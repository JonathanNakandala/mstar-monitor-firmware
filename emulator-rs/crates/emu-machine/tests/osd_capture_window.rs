//! The first `menu` press on a strict machine with no input signal reaches the OSD input-timing line and reads the
//! capture-window registers of `emu_devices::capture_window` (they were the only unmodelled registers of the scenario).
//! `#[ignore]`d (boots the stock image): `cargo test --release -p emu-machine --test osd_capture_window -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{patched_image, stock_image};
use emu_machine::Session;
use emu_machine::cache::{self, BootTarget};
use emu_testkit::skip_unless;
use serde_json::Value;
use std::cell::Cell;
use std::rc::Rc;

/// `osd_draw_input_timing` (label 0x258ee4, the application is linked 0x3800 above the listing) [C].
const DRAW_INPUT_TIMING: u32 = 0x25_C6E4;
/// `riu_read_u8` (label 0x23ec02): every register read of the application goes through it [C].
const RIU_READ_U8: u32 = 0x24_2402;
const MENU: u32 = 0x10;

fn noop_module_runs() -> Value {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/accuracy_goldens.json");
    let g: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    g["menu"]["module_diff"].clone()
}

fn apply_runs(image: &mut [u8], runs: &Value) {
    for run in runs.as_array().unwrap() {
        let hex = run[1].as_str().unwrap();
        let at = usize::try_from(run[0].as_u64().unwrap()).unwrap();
        for (i, pair) in hex.as_bytes().chunks(2).enumerate() {
            image[at + i] = u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap();
        }
    }
}

#[test]
#[ignore = "needs the flash dump; boots the application"]
fn strict_menu_press_without_signal_reaches_the_input_timing_line() {
    let base = skip_unless!(patched_image(&skip_unless!(stock_image())));
    let mut image = base.clone();
    apply_runs(&mut image, &noop_module_runs());
    let mut m = cache::booted(&base, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap(); // strict register table, no learn
    m.set_flash(&image).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    let timing = Rc::new(Cell::new(0u32));
    let reads = Rc::new(Cell::new(0u32));
    let (t, r) = (Rc::clone(&timing), Rc::clone(&reads));
    m.cpu.add_hook(
        DRAW_INPUT_TIMING,
        Box::new(move |_, _| {
            t.set(t.get() + 1);
            Ok(emu_aeon_exec::HookAction::Run)
        }),
    );
    m.cpu.add_hook(
        RIU_READ_U8,
        Box::new(move |c, _| {
            let handle = c.r[3];
            if emu_devices::capture_window::REGS.iter().any(|g| g.handle == handle & !1 || g.handle + 1 == handle) {
                r.set(r.get() + 1);
            }
            Ok(emu_aeon_exec::HookAction::Run)
        }),
    );
    session.run(&mut m, 8000).unwrap();
    session.set_key(MENU);
    let ended = session.run(&mut m, 300);
    assert!(ended.is_ok(), "strict run after the menu press: {ended:?}");
    session.set_key(0);
    assert!(session.run(&mut m, 4000).is_ok());
    assert!(timing.get() > 0, "the input-timing line is drawn");
    assert_eq!(reads.get() % 2, 0, "byte reads come in pairs (riu_read_u16)");
    assert!(reads.get() >= 10, "all five registers are read: {}", reads.get());
}
