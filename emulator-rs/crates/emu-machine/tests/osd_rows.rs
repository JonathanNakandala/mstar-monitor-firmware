//! OSD Timer and Transparency rows on the booted firmware. Rust only: the Python scenario port has
//! no such rows (see `rust_only_rows.txt`). Each row restores the boot snapshot, sets the bytes the spec names,
//! calls the stock functions with `Machine::call` in strict mode and compares with the spec values.
//!
//! `#[ignore]`d (one boot of 68 million instructions): `cargo test --release -p emu-machine --test osd_rows -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, dead_code)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_core::{Addr, Width};
use emu_devices::scenario::osd_rows::{self as osd, Expect, Kind, Row, Set};
use emu_machine::{Machine, Session};
use emu_testkit::skip_unless;
use hdmi_support::{Boot, boot, machine, word};

/// Instruction budget of one stock call (the transparency step waits on `delay(0x96)`, timer ISR driven).
/// Virtual ticks run before the snapshot (the probes use 2000).
const SETTLE_TICKS: u32 = 2000;
const LIMIT: u64 = 3_000_000;
/// UI states whose reload is the user's Timer value.
const USER_STATES: [u8; 3] = [0x0D, 0x17, 0x2F];
/// `(UI state, seconds)` of the fixed reloads [C run].
const FIXED_RELOADS: [(u8, u32); 7] = [(2, 3), (5, 5), (3, 8), (4, 10), (6, 240), (0x16, 300), (0, 0)];

struct Rig {
    m: Machine,
    boot: Boot,
    image: Vec<u8>,
}

impl Rig {
    /// A strict machine restored to the boot snapshot.
    fn fresh(&mut self) {
        self.m.restore(&self.boot.snapshot).unwrap();
    }

    fn s(&self) -> u32 {
        word(&self.m, osd::SETTINGS_PTR)
    }

    fn setting(&self, at: u32) -> u8 {
        self.m.read_memory(self.s() + at, 1).unwrap()[0]
    }

    fn put(&mut self, set: Set) {
        let (addr, value) = match set {
            Set::Setting { offset, value } => (self.s() + offset, value),
            Set::Ram { addr, value } => (addr, value),
        };
        self.m.write_memory(addr, &[value]).unwrap();
    }

    fn ram4(&mut self, addr: u32, v: u32) {
        self.m.write_memory(addr, &v.to_le_bytes()).unwrap();
    }

    fn byte(&self, addr: u32) -> u8 {
        self.m.read_memory(addr, 1).unwrap()[0]
    }

    fn reg(&mut self, addr: u32) -> u8 {
        self.m.map.read(Addr::new(addr), Width::Byte).unwrap() as u8
    }

    /// Calls a stock function by listing label; returns r3 (the result of the step functions).
    fn call(&mut self, label: u32, args: &[u32]) -> u32 {
        let saved = self.m.cpu.r;
        let pc = self.m.call(osd::run_addr(label), args, &[], LIMIT).unwrap();
        assert_eq!(pc, Machine::CALL_RETURN, "label {label:#x} stopped at {pc:#x}");
        let result = self.m.cpu.r[3];
        self.m.cpu.r = saved;
        result
    }
}

fn rig(image: Vec<u8>) -> Rig {
    let b = boot(&image, None);
    let mut m = machine(&image, false, &b.eeprom);
    m.restore(&b.snapshot).unwrap();
    // As the probes: 2000 virtual ticks of the main loop (OSD and GOP init) before the snapshot the rows start from.
    let mut session = Session::attach(&mut m, true).unwrap();
    session.run(&mut m, SETTLE_TICKS).unwrap();
    let b = Boot { snapshot: m.snapshot(), eeprom: b.eeprom };
    Rig { m, boot: b, image }
}

/// The alpha byte before any step (read 0xdd in the runs; low bits 01).
const ALPHA_BOOT: u8 = 0xDD;
/// Settings byte of the factory-mode flag: bit 1 of `S + 0xC3B` [C].
const FACTORY_AT: u32 = 0xC3B;
/// Deferred-save flag (1 = save the settings) and the save routine [C].
const SAVE_FLAG: u32 = 0x46_BB16;
const SAVE: u32 = 0x26_21FE;
/// The OSD timeout handler `[OsdTimeoutHandler]` [C].
const TIMEOUT_HANDLER: u32 = 0x25_6902;

impl Rig {
    fn set_all(&mut self, row: &Row) {
        for set in &row.sets {
            self.put(*set);
        }
    }

    /// One step call on a fresh state: `(returned, level after, alpha byte after)`.
    fn step(&mut self, level: u8, dir: u32) -> (bool, u8, u8) {
        self.fresh();
        self.put(Set::Setting { offset: osd::TRANSPARENCY_AT, value: level });
        let changed = self.call(osd::label::TRANSPARENCY_STEP, &[dir]) == 1;
        (changed, self.setting(osd::TRANSPARENCY_AT), self.reg(osd::ALPHA_REG))
    }

    fn transparency(&mut self, row: &Row) {
        let Expect::Transparency { alpha, up, down } = row.expect else { panic!("{}", row.id) };
        let Some(Set::Setting { value: level, .. }) = row.sets.first().copied() else { panic!("{}", row.id) };
        for (dir, want) in [(1, up), (0, down)] {
            let (changed, now, byte) = self.step(level, dir);
            assert_eq!((changed, now), (want.changed, want.level), "{} dir {dir}", row.id);
            let expect = if changed { osd::alpha_byte(osd::alpha_argument(now), ALPHA_BOOT) } else { ALPHA_BOOT };
            assert_eq!(byte, expect, "{} dir {dir}: GOP alpha byte", row.id);
        }
        // Reaching the row's level from its neighbour writes the alpha of the row: bits 7:2, low bits kept.
        let (from, dir) = if level == 0 { (1, 0) } else { (level - 1, 1) };
        let (changed, now, byte) = self.step(from, dir);
        assert!(changed && now == level, "{}: reach from {from}", row.id);
        assert_eq!((byte >> 2, byte & 3), (alpha, ALPHA_BOOT & 3), "{}: alpha at the register", row.id);
    }

    fn seconds_after_reload(&mut self, ui: u8) -> u32 {
        self.put(Set::Ram { addr: osd::UI_STATE, value: ui });
        self.ram4(osd::SECONDS, 0xFFFF);
        self.call(osd::label::RELOAD, &[]);
        word(&self.m, osd::SECONDS)
    }

    fn timer(&mut self, row: &Row) {
        let Expect::Timer { up, down, reload } = row.expect else { panic!("{}", row.id) };
        let Some(Set::Setting { value, .. }) = row.sets.first().copied() else { panic!("{}", row.id) };
        for (dir, want) in [(1, up), (0, down)] {
            self.fresh();
            self.set_all(row);
            let changed = self.call(osd::label::TIMER_STEP, &[dir]) == 1;
            assert_eq!(self.setting(osd::TIMER_AT), want, "{} dir {dir}", row.id);
            assert_eq!(changed, want != value, "{} dir {dir}: changed", row.id);
        }
        self.fresh();
        self.set_all(row);
        for ui in USER_STATES {
            assert_eq!(self.seconds_after_reload(ui), u32::from(reload), "{} state {ui:#x}", row.id);
        }
        for (ui, seconds) in FIXED_RELOADS {
            assert_eq!(self.seconds_after_reload(ui), seconds, "{} state {ui:#x}", row.id);
        }
    }

    /// Delivers `n` seconds ticks to the countdown; returns the seconds after each.
    fn countdown(&mut self, n: usize) -> Vec<u32> {
        (0..n)
            .map(|_| {
                self.put(Set::Ram { addr: osd::TICK_FLAG, value: 1 });
                self.call(osd::label::COUNTDOWN, &[]);
                assert_eq!(self.byte(osd::TICK_FLAG), 0, "the countdown consumes the tick flag");
                word(&self.m, osd::SECONDS)
            })
            .collect()
    }

    fn expiry(&mut self, row: &Row) {
        self.fresh();
        self.set_all(row);
        let ui = self.byte(osd::UI_STATE);
        assert_eq!(self.seconds_after_reload(ui), 5, "reload gives the Timer value");
        assert_eq!(word(&self.m, osd::EVENT) & 1, 0);
        assert_eq!(self.countdown(5), [4, 3, 2, 1, 0], "five tick flags count 5 down to 0");
        assert_eq!(word(&self.m, osd::EVENT) & 1, 1, "reaching 0 from 1 sets the event bit");
        assert_eq!(self.countdown(1), [0], "at 0 nothing more happens");
        self.call(TIMEOUT_HANDLER, &[]);
        assert_ne!(self.byte(osd::UI_STATE), ui, "the timeout handler leaves the user-timer state");
        assert_eq!(word(&self.m, osd::EVENT) & 1, 0, "and consumes the event bit");
    }

    fn zero_by_ddc(&mut self, row: &Row) {
        self.fresh();
        self.set_all(row);
        assert_eq!(self.seconds_after_reload(0x17), 0, "reload 0");
        assert_eq!(self.countdown(3), [0, 0, 0], "a countdown from 0 never fires");
        assert_eq!(word(&self.m, osd::EVENT) & 1, 0, "so the OSD never auto-hides in the user states");
    }

    /// Saves after the settings are set (`flag` = factory mode); returns `(timer, transparency)` in the EEPROM.
    fn save(&mut self, factory: bool) -> (u8, u8) {
        self.fresh();
        if factory {
            let c3b = self.setting(FACTORY_AT);
            self.put(Set::Setting { offset: FACTORY_AT, value: c3b | 2 });
        }
        for (offset, from, dir) in [(osd::TIMER_AT, 36, 1), (osd::TRANSPARENCY_AT, 2, 1)] {
            self.put(Set::Setting { offset, value: from });
            let label = if offset == osd::TIMER_AT { osd::label::TIMER_STEP } else { osd::label::TRANSPARENCY_STEP };
            assert_eq!(self.call(label, &[dir]), 1);
        }
        assert_eq!((self.setting(osd::TIMER_AT), self.setting(osd::TRANSPARENCY_AT)), (37, 3));
        self.put(Set::Ram { addr: SAVE_FLAG, value: 1 });
        self.m.call(osd::run_addr(SAVE), &[], &[], SAVE_LIMIT).unwrap();
        assert_eq!(self.byte(SAVE_FLAG), 0, "the save consumes its flag");
        let e = self.m.eeprom_data().unwrap();
        (e[osd::TIMER_AT as usize], e[osd::TRANSPARENCY_AT as usize])
    }
}

/// The deferred save writes about 4.5 million instructions' worth of EEPROM bit-banging.
const SAVE_LIMIT: u64 = 60_000_000;

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn osd_rows_reproduce_the_53c_report() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let mut r = rig(image);
    assert_eq!((r.byte(osd::UI_STATE), r.setting(osd::TIMER_AT), r.setting(osd::TRANSPARENCY_AT)), (8, 20, 1));
    assert_eq!(r.reg(osd::ALPHA_REG), ALPHA_BOOT);
    let (before_t, before_l) =
        (r.m.eeprom_data().unwrap()[osd::TIMER_AT as usize], r.m.eeprom_data().unwrap()[osd::TRANSPARENCY_AT as usize]);
    let rows = osd::rows().unwrap();
    assert_eq!(rows.len(), 14);
    for row in &rows {
        match row.kind {
            Kind::Transparency => r.transparency(row),
            Kind::Timer => r.timer(row),
            Kind::Expiry => r.expiry(row),
            Kind::ZeroByDdc => r.zero_by_ddc(row),
            Kind::SaveRoundtrip => {
                assert_eq!(r.save(false), (0x25, 0x03), "EEPROM 0x0C7B and 0x0C76 after the save");
            }
            Kind::FactoryNotSaved => {
                assert_eq!(r.save(true), (before_t, before_l), "factory mode saves 0x0C05..0x0C3A only");
                r.fresh();
                let c3b = r.setting(FACTORY_AT);
                r.put(Set::Setting { offset: FACTORY_AT, value: c3b | 2 });
                assert_eq!(r.seconds_after_reload(0x17), 0, "the user Timer reads 0 in factory mode");
            }
        }
        println!("ok {}", row.id);
    }
    // Strict mode ran every call: the registers the report lists were touched and none was unlisted.
    let used = r.m.registers_used();
    for reg in [osd::ALPHA_REG, osd::BANK_REG, osd::LATCH_REG] {
        assert_eq!(used.get(&reg), Some(&(true, true)), "{reg:#x} read and written");
    }
    assert!(used.get(&0xA020_2001).is_some_and(|rw| rw.0), "the 0x2425xx helper reads 0xA0202001");
}
