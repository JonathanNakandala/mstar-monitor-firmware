//! The proposal, overlay, apply and re-run behaviour on synthetic programs: nothing is applied by itself, applying is
//! idempotent, the overlay is a separate file, and a re-run reports the next unknown with the progress.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::*;
use emu_discover::{Class, Config, End, History, Model, Options, Overlay, discover, text, to_json};
use emu_machine::embedded;

/// Poll for bit 0x80, then an identity compare of a second register against 0x5a, then park.
fn two_step_program() -> Vec<u8> {
    let mut w = load_reg();
    w.extend([
        lbz(4, 3, 0),
        andi(4, 4, 0x80),
        sfeqi(4, 0),
        bf(-12), // 0x108..0x114: poll REG
        lbz(4, 3, 4),
        sfnei(4, 0x5a),
        bf(8),
        j(0),
        j(0), // 0x118..: REG+4 identity compare
    ]);
    image(&[(START, w)])
}

fn opts() -> Options {
    Options {
        cfg: Config { steps: 5000, poll_stop: 50 },
        use_board_table: false,
        borrow_from: Some(Vec::new()),
        skip_boards: Vec::new(),
        start_table: None,
    }
}

fn pass(img: &[u8], o: &Overlay) -> emu_discover::Report {
    discover(img, embedded("dell-up2718q").unwrap(), o, &opts()).unwrap()
}

#[test]
fn discovery_proposes_and_applies_nothing_by_itself() {
    let img = two_step_program();
    let overlay = Overlay::default();
    let r = pass(&img, &overlay);
    assert_eq!(r.run.end, End::PollBlocked { address: REG, pc: 0x108 });
    assert_eq!(r.proposals.len(), 1);
    assert_eq!(r.proposals[0].class, Class::PollWait);
    assert_eq!(r.proposals[0].model, Model::Fixed(0x80));
    assert!(overlay.rows.is_empty());
    let j = to_json(&r);
    assert_eq!(j["schema"], "emu.discover/1");
    assert_eq!(j["proposals"][0]["status"], "proposed");
    assert_eq!(j["proposals"][0]["model"]["kind"], "fixed_read");
    assert_eq!(j["unknown_reads"][0]["class"], "poll-wait");
}

#[test]
fn applying_moves_the_boot_on_to_the_next_unknown_and_is_idempotent() {
    let img = two_step_program();
    let mut overlay = Overlay::default();
    let first = pass(&img, &overlay);
    assert!(overlay.add(&first.proposals[0]));
    overlay.history.push(History {
        instructions: first.run.icount,
        end: "poll".into(),
        applied: vec!["P0001".into()],
        poll_stop: 50,
    });
    assert!(!overlay.add(&first.proposals[0]), "a second apply of the same row changes nothing");
    assert_eq!(overlay.rows.len(), 1);

    let second = pass(&img, &overlay);
    assert_eq!(second.run.end, End::Budget);
    assert_eq!(second.overlay_rows, 1);
    assert_eq!(second.previous, Some(first.run.icount));
    assert!(second.run.icount > first.run.icount);
    let next = &second.run.reads[0];
    assert_eq!((next.address, next.class), (REG + 4, Class::IdentityCompare));
    assert_eq!(second.proposals[0].model, Model::Fixed(0x5a));
    let t = text(&second);
    assert!(t.contains("progress: instructions reached") && t.contains("overlay rows 1"), "{t}");
    assert!(t.contains("next unknown: 0xa0f00104"), "{t}");
}

#[test]
fn overlay_round_trips_through_its_file_and_exports_registers_json() {
    let img = two_step_program();
    let mut overlay = Overlay::default();
    let r = pass(&img, &overlay);
    overlay.add(&r.proposals[0]);
    let dir = std::env::temp_dir().join(format!("emu_discover_overlay_{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("overlay.json");
    overlay.save(&path).unwrap();
    let back = Overlay::load(&path).unwrap();
    assert_eq!(back, overlay);
    assert!(Overlay::load(&dir.join("missing.json")).unwrap().rows.is_empty());
    let table = emu_bus::StrictTable::load(&back.registers_text()).unwrap();
    assert!(table.allows(REG, emu_bus::Kind::Read, 0));
    std::fs::write(&path, "{\"schema\": \"other\"}").unwrap();
    assert!(Overlay::load(&path).is_err());
}

#[test]
fn a_self_clear_row_is_modelled_as_a_boot_stub_device() {
    // Writes the start bit and waits for it to clear: unresolved with the latch, resolved by the overlay's self-clear row.
    let mut w = load_reg();
    w.extend([ori(5, 0, 0x80), sb(3, 0, 5), lbz(4, 3, 0), andi(4, 4, 0x80), sfnei(4, 0), bf(-12), j(0)]);
    let img = image(&[(START, w)]);
    let mut overlay = Overlay::default();
    let first = pass(&img, &overlay);
    assert!(matches!(first.run.end, End::PollBlocked { .. }), "{:?}", first.run.end);
    assert_eq!(first.proposals[0].model, Model::SelfClear(0x80));
    overlay.add(&first.proposals[0]);
    let second = pass(&img, &overlay);
    assert_eq!(second.run.end, End::Budget);
    assert!(second.run.reads.is_empty());
}

#[test]
fn a_read_of_an_address_that_only_has_a_write_row_adds_the_read_access() {
    // The firmware stores to REG+4 first, then a later pass reads it: the overlay row grows to rw instead of staying w.
    let mut w = load_reg();
    w.extend([ori(5, 0, 1), sb(3, 4, 5), lbz(4, 3, 4), j(0)]);
    let img = image(&[(START, w)]);
    let mut overlay = Overlay::default();
    let first = pass(&img, &overlay);
    let read = first.proposals.iter().find(|p| p.access.contains('r')).expect("the read is proposed").clone();
    let mut write_only = read.clone();
    write_only.access = "w";
    assert!(overlay.add(&write_only));
    assert!(overlay.add(&read), "the read access is added to the row");
    assert!(overlay.rows.iter().any(|r| r.address == read.address && r.access.contains('r') && r.access.contains('w')));
    assert!(!overlay.add(&read));
}
