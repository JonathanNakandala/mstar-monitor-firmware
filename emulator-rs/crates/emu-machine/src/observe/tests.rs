//! Observer tests. The synthetic ones drive the observed memory directly on a machine with an empty flash; the firmware
//! ones need the flash dump (and for the differentials, the reference emulator files) and skip without them.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use super::*;
use crate::consts::APP_ENTRY;
use crate::machine::Machine;
use emu_testkit::repo_file;

const DRAM: u32 = 0x0200_0000;
const UNKNOWN_REG: u32 = 0xA0FF_FFF0;

fn synthetic() -> Option<Machine> {
    crate::registers_path()?;
    Some(Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap())
}

fn stock() -> Option<Machine> {
    let image = emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()?;
    Some(Machine::from_flash(&image).unwrap())
}

/// A load or store the way the core makes it, through the wrapper.
fn access(m: &mut Machine, write: bool, addr: u32, width: Width, value: u32) -> EmuResult<u32> {
    let mut mem = Observed { map: &mut m.map, obs: &mut m.obs };
    if write { mem.store(Addr::new(addr), width, value).map(|()| 0) } else { mem.load(Addr::new(addr), width) }
}

fn begin(m: &mut Machine, pc: u32, icount: u64) {
    m.obs.begin_block(pc, icount, "app");
}

#[test]
fn watch_matches_ranges_kinds_and_partial_overlap() {
    let Some(mut m) = synthetic() else { return };
    assert!(m.add_watch(DRAM, 0, WATCH_READ, WatchAction::Log).is_err(), "empty range");
    assert!(m.add_watch(DRAM, 4, 0, WatchAction::Log).is_err(), "no kind");
    assert!(m.add_watch(DRAM, 4, 4, WatchAction::Log).is_err(), "unknown kind bit");
    let w = m.add_watch(DRAM + 2, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    begin(&mut m, 0x1234, 77);
    access(&mut m, true, DRAM, Width::Word, 0xAABB_CCDD).unwrap();
    access(&mut m, true, DRAM, Width::Half, 1).unwrap();
    access(&mut m, false, DRAM, Width::Word, 0).unwrap();
    access(&mut m, true, DRAM + 3, Width::Byte, 1).unwrap();
    let hits = m.watch_hits();
    assert_eq!(hits.len(), 1, "only the word store covers byte +2: {hits:?}");
    let h = hits[0];
    assert_eq!((h.id, h.pc, h.icount, h.addr, h.size, h.write), (w, 0x1234, 77, DRAM, 4, true));
    assert_eq!((h.value, h.seq, h.stop), (Some(0xAABB_CCDD), 1, false));
    assert!(m.remove_watch(w) && !m.remove_watch(w));
    assert!(!m.obs.active, "no observer left: the run takes the plain path");
}

#[test]
fn a_stop_watch_records_the_first_stop_and_the_cap_counts_the_rest() {
    let Some(mut m) = synthetic() else { return };
    m.set_watch_cap(2);
    m.add_watch(DRAM, 0x100, WATCH_READ | WATCH_WRITE, WatchAction::Stop).unwrap();
    begin(&mut m, 0x10, 5);
    for i in 0..4 {
        access(&mut m, true, DRAM + i, Width::Byte, i).unwrap();
    }
    assert_eq!((m.watch_hits().len(), m.watch_hit_count()), (2, 4));
    assert_eq!(m.watch_stop().map(|h| (h.seq, h.stop)), Some((1, true)));
    m.clear_watch_hits();
    assert!(m.watch_hits().is_empty() && m.watch_hit_count() == 4);
}

#[test]
fn register_log_and_trace_see_register_space_only_and_name_refusals() {
    let Some(mut m) = synthetic() else { return };
    m.set_register_log(true);
    m.set_bus_trace(2);
    begin(&mut m, 0x20, 9);
    access(&mut m, true, DRAM, Width::Word, 1).unwrap();
    let err = access(&mut m, false, UNKNOWN_REG, Width::Half, 0).unwrap_err();
    assert!(matches!(err, EmuError::UnknownRegister(_)));
    begin(&mut m, 0x40, 11);
    let _ = access(&mut m, true, UNKNOWN_REG, Width::Half, 0x55);
    let _ = access(&mut m, false, UNKNOWN_REG, Width::Half, 0);
    let log = m.register_log();
    assert_eq!(log.len(), 1, "memory is not logged: {log:?}");
    let u = log[&UNKNOWN_REG];
    assert_eq!((u.reads, u.writes, u.first_pc, u.first_icount), (2, 1, 0x20, 9));
    let t = m.bus_trace();
    assert_eq!((t.len(), m.bus_trace_total()), (2, 3), "cap 2, three seen");
    assert_eq!((t[0].seq, t[0].write, t[0].value, t[0].error), (1, false, None, Some("UnknownRegister")));
    assert_eq!((t[1].write, t[1].value, t[1].icount, t[1].phase), (true, Some(0x55), 11, "app"));
    m.set_bus_trace(0);
    m.set_register_log(false);
    assert!(m.bus_trace().is_empty() && m.register_log().is_empty() && !m.obs.active);
}

#[test]
fn a_stop_watch_ends_a_real_run_at_the_end_of_its_block() {
    let Some(mut m) = stock() else { return };
    m.set_bus_trace(1000);
    m.step(30_000).unwrap();
    let first = m.bus_trace()[0];
    assert!(first.write, "the stock boot starts by writing a register");
    let Some(mut m) = stock() else { return };
    let id = m.add_watch(first.address, 1, WATCH_WRITE, WatchAction::Stop).unwrap();
    let stopped_at = m.run_until(&[APP_ENTRY], 1_000_000).unwrap();
    let hit = m.watch_stop().expect("the watch stopped the run");
    assert_eq!((hit.id, hit.addr, hit.seq, hit.write, hit.value), (id, first.address, 1, true, first.value));
    assert_eq!(stopped_at, m.cpu.pc);
    assert!(m.cpu.icount >= hit.icount && m.cpu.icount - hit.icount <= 64, "stops at the end of the block");
    assert_eq!(hit.pc, 0x100, "the first block starts at the reset address");
    assert!(m.cpu.pc != APP_ENTRY);
}
