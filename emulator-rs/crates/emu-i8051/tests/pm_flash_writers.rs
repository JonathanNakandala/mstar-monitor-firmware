//! Ignored tier: every write the standby CPU's program makes to the flash controller's registers, over the PM
//! scenarios (buttons, standby and off requests, power wake). Model only: no AEON beside it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

use emu_i8051::XdataObserver;
use emu_i8051::pm::{POWER_STATE, Pm, STANDBY_WAIT};
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::collections::BTreeSet;
use std::rc::Rc;

/// Serial flash, command engine and quad-engine registers as the 8051 addresses them.
const ENGINES: std::ops::Range<u16> = 0x0800..0x0B00;

struct Log(Rc<RefCell<BTreeSet<(u16, u8)>>>);

impl XdataObserver for Log {
    fn on_write(&mut self, addr: u16, value: u8, _in_service: bool) {
        if ENGINES.contains(&addr) {
            self.0.borrow_mut().insert((addr, value));
        }
    }
}

#[test]
#[ignore = "runs the 8051 program of the UP2718Q dump"]
fn the_standby_program_starts_no_flash_command() {
    let Some(flash) =
        repo_file("firmware-library/UP2718Q-full-1.bin").and_then(|p| emu_core::dump::read_holed(&p).ok())
    else {
        println!("skip: no dump");
        return;
    };
    let writes = Rc::new(RefCell::new(BTreeSet::new()));
    let fresh = || {
        let mut pm = Pm::new(&flash).unwrap();
        pm.core.set_observer(Box::new(Log(Rc::clone(&writes))));
        pm
    };
    let run = |pm: &mut Pm, what: &str, n: u64| {
        let end = pm.core.run(n);
        println!("{what}: {:?}, power state {}", end.map(|_| ()), pm.peek(POWER_STATE).unwrap());
    };
    for button in ["power", "ladder 0", "ladder 1"] {
        let mut pm = fresh();
        pm.boot(50_000_000).unwrap();
        pm.press(button).unwrap();
        run(&mut pm, button, 60_000_000);
        pm.release().unwrap();
        run(&mut pm, "released", 30_000_000);
    }
    // The main CPU's requests: the power state byte, and the request word 1 (standby) and 2 (off) in the mailbox.
    for (request, word) in [(2, 0_u8), (0, 1), (0, 2)] {
        let mut pm = fresh();
        pm.boot(50_000_000).unwrap();
        if word == 0 {
            pm.poke(POWER_STATE, request).unwrap();
        } else {
            // The block at registers 0x103380.. (XDATA 0x3380..), then the doorbell 0x10181E = 1.
            pm.poke(0x3380, word).unwrap();
            pm.poke(0x3381, 0).unwrap();
            pm.poke(0x181E, 1).unwrap();
        }
        run(&mut pm, &format!("request {request}/{word}"), 100_000_000);
        pm.press("power").unwrap();
        run(&mut pm, "power pressed", 100_000_000);
    }
    let mut pm = fresh();
    pm.boot(50_000_000).unwrap();
    pm.core.pc = STANDBY_WAIT;
    run(&mut pm, "standby wait", 50_000_000);
    pm.press("power").unwrap();
    run(&mut pm, "power wake", 100_000_000);
    let writes = writes.borrow();
    println!("engine register writes: {writes:x?}");
    // 0x09C0..0x09E0 is the command engine: nothing there means no flash command was built or started.
    assert!(!writes.iter().any(|&(a, _)| (0x09C0..0x09F8).contains(&a)), "{writes:x?}");
}
