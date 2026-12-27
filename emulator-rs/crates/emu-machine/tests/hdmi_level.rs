//! A change to the HDMI rows (level event word `0x170264`, capture h-total register served) against the
//! firmware: the UI state timeline and the port record 2 after 14,000 ticks, with the change (default) and with the spec's
//! one-shot event (`level_event: false`). `#[ignore]`d: boots 68 million instructions (release).
//! `cargo test --release -p emu-machine --test hdmi_level -- --ignored --nocapture`
#![allow(
    clippy::format_push_string,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code
)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_bus::StrictTable;
use emu_devices::scenario::{Options, Scenario};
use emu_machine::{Machine, Session, registers_path};
use emu_testkit::skip_unless;
use hdmi_support::{PORT_RECORDS, SOURCE_AT, UI_STATE, boot, machine, word};

/// Returns the report text and `(ended, port record 2 state, +0x1c low byte, HDMI record kind, +0x4b)`.
fn timeline(
    image: &[u8],
    eeprom: &[u8],
    snapshot: &[u8],
    opts: &Options,
    learn: bool,
) -> (String, (String, u32, u32, u32, u8)) {
    let mut m: Machine = machine(image, learn, eeprom);
    m.restore(snapshot).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    m.attach_scenario(Scenario::from_embedded(&["hdmi_1080p60_rgb"], opts).unwrap());
    let mut out = String::new();
    let mut last = 0xFFu8;
    let mut ended = "time".to_owned();
    while session.elapsed(&mut m).unwrap() < 14_000 {
        if let Err(e) = session.run(&mut m, 250) {
            ended = format!("stopped: {e}");
            break;
        }
        let ui = m.read_memory(UI_STATE, 1).unwrap()[0];
        if ui != last {
            out.push_str(&format!("  tick {:>6}: ui {ui:#04x}\n", session.elapsed(&mut m).unwrap()));
            last = ui;
        }
    }
    let rec = |off: u32| word(&m, PORT_RECORDS + 0x60 * 2 + off);
    let facts = (
        ended.clone(),
        rec(8),
        rec(0x1C) & 0xFF,
        word(&m, 0x0048_82DC) & 0xFF,
        m.read_memory(0x0048_82DC + 0x4B, 1).unwrap()[0],
    );
    out.push_str(&format!(
        "  end ({ended}): port record 2 state {} +0x1c {:#x} +0x22 {}; hdmi record 0 kind {} +0x4b {}\n",
        rec(8),
        rec(0x1C),
        rec(0x22) & 0xFFFF,
        word(&m, 0x0048_82DC) & 0xFF,
        m.read_memory(0x0048_82DC + 0x4B, 1).unwrap()[0]
    ));
    (out, facts)
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn level_event_and_htotal_lock_the_1080p_row() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let blank = boot(&image, None);
    let mut e = blank.eeprom.clone();
    e[SOURCE_AT] = 1;
    let b = boot(&image, Some(&e));
    let _ = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    for (name, opts) in [
        ("(level event, h-total)", Options::default()),
        ("spec one-shot event", Options { level_event: false, ..Options::default() }),
    ] {
        for learn in [false, true] {
            let (text, facts) = timeline(&image, &b.eeprom, &b.snapshot, &opts, learn);
            eprintln!("{name} [{}]\n{text}", if learn { "learn" } else { "strict" });
            if opts.level_event {
                // The lock row runs strict-clean (no unlisted register) for the bounded run and locks.
                assert_eq!(facts, ("time".to_owned(), 4, 0x40, 4, 0), "{name} [learn: {learn}]");
            } else {
                assert_eq!((facts.1, facts.2), (0, 0xC), "the spec 1.0.0 one-shot never locks");
            }
        }
    }
}
