//! Prints the key-map summary of an application image: counts and ids only.
//! Usage: `cargo run --example keymap_summary -- IMAGE [BASE_HEX]` (default base 0x203800, the Dell application image).
#![allow(clippy::print_stdout)]

use emu_keys::keymap::{
    self, anchors,
    image::{AppImage, DELL_APP_BASE},
    summary,
};

fn main() {
    let mut args = std::env::args().skip(1);
    let Some(path) = args.next() else {
        println!("usage: keymap_summary IMAGE [BASE_HEX]");
        return;
    };
    let base =
        args.next().and_then(|b| u32::from_str_radix(b.trim_start_matches("0x"), 16).ok()).unwrap_or(DELL_APP_BASE);
    let bytes = match emu_core::dump::read(&path) {
        Ok(b) => b,
        Err(e) => {
            println!("cannot read the image: {e}");
            return;
        }
    };
    let img = AppImage::new(&bytes, base);
    match keymap::find(&img) {
        Ok(found) => {
            let a = anchors::sweep(&img, &[0x46_e134]);
            println!("{}", summary::render(&img, &found, &a));
        }
        Err(e) => println!("{e}"),
    }
}
