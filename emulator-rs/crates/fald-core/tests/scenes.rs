//! Every still and every scene against the Python generators: pixel checksums, probes and statistics.
#![allow(clippy::indexing_slicing, clippy::unwrap_used)] // test helpers
mod common;

use common::Vectors;
use fald_core::patterns::{STILL_NAMES, still};
use fald_core::scene::{Probe, Scene};
use fald_core::{scenarios, video};

fn v() -> Vectors {
    Vectors::load(include_str!("../vectors/scenes.tsv"))
}

fn checksum_of(f: &fald_core::Frame) -> Vec<i64> {
    let (a, b) = f.checksum();
    vec![a as i64, b as i64]
}

fn parse_probes(text: &str) -> Vec<Probe> {
    text.split(';')
        .filter(|s| !s.is_empty())
        .map(|p| {
            let t: Vec<&str> = p.split(':').collect();
            let n = |i: usize| t[i].parse::<i64>().unwrap();
            Probe::new(t[0], (n(1), n(2), n(3), n(4)), t[5].parse().unwrap())
        })
        .collect()
}

fn check_frames(v: &Vectors, case: &str, sc: &Scene) {
    assert_eq!(sc.len as i64, v.one(case, "len"), "{case} len");
    let (idx, sums) = (v.ints(case, "idx"), v.ints(case, "sums"));
    for (k, &i) in idx.iter().enumerate() {
        assert_eq!(checksum_of(&sc.frame(i as usize)), sums[2 * k..2 * k + 2], "{case} frame {i}");
    }
}

#[test]
fn stills_match() {
    let v = v();
    for name in STILL_NAMES {
        let case = format!("still_{name}");
        let f = still(name).unwrap();
        assert_eq!(checksum_of(&f), v.ints(&case, "sum"), "{case}");
        let (avg, peak) = f.block_stats();
        assert_eq!(avg.data(), v.ints(&case, "avg"), "{case} avg");
        assert_eq!(peak.data(), v.ints(&case, "max"), "{case} max");
    }
}

#[test]
fn scenarios_match() {
    let v = v();
    for name in scenarios::NAMES {
        let case = format!("scn_{name}");
        let sc = scenarios::scene(name).unwrap();
        check_frames(&v, &case, &sc);
        assert_eq!(sc.lead_in as i64, v.one(&case, "lead_in"), "{case} lead_in");
        for i in v.ints(&case, "idx") {
            assert_eq!(sc.probes(i as usize), parse_probes(v.raw(&case, &format!("probes{i}"))), "{case} probes {i}");
        }
    }
}

#[test]
fn scenario_statistics_match() {
    let v = v();
    for (name, i) in [("stars", 0), ("stars", 40), ("fast", 0), ("fast", 35)] {
        let case = format!("scn_{name}_stats{i}");
        let s = scenarios::scene(name).unwrap().frame(i).stats(4, 3);
        assert_eq!(s.avg.data(), v.ints(&case, "avg"), "{case}");
        assert_eq!(s.max.data(), v.ints(&case, "max"), "{case}");
        assert_eq!(s.sub_avg.data(), v.ints(&case, "sub_avg"), "{case}");
        assert_eq!(s.sub_max.data(), v.ints(&case, "sub_max"), "{case}");
    }
}

#[test]
fn video_scenes_match() {
    let v = v();
    for name in video::NAMES {
        let case = format!("vid_{name}");
        let sc = video::scene(name).unwrap();
        check_frames(&v, &case, &sc);
        if v.has(&case, "stats_at") {
            let s = sc.frame(v.one(&case, "stats_at") as usize).stats(2, 3);
            let vc = format!("{case}_vstats");
            assert_eq!(s.avg.data(), v.ints(&vc, "avg"), "{vc}");
            assert_eq!(s.max.data(), v.ints(&vc, "max"), "{vc}");
            assert_eq!(s.sub_avg.data(), v.ints(&vc, "sub_avg"), "{vc}");
            assert_eq!(s.sub_max.data(), v.ints(&vc, "sub_max"), "{vc}");
        }
    }
}
