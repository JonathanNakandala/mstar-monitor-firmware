//! OK on an entry of the Dell Input Select menu halted the machine on an unknown register (0xa02e6055 and its
//! neighbours). The sidecar `registers/dell-up2718q.input_select.registers.json` lists them. The rows are tested in
//! `emu-machine/tests/input_select_rows.rs`. Ignored tier (skips when the stock dump is absent): the key walk selects
//! each entry strict, with no halt, and the menu is closed afterwards.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_testkit::repo_file;

fn probe() -> Probe {
    Probe { ui_state: Some(0x46_e088), page_var: Some(0x46_e134), focus_word: Some(0x3f_e22c), names: vec![] }
}

/// Plug, open the main menu, enter Input Source, move down `k`, press OK, then OK again; the end state line.
fn select(image: &[u8], k: usize) -> String {
    let mut script =
        String::from("plug\nwait 10000\ntap ok 300 3000\ntap ok 300 3000\ntap down 300 3000\ntap ok 300 8000\n");
    script.push_str(&"tap down 300 8000\n".repeat(k));
    script.push_str("tap ok 300 20000\ntap ok 300 20000\n");
    let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let mut d = Driver::start(&mut m, probe(), 250).unwrap();
    for cmd in parse(&script).unwrap() {
        d.exec(&mut m, &cmd, &mut |_| {}).unwrap_or_else(|e| panic!("entry {k} halted: {e} at pc {:#x}", m.cpu.pc));
    }
    d.record(&mut m).unwrap().line()
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 90,000 ticks per entry"]
fn every_input_select_entry_can_be_selected_without_a_halt() {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let ends: Vec<_> = (0..7).map(|k| select(&image, k)).collect();
    // No halt (a halt panics in `select`); the menu is closed afterwards: the picture (ui 0x10) or, with the chosen input
    // empty, the no-signal state (ui 0x02).
    for (k, end) in ends.iter().enumerate() {
        assert!(end.contains("ui=0x10") || end.contains("ui=0x02"), "{k}: {end}");
    }
}
