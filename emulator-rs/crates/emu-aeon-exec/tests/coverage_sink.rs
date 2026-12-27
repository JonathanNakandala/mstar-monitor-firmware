//! The coverage sink (`EMU_EXEC_DIR`) records the instructions that ran, not everything a block was translated from.
//! The variable is read once per process and setting it here would need `unsafe`, so each test runs its body in a child.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::{Cpu, CpuMemory, flags};
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};
use std::collections::BTreeSet;
use std::path::Path;
use std::process::Command;

const AT: u32 = 0x30_0000;
const OUT: u32 = 0x40_0000;
/// `bn.bf +9`: taken when F is set.
const BF: [u8; 3] = [0x20, 0x00, 0x25];
const RFE: [u8; 2] = [0x84, 0x00];

/// Two nops, the branch, two nops, `rfe`. Taken, the branch goes to `AT + 15` (the `rfe`), past the two nops.
fn rig() -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    let mut code = [0u8; 17];
    code[6..9].copy_from_slice(&BF);
    code[15..17].copy_from_slice(&RFE);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(AT + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.sprs.set(0x20, OUT);
    (cpu, map)
}

fn run(cpu: &mut Cpu, map: &mut MemoryMap, flag: bool) -> u64 {
    cpu.pc = AT;
    cpu.icount = 0;
    cpu.f[flags::F] = u8::from(flag);
    cpu.step_block(map).unwrap();
    cpu.icount
}

/// The offsets from `AT` in this process's record file, after the lines of earlier calls.
fn recorded(dir: &Path) -> BTreeSet<u32> {
    let file = dir.join(format!("exec-{}.tsv", std::process::id()));
    let text = std::fs::read_to_string(file).unwrap_or_default();
    text.lines().map(|l| u32::from_str_radix(l.split('\t').nth(1).unwrap(), 16).unwrap() - AT).collect()
}

/// Runs the named test of this binary again with the sink on; true in that child, with its folder.
fn in_child(name: &str) -> Option<std::path::PathBuf> {
    // A marker of its own: a coverage run sets `EMU_EXEC_DIR` for every test.
    if std::env::var_os("SINK_TEST_CHILD").is_some() {
        return std::env::var_os("EMU_EXEC_DIR").map(Into::into);
    }
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("sink-{name}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let status = Command::new(std::env::current_exe().unwrap())
        .args([name, "--exact", "--nocapture"])
        .env("EMU_EXEC_DIR", &dir)
        .env("SINK_TEST_CHILD", "1")
        .status()
        .unwrap();
    assert!(status.success(), "the child failed");
    assert!(std::fs::read_dir(&dir).unwrap().count() > 0, "the child recorded nothing");
    None
}

#[test]
fn a_taken_branch_leaves_the_rest_of_the_block_unrecorded() {
    let Some(dir) = in_child("a_taken_branch_leaves_the_rest_of_the_block_unrecorded") else { return };
    let (mut cpu, mut map) = rig();
    assert_eq!(run(&mut cpu, &mut map, true), 3, "two nops and the taken branch");
    assert_eq!(recorded(&dir), BTreeSet::from([0, 3, 6]));
    // The same cached block, now falling through: the rest runs and is recorded.
    assert_eq!(run(&mut cpu, &mut map, false), 6);
    assert_eq!(recorded(&dir), BTreeSet::from([0, 3, 6, 9, 12, 15]));
}

#[test]
fn restoring_a_state_records_nothing() {
    let Some(dir) = in_child("restoring_a_state_records_nothing") else { return };
    let (mut cpu, mut map) = rig();
    run(&mut cpu, &mut map, true);
    let mut state = cpu.state();
    assert_eq!(state.executed.len(), 6, "the executed set stays a translation-time set, as in Python");
    state.executed.push((AT + 100, 0, 3));
    cpu.restore(&state);
    assert_eq!(recorded(&dir), BTreeSet::from([0, 3, 6]));
}
