//! Developer mode across every way to sleep: the start that follows is disarmed and holds no program. Set
//! `MENU_IMAGES`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_dev_support;
mod custom_menu_message_support;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_dev_support::{HOOK, VALUE, armed, developer, example, upload};
use custom_menu_message_support::DISARMED;
use custom_menu_support::*;
use emu_keys::{Driver, Probe, parse};
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_sleep_ends_in_a_disarmed_start() {
    for how in [How::PowerKey, How::Ddc(5, 0), How::Ddc(4, 0), How::Unplug] {
        let mut monitor = skip_unless!(developer());
        let mut k = armed(&monitor);
        upload(&mut k, &example("signal_values"), VALUE);
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        let slept = run.word(symbol("dev"));
        eprintln!("{how:?}: standby after {:?} ticks; state {slept} when it got there", ended.standby_at);
        monitor.power_off(&run);
        let (mut woken, _) = wake(&monitor, Wake::by(0xC));
        let mut driver = Driver::start(&mut woken.m, Probe::default(), 250).unwrap();
        for cmd in parse("plug\nwait 95000").unwrap() {
            driver.exec(&mut woken.m, &cmd, &mut |_| {}).unwrap();
        }
        assert_eq!(woken.manager_phase(), ACTIVE, "{how:?}");
        assert_eq!(woken.word(symbol("dev")), DISARMED, "{how:?}");
        assert_eq!(woken.word(symbol("dev") + HOOK), 0, "{how:?}: no program");
    }
}
