//! The start-up loader (`firmware/loader/README.md`) on scratch images: build the image, power it on with an
//! EEPROM that carries over between power cycles, step main-loop passes, and read what the loader did.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

pub mod manager;

use emu_devices::eeprom::I2cEeprom;
use emu_machine::{Board, DdcHost, Machine, ScratchFlash, Session};
use emu_testkit::repo_file;
use serde_json::Value;

pub use crate::flash_boot_support::{PREFIX_AT, stock};

/// The first call of the main loop: where a pass starts.
pub const MAIN: u32 = 0x26_4BC1;
/// The loop's last call, the standby sender: where the loader is hooked.
pub const LAST_CALL: u32 = 0x26_4BD1;
/// The patcher (a jump target, so a run can stop on it) and the instruction after it returns.
pub const PATCHER: u32 = 0x20_0EC4;
pub const ENTRY_DONE: u32 = 0x20_010B;
pub const STATE: u32 = 0x0053_24F0;
pub const HEAP_WORD: u32 = 0x46_9CD4;
pub const PROTECT_CALL: u32 = 0x29_DDB6;
/// Stock driver routines the loader calls, and a stock `bt.jr r9` to stub one of them out with.
pub const EE_READ: u32 = 0x24_97A9;
pub const EE_WRITE: u32 = 0x24_97C9;
pub const RETURN_INSN: u32 = 0x24_9885;
pub const RECORD: usize = 0x1_FF00;
pub const MODULE_AT: u32 = 0x37_4000;
/// Instructions one main-loop pass may take before the run counts as hung.
pub const PASS_LIMIT: u64 = 40_000_000;

pub const PHASE_WAIT: u32 = 1;
pub const PHASE_OFF: u32 = 2;
pub const PHASE_RUN: u32 = 3;
pub const PHASE_IN_MODULE: u32 = 4;

fn read(path: &str) -> String {
    std::fs::read_to_string(repo_file(path).expect(path)).unwrap()
}

/// The test module `name` (`firmware/loader/test_modules`, built by `build_test_modules.py`).
pub fn module(name: &str) -> Vec<u8> {
    emu_core::dump::read(
        repo_file(&format!("firmware/loader/out/{name}.module")).expect("run firmware/loader/build_test_modules.py"),
    )
    .unwrap()
}

/// The patches of the loader, a file of `fwtool/patches`.
pub fn manifest(variant: &str) -> Value {
    serde_json::from_str(&read(&format!("fwtool/patches/{variant}.json"))).unwrap()
}

/// Where the build put block `name`.
pub fn block(variant: &str, name: &str) -> u32 {
    let map: Value = serde_json::from_str(&read(&format!("firmware/loader/out/{variant}.map.json"))).unwrap();
    u32::from_str_radix(map[name].as_str().unwrap().trim_start_matches("0x"), 16).unwrap()
}

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

/// The stock image with the loader's prefix patches and the boot CRC-32 of this scratch copy recomputed.
pub fn with_variant(stock: &ScratchFlash, variant: &str) -> ScratchFlash {
    let mut out = stock.clone();
    for p in manifest(variant)["patches"].as_array().unwrap() {
        let at = PREFIX_AT + u32::try_from(p["offset"].as_u64().unwrap()).unwrap();
        let new = unhex(p["replacement"].as_str().unwrap());
        if let Some(old) = p["expected"].as_str() {
            assert_eq!(&stock.image()[at as usize..][..new.len()], unhex(old), "stock bytes at {at:#x}");
        }
        out.put(at, &new).unwrap();
    }
    out.stamp_boot_crc().unwrap();
    out
}

/// `variant` with module `name` in unused flash at the variant's module area. `manager`: the manager there instead,
/// with healthy code in both slots (slot A the newer).
pub fn installed(stock: &ScratchFlash, variant: &str, name: &str) -> ScratchFlash {
    if name == "manager" {
        let code = manager::code("healthy");
        let (a, b) = (manager::pack(&code, manager::COPY_A, 2), manager::pack(&code, manager::COPY_B, 1));
        return manager::image(stock, variant, &a, &b);
    }
    let mut out = with_variant(stock, variant);
    let area = u32::try_from(manifest(variant)["module_area"].as_u64().unwrap()).unwrap();
    out.place_high(area, &module(name)).unwrap();
    out
}

/// The monitor: a flash image and an EEPROM that keeps its bytes while the power is off.
pub struct Monitor {
    pub image: ScratchFlash,
    pub eeprom: Vec<u8>,
}

pub fn monitor(image: ScratchFlash) -> Monitor {
    Monitor { image, eeprom: I2cEeprom::default().data().to_vec() }
}

pub struct Run {
    pub m: Machine,
    session: Option<Session>,
}

impl Monitor {
    /// A power-on up to `target` (no watchdog). Traps are on: a fault goes to the stock vector, as on a chip.
    pub fn power_on_to(&self, target: u32, setup: impl FnOnce(&mut Machine)) -> Run {
        // The Dell board's tables, extras included, as `emu run` builds it: a carried EEPROM selects other inputs.
        let mut m = Machine::from_board(self.image.image(), Board::dell().unwrap()).unwrap();
        m.attach_eeprom(I2cEeprom::with_image(&self.eeprom).unwrap());
        m.cpu.traps.bus_error = true;
        m.cpu.traps.alignment = true;
        m.cpu.traps.illegal = true;
        setup(&mut m);
        m.run_until(&[target], 900_000_000).unwrap();
        Run { m, session: None }
    }

    /// As `power_on_to`, on a machine that records registers it does not know instead of stopping.
    pub fn power_on_learning(&self, target: u32, setup: impl FnOnce(&mut Machine)) -> Run {
        let mut m = Machine::with_learning_from_registers(self.image.image()).unwrap();
        m.attach_eeprom(I2cEeprom::with_image(&self.eeprom).unwrap());
        m.cpu.traps.bus_error = true;
        m.cpu.traps.alignment = true;
        m.cpu.traps.illegal = true;
        setup(&mut m);
        m.run_until(&[target], 900_000_000).unwrap();
        Run { m, session: None }
    }

    pub fn power_on(&self) -> Run {
        self.power_on_to(MAIN, |_| {})
    }

    /// Power off: the EEPROM keeps what was written.
    pub fn power_off(&mut self, run: &Run) {
        self.eeprom = run.m.eeprom_data().unwrap();
    }

    pub fn record(&self) -> [u8; 6] {
        self.eeprom[RECORD..RECORD + 6].try_into().unwrap()
    }
}

/// What one power-on came to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Boot {
    /// The application runs and the module is off for this power-on.
    Stock,
    /// The application runs and the module runs.
    Active,
    /// The main loop stopped coming round: only a power cycle helps.
    Dead,
}

impl Run {
    /// Sets the button byte the application reads from the standby CPU.
    pub fn set_key(&mut self, key: u32) {
        if self.session.is_none() {
            self.session = Some(Session::attach(&mut self.m, false).unwrap());
        }
        self.session.as_ref().unwrap().set_key(key);
    }

    pub fn word(&self, at: u32) -> u32 {
        u32::from_le_bytes(self.m.read_memory(at, 4).unwrap().try_into().unwrap())
    }

    pub fn phase(&self) -> u32 {
        self.word(STATE + 4)
    }

    pub fn calls(&self) -> u32 {
        self.word(STATE + 8)
    }

    /// `n` main-loop passes; false as soon as one does not come back.
    pub fn passes(&mut self, n: usize) -> bool {
        (0..n).all(|_| self.m.run_until(&[MAIN], PASS_LIMIT).is_ok())
    }

    /// Lets the loader's 30 s pass and gives the module a few calls.
    pub fn load_time(&mut self) -> bool {
        self.passes(1) && self.m.advance(30_000).is_ok() && self.passes(3)
    }

    /// Lets the 60 s of the trial pass.
    pub fn trial_end(&mut self) -> bool {
        self.m.advance(60_000).is_ok() && self.passes(3)
    }

    /// The application still answers DDC/CI (Get brightness).
    pub fn answers_ddc(&mut self) -> bool {
        DdcHost::new(&mut self.m, &[]).get_vcp(0x10, 0).is_ok_and(|r| !r.data().is_empty())
    }

    pub fn verdict(&mut self, alive: bool) -> Boot {
        match (alive, self.phase()) {
            (false, _) => Boot::Dead,
            (true, PHASE_RUN) => Boot::Active,
            (true, _) => Boot::Stock,
        }
    }

    /// Makes the stock routine at `at` return at once.
    pub fn stub_out(&mut self, at: u32) {
        let insn = self.m.read_memory(RETURN_INSN, 2).unwrap();
        self.m.write_memory(at, &insn).unwrap();
    }
}

/// One whole power-on of an ordinary day: load time, then past the trial, then a few more calls.
pub fn session(monitor: &mut Monitor) -> Boot {
    let mut run = monitor.power_on();
    let mut alive = run.load_time() && run.trial_end() && run.passes(30);
    alive = alive && run.answers_ddc();
    let verdict = run.verdict(alive);
    monitor.power_off(&run);
    verdict
}
