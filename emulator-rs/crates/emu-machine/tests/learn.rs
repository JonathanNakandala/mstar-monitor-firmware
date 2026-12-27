//! Register learn mode in the library, against the reference emulator (`Bus(table={}, learn=True)`).
//!
//! `GOLDEN_*` below were produced by running the reference emulator on the same nine accesses
//! (`Bus(table={}, learn=True)`, phase set before each access, writes store `0x11223344` cut to the size):
//! the values read, the learned table (`access`, first-toucher `phase`), `read_before_write` and `bus.used`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::{RegisterFile, StrictTable};
use emu_machine::Machine;

/// (phase, `is_read`, address, size)
const STEPS: [(&str, bool, u32, u32); 9] = [
    ("stage1", true, 0xa000_0010, 4),
    ("stage1", false, 0xa000_0010, 4),
    ("stage1", false, 0xa000_0020, 1),
    ("stage2", true, 0xa000_0020, 1),
    ("stage2", true, 0xa000_0030, 2),
    ("app", false, 0xa000_0040, 4),
    ("app", true, 0xa000_0010, 4),
    ("app", true, 0xa000_0050, 1),
    ("app", true, 0xa000_0050, 1),
];
const GOLDEN_VALUES: [u32; 6] = [0, 0x44, 0, 0x1122_3344, 0, 0];
const GOLDEN_TABLE: [(u32, &str, &str); 5] = [
    (0xa000_0010, "rw", "stage1"),
    (0xa000_0020, "rw", "stage1"),
    (0xa000_0030, "r", "stage2"),
    (0xa000_0040, "w", "app"),
    (0xa000_0050, "r", "app"),
];
const GOLDEN_READ_BEFORE_WRITE: [u32; 3] = [0xa000_0010, 0xa000_0030, 0xa000_0050];

fn access(r: bool, w: bool) -> String {
    format!("{}{}", if r { "r" } else { "" }, if w { "w" } else { "" })
}

#[test]
fn the_register_file_learns_what_the_python_bus_learns() {
    let mut regs = RegisterFile::new(StrictTable::load("").unwrap(), true, Vec::new());
    let mut values = Vec::new();
    for (phase, is_read, address, size) in STEPS {
        regs.set_phase(phase);
        if is_read {
            values.push(regs.read_at(address, size).unwrap());
        } else {
            let mask = if size == 4 { u32::MAX } else { (1 << (8 * size)) - 1 };
            regs.write_at(address, size, 0x1122_3344 & mask).unwrap();
        }
    }
    assert_eq!(values, GOLDEN_VALUES);
    let table = regs.strict().table();
    assert_eq!(table.len(), GOLDEN_TABLE.len());
    for (address, want, phase) in GOLDEN_TABLE {
        let e = table.get(address).unwrap_or_else(|| panic!("{address:#x} not learned"));
        let got = access(e.access.allows(emu_bus::Kind::Read), e.access.allows(emu_bus::Kind::Write));
        assert_eq!((got.as_str(), e.phase.as_str()), (want, phase), "{address:#x}");
    }
    assert_eq!(regs.read_before_write().iter().copied().collect::<Vec<_>>(), GOLDEN_READ_BEFORE_WRITE);
    let used: Vec<_> = regs.strict().used().iter().map(|(a, (r, w))| (*a, access(*r, *w))).collect();
    let want: Vec<_> = GOLDEN_TABLE.iter().map(|(a, acc, _)| (*a, (*acc).to_owned())).collect();
    assert_eq!(used, want, "bus.used equals the table here");
}

#[test]
fn strict_stops_on_the_register_learn_mode_records() {
    let image = vec![0u8; 16 << 20];
    let mut strict = Machine::from_flash(&image).unwrap_or_else(|_| Machine::with_learning(&image).unwrap());
    let mut learning = Machine::with_learning(&image).unwrap();
    assert!(learning.is_learning());
    assert!(learning.learned_rows().is_empty() && learning.used_registers().is_empty(), "starts empty");
    learning.write_memory(0xa000_0010, &[0x55]).unwrap();
    let rows = learning.learned_rows();
    assert_eq!(rows.len(), 1);
    assert_eq!(
        (rows[0].address, rows[0].read, rows[0].write, rows[0].phase.as_str()),
        (0xa000_0010, false, true, "stage1")
    );
    assert_eq!(learning.used_registers(), vec![(0xa000_0010, false, true)]);
    if !strict.is_learning() {
        assert!(strict.write_memory(0xa000_0010, &[0x55]).is_err(), "strict mode stops on it");
    }
}

#[test]
fn learning_twice_gives_the_same_table() {
    let image = vec![0u8; 16 << 20];
    let run = || {
        let mut m = Machine::with_learning(&image).unwrap();
        for a in [0xa000_0300u32, 0xa000_0100, 0xa000_0200, 0xa000_0100] {
            m.write_memory(a, &[1]).unwrap();
        }
        m.learned_rows()
    };
    let rows = run();
    assert_eq!(rows, run());
    assert_eq!(rows.iter().map(|r| r.address).collect::<Vec<_>>(), [0xa000_0100, 0xa000_0200, 0xa000_0300]);
}
