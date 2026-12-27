//! A monitor in the emulator, driven by its keys, and what its menu shows.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Probe, parse};

use crate::safe_loader_support::{Monitor, Run};

pub const UI: u32 = 0x46_E088;
pub const FOCUS: u32 = 0x3F_E22C;
/// The window list of the open page: the menu block's table copy while it is in use.
pub const PAGE_LIST: u32 = 0x46_A4CC;
pub const SHOWN_BITS: u32 = 0x46_E1C0;

pub struct Keys {
    pub run: Run,
    driver: Driver,
}

impl Keys {
    pub fn power_on(monitor: &Monitor) -> Self {
        Self::drive(monitor.power_on())
    }

    pub fn drive(mut run: Run) -> Self {
        let driver = Driver::start(&mut run.m, Probe::default(), 250).unwrap();
        Self { run, driver }
    }

    pub fn go(&mut self, script: &str) {
        for cmd in parse(script).unwrap() {
            self.driver.exec(&mut self.run.m, &cmd, &mut |_| {}).unwrap();
        }
    }

    /// `n` taps of one key.
    pub fn tap(&mut self, key: &str, n: usize) {
        for _ in 0..n {
            self.go(&format!("tap {key}"));
        }
    }

    /// Past the loader's delay and the trial, then the main menu with the focus on its first row.
    pub fn boot_to_menu(monitor: &Monitor) -> Self {
        let mut keys = Self::power_on(monitor);
        keys.go("plug\nwait 95000");
        keys.tap("ok", 2);
        keys
    }

    pub fn byte(&self, at: u32) -> u8 {
        self.run.m.read_memory(at, 1).unwrap()[0]
    }

    pub fn word_at(&self, at: u32) -> u32 {
        self.run.word(at)
    }

    pub fn focus(&self) -> u32 {
        u32::from(u16::from_le_bytes(self.run.m.read_memory(FOCUS, 2).unwrap().try_into().unwrap()))
    }

    pub fn shown(&self, id: u32) -> bool {
        let bits = self.run.word(SHOWN_BITS);
        self.run.word(bits + 4 * (id >> 5)) >> (id & 31) & 1 == 1
    }
}
