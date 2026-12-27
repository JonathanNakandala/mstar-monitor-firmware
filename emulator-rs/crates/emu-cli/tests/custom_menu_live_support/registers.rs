//! What stock's HDR loader and the block write to the scaler, and what its registers hold.
use std::cell::RefCell;
use std::rc::Rc;

use emu_aeon_exec::HookAction;
use emu_core::{Addr, Width};
use emu_machine::{WATCH_WRITE, WatchAction};

use crate::custom_menu_source::*;
use crate::custom_menu_support::*;

const XC_WINDOW: u32 = 0xA020_5E00;
/// Stock's HDR table loader and the place its one caller gets control back.
const LOADER: u32 = 0x20_87D7;
const LOADER_BACK: u32 = 0x2B_7B04;

/// One register write: sub-bank, byte offset in the window as addressed, value, width.
pub type Write = (u8, u32, u32, u8);

/// Runs `what` and returns the scaler register writes of each load of stock's HDR tables in it, in order.
pub fn loads(k: &mut Keys, what: impl FnOnce(&mut Keys)) -> Vec<Vec<Write>> {
    let marks = Rc::new(RefCell::new(Vec::<(bool, u64)>::new()));
    for (at, start) in [(LOADER, true), (LOADER_BACK, false)] {
        let marks = Rc::clone(&marks);
        k.run.m.cpu.add_hook(
            at,
            Box::new(move |cpu, _| {
                marks.borrow_mut().push((start, cpu.icount));
                Ok(HookAction::Run)
            }),
        );
    }
    let watch = k.run.m.add_watch(XC_WINDOW, 0x200, WATCH_WRITE, WatchAction::Log).unwrap();
    k.run.m.set_watch_cap(8_000_000);
    k.run.m.clear_watch_hits();
    what(k);
    let marks = marks.take();
    let mut bank = 0;
    let mut out = Vec::new();
    let mut hits = k.run.m.watch_hits().iter().filter(|h| h.id == watch).peekable();
    let mut note = |h: &emu_machine::WatchHit| {
        let value = h.value.unwrap();
        if h.addr == XC_WINDOW {
            bank = value as u8;
        }
        (bank, h.addr - XC_WINDOW, value, h.size)
    };
    for pair in marks.windows(2).filter(|p| p[0].0 && !p[1].0) {
        while let Some(h) = hits.next_if(|h| h.icount < pair[0].1) {
            note(h);
        }
        let mut load = Vec::new();
        while let Some(h) = hits.next_if(|h| h.icount < pair[1].1) {
            load.push(note(h));
        }
        out.push(load);
    }
    k.run.m.clear_watch_hits();
    k.run.m.remove_watch(watch);
    for at in [LOADER, LOADER_BACK] {
        k.run.m.cpu.remove_hook(at);
    }
    out
}

/// The writes of a load, and the PQ table that is downloaded after it.
pub type Picture = (Vec<Write>, Vec<u32>);

pub fn picture(k: &mut Keys, what: impl FnOnce(&mut Keys)) -> Picture {
    let mut all = loads(k, |k| {
        what(k);
        k.go("wait 8000");
    });
    (all.pop().expect("stock loaded its HDR tables"), lut(k))
}

/// The 256 bytes of one scaler sub-bank as they read now; unmodelled ones read 0.
pub fn scaler(k: &mut Keys, bank: u8) -> Vec<u8> {
    let mut at = |a: u32, write: Option<u32>| {
        if let Some(v) = write {
            k.run.m.map.write(Addr::new(a), Width::Byte, v).unwrap();
        }
        k.run.m.map.read(Addr::new(a), Width::Byte).unwrap_or(0)
    };
    let select = at(XC_WINDOW, None);
    at(XC_WINDOW, Some(u32::from(bank)));
    let out = (0..0x100_u32).map(|b| at(XC_WINDOW + 2 * b - (b & 1), None) as u8).collect();
    at(XC_WINDOW, Some(select));
    out
}

/// `assert_eq!` without printing thousands of writes.
pub fn same(a: &Picture, b: &Picture, what: &str) {
    assert!(a.0.len() > 1000, "{what}: only {} writes", a.0.len());
    let first: Vec<_> = a.0.iter().zip(&b.0).filter(|(x, y)| x != y).take(4).collect();
    assert_eq!((a.0.len(), first), (b.0.len(), vec![]), "{what}: register writes");
    assert!(a.1 == b.1, "{what}: PQ table");
}

/// Six-colour block, brightness curve, return conversion, hue: the banks the switches and the Reference modes write.
pub fn switched(k: &mut Keys) -> Vec<Vec<u8>> {
    [0x2B, 0x1A, 0x10, 0x1C].iter().map(|&bank| scaler(k, bank)).collect()
}
