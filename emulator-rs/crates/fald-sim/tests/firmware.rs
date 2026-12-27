//! The Dell firmware's six FALD stages (run in the Rust emulator by `simulators/fald_sim/firmware_runner.py`) against the
//! `fald-core` port. Skipped with a message when the Dell dump, poetry or a fresh `libemu_ffi` is absent.
//! The full scene set is `#[ignore]` (frame generation is slow in debug): `cargo test --release -p fald-sim --test firmware -- --ignored`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use std::collections::BTreeMap;

use fald_sim::firmware::{Case, Options, SceneResult, cases, compare, repo, report, run, unavailable};
use fald_sim::run::scene_names;

fn guard() -> bool {
    if let Some(why) = unavailable() {
        eprintln!("SKIPPED (firmware runner unavailable): {why}");
        return false;
    }
    true
}

fn gather(names: &[String]) -> Vec<Case> {
    std::thread::scope(|s| {
        let handles: Vec<_> = names.iter().map(|n| s.spawn(move || cases(n).unwrap())).collect();
        handles.into_iter().flat_map(|h| h.join().unwrap()).collect()
    })
}

fn assert_equal(results: &BTreeMap<String, SceneResult>, text: &str) {
    assert!(results.values().all(|r| r.bad == [0; 6] && r.dimmer_bad == 0), "{text}");
}

#[test]
fn unknown_scene_and_lead_in() {
    assert!(cases("nonsense").is_none());
    let c = cases("scn_blink").unwrap();
    assert!(c.len() > 120 && c[0].avg == c[1].avg, "lead-in copies of frame 0 come first");
    assert_eq!(cases("vid_blink").unwrap().len(), 120);
    assert_eq!(cases("still_dot20").unwrap().len(), 1);
}

#[test]
fn stills_and_a_short_scene_equal_the_port() {
    if !guard() {
        return;
    }
    let mut names: Vec<String> = scene_names().into_iter().filter(|n| n.starts_with("still_")).collect();
    names.push("scn_blink".into());
    let all = gather(&names);
    let r = run(&all, &Options { shards: 3, ..Options::default() }).unwrap();
    assert_eq!(r.params.strength, 255, "the default run holds the HDR mode strength");
    let results = compare(&all, &r);
    let text = report(&results, &r);
    println!("{text}");
    assert_equal(&results, &text);
    assert_eq!(results.len(), 9);
}

#[test]
fn patched_image_and_other_strength_equal_the_port() {
    if !guard() {
        return;
    }
    let patch = repo().join("mstarfw/patches/fald-fade-192-240.toml");
    let all: Vec<Case> = cases("scn_step").unwrap().into_iter().take(90).collect();
    let r = run(&all, &Options { shards: 1, patch: Some(patch), blend: 3, strength: Some(100) }).unwrap();
    assert_eq!((r.params.up, r.params.down, r.params.blend), (192, 240, 3));
    assert_eq!(r.params.strength, 100);
    let results = compare(&all, &r);
    let text = report(&results, &r);
    println!("{text}");
    assert_equal(&results, &text);
    let stock = run(&all, &Options { shards: 1, blend: 3, strength: Some(100), ..Options::default() }).unwrap();
    assert_eq!((stock.params.up, stock.params.down), (246, 246));
    assert_ne!(
        stock.frames[&("scn_step".to_string(), 40)][2],
        r.frames[&("scn_step".to_string(), 40)][2],
        "the patch changes the temporal output"
    );
}

#[test]
#[ignore = "full scene set: run with --release -- --ignored"]
fn full_scene_set_equals_the_port_at_300_updates_per_second() {
    if !guard() {
        return;
    }
    let names = scene_names();
    let all = gather(&names);
    let r = run(&all, &Options { shards: 6, ..Options::default() }).unwrap();
    let results = compare(&all, &r);
    let text = report(&results, &r);
    println!("scenes run: {}\n{text}", names.join(" "));
    assert_equal(&results, &text);
    assert_eq!(results.len(), names.len());
    assert!(r.rate >= 300.0, "{:.0} updates/s", r.rate);
}
