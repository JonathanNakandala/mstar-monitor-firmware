//! Machine behaviour on a made-up flash image (nop sled and one `bt.jr r9`): hooks, tick delivery, snapshot. No firmware
//! needed; skipped only if `registers.json` cannot be found.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, EmuError, Width};
use emu_machine::{
    ASSERT, DELAY_BUSY, DELAY_MS, FLASH_READ, INSTRUCTIONS_PER_TICK, Machine, PREFIX_ENTRY, Phase, STAGE2,
    TICK_HANDLER, TICK_WORD, registers_path,
};

const FLASH: usize = 0x0100_0000;

/// `bt.jr r9`: the whole tick handler of these tests.
const JR_R9: [u8; 2] = [0x85, 0x29];

fn flash() -> Vec<u8> {
    let mut image = vec![0u8; FLASH];
    image[TICK_HANDLER as usize..TICK_HANDLER as usize + 2].copy_from_slice(&JR_R9);
    image
}

fn machine() -> Option<Machine> {
    registers_path()?;
    Some(Machine::from_flash(&flash()).unwrap())
}

macro_rules! machine {
    () => {
        match machine() {
            Some(m) => m,
            None => return,
        }
    };
}

#[test]
fn wrong_size_image_is_refused() {
    assert!(Machine::from_flash(&[0; 4]).is_err());
}

#[test]
fn a_fresh_machine_is_at_reset_with_stage1_milestone() {
    let m = machine!();
    assert_eq!((m.cpu.pc, m.cpu.icount, m.cpu.next_event), (0x100, 0, INSTRUCTIONS_PER_TICK));
    assert_eq!(
        (m.phase(), m.milestones(), m.skipped_delays(), m.interrupts()),
        (Phase::Stage1, vec![("stage1".into(), 0)], 0, 0)
    );
    assert!(m.xip());
}

#[test]
fn phase_hooks_record_milestones_once() {
    let mut m = machine!();
    m.cpu.pc = STAGE2;
    m.step(1).unwrap();
    m.cpu.pc = PREFIX_ENTRY;
    m.step(1).unwrap();
    m.cpu.pc = STAGE2;
    m.step(1).unwrap();
    let names: Vec<String> = m.milestones().into_iter().map(|(n, _)| n).collect();
    assert_eq!(names, ["stage1", "stage2", "prefix", "stage2"]);
    assert_eq!(m.phase(), Phase::Stage2);
}

#[test]
fn delay_busy_is_skipped_and_counted() {
    let mut m = machine!();
    m.cpu.pc = DELAY_BUSY;
    m.cpu.r[9] = 0x4000;
    assert_eq!(m.run_until(&[0x4000], 10), Ok(0x4000));
    assert_eq!((m.skipped_delays(), m.cpu.icount), (1, 0));
}

#[test]
fn delay_ms_advances_virtual_time() {
    let mut m = machine!();
    m.map.control().set_xip(false);
    m.map.write(Addr::new(TICK_WORD), Width::Word, 0).unwrap();
    m.cpu.pc = DELAY_MS;
    m.cpu.r[9] = 0x4000;
    m.cpu.r[3] = 5;
    m.run_until(&[0x4000], 10).unwrap();
    m.cpu.pc = DELAY_MS;
    m.cpu.r[3] = 0;
    m.run_until(&[0x4000], 10).unwrap();
    assert_eq!((m.now(), m.skipped_delays()), (Ok(6), 2));
    assert_eq!(m.map.read(Addr::new(TICK_WORD), Width::Word), Ok(6));
}

#[test]
fn assert_stops_with_the_file_name() {
    let mut m = machine!();
    m.map.control().set_xip(false);
    for (i, b) in b"src/foo.c\0".iter().enumerate() {
        m.map.write(Addr::new(0x10_0000 + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    m.cpu.pc = ASSERT;
    m.cpu.r[3] = 0x10_0000;
    m.cpu.r[4] = 77;
    match m.run_until(&[], 10) {
        Err(EmuError::Stuck(text)) => assert!(text.contains("src/foo.c") && text.contains("77"), "{text}"),
        other => panic!("{other:?}"),
    }
}

#[test]
fn flash_read_is_recorded_and_the_code_still_runs() {
    let mut m = machine!();
    m.cpu.pc = FLASH_READ;
    m.cpu.r[3..6].copy_from_slice(&[0x1000, 0x2000, 0x40]);
    m.step(1).unwrap();
    assert_eq!(m.flash_reads(), [(0x1000, 0x2000, 0x40)]);
    assert!(m.cpu.icount > 0);
}

#[test]
fn no_tick_is_delivered_while_sr_tee_is_clear() {
    let mut m = machine!();
    m.step(3000).unwrap();
    assert_eq!(m.interrupts(), 0);
    assert!(m.cpu.next_event > m.cpu.icount);
}

#[test]
fn tick_runs_the_handler_on_saved_registers_at_the_block_boundary() {
    let mut m = machine!();
    m.cpu.sprs.set(SR, 3);
    m.cpu.r[1] = 0x1234_5678;
    m.step(2040).unwrap();
    // 32 blocks of 64 nops reach icount 2048 >= 2000; the tick is delivered at the next loop top (one `bt.jr r9`).
    assert_eq!((m.interrupts(), m.cpu.icount, m.cpu.next_event), (1, 2049, 2049 + INSTRUCTIONS_PER_TICK));
    assert_eq!((m.cpu.r[1], m.cpu.sprs.get(SR), m.cpu.pc), (0x1234_5678, 3, 0x100 + 3 * 2048));
}

#[test]
fn a_handler_that_never_returns_is_stuck() {
    let mut image = flash();
    image[TICK_HANDLER as usize..TICK_HANDLER as usize + 2].fill(0);
    let Some(_) = registers_path() else { return };
    let mut m = Machine::from_flash(&image).unwrap();
    m.cpu.sprs.set(SR, 3);
    assert!(matches!(m.step(3000), Err(EmuError::Stuck(_))));
}

#[test]
fn snapshot_then_restore_then_run_equals_run() {
    let mut m = machine!();
    m.map.control().set_xip(false);
    m.map.write(Addr::new(0x2000), Width::Word, 0xDEAD_BEEF).unwrap();
    m.step(500).unwrap();
    let snap = m.snapshot();
    let at_snapshot = m.state_fields();
    m.cpu.pc = DELAY_BUSY;
    m.cpu.r[9] = 0x100;
    m.map.write(Addr::new(0x2000), Width::Word, 1).unwrap();
    m.step(700).unwrap();
    assert_ne!(m.state_fields_with(false, true), at_snapshot);
    m.restore(&snap).unwrap();
    assert_eq!(m.state_fields(), at_snapshot);
    assert!(!m.xip());
    assert_eq!(m.map.read(Addr::new(0x2000), Width::Word), Ok(0xDEAD_BEEF));
    let mut fresh = m.snapshot();
    assert_eq!(fresh.len(), snap.len());
    fresh.clear();
    m.step(700).unwrap();
    let a = m.state_fields_with(false, true);
    m.restore(&snap).unwrap();
    m.step(700).unwrap();
    assert_eq!(a, m.state_fields_with(false, true));
}

#[test]
fn a_bad_snapshot_is_refused_and_changes_nothing() {
    let mut m = machine!();
    let before = m.state_fields_with(false, true);
    assert!(m.restore(&[1, 2, 3]).is_err());
    let snap = m.snapshot();
    assert!(m.restore(&snap[..snap.len() - 1]).is_err());
    assert_eq!(m.state_fields_with(false, true), before);
}

#[test]
fn signal_overlay_changes_reads_and_a_restore_undoes_it() {
    let mut m = machine!();
    let snap = m.snapshot();
    m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
    assert_eq!(m.map.read(Addr::new(0xA02C_3CD0), Width::Half), Ok(4400));
    m.restore(&snap).unwrap();
    assert_eq!(m.map.read(Addr::new(0xA02C_3CD0), Width::Half), Ok(0));
}

#[test]
fn xc_sub_bank_latch_survives_a_snapshot() {
    let mut m = machine!();
    for (bank, value) in [(0x23u32, 1u32), (0x24, 5)] {
        m.map.write(Addr::new(0xA020_5E00), Width::Byte, bank).unwrap();
        m.map.write(Addr::new(0xA020_5F01), Width::Byte, value).unwrap();
    }
    let (snap, fields) = (m.snapshot(), m.state_fields_with(false, true));
    assert!(fields.latch.iter().any(|(k, _)| k >> 32 == 0x23));
    let mut other = machine!();
    other.restore(&snap).unwrap();
    assert_eq!(other.state_fields_with(false, true), fields);
}

#[test]
fn state_digest_follows_the_fields() {
    let mut m = machine!();
    let a = emu_machine::digest(&m.state_fields_with(false, true));
    assert_eq!(a, emu_machine::digest(&m.state_fields_with(false, true)));
    m.step(10).unwrap();
    assert_ne!(a, emu_machine::digest(&m.state_fields_with(false, true)));
}

#[test]
fn set_flash_swaps_the_chip_and_keeps_the_state() {
    let mut m = machine!();
    m.step(500).unwrap();
    let (icount, pc) = (m.cpu.icount, m.cpu.pc);
    let mut other = flash();
    other[0x100..0x102].copy_from_slice(&JR_R9);
    m.set_flash(&other).unwrap();
    assert_eq!((m.cpu.icount, m.cpu.pc), (icount, pc), "the state stays");
    assert_eq!(m.read_memory(0x100, 2).unwrap(), JR_R9.to_vec(), "the new chip is read from now on");
    assert!(m.set_flash(&[0; 4]).is_err());
    assert_eq!(m.read_memory(0x100, 2).unwrap(), JR_R9.to_vec(), "a refused image changes nothing");
    // Code that was cached is re-read: a block over the changed bytes runs the new code.
    m.cpu.pc = 0x100;
    let before = m.cpu.icount;
    m.cpu.step_block(&mut m.map).unwrap();
    assert_eq!(m.cpu.icount - before, 1, "the new first instruction is a jump, so the block is one instruction");
}

#[test]
fn a_port_added_to_the_machine_serves_its_addresses() {
    use emu_bus::MmioPort;
    use emu_core::EmuResult;
    struct Fixed;
    impl MmioPort for Fixed {
        fn owns(&self, addr: u32) -> bool {
            addr == 0xa0ff_0000
        }
        fn read(&mut self, _addr: u32, _size: u32) -> EmuResult<u32> {
            Ok(0xCAFE)
        }
        fn write(&mut self, _addr: u32, _size: u32, _value: u32) -> EmuResult<()> {
            Ok(())
        }
    }
    let mut m = machine!();
    m.add_port(Box::new(Fixed));
    assert_eq!(m.map.read(Addr::new(0xa0ff_0000), Width::Word).unwrap(), 0xCAFE);
}
