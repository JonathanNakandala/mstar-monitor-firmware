//! The sibling firmwares answer DDC/CI through the maps in `emulator-rs/data/ddc/`.
//! Images come from the firmware library (git-ignored); tests skip with a message when an image is absent. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;

fn image(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(fragment) && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image {dir}/{fragment}");
    None
}

fn map(board: &str) -> DdcMap {
    let path = repo_file(&format!("emulator-rs/data/ddc/{board}.json")).unwrap();
    DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// A machine booted to the map's pass address, and the data of replies to each payload (one fresh run per payload).
fn replies(dir: &str, fragment: &str, board: &str, payloads: &[&[u8]]) -> Option<Vec<Vec<u8>>> {
    let flash = image(dir, fragment)?;
    let map = map(board);
    let target = BootTarget::Pc { stops: vec![map.main_loop], limit: 2_000_000_000 };
    let mut m = cache::boot_cached(&flash, &embedded(board).unwrap().without_pm_peer(), &target).unwrap().machine; // pre-peer
    let snapshot = m.snapshot();
    let mut out = Vec::new();
    for p in payloads {
        m.restore(&snapshot).unwrap();
        let r = DdcHost::with_map(&mut m, &[], map.clone()).send(p, 0, 2).unwrap();
        assert_eq!(r.ended, "replied", "{board}: {p:02x?}");
        out.push(r.data().to_vec());
    }
    Some(out)
}

fn check(dir: &str, fragment: &str, board: &str) {
    let payloads: [&[u8]; 4] = [&[1, 0x10], &[1, 0x03], &[7], &[0xF3, 0, 0]];
    let Some(r) = replies(dir, fragment, board, &payloads) else { return };
    assert_eq!(&r[0][..3], &[0x02, 0x00, 0x10], "{board}: Get VCP 10 answers with result 0");
    assert_eq!(&r[1][..3], &[0x02, 0x01, 0x03], "{board}: an unsupported code gets result 1");
    assert_eq!(r[2][0], 0x4E, "{board}: timing report");
    assert_eq!(r[3][0], 0xE3, "{board}: capabilities fragment");
}

#[test]
fn ktc_answers_ddc_through_its_map() {
    check("ktc-m27p20p", "ktc-m27p20p", "ktc-m27p20p");
}

#[test]
fn gp27u_answers_ddc_through_its_map() {
    check("cooler-master-gp27u", "gp27u_1.45", "cooler-master-gp27u");
}

/// As [`check`], but with an explicit map path and a fixed-step boot (`map.boot_steps`) instead of `run_until`: the
/// Samsung application parks in its standby self-loop, so running to `main_loop` would not return.
fn check_fixed_boot(dir: &str, fragment: &str, board: &str, ddc_map_path: &str) {
    let Some(flash) = image(dir, fragment) else { return };
    let path = repo_file(ddc_map_path).unwrap();
    let map = DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap();
    let target = match map.boot_steps {
        Some(n) => BootTarget::Steps(n),
        None => BootTarget::Pc { stops: vec![map.main_loop], limit: 2_000_000_000 },
    };
    let mut m = cache::boot_cached(&flash, &embedded(board).unwrap().without_pm_peer(), &target).unwrap().machine; // pre-peer
    let snapshot = m.snapshot();
    let payloads: [&[u8]; 4] = [&[1, 0x10], &[1, 0x03], &[7], &[0xF3, 0, 0]];
    let mut r = Vec::new();
    for p in &payloads {
        m.restore(&snapshot).unwrap();
        let rep = DdcHost::with_map(&mut m, &[], map.clone()).send(p, 0, 2).unwrap();
        assert_eq!(rep.ended, "replied", "{board}: {p:02x?}");
        r.push(rep.data().to_vec());
    }
    assert_eq!(&r[0][..3], &[0x02, 0x00, 0x10], "{board}: Get VCP 10 answers with result 0");
    assert_eq!(&r[1][..3], &[0x02, 0x01, 0x03], "{board}: an unsupported code gets result 1");
    assert_eq!(r[2][0], 0x4E, "{board}: timing report");
    assert_eq!(r[3][0], 0xE3, "{board}: capabilities fragment");
}

#[test]
fn samsung_1005_3_answers_ddc_through_its_map() {
    check_fixed_boot(
        "samsung-odyssey-g5-lc34g55t",
        "1005.3",
        "samsung-odyssey-g5",
        "emulator-rs/data/ddc/samsung-odyssey-g5.json",
    );
}

/// The 1012.1 update image needs its own map (`buffers`, `lengths` and `states` are RAM and shift between
/// firmware versions even though the poll, parser and checksum-hook code addresses do not).
#[test]
fn samsung_1012_1_answers_ddc_through_its_map() {
    check_fixed_boot(
        "samsung-odyssey-g5-lc34g55t",
        "1012.1",
        "samsung-odyssey-g5",
        "emulator-rs/data/ddc/samsung-odyssey-g5-1012.1.json",
    );
}

#[test]
fn a_short_set_vcp_is_applied_from_stale_bytes_on_the_siblings() {
    // D1 on the siblings: `03 10 00` (no value low byte) still sets brightness, from what the buffer held before.
    for (dir, frag, board) in
        [("ktc-m27p20p", "ktc-m27p20p", "ktc-m27p20p"), ("cooler-master-gp27u", "gp27u_1.45", "cooler-master-gp27u")]
    {
        let Some(flash) = image(dir, frag) else { continue };
        let map = map(board);
        let target = BootTarget::Pc { stops: vec![map.main_loop], limit: 2_000_000_000 };
        let mut m = cache::boot_cached(&flash, &embedded(board).unwrap().without_pm_peer(), &target).unwrap().machine; // pre-peer
        let before = DdcHost::with_map(&mut m, &[], map.clone()).get_vcp(0x10, 0).unwrap().data().to_vec();
        DdcHost::with_map(&mut m, &[], map.clone()).send(&[3, 0x10, 0x00], 0, 2).unwrap();
        let after = DdcHost::with_map(&mut m, &[], map.clone()).get_vcp(0x10, 0).unwrap().data().to_vec();
        assert_ne!(before[7], after[7], "{board}: the short Set changed brightness");
    }
}

#[test]
fn every_shipped_map_parses_and_names_a_board() {
    let dir = repo_file("emulator-rs/data/ddc").unwrap();
    let mut n = 0;
    for e in std::fs::read_dir(dir).unwrap().flatten() {
        let text = std::fs::read_to_string(e.path()).unwrap();
        let v: serde_json::Value = serde_json::from_str(&text).unwrap();
        let board = v["board"].as_str().unwrap();
        assert!(embedded_ids().contains(&board), "{board} is an embedded board");
        // A file with a map for each build is read through the board's builds.
        let maps = if v.get("builds").is_some() {
            let mut b = embedded(board).unwrap();
            let ids: Vec<String> = b.builds.iter().map(|b| b.id.clone()).collect();
            assert_eq!(v["builds"].as_object().unwrap().len(), ids.len(), "{board}: one map for each build");
            let of = |id: String| {
                b.build_id = Some(id);
                DdcMap::for_board(&b).unwrap().unwrap()
            };
            ids.into_iter().map(of).collect()
        } else {
            vec![DdcMap::from_json(&text).unwrap()]
        };
        assert!(maps.iter().all(|m| m.main_loop >= 0x20_0000 && m.parser >= 0x20_0000));
        n += 1;
    }
    assert!(n >= 4);
}

/// Each build was read by itself; the brightness answer is 50 of 100, and an unsupported code says so.
#[test]
fn every_dough_build_answers_ddc_through_its_own_map() {
    let ids: Vec<String> = embedded("dough-spectrum-one").unwrap().builds.iter().map(|b| b.id.clone()).collect();
    assert_eq!(ids.len(), 13);
    for id in ids {
        let Some(flash) = image("dough-spectrum-one", &format!("_{id}_update-image")) else { continue };
        let mut m = Machine::from_board(&flash, embedded("dough-spectrum-one").unwrap()).unwrap();
        assert_eq!(m.board().build_id.as_deref(), Some(id.as_str()));
        let map = DdcMap::for_board(m.board()).unwrap().unwrap();
        m.run_until(&[map.main_loop], 600_000_000).unwrap();
        let start = m.snapshot();
        let mut ask = |p: &[u8]| {
            m.restore(&start).unwrap();
            let r = DdcHost::with_map(&mut m, &[], map.clone()).send(p, 0, 2).unwrap();
            assert_eq!(r.ended, "replied", "{id}: {p:02x?}");
            r.data().to_vec()
        };
        assert_eq!(ask(&[1, 0x10]), [0x02, 0, 0x10, 0, 0, 100, 0, 50], "{id}");
        assert_eq!(ask(&[1, 0x03])[..3], [0x02, 1, 0x03], "{id}");
        assert!(ask(&[0xF3, 0, 0]).starts_with(b"\xe3\0\0(prot(monitor)"), "{id}");
    }
}
