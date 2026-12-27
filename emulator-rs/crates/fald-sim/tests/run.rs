//! The CLI's library path: scene lookup, a still run and the files written.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::float_cmp,
    clippy::cast_precision_loss
)]

use fald_sim::png;
use fald_sim::run::{Config, scene_names, simulate, source, write_outputs};

#[test]
fn names_resolve() {
    assert_eq!(scene_names().len(), 8 + 10 + 9);
    assert!(source("nonsense").is_none());
    assert!(source("still_dot20").is_some() && source("dot20").is_some() && source("vid_blink").is_some());
    assert!(source("scn_blink").is_some() && source("still_blink").is_none());
}

#[test]
fn still_run_writes_readable_files() {
    let src = source("still_dot20").unwrap();
    let shown =
        simulate(&src, &Config { params: fald_core::Params { blend: 8, ..Default::default() }, ..Config::default() });
    assert_eq!(shown.len(), 1);
    let halo = shown[0].metrics.halo.unwrap();
    assert!(halo.max_nits > 0.0 && shown[0].metrics.highlight_nits > 100.0);
    let dir = std::env::temp_dir().join(format!("fald_sim_test_{}", std::process::id()));
    let paths = write_outputs("still_dot20", &shown, &dir).unwrap();
    assert_eq!(paths.len(), 5);
    let img = png::decode(&std::fs::read(dir.join("lum_0000.png")).unwrap()).unwrap();
    assert_eq!((img.width, img.height, img.channels), (768, 432, 1));
    assert!(img.data.iter().any(|&v| v > 100));
    let html = std::fs::read_to_string(dir.join("index.html")).unwrap();
    assert!(!html.contains("http"));
    for p in paths {
        std::fs::remove_file(p).unwrap();
    }
    std::fs::remove_dir(dir).unwrap();
}
