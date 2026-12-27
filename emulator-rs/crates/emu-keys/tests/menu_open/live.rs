//! Live drivers of (ignored tier): boot an image on its board profile, drive keys or the labelled LG poke and read the
//! words back. Every helper returns `None` when the input image is absent. The environment variable `EXTRA_SIDECAR` may
//! name one more strict register table (a scratch table of rows a task in flight has not settled).
#![allow(dead_code, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use super::walk::{LgPage, MenuWalk, State};
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Machine, Session, WATCH_WRITE, WatchAction, embedded};
use emu_testkit::repo_file;
use std::cell::Cell;
use std::rc::Rc;

const LG_FOCUS: u32 = 0x40_987c;
const LG_SET_FOCUS: u32 = 0x26_cfac;
const LG_UI_FLAG: u32 = 0x53_76f8;
const LG_PAGE_STATE: u32 = 0x53_b614;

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
    let mut board = embedded("lg-28mq780").unwrap();
    for f in ["lg-28mq780.focus.registers.json", "lg-28mq780.menu_open.registers.json"] {
        board
            .registers
            .extra
            .push(repo_file(&format!("emulator-rs/data/boards/registers/{f}"))?.to_string_lossy().into_owned());
    }
    if let Ok(extra) = std::env::var("EXTRA_SIDECAR") {
        board.registers.extra.push(extra);
    }
    let mut m = cache::boot_cached(image, &board, &BootTarget::MAIN_LOOP).unwrap().machine;
    if let Some(page) = poke_page {
        // Labelled poke: the UI init opens a page only when flag 0x5376f8 bit 0 is set; set it and ask for `page`.
        m.add_call_hook_ctx(0x26_50e9, |_r, _pc, ctx| {
            let mut b = ctx.read(LG_UI_FLAG, 1)?;
            b[0] |= 1;
            ctx.write(LG_UI_FLAG, &b)?;
            Ok(0)
        });
        m.add_call_hook(0x26_50f9, move |r, _pc| {
            r[3] = page;
            Ok(0)
        });
    }
    Some(m)
}

/// The Samsung timed walk: the state before the first tap and after each tap (no poke).
pub(crate) fn samsung(image: &[u8], w: &MenuWalk) -> (State, Vec<State>) {
    let mut m = cache::booted(image, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
    let mut ev = vec![String::from("{\"at\": {\"ticks\": 100}, \"event\": \"source_present\"}")];
    for t in &w.taps {
        ev.push(format!("{{\"at\": {{\"ticks\": {}}}, \"event\": \"key_press_code_{}\"}}", t.tick, t.code));
        ev.push(format!("{{\"at\": {{\"ticks\": {}}}, \"event\": \"key_release_all\"}}", t.tick + t.hold));
    }
    let mut s = attach(&mut m, &ev);
    let [mode, focus, flag, cursor] = w.addrs;
    let read = |m: &Machine| State {
        mode: word(m, mode, 1) as usize,
        flag: word(m, flag, 1),
        cursor: word(m, cursor, 1),
        focus: word(m, focus, 2) as u16,
    };
    run_to(&mut s, &mut m, w.taps[0].tick - 100);
    let start = read(&m);
    let mut out = vec![];
    for i in 0..w.taps.len() {
        run_to(&mut s, &mut m, w.taps.get(i + 1).map_or(w.end, |n| n.tick) - 100);
        out.push(read(&m));
    }
    (start, out)
}

/// One LG page opened by the labelled poke: page state, focus after the open and the ids `SetFocus` accepts below `count`.
pub(crate) fn lg_page(image: &[u8], page: usize, limit: u32, count: u32) -> Option<LgPage> {
    let mut m = lg_machine(image, Some(page as u32))?;
    let mut s = attach(&mut m, &[]);
    run_to(&mut s, &mut m, 42_000);
    s.close(&mut m);
    let (state, open) = (word(&m, LG_PAGE_STATE, 4), word(&m, LG_FOCUS, 2) as u16);
    let mut accepted = vec![];
    for id in 0..limit {
        m.call(LG_SET_FOCUS, &[id], &[], 50_000_000).unwrap();
        if word(&m, LG_FOCUS, 2) == id && id < count {
            accepted.push(id as u16);
        }
    }
    Some(LgPage { page, limit, state, open, accepted })
}

/// Real LG key frames for `ids` (no poke): `(hits of the window engine, writes to 0x5376f8 after the boot)`.
/// The engine hooks are the page opener 0x26561a, the page-event dispatcher 0x2652f0 and `SetFocus` 0x26cfac.
pub(crate) fn lg_sweep(image: &[u8], ids: &[u16]) -> Option<(u32, usize)> {
    let mut m = lg_machine(image, None)?;
    let hits = Rc::new(Cell::new(0u32));
    for a in [0x26_561a, 0x26_52f0, 0x26_cfac] {
        let h = Rc::clone(&hits);
        m.add_call_hook(a, move |_r, _pc| {
            h.set(h.get() + 1);
            Ok(0)
        });
    }
    m.add_watch(LG_UI_FLAG, 4, WATCH_WRITE, WatchAction::Log).unwrap();
    let mut ev = vec![];
    for (i, id) in ids.iter().enumerate() {
        let t = 40_000 + 2_500 * i as u32;
        ev.push(format!("{{\"at\": {{\"ticks\": {t}}}, \"event\": \"key_press_ir\", \"payload\": [4, 244, {id}, 0]}}"));
        ev.push(format!("{{\"at\": {{\"ticks\": {}}}, \"event\": \"key_release_all\"}}", t + 1_200));
    }
    let mut s = attach(&mut m, &ev);
    run_to(&mut s, &mut m, 40_000 + 2_500 * ids.len() as u32 + 2_000);
    s.close(&mut m);
    Some((hits.get(), m.watch_hits().len()))
}
