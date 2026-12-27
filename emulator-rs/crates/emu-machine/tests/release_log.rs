//! The logged Secure R2 release write: recorded, nothing behind it, latch unchanged.
//! No firmware: a blank image, and host stores through the strict table.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_machine::events::check_row;
use emu_machine::*;

const RELEASE: u32 = 0xA020_1D00;
/// Boards whose table has the release row and whose profile logs it.
const LOGGED: [&str; 3] = ["dell-up2718q", "lg-27gl850", "dell-s718ql"];

fn machine(id: &str) -> Machine {
    let mut board = embedded(id).unwrap();
    // a blank image has no partition table to place them with
    board.dma.withheld_partitions.clear();
    Machine::from_board(&vec![0xff; 0x0100_0000], board).unwrap()
}

#[test]
fn a_write_is_logged_and_latched_and_nothing_else() {
    for id in LOGGED {
        let mut m = machine(id);
        assert!(m.release_writes().is_empty(), "{id}");
        m.write_memory(RELEASE, &[0x2f]).unwrap();
        let writes = m.release_writes();
        assert_eq!(writes.len(), 1, "{id}");
        // a store by the host has no caller
        assert_eq!((writes[0].value, writes[0].size, writes[0].pc), (0x2f, 1, None), "{id}");
    }
}

#[test]
fn the_table_still_decides_and_a_neighbour_stays_refused() {
    // the device is on, but an empty table refuses the store before anything sees it
    let empty = emu_bus::StrictTable::load("").unwrap();
    let mut m = Machine::with_board(&vec![0xff; 0x0100_0000], empty, false, embedded("lg-27gl850").unwrap()).unwrap();
    assert!(m.write_memory(RELEASE, &[1]).is_err());
    assert!(m.release_writes().is_empty());
    let mut m = machine("dell-s718ql");
    assert!(m.write_memory(RELEASE + 1, &[1]).is_err());
    assert!(m.release_writes().is_empty());
}

#[test]
fn a_request_cannot_name_the_release_row() {
    assert!(check_row("dell-s718ql", RELEASE).is_err());
}
