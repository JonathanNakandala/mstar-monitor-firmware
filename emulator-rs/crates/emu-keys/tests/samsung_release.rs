//! while a key is held the Samsung G5 key handler calls a timed delay over and over and no main-loop pass ends. A
//! key script's wait must return in the delay's spin loop so that the release can be posted (`hooks.key_release_wait`);
//! before, the hold never ended and the run stopped `stuck`.
//! Ignored tier (skips an image that is absent).
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_keys::{Driver, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_testkit::repo_file;

const DIR: &str = "firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t/samsung-odyssey-g5-lc34g55t";

#[test]
#[ignore = "boots both Samsung G5 images"]
fn a_key_held_into_the_release_wait_is_let_go() {
    for (name, wait) in
        [("1005.3_update-image_2b4d48988693", 0x24_dfe6), ("1012.1_update-image_08085c409172", 0x24_e33c)]
    {
        let Some(path) = repo_file(&format!("{DIR}_{name}.bin")) else {
            eprintln!("skipped: no {name}");
            continue;
        };
        let image = emu_core::dump::read(path).unwrap();
        let mut m = cache::booted(&image, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
        let mut d = Driver::start(&mut m, Probe::default(), 250).unwrap();
        let mut run = |m: &mut emu_machine::Machine, script: &str| {
            for cmd in parse(script).unwrap() {
                d.exec(m, &cmd, &mut |_| {}).unwrap_or_else(|e| panic!("{name}: {e}"));
            }
        };
        // Held: the wait returns on time with the firmware still in its loop.
        run(&mut m, "wait 3442\npress code_10\nwait 4000\n");
        assert_eq!(m.cpu.pc, wait, "{name}");
        run(&mut m, "wait 1000\n");
        assert_eq!(m.cpu.pc, wait, "{name}");
        // Let go: the main loop comes round again.
        run(&mut m, "release\nwait 3000\n");
        assert_eq!(Some(m.cpu.pc), m.board().hooks.main_loop, "{name}");
        // The reproducers' taps.
        run(&mut m, "tap code_10 2656 3000\ntap code_0c 3796 300\ntap code_08 4068 50\nwait 3000\n");
        assert_eq!(Some(m.cpu.pc), m.board().hooks.main_loop, "{name}");
    }
}
