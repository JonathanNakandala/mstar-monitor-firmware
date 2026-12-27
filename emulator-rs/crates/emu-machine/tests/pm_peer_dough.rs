//! The Dough `pm_peer` group and the narrow `no_key_range` exception. Default tier: the loader
//! accepts an empty `pm_image.masked` only with the acknowledgement and PM image hashes the decision covers. Ignored
//! tier: the two Dough PM images boot with the peer, each to its own main-loop top, and the front-end link gets replies.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Board, Machine, embedded};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const DOUGH: &str = include_str!("../../../data/boards/dough-spectrum-one.json");
const KTC: &str = include_str!("../../../data/boards/ktc-m27p20p.json");

fn with(base: &str, edit: impl FnOnce(&mut Value)) -> Result<Board, String> {
    let mut v: Value = serde_json::from_str(base).unwrap();
    edit(&mut v["pm_peer"]);
    Board::parse(&v.to_string()).map_err(|e| e.to_string())
}

fn refused(edit: impl FnOnce(&mut Value), what: &str) {
    let err = with(DOUGH, edit).expect_err("must be refused");
    assert!(err.contains(what), "error {err:?} does not name {what}");
}

#[test]
fn dough_carries_the_acknowledged_peer_with_a_stop_per_build() {
    let p = embedded("dough-spectrum-one").unwrap().pm_peer().unwrap();
    assert!(p.masked.is_empty() && p.attach_by_default);
    assert_eq!(p.image_sha12, ["614504b1b8fb", "8d0ced64085b"]);
    assert_eq!((p.stop_pc.value, p.stop_pc_by_image["8d0ced64085b"].value), (0x9574, 0x9592));
    let got: Vec<(u8, u8)> = p.acks.iter().map(|a| (a.class, a.command)).collect();
    let acked = [(0x60, 0x00), (0x60, 0x10), (0x60, 0x02), (0x80, 0x04), (0x20, 0x0e), (0x60, 0x06)];
    assert_eq!(got[..6], acked, "posted at start-up");
    assert_eq!(got[6..], [(0x20, 0x0c), (0x20, 0x10), (0x40, 0x01), (0x20, 0x00), (0x20, 0x03)]);
    // the hello word is what the application's compare expects, not a word read from the chip.
    let answered: Vec<(u8, u8)> = p.answers.iter().map(|a| (a.class, a.command)).collect();
    assert_eq!(answered, [(0x30, 0xff), (0x70, 0xff)]);
}

#[test]
fn an_empty_masked_list_is_accepted_with_the_acknowledgement() {
    assert!(with(DOUGH, |_| {}).is_ok());
    // One covered image is enough; the Samsung G5 images are covered too.
    let samsung = |p: &mut Value| {
        p["pm_image"]["image_sha12"] = json!(["8766aa9d115a", "b12c4d1e486f"]);
        p["boot"].as_object_mut().unwrap().remove("stop_pc_by_image");
    };
    assert!(with(DOUGH, samsung).is_ok());
}

#[test]
fn an_empty_masked_list_without_the_acknowledgement_is_refused_as_before() {
    refused(
        |p| {
            p["pm_image"].as_object_mut().unwrap().remove("no_key_range");
        },
        "$.pm_peer.pm_image.masked: at least one range (a PM image is never loaded unmasked)",
    );
    // The same for the KTC profile with its key range removed and no acknowledgement.
    let err = with(KTC, |p| p["pm_image"]["masked"] = json!([])).unwrap_err();
    assert!(err.contains("at least one range"), "{err}");
}

#[test]
fn a_wrong_or_misplaced_acknowledgement_is_refused() {
    refused(|p| p["pm_image"]["no_key_range"] = json!("something else"), "$.pm_peer.pm_image.no_key_range");
    refused(|p| p["pm_image"]["no_key_range"] = json!(true), "$.pm_peer.pm_image.no_key_range");
    refused(|p| p["pm_image"]["no_key_range"] = json!(""), "$.pm_peer.pm_image.no_key_range");
    // Not with a masked range, and not by itself on the KTC profile.
    let err = with(KTC, |p| p["pm_image"]["no_key_range"] = json!("reviewed-no-key-range")).unwrap_err();
    assert!(err.contains("$.pm_peer.pm_image.no_key_range: only with an empty masked list"), "{err}");
}

#[test]
fn an_image_the_decision_does_not_cover_is_refused() {
    refused(|p| p["pm_image"]["image_sha12"] = json!(["614504b1b8fb", "0123456789ab"]), "0123456789ab is not covered");
    refused(|p| p["pm_image"]["image_sha12"] = json!([]), "$.pm_peer.pm_image.image_sha12");
    refused(
        |p| {
            p["pm_image"].as_object_mut().unwrap().remove("image_sha12");
        },
        "image_sha12",
    );
    refused(|p| p["pm_image"]["image_sha12"] = json!(["ABC"]), "$.pm_peer.pm_image.image_sha12[0]");
    refused(
        |p| p["boot"]["stop_pc_by_image"]["0123456789ab"] = p["boot"]["stop_pc"].clone(),
        "not in pm_image.image_sha12",
    );
}

fn dough_image(fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file("firmware-library/mstar/mst9u4/dough-spectrum-one")?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(fragment)
            && name.contains("update-image")
            && std::path::Path::new(&name).extension().is_some_and(|x| x == "bin")
        {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no Dough image {fragment}");
    None
}

fn boots_with_peer(fragment: &str, stop: u32) {
    let Some(img) = dough_image(fragment) else { return };
    let m = Machine::from_board(&img, embedded("dough-spectrum-one").unwrap()).unwrap();
    let note = m.pm_peer_note().unwrap().to_owned();
    assert!(note.starts_with("pm peer: attached"), "{fragment}: {note}");
    assert_eq!(u32::from(m.pm_core().unwrap().pc), stop, "{fragment}: the PM stops at its main-loop top");
}

#[test]
#[ignore = "Dough image from the firmware library"]
fn the_es07dc9_pm_image_boots_to_0x9574() {
    boots_with_peer("es07dc9-101", 0x9574);
}

#[test]
#[ignore = "Dough image from the firmware library"]
fn the_es07d02_pm_image_boots_to_0x9592() {
    boots_with_peer("es07d02-101", 0x9592);
}

#[test]
#[ignore = "Dough image from the firmware library"]
fn an_image_not_listed_by_the_profile_is_not_attached() {
    let Some(img) = dough_image("es07d02-101") else { return };
    let only_dc9 = |p: &mut Value| {
        p["pm_image"]["image_sha12"] = json!(["614504b1b8fb"]);
        p["boot"].as_object_mut().unwrap().remove("stop_pc_by_image");
    };
    let board = with(DOUGH, only_dc9).unwrap();
    let m = Machine::from_board(&img, board).unwrap();
    let note = m.pm_peer_note().unwrap();
    assert!(note.starts_with("pm peer: not attached") && note.contains("8d0ced64085b"), "{note}");
    assert!(m.pm_core().is_none());
}

/// Byte address of register index `idx` of bank 0x1033 (even: low byte of a pair, odd: high byte).
const fn reg(idx: u32) -> u32 {
    0xA000_0000 + 2 * (0x10_3300 + idx) - (idx & 1)
}

/// The application's side of a request (class, command, header, doorbell), as the PM link tests do it; the real Dough
/// PM code then forwards it on UART 1 and the profile's front end answers.
#[test]
#[ignore = "Dough image from the firmware library"]
fn the_front_end_link_gets_replies_on_dough() {
    for fragment in ["es07dc9-101", "es07d02-101"] {
        let Some(img) = dough_image(fragment) else { continue };
        let mut m = Machine::from_board(&img, embedded("dough-spectrum-one").unwrap()).unwrap();
        for (i, v) in [(0xc2, 0x20), (0xc3, 0x0c), (0xc4, 1), (0xc0, 1)] {
            m.write_memory(reg(i), &[v]).unwrap();
        }
        m.tick().unwrap();
        for _ in 0..40 {
            m.cpu.icount += 2 * 100_000;
            m.tick().unwrap();
        }
        let fe = m.pm_front_end().unwrap();
        let fe = fe.borrow();
        let frames: Vec<(u8, u8, bool)> =
            fe.frames().iter().map(|l| (l.frame.class, l.frame.command, l.answered)).collect();
        let s = m.pm_status().unwrap();
        eprintln!("{fragment}: {} frames, {} unanswered, {s:?}, {frames:?}", frames.len(), fe.unanswered());
        assert!(s.activated && s.error.is_none(), "{fragment}: {s:?}");
        assert!(frames.contains(&(0x20, 0x0c, true)), "{fragment}: the request was not forwarded and answered");
    }
}
