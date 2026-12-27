//! `Machine::call_observed` on a four-instruction function (store r0 to an absolute address, return) on a machine
//! with an empty flash: where the store lands decides the list it is in; the registers before and after are reported.
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_machine::{CallEnd, CallOptions, Machine, registers_path};

/// bg.movhi r7,0x54; bg.ori r7,r7,0x24ec; bn.sw 0(r7),r0; bt.jr r9 (the module of the reservation tests).
const STORE_AT_5424EC: &str = "c0e00a81c8e724ec0c07008529";

fn bytes(hex: &str) -> Vec<u8> {
    (0..hex.len()).step_by(2).map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap()).collect()
}

fn run(sp: u32) -> Option<emu_machine::CallObservation> {
    registers_path()?;
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = sp;
    m.cpu.r[2] = 0x1234;
    m.write_memory(0x0100, &bytes(STORE_AT_5424EC)).unwrap();
    Some(m.call_observed(0x0100, &[7, 8], &[], &CallOptions::default()).unwrap())
}

#[test]
fn a_store_below_the_entry_r1_is_a_frame_store() {
    let Some(o) = run(0x5424F0) else { return };
    assert_eq!(o.end, CallEnd::Returned);
    assert_eq!((o.frame_stores.len(), o.caller_stores.len()), (1, 0));
    assert_eq!((o.frame_stores[0].addr, o.frame_stores[0].size, o.frame_stores[0].value), (0x5424EC, 4, 0));
    assert_eq!(o.instructions, 4);
    assert_eq!((o.before[1], o.after[1], o.before[2], o.after[2]), (0x5424F0, 0x5424F0, 0x1234, 0x1234));
    assert_eq!((o.before[3], o.before[4], o.before[9]), (7, 8, Machine::CALL_RETURN));
    assert_eq!((o.mmio_reads, o.mmio_writes), (0, 0));
}

#[test]
fn a_store_at_the_entry_r1_is_a_caller_store() {
    let Some(o) = run(0x5424EC) else { return };
    assert_eq!((o.frame_stores.len(), o.caller_stores.len()), (0, 1));
}

#[test]
fn a_store_outside_the_window_is_not_listed() {
    let Some(o) = run(0x0090_0000) else { return };
    assert_eq!((o.frame_stores.len(), o.caller_stores.len()), (0, 0));
}

#[test]
fn too_many_arguments_is_an_error() {
    if registers_path().is_none() {
        return;
    }
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    assert!(m.call_observed(0x100, &[0; 7], &[], &CallOptions::default()).is_err());
}
