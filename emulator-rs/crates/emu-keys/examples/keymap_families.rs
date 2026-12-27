//! Harness: boots a library image on its board profile (cached boot), reads the emulated application memory and
//! runs the key-map family probe on it. Counts and ids only; no vendor string is printed.
//! Usage: `keymap_families file DUMP` reports on a dump written earlier; `keymap_families BOARD IMAGE [DUMP_OUT|-] [STEPS]` (the optional file receives the application memory; STEPS
//! boots for that many instructions instead of to the main loop, for boards without a main-loop hook).
#![allow(clippy::print_stdout)]

use emu_keys::keymap::family::{self, APP_BASE, APP_LEN};
use emu_keys::keymap::image::AppImage;
use emu_machine::cache::{self, BootTarget};

fn main() {
    let mut args = std::env::args().skip(1);
    let (Some(board), Some(path)) = (args.next(), args.next()) else {
        println!("usage: keymap_families BOARD IMAGE [DUMP_OUT]");
        return;
    };
    let extra: Vec<u32> = std::env::var("KEYMAP_EXTRA")
        .map(|v| v.split(',').filter_map(|h| u32::from_str_radix(h.trim_start_matches("0x"), 16).ok()).collect())
        .unwrap_or_default();
    if board == "file" {
        // an application memory dump written by an earlier run
        match emu_core::dump::read(&path) {
            Ok(ram) => println!("{}", family::report_with(&AppImage::new(&ram, APP_BASE), &extra)),
            Err(e) => println!("cannot read the dump: {e}"),
        }
        return;
    }
    let flash = match emu_core::dump::read(&path) {
        Ok(b) => b,
        Err(e) => {
            println!("cannot read the image: {e}");
            return;
        }
    };
    let out = args.next().filter(|o| o != "-");
    let target = args.next().and_then(|n| n.parse().ok()).map_or(BootTarget::MAIN_LOOP, BootTarget::Steps);
    let m = match cache::booted(&flash, &board, &target) {
        Ok(m) => m,
        Err(e) => {
            println!("boot failed: {e}");
            return;
        }
    };
    let ram = match m.read_memory(APP_BASE, APP_LEN) {
        Ok(r) => r,
        Err(e) => {
            println!("cannot read application memory: {e}");
            return;
        }
    };
    if let Some(out) = out
        && let Err(e) = std::fs::write(&out, &ram)
    {
        println!("cannot write the dump: {e}");
    }
    println!("{}", family::report_with(&AppImage::new(&ram, APP_BASE), &extra));
}
