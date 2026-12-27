//! Stage 1 on the Dell UP2718Q: a key script drives the stock firmware through its menu, in virtual ticks. Ignored tier:
//! boots the stock dump (`firmware-library/UP2718Q-full-1.bin`; skips with a message when absent).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Observed, Probe, parse};
use emu_machine::Machine;
use emu_machine::cache::{self, BootTarget};
use emu_testkit::repo_file;

const SCRIPT: &str = "plug\nwait 10000\nmark settled\ntap ok\ntap ok\ntap down\n";

fn probe() -> Probe {
    Probe {
        ui_state: Some(0x46_e088),
        page_var: Some(0x46_e134),
        focus_word: Some(0x3f_e22c),
        names: vec![(0x18, "main-menu".into())],
    }
}

/// Runs `SCRIPT` from the cached boot; the lines printed and the marks `(label, ui, focus)`.
type Mark = (String, Option<u32>, Option<u32>);

fn run(image: &[u8]) -> (Vec<String>, Vec<Mark>, Machine) {
    let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let mut d = Driver::start(&mut m, probe(), 250).unwrap();
    let (mut lines, mut marks) = (Vec::new(), Vec::new());
    for cmd in parse(SCRIPT).unwrap() {
        d.exec(&mut m, &cmd, &mut |o| match o {
            Observed::Slice(r) => lines.push(r.line()),
            Observed::Mark(l, r) => marks.push((l.to_owned(), r.ui, r.focus)),
            _ => {}
        })
        .unwrap();
    }
    (lines, marks, m)
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 24,000 ticks"]
fn a_key_script_opens_the_menu_and_replays_identically() {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let (lines, marks, m1) = run(&image);
    // UI state: idle picture, the shortcut bar (0x17), the main menu (0x18), still the main menu after a Down
    let ui: Vec<_> = marks.iter().map(|m| m.1).collect();
    assert_eq!(ui, [Some(0x10), Some(0x17), Some(0x18), Some(0x18)], "{marks:?}");
    let focus: Vec<_> = marks.iter().map(|m| m.2).collect();
    assert_eq!(focus[1..], [Some(3), Some(45), Some(54)], "the window the focus getter reports after each key");
    // slices: one line per 250 ticks of waiting, ticks never go backwards
    let ticks: Vec<u32> = lines
        .iter()
        .map(|l| l.split_whitespace().next().unwrap().trim_start_matches("tick=").parse().unwrap())
        .collect();
    assert!(ticks.windows(2).all(|w| w[0] <= w[1]) && lines.len() > 40, "{} lines", lines.len());
    assert!(lines.iter().any(|l| l.contains("menu=main-menu")));
    // determinism: the same script from the same snapshot gives the same lines and the same machine
    let (again, marks2, m2) = run(&image);
    assert_eq!((&lines, &marks), (&again, &marks2));
    assert_eq!(m1.snapshot(), m2.snapshot());
}
