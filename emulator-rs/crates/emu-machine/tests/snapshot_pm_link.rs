//! The PM link in a snapshot is complete. earlier work found that a KTC or GP27U boot restored at 200 M steps (peer
//! attached) ran differently from the continuous run; the bisection (this test's `first_difference`) showed the cause:
//! the footer's XDATA image was all zeros because the block read of the three-region PM bus fails across a region edge
//! and the error was dropped, so a restored PM lost its XDATA (the PM's tick ISR then read 0 where the continuous run
//! read 17). Needs the KTC and GP27U images of the git-ignored firmware library; skips with a message when absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::Addr;
use emu_machine::{Machine, embedded};
use emu_testkit::repo_file;

fn library_image(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    let path = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(fragment));
    if path.is_none() {
        eprintln!("skip: no {dir} image");
    }
    emu_core::dump::read(path?).ok()
}

/// The PM core pieces that are compared window by window: name and bytes.
fn pm_parts(m: &Machine) -> Vec<(&'static str, Vec<u8>)> {
    let c = m.pm_core().expect("peer attached");
    let mut xdata = vec![0u8; 0x1_0000];
    let (win, top) = (0x3380usize, 0x3400usize);
    for (from, to) in [(0, win), (win, top), (top, 0x1_0000)] {
        c.xdata().read_block(Addr::new(from as u32), &mut xdata[from..to]).unwrap();
    }
    let serial = c.serial_state().map(|s| format!("{s:?}").into_bytes()).unwrap_or_default();
    let regs = [c.pc.to_le_bytes().to_vec(), c.icount.to_le_bytes().to_vec(), vec![u8::from(c.in_service)]].concat();
    vec![
        ("pc/icount/in-service", regs),
        ("iram", c.iram.to_vec()),
        ("sfr", c.sfr.to_vec()),
        ("xdata", xdata),
        ("uart", serial),
    ]
}

/// The first window (of `window` steps, `windows` of them) after which the continuous machine and the restored one
/// differ, and which part: the PM core components first, then the whole snapshot. `None` when they never differ.
fn first_difference(a: &mut Machine, b: &mut Machine, window: u64, windows: u64) -> Option<String> {
    for i in 0..windows {
        a.step(window).unwrap();
        b.step(window).unwrap();
        for ((name, x), (_, y)) in pm_parts(a).into_iter().zip(pm_parts(b)) {
            if x != y {
                return Some(format!("window {i} (icount {}): PM {name} differs", a.cpu.icount));
            }
        }
        if a.snapshot() != b.snapshot() {
            return Some(format!("window {i} (icount {}): snapshot bytes differ outside the PM core", a.cpu.icount));
        }
    }
    None
}

fn restored_twin(image: &[u8], id: &str, live: &Machine) -> Machine {
    let mut twin = Machine::from_board(image, embedded(id).unwrap()).unwrap();
    twin.restore(&live.snapshot()).unwrap();
    twin
}

#[test]
fn the_footer_carries_the_pm_xdata_it_had() {
    // Fast: after 30 M steps (before the PM is activated) and after the main loop, the PM XDATA of a restored twin is the
    // live one and is not all zeros (the PM's own boot wrote its variables).
    let Some(image) = library_image("ktc-m27p20p", "M2720") else { return };
    let mut live = Machine::from_board(&image, embedded("ktc-m27p20p").unwrap()).unwrap();
    live.step(30_000_000).unwrap();
    let twin = restored_twin(&image, "ktc-m27p20p", &live);
    let (a, b) = (pm_parts(&live), pm_parts(&twin));
    assert!(a[3].1.iter().any(|v| *v != 0), "the PM boot leaves XDATA that is not all zero");
    assert_eq!(a, b, "restored PM parts equal the live ones");
}

#[test]
#[ignore = "boots 200 million instructions on two boards and runs 1 M more (about 1 minute in the ci profile)"]
fn a_restore_at_200_million_runs_on_like_the_continuous_run() {
    for (dir, fragment, id) in
        [("ktc-m27p20p", "M2720", "ktc-m27p20p"), ("cooler-master-gp27u", "gp27u_1.45", "cooler-master-gp27u")]
    {
        let Some(image) = library_image(dir, fragment) else { continue };
        let mut live = Machine::from_board(&image, embedded(id).unwrap()).unwrap();
        live.step(200_000_000).unwrap();
        let mut twin = restored_twin(&image, id, &live);
        // 1 M steps in windows of 10 k: the window of the first difference and its part are the message.
        let diff = first_difference(&mut live, &mut twin, 10_000, 100);
        assert_eq!(diff, None, "{id}");
        assert!(live.pm_status().unwrap().activated, "{id}: the PM runs alongside by now");
    }
}
