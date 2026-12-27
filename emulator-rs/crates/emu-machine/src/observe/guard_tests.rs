//! The deny action, the pc filter and the tick flag, on the observed memory of a machine with an empty flash.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use super::*;
use crate::machine::Machine;

const DRAM: u32 = 0x0200_0000;

fn synthetic() -> Option<Machine> {
    crate::registers_path()?;
    Some(Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap())
}

fn store(m: &mut Machine, addr: u32, value: u32) -> EmuResult<()> {
    Observed { map: &mut m.map, obs: &mut m.obs }.store(Addr::new(addr), Width::Word, value)
}

fn word(m: &mut Machine, addr: u32) -> u32 {
    Observed { map: &mut m.map, obs: &mut m.obs }.load(Addr::new(addr), Width::Word).unwrap()
}

#[test]
fn a_deny_watch_refuses_the_store_and_records_the_hit_with_the_pc_of_the_block() {
    let Some(mut m) = synthetic() else { return };
    assert!(m.add_watch(DRAM, 4, WATCH_READ | WATCH_WRITE, WatchAction::Deny).is_err(), "stores only");
    let id = m.add_watch(DRAM, 4, WATCH_WRITE, WatchAction::Deny).unwrap();
    m.obs.begin_block(0x1234, 9, "app");
    let before = word(&mut m, DRAM);
    store(&mut m, DRAM + 8, 7).unwrap();
    assert_eq!(word(&mut m, DRAM + 8), 7, "a store outside the watch happens");
    let error = store(&mut m, DRAM, 5).unwrap_err().to_string();
    assert!(error.contains(&format!("denied by watch {id}")) && error.contains("0x1234"), "{error}");
    assert_eq!(word(&mut m, DRAM), before, "the denied store did not happen");
    let hit = m.watch_stop().expect("the deny is reported as the stop");
    assert_eq!((hit.id, hit.addr, hit.pc, hit.value, hit.stop), (id, DRAM, 0x1234, Some(5), true));
    assert_eq!(m.watch_hits().len(), 1);
    store(&mut m, DRAM + 4, 1).unwrap();
}

#[test]
fn the_pc_filter_and_the_tick_flag_decide_which_accesses_match() {
    let Some(mut m) = synthetic() else { return };
    m.add_watch_ex(DRAM, 4, WATCH_WRITE, WatchAction::Log, WATCH_NO_TICK, Some((0x100, 0x200))).unwrap();
    for (pc, tick) in [(0x50, false), (0x200, false), (0x150, true), (0x1ff, false), (0x100, false)] {
        m.obs.begin_block(pc, 1, "app");
        m.obs.set_tick(tick);
        store(&mut m, DRAM, 1).unwrap();
    }
    let pcs: Vec<u32> = m.watch_hits().iter().map(|h| h.pc).collect();
    assert_eq!(pcs, [0x1ff, 0x100], "[lo, hi) on the block pc, and the tick handler skipped");
    assert!(m.add_watch_ex(DRAM, 4, WATCH_WRITE, WatchAction::Log, 2, None).is_err(), "unknown flag");
}

#[test]
fn the_hit_counter_is_shared_with_the_hooks_mark() {
    let Some(mut m) = synthetic() else { return };
    let seq = m.obs.seq_cell();
    m.add_watch(DRAM, 4, WATCH_WRITE, WatchAction::Log).unwrap();
    assert_eq!(seq.get(), 0);
    store(&mut m, DRAM, 1).unwrap();
    store(&mut m, DRAM, 2).unwrap();
    assert_eq!((seq.get(), m.watch_hit_count()), (2, 2));
}
