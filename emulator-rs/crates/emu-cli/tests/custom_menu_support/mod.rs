//! The whole stack of the Custom menu: an application (stock, or one built with the `fixes` recipe), the fail-safe
//! loader, the slot manager as its module, and the menu block (`firmware/menu`) as slot code.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{DdcHost, ScratchFlash};
use emu_testkit::repo_file;
use serde_json::Value;
use std::cell::RefCell;

mod features;
pub mod live_list;

pub use crate::menu_keys_support::{Keys, PAGE_LIST};
pub use crate::safe_loader_support::manager::*;
pub use crate::safe_loader_support::*;
pub use features::*;

pub const STOCK_LIST: u32 = 0x3E_7C14;
pub const PAGE1_COUNT: u32 = 0x3E_FFEC;
pub const OTHERS_FIRST: u32 = 280;
pub const OTHERS_LAST: u32 = 294;
pub const ENTRY: u32 = 1221;
pub const LIST: u32 = 1223;

pub const fn row(i: u32) -> u32 {
    LIST + 1 + 2 * i
}

/// Home screen rows.
pub const MASTER: u32 = 0;
pub const HDR: u32 = 1;
pub const HDR_SCREEN: u32 = 2;
pub const BACKLIGHT: u32 = 3;
pub const LATENCY: u32 = 4;
pub const PATTERNS: u32 = 5;
pub const STATUS: u32 = 6;
pub const SIGNAL: u32 = 7;
pub const BACK_TO_STOCK: u32 = 8;
/// Rows of the HDR screen and of Backlight.
pub const TONE: u32 = 0;
pub const HLG: u32 = 1;
pub const LOOK: u32 = 2;
pub const DIMMING: u32 = 0;
pub const RESPONSE: u32 = 1;
pub const HIGHLIGHTS: u32 = 2;

/// Hook groups (block.h).
pub const MENU: u64 = 1;
pub const ZONES: u64 = 2;
pub const DDC: u64 = 4;
pub const LUT: u64 = 8;
pub const TONE_HOOKS: u64 = 16;
pub const MODES: u64 = 32;
pub const DIM_HOOKS: u64 = 64;
pub const LAG: u64 = 256;
pub const FIX_DDC: u64 = 512;
pub const FIX_RESET: u64 = 1024;
pub const FIX_STANDBY: u64 = 2048;
pub const FIX_FSLIMIT: u64 = 4096;
pub const FIX_RANGE: u64 = 65_536;
/// The fixes, written at load. Their places are not stock in an application with the `fixes` recipe, so [`hooked`]
/// leaves them out; [`fix_hooked`] reads them.
pub const FIXES: u64 = FIX_DDC | FIX_RESET | FIX_STANDBY | FIX_FSLIMIT | FIX_RANGE;
pub const OVERSCAN: u64 = 8192;
pub const SDR_DIM: u64 = 16384;
pub const STEPS: u64 = 32768;
pub const UNIFORMITY: u64 = 131_072;

thread_local! {
    static BUILD: RefCell<String> = RefCell::new(std::env::var("MENU_BUILD").unwrap_or_else(|_| "menu".to_owned()));
}

/// Which build of the block the functions here run and read symbols of, from now on: `menu` (the default, or
/// `MENU_BUILD`), `menu_dev`, `menu_live`. The same tests run on every variant that way.
pub fn use_build(name: &str) {
    BUILD.with_borrow_mut(|b| name.clone_into(b));
}

/// A file of the menu's build.
pub fn built(name: &str) -> Vec<u8> {
    let path = repo_file(&format!("firmware/menu/{name}")).and_then(|path| emu_core::dump::read(path).ok());
    path.unwrap_or_else(|| panic!("no firmware/menu/{name}: see firmware/menu/build_custom.py --help"))
}

pub fn info() -> Value {
    let name = BUILD.with_borrow(Clone::clone);
    serde_json::from_slice(&built(&format!("{name}.json"))).unwrap()
}

pub fn symbol(name: &str) -> u32 {
    u32::try_from(info()["symbols"][name].as_u64().unwrap()).unwrap()
}

/// The menu block as slot code at `at`.
pub fn block_slot(at: u32, sequence: u32) -> Vec<u8> {
    let name = BUILD.with_borrow(Clone::clone);
    let body = built(&format!("{name}.bin"));
    let entry = u32::try_from(info()["entry"].as_u64().unwrap()).unwrap();
    patched(pack(&body, at, sequence), 20, &entry.to_le_bytes())
}

/// `stock`, or `fixes`: the application with the fixes recipe, from the folder `MENU_IMAGES`.
pub fn app(name: &str) -> Option<ScratchFlash> {
    if name == "stock" {
        return stock();
    }
    let dir = std::env::var("MENU_IMAGES").expect("MENU_IMAGES: the folder with fixes.bin");
    let bytes = emu_core::dump::read(format!("{dir}/{name}.bin")).expect(name);
    Some(ScratchFlash::new(&bytes).unwrap())
}

pub fn stack(app_name: &str, a: &[u8], b: &[u8]) -> Option<Monitor> {
    Some(monitor(image(&app(app_name)?, "safe_loader", a, b)))
}

pub fn good(app_name: &str) -> Option<Monitor> {
    stack(app_name, &block_slot(COPY_A, 2), &block_slot(COPY_B, 1))
}

/// Past the loader's delay and the trial, then the main menu with the focus on its first row.
pub fn booted(monitor: &Monitor) -> Keys {
    Keys::boot_to_menu(monitor)
}

/// From any main menu row into Others, focus on its first row. A reopened menu keeps the last row.
pub fn others(k: &mut Keys) {
    for _ in 0..9 {
        if k.focus() == 117 {
            break;
        }
        k.tap("up", 1);
    }
    k.tap("ok", 1);
    assert_eq!(k.focus(), OTHERS_FIRST, "Others");
}

/// From the main menu to the first row of the Custom screen.
pub fn enter(k: &mut Keys) {
    others(k);
    k.tap("up", 1);
    assert_eq!(k.focus(), ENTRY, "Custom row");
    k.tap("ok", 1);
    assert_eq!(k.focus(), row(0), "Custom screen");
}

fn on_screen(k: &Keys) -> bool {
    (row(0)..row(16)).contains(&k.focus())
}

/// Selects home row `to`, walking down or up from the focused home row.
pub fn select(k: &mut Keys, to: u32) {
    // A closed menu has focus 0xFFFF, which would read as thousands of rows to walk.
    assert!(on_screen(k), "no home or sub screen row is focused: {}", k.focus());
    let from = (k.focus() - row(0)) / 2;
    if to >= from {
        k.tap("down", (to - from) as usize);
    } else {
        k.tap("up", (from - to) as usize);
    }
    assert_eq!(k.focus(), row(to));
    k.tap("ok", 1);
    k.go("wait 500");
}

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

/// The groups among `wanted` whose hooks are written now; each hook must hold either its stock bytes or ours.
fn written(k: &Keys, wanted: u64) -> u64 {
    let (mut on, mut off) = (0, 0);
    for h in info()["hooks"].as_array().unwrap() {
        let group = h["group"].as_u64().unwrap();
        if group & wanted == 0 {
            continue;
        }
        let at = u32::try_from(h["address"].as_u64().unwrap()).unwrap();
        let (old, new) = (unhex(h["old"].as_str().unwrap()), unhex(h["new"].as_str().unwrap()));
        let now = k.run.m.read_memory(at, old.len()).unwrap();
        if now == new {
            on |= group;
        } else {
            assert_eq!(now, old, "{}: neither stock nor ours", h["name"]);
            off |= group;
        }
    }
    assert_eq!(on & off, 0, "a group is half written");
    on
}

/// The menu's and the features' groups that are written.
pub fn hooked(k: &Keys) -> u64 {
    written(k, !FIXES)
}

/// The fixes' groups that are written (an application whose places are stock).
pub fn fix_hooked(k: &Keys) -> u64 {
    written(k, FIXES)
}

/// The data bytes of the reply to Get VCP `code`.
pub fn get(k: &mut Keys, code: u8) -> Vec<u8> {
    DdcHost::new(&mut k.run.m, &[]).get_vcp(code, 0).unwrap().data().to_vec()
}

pub fn set(k: &mut Keys, code: u8, value: u16) {
    DdcHost::new(&mut k.run.m, &[]).set_vcp(code, value, 0).unwrap();
    assert!(k.run.passes(3));
}

/// Opens the sub screen at home row `at`, from the home screen.
pub fn open_screen(k: &mut Keys, at: u32) {
    select(k, at);
    assert_eq!(k.focus(), row(0), "sub screen");
}

/// Whether live calibration or its like has the Signal row's place on the home screen.
pub fn signal_in_status() -> bool {
    ["dev", "cal_why"].iter().any(|name| !info()["symbols"][name].is_null())
}

/// The live build: HDR opens a list of the modes, and Status has a row with the hours.
pub fn live_menu() -> bool {
    !info()["symbols"]["live_applied"].is_null()
}

/// "Fixes and options" on the Status screen, its last row.
pub fn status_options() -> u32 {
    if live_menu() {
        8
    } else if signal_in_status() {
        7
    } else {
        6
    }
}

/// Opens the Signal screen, from the home screen.
pub fn open_signal(k: &mut Keys) {
    if signal_in_status() {
        open_screen(k, STATUS);
        select(k, status_options() - 1);
    } else {
        select(k, SIGNAL);
    }
}

/// Back from a sub screen to the home screen.
pub fn leave_screen(k: &mut Keys, at: u32) {
    k.tap("back", 1);
    k.go("wait 500");
    assert_eq!(k.focus(), row(at));
}

/// Stock closes the menu when its Smart HDR changes: waits, closes what is left and opens the Custom screen again.
pub fn reopen(k: &mut Keys) {
    k.go("wait 5000");
    k.tap("back", 4);
    k.go("wait 8000");
    k.tap("ok", 2);
    enter(k);
}

/// Presses the HDR row until the mode is `mode` (master on, on the home screen); the live build has a list.
pub fn hdr_to(k: &mut Keys, mode: u8) {
    if live_menu() {
        live_list::take(k, mode);
        return;
    }
    for _ in 0..5 {
        if features(k).hdr == mode {
            return;
        }
        if !on_screen(k) {
            reopen(k);
        }
        select(k, HDR);
        k.go("wait 3000");
        if !(k.shown(row(HDR)) && k.focus() == row(HDR)) {
            reopen(k);
        }
    }
    assert_eq!(features(k).hdr, mode, "HDR mode");
}
