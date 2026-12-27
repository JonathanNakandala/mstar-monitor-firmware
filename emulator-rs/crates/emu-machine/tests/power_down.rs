//! The Dell's full power-down after the source goes away, run for real (no standby hook) to its closing spin.
#![allow(clippy::unwrap_used, clippy::expect_used)]
mod common;

use emu_machine::{BOOT_LIMIT, Machine, embedded};

/// The standby routine and the `bt.j` to itself at its end (stock image).
const STANDBY: u32 = 0x0021_1372;
const SPIN: u32 = 0x0021_13bc;
/// Reads two 16-bit registers by index (byte address `0xa0200000 + 2 * index`); 0x1948 is the FIQ mask at 0xa0203290.
const READ_REG32: u32 = 0x002d_eb8f;
const FIQ_MASK_INDEX: u32 = 0x1948;

#[test]
fn unplugged_monitor_masks_the_interrupts_and_reaches_the_power_down_spin() {
    let Some(flash) = common::stock_image() else { return };
    let mut m = Machine::from_board(&flash, embedded("dell-up2718q").unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], BOOT_LIMIT).unwrap();
    m.post_event("source_plug_dp1").unwrap();
    m.run_ticks(8_000, BOOT_LIMIT).unwrap();
    m.post_event("source_unplug_dp1").unwrap();
    m.run_until(&[STANDBY], BOOT_LIMIT).unwrap();
    m.run_until(&[SPIN], 20_000_000).unwrap();
    assert_eq!(m.cpu.pc, SPIN);
    // The firmware's own 32-bit register read, on the FIQ mask (all sources masked).
    m.call(READ_REG32, &[FIQ_MASK_INDEX], &[], 1_000).unwrap();
    assert_eq!(m.cpu.r[3], 0xffff_ffff);
}
