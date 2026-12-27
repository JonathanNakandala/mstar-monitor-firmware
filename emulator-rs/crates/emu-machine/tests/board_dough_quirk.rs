//! The Dough profile's per-build hello words and a plain boot. The ready wait is answered by the stubbed
//! R2 (`stub_r2.rs`), which replaced the RAM-write quirk of that task.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use emu_machine::{Board, Machine, embedded};
use std::path::Path;

const ID: &str = "es07d";

fn hello(board: &Board) -> Vec<u8> {
    let peer = board.pm_peer().expect("Dough has a front-end peer");
    peer.answers.iter().find(|a| a.class == 0x70).expect("hello answer").payload.clone()
}

fn image(build: &str) -> Option<Vec<u8>> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4/dough-spectrum-one");
    let prefix = format!("dough-spectrum-one_{build}_update-image_");
    let entry = std::fs::read_dir(dir)
        .ok()?
        .filter_map(Result::ok)
        .find(|e| e.file_name().to_string_lossy().starts_with(&prefix))?;
    emu_core::dump::read(entry.path()).ok()
}

#[test]
fn no_build_writes_ram_for_the_ready_wait() {
    let board = embedded("dough-spectrum-one").unwrap();
    assert!(board.quirks.iter().all(|q| q.patch.is_none()), "only the note");
    assert_eq!(board.builds.len(), 13);
    for build in &board.builds {
        assert!(build.id.starts_with(ID));
        let b = board.with_build(build).unwrap();
        assert!(b.quirks.iter().all(|q| q.patch.is_none()), "{}: {:?}", build.id, b.quirks);
    }
}

#[test]
fn hello_words_follow_the_build() {
    let board = embedded("dough-spectrum-one").unwrap();
    let of = |id: &str| {
        let build = board.builds.iter().find(|b| b.id == id).unwrap();
        hello(&board.with_build(build).unwrap())
    };
    assert_eq!(of("es07d02-101"), [0xc0, 0, 0, 4]);
    assert_eq!(of("es07d03-102"), [0xb0, 0, 0, 3]);
    assert_eq!(of("es07dc9-101"), [0xb0, 0, 0, 8]);
    assert_eq!(hello(&board), [0xb0, 0, 0, 8], "the board default");
    // Switching the peer off survives the build overlay.
    let off = board.clone().without_pm_peer();
    for build in &off.builds {
        assert!(off.with_build(build).unwrap().pm_peer().is_none(), "{}", build.id);
    }
}

#[test]
fn without_quirks_survives_the_build_overlay_and_children_get_none() {
    let off = embedded("dough-spectrum-one").unwrap().without_quirks();
    assert!(off.quirks.is_empty());
    for build in &off.builds {
        assert!(off.with_build(build).unwrap().quirks.is_empty(), "{}", build.id);
    }
    let child = Board::parse(r#"{"extends":"dough-spectrum-one","id":"dough-child"}"#).unwrap();
    assert!(child.quirks.is_empty());
    for build in &child.builds {
        assert!(child.with_build(build).unwrap().quirks.is_empty(), "{}", build.id);
    }
}

#[test]
fn a_ram_write_is_validated() {
    let parse = |address: &str| {
        Board::parse(&format!(
            r#"{{"extends":"hp-u28","id":"hp-child","quirks":{{"status":"proposed","entries":[{{"id":"a",
            "kind":"ram_write","evidence":"t","at":"0x1000"{address},"expect":"0000","replace":"0100"}}]}}}}"#
        ))
    };
    let p = parse(r#","address":"0x2000""#).unwrap().quirks[0].patch.clone().unwrap();
    assert_eq!((p.at, p.target, p.once), (0x1000, 0x2000, true));
    assert!(parse("").is_err(), "no address");
    assert!(parse(r#","address":"0xa0000000""#).is_err(), "not RAM");
}

/// `Machine::from_board` with nothing posted and nothing written: what `emu run` does.
fn boots(build: &str) {
    let Some(img) = image(build) else {
        eprintln!("skipped: no image of {build}");
        return;
    };
    let mut m = Machine::from_board(&img, embedded("dough-spectrum-one").unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 1_500_000_000).unwrap();
    assert_eq!(m.cpu.pc, main_loop, "{build}: at instruction {}", m.cpu.icount);
    assert!(m.quirk_log().is_empty(), "{build}");
    assert!(m.r2_ready(), "{build}");
    eprintln!("{build}: main loop at instruction {}", m.cpu.icount);
    for pass in 0..40 {
        m.run_until(&[main_loop], 50_000_000).unwrap_or_else(|e| panic!("{build}: pass {pass}: {e}"));
        assert_eq!(m.cpu.pc, main_loop, "{build}: pass {pass}");
    }
}

#[test]
#[ignore = "boots all 13 Dough builds"]
fn every_build_reaches_the_main_loop_plainly() {
    for build in &embedded("dough-spectrum-one").unwrap().builds {
        boots(&build.id);
    }
}
