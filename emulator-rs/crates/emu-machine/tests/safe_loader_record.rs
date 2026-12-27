//! The attempt record under a power cut. The loader's own gate routine is called on every state a cut write can leave
//! (each byte in flight old, new, erased, zero or noise), and counted: how many more attempts does it grant? Needs the
//! dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::*;

/// Free RAM in the loader's reservation.
const SCRATCH: u32 = 0x0053_3800;
const CRC: [u8; 2] = [0x34, 0x12];
const LIMIT: u64 = 80_000_000;

struct Rig {
    run: Run,
    gate: u32,
}

impl Rig {
    fn set(&mut self, record: [u8; 6]) {
        self.run.m.write_memory(SCRATCH, &record).unwrap();
        self.run.m.call(EE_WRITE, &[RECORD as u32, SCRATCH, 6], &[], LIMIT).unwrap();
    }

    fn record(&self) -> [u8; 6] {
        self.run.m.eeprom_data().unwrap()[RECORD..][..6].try_into().unwrap()
    }

    /// One power-on's gate: true when an attempt is granted.
    fn gate(&mut self) -> bool {
        let mut regs = self.run.m.cpu.r;
        regs[10] = STATE;
        self.run.m.set_registers(&regs, None);
        self.run.m.call(self.gate, &[], &[], LIMIT).unwrap();
        self.run.m.cpu.r[3] == 1
    }

    /// Attempts granted from `record` if every one of them then fails.
    fn attempts(&mut self, record: [u8; 6]) -> u32 {
        self.set(record);
        let n = (0..6).take_while(|_| self.gate()).count() as u32;
        assert!(n <= 3, "{record:02x?} grants {n}");
        if record[..2] != *b"LS" && record[..2] != [0xFF, 0xFF] {
            assert_eq!((n, self.record()), (0, record), "not ours: untouched");
        }
        n
    }
}

fn whole(left: u8) -> [u8; 6] {
    [b'L', b'S', CRC[0], CRC[1], left, !left]
}

/// Every mix of bytes a cut write from `old` to `new` can leave, over the bytes that write touches.
fn torn(old: [u8; 6], new: [u8; 6], bytes: std::ops::Range<usize>) -> Vec<[u8; 6]> {
    let mut states = vec![old];
    for i in bytes {
        let choices = [old[i], new[i], 0xFF, 0x00, old[i] ^ new[i] ^ 0x41];
        states = states
            .iter()
            .flat_map(|s| {
                choices.map(|c| {
                    let mut t = *s;
                    t[i] = c;
                    t
                })
            })
            .collect();
    }
    states.sort_unstable();
    states.dedup();
    states
}

#[test]
#[ignore = "one boot and some thousands of gate calls; needs the dump"]
fn no_state_a_cut_can_leave_grants_more_than_three_attempts_or_touches_foreign_bytes() {
    let stock = skip_unless!(stock());
    let monitor = monitor(installed(&stock, "safe_loader", "healthy"));
    let run = monitor.power_on();
    let mut rig = Rig { run, gate: block("safe_loader", "b_gate") };
    // The header word the gate compares with: the module's CRC.
    rig.run.m.write_memory(STATE + 0x14, &[CRC[0], CRC[1], 0, 0]).unwrap();
    let blank = [0xFF; 6];
    assert_eq!(rig.attempts(blank), 3);
    assert_eq!(rig.attempts(whole(3)), 3);
    assert_eq!(rig.attempts(whole(1)), 1);
    assert_eq!(rig.attempts(whole(0)), 0);
    assert_eq!(rig.attempts([b'L', b'S', 9, 9, 0, 0xFF]), 3, "another module's record");
    let mut counts = [0_u32; 4];
    let mut cases = Vec::new();
    // First claim: the module id and count, then the magic.
    cases.extend(torn(blank, whole(2), 2..6));
    cases.extend(torn([0xFF, 0xFF, CRC[0], CRC[1], 2, 0xFD], whole(2), 0..2));
    // A mark (2 left to 1 left) and the refill after a healthy run.
    cases.extend(torn(whole(2), whole(1), 2..6));
    cases.extend(torn(whole(1), whole(0), 2..6));
    cases.extend(torn(whole(0), whole(3), 2..6));
    // A re-claim for a new module.
    cases.extend(torn([b'L', b'S', 9, 9, 0, 0xFF], whole(2), 2..6));
    for state in &cases {
        counts[rig.attempts(*state) as usize] += 1;
    }
    println!("{} cut states, by attempts still granted 0..3: {counts:?}", cases.len());
}
