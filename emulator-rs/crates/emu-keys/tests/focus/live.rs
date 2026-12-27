//! Live drivers of (ignored tier): boot an image on its board profile, drive the keys or the poke, and read the focus
//! words back. Every helper returns `None` when the input image is absent.
#![allow(
    dead_code,
    clippy::type_complexity,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use emu_keys::keymap::stored::TapWalk;
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Machine, Session, embedded};
use emu_testkit::repo_file;

/// The LG focus word (a half word; `0x40987e` holds the previous focus) and the page-event dispatcher [C code].
pub(crate) const LG_FOCUS: u32 = 0x40_987c;
const LG_DISPATCH: u32 = 0x26_52f0;
const LG_SET_FOCUS: u32 = 0x26_cfac;

pub(crate) fn library(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    let mut names: Vec<_> = std::fs::read_dir(root).ok()?.flatten().map(|e| e.path()).collect();
    names.sort();
    let path = names.into_iter().find(|p| {
        let n = p.file_name().unwrap().to_string_lossy().into_owned();
        n.contains(fragment) && n.contains("update-image") && p.extension().is_some_and(|x| x == "bin")
    });
    if path.is_none() {
        eprintln!("skipped: no image {dir} {fragment}");
    }
    path.map(|p| emu_core::dump::read(p).unwrap())
}

fn word(m: &Machine, addr: u32, n: usize) -> u32 {
    m.read_memory(addr, n).unwrap().iter().rev().fold(0, |v, b| (v << 8) | u32::from(*b))
}

fn attach(m: &mut Machine, events: &[String]) -> Session {
    let text = format!("{{\"schema\": \"emu.events/1\", \"events\": [{}]}}", events.join(","));
    m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
    Session::attach(m, false).unwrap()
}

fn run_to(s: &mut Session, m: &mut Machine, until: u32) {
    while s.elapsed(m).unwrap() < until {
        s.run(m, 100).unwrap();
    }
}

fn lg_machine(image: &[u8], poke_page: Option<u32>) -> Option<Machine> {
    let side = repo_file("emulator-rs/data/boards/registers/lg-28mq780.focus.registers.json")?;
    let mut board = embedded("lg-28mq780").unwrap();
    board.registers.extra.push(side.to_string_lossy().into_owned());
    let mut m = cache::boot_cached(image, &board, &BootTarget::MAIN_LOOP).unwrap().machine;
    if let Some(page) = poke_page {
        // Labelled poke: the UI init opens page 5 only when flag 0x5376f8 bit 0 is set; set it and ask for `page`.
        m.add_call_hook_ctx(0x26_50e9, |_r, _pc, ctx| {
            let mut b = ctx.read(0x53_76f8, 1)?;
            b[0] |= 1;
            ctx.write(0x53_76f8, &b)?;
            Ok(0)
        });
        m.add_call_hook(0x26_50f9, move |r, _pc| {
            r[3] = page;
            Ok(0)
        });
    }
    Some(m)
}

/// The LG poke-assisted walk: the focus right after the open and after each dispatcher event.
pub(crate) fn lg_dispatch(image: &[u8], page: u32, events: &[(u32, Option<u16>)]) -> Option<(u16, Vec<u16>)> {
    let mut m = lg_machine(image, Some(page))?;
    let mut s = attach(&mut m, &[]);
    run_to(&mut s, &mut m, 42_000);
    s.close(&mut m);
    let open = word(&m, LG_FOCUS, 2) as u16;
    let mut out = vec![];
    for (ev, jump) in events {
        match jump {
            // assisted jump: the firmware's own SetFocus
            Some(id) => m.call(LG_SET_FOCUS, &[u32::from(*id)], &[], 50_000_000).unwrap(),
            None => m.call(LG_DISPATCH, &[*ev], &[], 50_000_000).unwrap(),
        };
        out.push(word(&m, LG_FOCUS, 2) as u16);
    }
    Some((open, out))
}

/// Real LG key ids (the code frame `4, 0xf4, id, 0`), each held 1500 ticks with 3500 between; the focus word after each.
/// `poke_page` opens the window system as in [`lg_dispatch`]; `None` leaves the firmware as it boots.
pub(crate) fn lg_keys(image: &[u8], ids: &[u8], poke_page: Option<u32>) -> Option<Vec<u16>> {
    let mut m = lg_machine(image, poke_page)?;
    let mut ev = vec![];
    for (i, id) in ids.iter().enumerate() {
        let t = 40_000 + 5_000 * i as u32;
        ev.push(format!("{{\"at\": {{\"ticks\": {t}}}, \"event\": \"key_press_ir\", \"payload\": [4, 244, {id}, 0]}}"));
        ev.push(format!("{{\"at\": {{\"ticks\": {}}}, \"event\": \"key_release_all\"}}", t + 1500));
    }
    let mut s = attach(&mut m, &ev);
    let mut out = vec![];
    for i in 0..ids.len() {
        run_to(&mut s, &mut m, 40_000 + 5_000 * i as u32 + 4_500);
        out.push(word(&m, LG_FOCUS, 2) as u16);
    }
    Some(out)
}

/// A Samsung tap walk: `(mode, focus)` before the first tap and after each tap, plus the menu-flag half word per tap when
/// `flag` is given.
pub(crate) fn samsung(
    image: &[u8],
    mode: u32,
    focus: u32,
    w: &TapWalk,
    flag: Option<u32>,
) -> ((u32, u32), Vec<(u32, u32, u32)>) {
    let mut m = cache::booted(image, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
    let mut ev = vec![String::from("{\"at\": {\"ticks\": 100}, \"event\": \"source_present\"}")];
    for (i, tap) in w.taps.iter().enumerate() {
        if tap.code == "u" {
            continue;
        }
        let t = w.first + w.gap * i as u32;
        ev.push(format!("{{\"at\": {{\"ticks\": {t}}}, \"event\": \"key_press_code_{}\"}}", tap.code));
        ev.push(format!("{{\"at\": {{\"ticks\": {}}}, \"event\": \"key_release_all\"}}", t + w.hold));
    }
    let mut s = attach(&mut m, &ev);
    run_to(&mut s, &mut m, w.first - 100);
    let start = (word(&m, mode, 1), word(&m, focus, 2));
    let mut out = vec![];
    for i in 0..w.taps.len() {
        run_to(&mut s, &mut m, w.first + w.gap * (i as u32 + 1) - 100);
        out.push((word(&m, mode, 1), word(&m, focus, 2), flag.map_or(0, |f| word(&m, f, 2))));
    }
    (start, out)
}
