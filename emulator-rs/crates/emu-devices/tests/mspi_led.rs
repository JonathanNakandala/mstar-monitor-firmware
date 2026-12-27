//! The LDM-DMA and MSPI chip select on their own: the register behaviours the Dell driver relies on, without firmware.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_bus::{MmioPort, Ram, SharedRam};
use emu_core::Width;
use emu_devices::ldm_dma::{BASE as LDM, LdmDma, LdmDmaPort, Trigger};
use emu_devices::mspi::{BASE as CS, Mspi, MspiPort, Wire};
use emu_devices::{Device, Region};
use std::cell::RefCell;
use std::rc::Rc;

const BUFFER: u32 = 0x1000;

/// A DMA with `entries` 16-bit entries in memory (low byte `i`, high byte 0xEE: it must never reach the wire).
fn rig(entries: u32) -> (LdmDma, emu_devices::mspi::SharedWire, Mspi) {
    let wire = Wire::shared();
    let mut ram = Ram::new(0x10000, 0);
    let data: Vec<u8> = (0..entries).flat_map(|i| [i as u8, 0xEE]).collect();
    ram.write_block(BUFFER, &data).unwrap();
    let mut dma = LdmDma::new(Rc::clone(&wire));
    dma.attach(SharedRam::new(ram), BUFFER);
    (dma, Rc::clone(&wire), Mspi::new(wire))
}

fn program(dma: &mut LdmDma, length: u32, enable: bool) {
    dma.write(0x04, Width::Half, length).unwrap();
    dma.write(0x18, Width::Byte, u32::from(enable)).unwrap();
}

#[test]
fn a_start_sends_the_low_byte_of_each_entry_and_clears_itself() {
    let (mut dma, wire, _) = rig(300);
    program(&mut dma, 300, true);
    dma.write(0x10, Width::Byte, 1).unwrap();
    let w = wire.borrow();
    assert_eq!(w.frames.len(), 1);
    assert_eq!(w.frames[0].bytes, (0..300u32).map(|i| i as u8).collect::<Vec<_>>());
    assert!(w.frames[0].cs_low && !w.frames[0].released, "chip select reads 0 (asserted) until the driver writes it");
    drop(w);
    assert_eq!(dma.read(0x10, Width::Byte).unwrap(), 0, "the start bit is one-shot");
}

#[test]
fn the_busy_bit_reads_one_for_the_configured_polls_then_zero() {
    let (mut dma, _, _) = rig(4);
    dma.busy_polls = 2;
    program(&mut dma, 4, true);
    assert_eq!(dma.read(0x01, Width::Byte).unwrap() & 1, 0, "idle before a start");
    dma.write(0x10, Width::Byte, 1).unwrap();
    let polls: Vec<u32> = (0..4).map(|_| dma.read(0x01, Width::Byte).unwrap() & 1).collect();
    assert_eq!(polls, [1, 1, 0, 0]);
}

#[test]
fn a_start_without_enable_memory_or_a_sane_length_is_counted_and_ignored() {
    let (mut dma, wire, _) = rig(4);
    dma.write(0x10, Width::Byte, 1).unwrap();
    program(&mut dma, 0xFFFF, true);
    dma.write(0x10, Width::Byte, 1).unwrap();
    let mut bare = LdmDma::new(Rc::clone(&wire));
    program(&mut bare, 4, true);
    bare.write(0x10, Width::Byte, 1).unwrap();
    assert_eq!((wire.borrow().frames.len(), wire.borrow().ignored_triggers), (0, 3));
}

#[test]
fn chip_select_bit_zero_low_asserts_and_a_rise_closes_the_last_frame() {
    let (mut dma, wire, mut cs) = rig(8);
    program(&mut dma, 8, true);
    cs.write(0, Width::Byte, 1).unwrap();
    cs.write(0, Width::Byte, 0).unwrap();
    dma.write(0x10, Width::Byte, 1).unwrap();
    assert!(wire.borrow().cs_low && !wire.borrow().frames[0].released);
    cs.write(0, Width::Byte, 1).unwrap();
    let w = wire.borrow();
    assert!(!w.cs_low && w.frames[0].released && w.frames[0].cs_low);
    assert_eq!(w.cs_edges, 3);
    drop(w);
    assert_eq!(cs.read(0, Width::Byte).unwrap(), 1, "the register reads back what was written");
}

#[test]
fn the_ports_own_their_bytes_and_serve_wide_accesses() {
    let (dma, wire, cs) = rig(4);
    let (mut dma_port, mut cs_port) = (LdmDmaPort(Rc::new(RefCell::new(dma))), MspiPort(Rc::new(RefCell::new(cs))));
    assert!(dma_port.owns(LDM) && dma_port.owns(LDM + 0xFF) && !dma_port.owns(LDM + 0x100));
    assert!(cs_port.owns(CS) && cs_port.owns(CS + 1) && !cs_port.owns(CS + 2) && !cs_port.owns(CS - 1));
    dma_port.write(LDM + 0x04, 2, 0x031A).unwrap();
    assert_eq!(dma_port.read(LDM + 0x04, 2).unwrap(), 0x031A);
    assert_eq!(dma_port.read(LDM + 0x04, 1).unwrap(), 0x1A);
    assert!(dma_port.write(LDM, 3, 0).is_err(), "no 3-byte accesses");
    cs_port.write(CS, 2, 0x0101).unwrap();
    assert_eq!(cs_port.read(CS, 2).unwrap(), 0x0101);
    assert!(!wire.borrow().cs_low);
}

#[test]
fn snapshots_round_trip_and_reject_foreign_data() {
    let (mut dma, wire, mut cs) = rig(16);
    program(&mut dma, 16, true);
    dma.write(0x10, Width::Byte, 1).unwrap();
    cs.write(0, Width::Byte, 1).unwrap();
    let (a, b) = (dma.snapshot(), cs.snapshot());
    let (mut dma2, wire2, mut cs2) = rig(16);
    assert_eq!(dma2.restore(&a), Ok(()));
    assert_eq!(cs2.restore(&b), Ok(()));
    assert_eq!((dma2.snapshot(), cs2.snapshot()), (a.clone(), b));
    assert_eq!(*wire2.borrow(), *wire.borrow());
    assert!(dma2.restore(&a[..a.len() - 1]).is_err() && cs2.restore(&a).is_err() && dma2.restore(&[]).is_err());
}

#[test]
fn the_length_write_trigger_of_the_ktc_and_gp27u_starts_on_the_high_length_byte_with_control_bit_0() {
    let (mut dma, wire, _) = rig(582);
    dma.trigger = Trigger::LengthWrite;
    // Neither the start bit nor the enable byte is involved; the control byte alone gates it.
    dma.write(0x10, Width::Byte, 1).unwrap();
    dma.write(0x04, Width::Byte, 0x46).unwrap();
    dma.write(0x05, Width::Byte, 0x02).unwrap();
    assert!(wire.borrow().frames.is_empty(), "control bit 0 clear: no start");
    dma.write(0x00, Width::Byte, 0x81).unwrap();
    dma.write(0x04, Width::Byte, 0x46).unwrap();
    assert!(wire.borrow().frames.is_empty(), "the low length byte does not start it");
    dma.write(0x05, Width::Byte, 0x02).unwrap();
    let w = wire.borrow();
    assert_eq!(w.frames.len(), 1);
    assert_eq!(w.frames[0].bytes.len(), 582);
    assert_eq!(w.ignored_triggers, 0);
}
