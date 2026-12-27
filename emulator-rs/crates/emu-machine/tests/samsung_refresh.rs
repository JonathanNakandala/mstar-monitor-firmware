//! The Samsung Odyssey G5 function at app offset 0x91e80 (1005.3) / 0x925bf (1012.1), run-time 0x295680 / 0x295dbf,
//! that ranked as the "refresh-rate function". It is the OSD item-label function: argument = OSD item (event) id
//! 7..=638, state = menu id halfword, sub-item halfword and the current event halfword; output = calls of the text and label
//! setters. It programs no output timing. Tags: [C] seen in a run of these tests, [I] inferred, [U] unknown. Images come from
//! the git-ignored firmware library; every test skips with a message when one is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_machine::Machine;
use emu_machine::cache::{self, BootTarget};
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::rc::Rc;

/// One build: function, the three state halfwords (menu, sub-item, event) and the text and label setters.
struct Build {
    fragment: &'static str,
    func: u32,
    state: [u32; 3],
    text: u32,
    label: u32,
}
const B1005: Build = Build {
    fragment: "1005.3_update-image",
    func: 0x295680,
    state: [0x44bb1e, 0x44bb22, 0x44be7c],
    text: 0x2a5133,
    label: 0x2a50fb,
};
const B1012: Build = Build {
    fragment: "1012.1_update-image",
    func: 0x295dbf,
    state: [0x44ee24, 0x44ee28, 0x44f194],
    text: 0x2a58d4,
    label: 0x2a589c,
};

fn booted(b: &Build) -> Option<Machine> {
    let mut stack = vec![repo_file("firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t")?];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let p = e.path();
            let n = p.file_name()?.to_str()?.to_owned();
            if p.is_dir() {
                stack.push(p);
            } else if n.contains(b.fragment)
                && std::path::Path::new(&n).extension().is_some_and(|e| e.eq_ignore_ascii_case("bin"))
            {
                let image = emu_core::dump::read(p).ok()?;
                return Some(cache::booted(&image, "samsung-odyssey-g5", &BootTarget::Steps(300_000_000)).unwrap());
            }
        }
    }
    eprintln!("skip: no image {}", b.fragment);
    None
}

type Calls = Rc<RefCell<Vec<String>>>;

/// Replaces the two setters by stubs that log their first argument (the literal text, or the OSD string id).
fn stub_setters(m: &mut Machine, b: &Build) -> Calls {
    let log = Calls::default();
    for (addr, is_text) in [(b.text, true), (b.label, false)] {
        let l = Rc::clone(&log);
        m.add_call_hook_ctx(addr, move |r, pc, ctx| {
            let s = if is_text {
                let d = ctx.read(r[3], 16).unwrap();
                format!("text {}", String::from_utf8_lossy(&d.into_iter().take_while(|c| *c != 0).collect::<Vec<_>>()))
            } else {
                format!("label {:#x}", r[3])
            };
            l.borrow_mut().push(s);
            *pc = r[9];
            r[3] = 0;
            Ok(1)
        });
    }
    log
}

/// Runs the function for `event` with the given menu and sub-item, returns what it asked for.
fn item(m: &mut Machine, b: &Build, log: &Calls, menu: u16, sub: u16, event: u32) -> Vec<String> {
    for (a, v) in b.state.iter().zip([menu, sub, event as u16]) {
        m.write_memory(*a, &v.to_le_bytes()).unwrap();
    }
    log.borrow_mut().clear();
    let (r, f, pc) = (m.cpu.r, m.cpu.f, m.cpu.pc);
    // Other setters (not stubbed) can reach the flash string loader, which asserts in this partly booted machine [C].
    let res = m.call(b.func, &[event], &[], 5_000_000);
    m.cpu.f = f;
    m.set_registers(&r, Some(pc));
    let mut out = log.borrow().clone();
    if res.is_err() {
        out.push("error".into());
    }
    out
}

#[test]
fn hz_texts_belong_to_four_osd_items_and_are_the_same_in_both_builds() {
    for b in [&B1005, &B1012] {
        let Some(mut m) = booted(b) else { return };
        let log = stub_setters(&mut m, b);
        for (event, text) in [(0x15d, "165 Hz"), (0x17c, "120 Hz"), (0x184, "165 Hz"), (0x195, "100 Hz")] {
            assert_eq!(
                item(&mut m, b, &log, 0x57, 1, event),
                [format!("text {text}")],
                "{} event {event:#x}",
                b.fragment
            );
        }
        // Menu 0x57 only: the same items in menu 0x5d give no Hz text [C].
        let others = (7..640).filter(|e| item(&mut m, b, &log, 0x5d, 1, *e).iter().any(|s| s.contains("Hz"))).count();
        assert_eq!(others, 0);
    }
}

#[test]
fn the_new_1012_branch_is_the_kyrgyz_language_item_and_other_labels_only_shift_by_one() {
    let (Some(mut o), Some(mut n)) = (booted(&B1005), booted(&B1012)) else { return };
    let (lo, ln) = (stub_setters(&mut o, &B1005), stub_setters(&mut n, &B1012));
    assert!(item(&mut o, &B1005, &lo, 0xac, 3, 0x1b1).is_empty(), "1005.3: no label for item 0x1b1");
    assert_eq!(
        item(&mut n, &B1012, &ln, 0xac, 3, 0x1b1),
        ["label 0x375"],
        "string id 885 = Kyrgyz in the language list"
    );
    // An old label id N is N + 1 in the new build for the items tried (the string-id shift) [C].
    for ev in [8u32, 0xb, 0x1d, 0x41, 0x7d, 0xc3] {
        let a = item(&mut o, &B1005, &lo, 0x57, 1, ev);
        let b = item(&mut n, &B1012, &ln, 0x57, 1, ev);
        let id = |v: &[String]| u32::from_str_radix(v[0].trim_start_matches("label 0x"), 16).unwrap();
        assert!(matches!(id(&b) - id(&a), 0 | 1), "{ev:#x}: {a:?} -> {b:?}");
    }
}

#[test]
fn the_real_function_touches_no_register_for_the_hz_items() {
    // No stubs: the setters run (they draw into RAM). The register bus trace stays empty [C].
    let Some(mut m) = booted(&B1005) else { return };
    m.set_bus_trace(100_000);
    for (menu, event) in [(0x57u16, 0x15du32), (0x57, 0x17c), (0x57, 0x184), (0x57, 0x195)] {
        let before = m.bus_trace_total();
        m.write_memory(B1005.state[0], &menu.to_le_bytes()).unwrap();
        m.write_memory(B1005.state[1], &1u16.to_le_bytes()).unwrap();
        m.write_memory(B1005.state[2], &(event as u16).to_le_bytes()).unwrap();
        let (r, f, pc) = (m.cpu.r, m.cpu.f, m.cpu.pc);
        m.call(B1005.func, &[event], &[], 50_000_000).unwrap();
        m.cpu.f = f;
        m.set_registers(&r, Some(pc));
        assert_eq!(m.bus_trace_total(), before, "event {event:#x}");
    }
}
