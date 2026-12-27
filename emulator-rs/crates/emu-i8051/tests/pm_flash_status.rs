//! Ignored tier: does the standby CPU's program write the flash status register? Its `init_all` holds a fixed
//! `WREN` + `WRSR 00 00` + `RDSR` sequence for the serial flash controller (XDATA `0x09C0..0x09E0`), behind one RAM bit
//! that the startup table clears. A stock run from reset, then the routine entered directly. Model results only; skips when the dump is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_i8051::pm::{IMAGES, Pm};
use emu_i8051::{RunEnd, XdataObserver};
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::rc::Rc;

const INIT_ALL: u16 = 0x737B;
const STATUS_WRITE: u16 = 0x8D0D;
/// The serial flash controller's registers as the 8051 addresses them.
const FSP: std::ops::Range<u16> = 0x09C0..0x09E0;
#[derive(Default)]
struct Writes(Rc<RefCell<Vec<(u16, u8)>>>);

impl XdataObserver for Writes {
    fn on_write(&mut self, addr: u16, value: u8, _in_service: bool) {
        if FSP.contains(&addr) {
            self.0.borrow_mut().push((addr, value));
        }
    }
}

/// What a stock run from reset reaches and writes.
fn from_reset(flash: &[u8], budget: u64) -> (bool, Vec<(u16, u8)>) {
    assert_eq!(IMAGES[0].0, 0x10080);
    let mut pm = Pm::new(flash).unwrap();
    let writes = Rc::new(RefCell::new(Vec::new()));
    pm.core.set_observer(Box::new(Writes(Rc::clone(&writes))));
    let end = pm.core.run_until(budget, &[INIT_ALL, STATUS_WRITE]).unwrap();
    let log = writes.borrow().clone();
    (end == RunEnd::Stopped, log)
}

/// The status write entered directly (argument 0, as `init_all` passes it), to show what it would send.
fn entered_directly(flash: &[u8]) -> Vec<(u16, u8)> {
    let mut pm = Pm::new(flash).unwrap();
    let writes = Rc::new(RefCell::new(Vec::new()));
    pm.core.set_observer(Box::new(Writes(Rc::clone(&writes))));
    pm.core.pc = STATUS_WRITE;
    pm.core.run(4_000).unwrap();
    writes.take()
}

#[test]
#[ignore = "runs the 8051 program of the UP2718Q dump"]
fn the_status_write_sits_behind_a_bit_the_boot_leaves_clear() {
    let Some(flash) =
        repo_file("firmware-library/UP2718Q-full-1.bin").and_then(|p| emu_core::dump::read_holed(&p).ok())
    else {
        eprintln!("skip: no UP2718Q dump");
        return;
    };
    let (reached, writes) = from_reset(&flash, 200_000_000);
    println!("stock: reached {reached}, fsp writes {writes:x?}");
    assert!(!reached && writes.is_empty(), "a stock run from reset does not reach the status write");
    let writes = entered_directly(&flash);
    println!("entered directly: {writes:x?}");
    assert_eq!(&writes[..4], &[(0x9C0, 0x06), (0x9C1, 0x01), (0x9C2, 0x00), (0x9C3, 0x00)], "WREN, WRSR, 00 00");
}
