//! Every scene run through a whole `Dimmer` (lead-in copies, then every frame): the duty and status sequences must
//! match those of the pure-Python reference (`simulators/fald_sim/core_ref.py`) by their four sums. The `PyO3` bridge
//! (`simulators/fald_sim/tests/test_core_bridge.py`) is checked against the same file.
#![allow(clippy::indexing_slicing, clippy::unwrap_used)] // test helpers
mod common;

use common::{Vectors, firmware};
use fald_core::patterns::{STILL_NAMES, still};
use fald_core::scene::Scene;
use fald_core::{Curve, Dimmer, Grid, Params, Spatial, scenarios, video};

fn scene(name: &str) -> Scene {
    if let Some(n) = name.strip_prefix("scn_") {
        scenarios::scene(n).unwrap()
    } else if let Some(n) = name.strip_prefix("vid_") {
        video::scene(n).unwrap()
    } else {
        let f = still(name.strip_prefix("still_").unwrap()).unwrap();
        Scene::bare(1, Box::new(move |_| f.clone()))
    }
}

fn tuned() -> Params {
    Params {
        blend: 5,
        input_curve: Curve::Index(1),
        output_curve: Curve::Table((0..256).map(|i| i * 7 % 251).collect()),
        weights: [10, 20, 30, 40, 255],
        spatial: Spatial::Rings,
        up: 200,
        down: 240,
        per_zone: true,
        max_speed: 6,
        strength: 200,
        min_clamp: 3,
        global_strength: 230,
        level16: 40000,
        budget: 100_000,
        ..Params::default()
    }
}

fn sums(duty: &[Grid], status: &[i64]) -> Vec<i64> {
    let flat = duty.iter().flat_map(|g| g.data().iter().copied());
    let weighted = |it: &mut dyn Iterator<Item = i64>| it.zip(1_i64..).map(|(v, k)| v * k).sum::<i64>();
    vec![flat.clone().sum(), weighted(&mut flat.clone()), status.iter().sum(), weighted(&mut status.iter().copied())]
}

#[test]
fn scene_duty_matches_the_python_reference() {
    let v = Vectors::load(include_str!("../vectors/scene_duty.tsv"));
    let fw = firmware(&Vectors::load(include_str!("../vectors/stages.tsv")));
    let mut names: Vec<String> = STILL_NAMES.iter().map(|n| format!("still_{n}")).collect();
    names.extend(scenarios::NAMES.iter().map(|n| format!("scn_{n}")));
    names.extend(video::NAMES.iter().map(|n| format!("vid_{n}")));
    assert_eq!(names.len(), 27);
    for name in names {
        let sc = scene(&name);
        let first = sc.frame(0).block_stats();
        let mut zones = vec![first; sc.lead_in];
        zones.extend((0..sc.len).map(|i| sc.frame(i).block_stats()));
        for (tag, p) in [("default", Params::default()), ("tuned", tuned())] {
            let case = format!("{name}@{tag}");
            let mut d = Dimmer::new(fw.clone(), p);
            let (duty, status): (Vec<Grid>, Vec<i64>) = zones.iter().map(|(a, m)| d.frame(a, m)).unzip();
            assert_eq!(duty.len() as i64, v.one(&case, "fed"), "{case} fed");
            assert_eq!(sums(&duty, &status), v.ints(&case, "sums"), "{case}");
        }
    }
}
