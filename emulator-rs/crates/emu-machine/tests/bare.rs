//! The bare-program machine (`BareMachine`, board `bare-aeon`): ports, end reasons, profile validation. No firmware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::EmuError;
use emu_machine::{BareEnd, BareMachine, Board, embedded};

fn machine() -> BareMachine {
    BareMachine::new(embedded("bare-aeon").unwrap()).unwrap()
}

/// `bt.jr r9` (0x8529): returns at once. The programs that print and exit are the CLI tests' fixtures.
const JR_R9: [u8; 2] = [0x85, 0x29];

#[test]
fn a_return_to_the_park_address_ends_cleanly() {
    let mut m = machine();
    let h = *m.harness();
    m.load(h.load, &JR_R9).unwrap();
    m.start(h.load, h.sp, &[]).unwrap();
    let run = m.run(100);
    assert_eq!((run.end, run.instructions), (BareEnd::Park, 1));
    assert_eq!(m.machine.cpu.pc, h.park);
}

#[test]
fn the_ports_take_stores_through_the_bus() {
    use emu_core::{Addr, Width};
    let mut m = machine();
    let h = *m.harness();
    for (i, b) in b"ok\n".iter().enumerate() {
        // Any width: a store appends the low byte only.
        let width = [Width::Byte, Width::Half, Width::Word][i];
        m.machine.map.write(Addr::new(h.console_port), width, u32::from(*b) | 0x4100).unwrap();
    }
    assert_eq!(m.console(), b"ok\n");
    assert_eq!(m.machine.map.read(Addr::new(h.console_port), Width::Word).unwrap(), 0);
    assert_eq!(m.exit_code(), None);
    m.machine.map.write(Addr::new(h.exit_port), Width::Word, 9).unwrap();
    m.machine.map.write(Addr::new(h.exit_port), Width::Word, 10).unwrap();
    assert_eq!(m.exit_code(), Some(9), "the first exit store counts");
}

#[test]
fn a_run_that_exits_is_cut_exactly_at_the_store() {
    let mut m = machine();
    let h = *m.harness();
    m.start(h.load, h.sp, &[]).unwrap();
    // The exit store happens in a poke before the run: no instruction executes.
    m.machine.map.write(emu_core::Addr::new(h.exit_port), emu_core::Width::Word, 3).unwrap();
    let run = m.run(10);
    assert_eq!((run.end, run.instructions), (BareEnd::Exit(3), 0));
}

#[test]
fn execution_outside_memory_is_a_fault_and_the_budget_is_exact() {
    let mut m = machine();
    let h = *m.harness();
    m.start(0x3000_0000, h.sp, &[]).unwrap();
    assert!(matches!(m.run(10).end, BareEnd::Fault(EmuError::BadAccess { .. })));
    // Unloaded RAM is 0x5a bytes: an endless run of whatever that decodes to, ended by the budget or by a fault.
    let mut m = machine();
    m.load(h.load, &[0x90, 0x00]).unwrap(); // bt.j to itself
    m.start(h.load, h.sp, &[]).unwrap();
    let run = m.run(1234);
    assert_eq!((run.end, run.instructions), (BareEnd::MaxInsns, 1234));
}

#[test]
fn a_board_without_harness_is_refused_and_the_profile_validates() {
    let dell = Board::dell().unwrap();
    assert!(BareMachine::new(dell).err().unwrap().to_string().contains("$.harness"));
    let bare = embedded("bare-aeon").unwrap();
    let h = bare.harness.unwrap();
    assert_eq!(
        (h.load, h.sp, h.park, h.console_port, h.exit_port),
        (0x53_4000, 0x80_0000, 0x0fff_ffe0, 0xa0ff_0000, 0xa0ff_0004)
    );
    let text = include_str!("../../../data/boards/bare-aeon.json");
    for (from, to, why) in [
        ("\"console_port\": \"0xa0ff0000\"", "\"console_port\": \"0x1000\"", "console_port"),
        ("\"exit_port\": \"0xa0ff0004\"", "\"exit_port\": \"0xa0ff0000\"", "differ"),
        ("\"sp\": \"0x800000\"", "\"sp\": \"0x800002\"", "sp"),
        ("\"park\": \"0xfffffe0\"", "\"park\": \"0x20000000\"", "park"),
        ("\"load\": \"0x534000\"", "\"loadd\": \"0x534000\"", "unknown key"),
    ] {
        let e = Board::parse(&text.replace(from, to)).unwrap_err().to_string();
        assert!(e.contains(why) || e.contains("loadd"), "{why}: {e}");
    }
}

#[test]
fn the_read_window_counts_loads() {
    use emu_core::{Addr, Width};
    use emu_machine::{READ_WINDOW, counted_value};
    let mut m = machine();
    let h = *m.harness();
    let base = h.console_port + READ_WINDOW;
    let read = |m: &mut BareMachine, off: u32, width| m.machine.map.read(Addr::new(base + off), width).unwrap();
    let got = [read(&mut m, 0, Width::Word), read(&mut m, 4, Width::Half), read(&mut m, 9, Width::Byte)];
    assert_eq!(got, [counted_value(0, 0, 4), counted_value(1, 4, 2), counted_value(2, 9, 1)]);
    assert_eq!(got, [0x4444_4444, 0x5DDF, 0x58]);
    // A store to the window is ignored and does not count; a reset starts the count again.
    m.machine.map.write(Addr::new(base), Width::Word, 7).unwrap();
    assert_eq!((m.console().len(), m.exit_code()), (0, None));
    assert_eq!(read(&mut m, 0, Width::Word), counted_value(3, 0, 4));
    m.reset_ports();
    assert_eq!(read(&mut m, 0, Width::Word), counted_value(0, 0, 4));
}
