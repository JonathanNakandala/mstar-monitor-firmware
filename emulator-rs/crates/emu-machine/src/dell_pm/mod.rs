//! The Dell UP2718Q's 8051 standby processor next to the application. Built by
//! [`Machine::attach_dell_pm`](crate::Machine::attach_dell_pm).
//!
//! What runs: the PM program of both banks (the closed range is never read, and executing it is an error) on the
//! `emu-i8051` core, on one register array with the application ([`port`]). Coupling modelled: the XDATA bridge, the
//! shared GPIO, wake-block and semaphore registers, and the application's 8051 reset sequence, which is what starts the
//! program (before it the 8051 is parked in the stub at flash 0 [I]). The other direction: the program's writes of
//! register 0x38A bit 7, read as holding and releasing the application processor [I].
//!
//! Time: the 8051 runs one instruction per `ap_per_pm` application instructions, brought up to date at every tick and
//! after every skipped `delay_ms`. The ratio is a model value (with 2000 instructions per tick and ratio 2 both
//! processors count a 1 ms tick); the real clocks are unmeasured.
//!
//! Wake by a source, DDC in standby and the output pins are in `inputs`, `standby_ddc` and `outputs`. Not modelled: the
//! 8051's extended interrupts, its DDC slave hardware and serial ports, the key engine and the security processor.

mod attach;
mod image;
mod inputs;
mod log;
mod outputs;
mod port;
mod standby_ddc;
mod stubs;
mod system;

pub use image::{HOLES, PM_BANKS, PM_CLOSED, PM_FENCE, code_images, read_holed};
pub use inputs::{EVENT_STEPS, Input, Link};
pub use outputs::Outputs;
pub use stubs::PmEeprom;
pub use system::{ApState, Button, DellSystem, STANDBY_SPIN};

use emu_bus::{Bus, Region};
use emu_core::{Addr, EmuResult, Width};
use emu_devices::gpio_i2c::GpioI2c;
use emu_i8051::{AccessLog, Cpu8051, RunEnd, XdataObserver, stub};
use port::Shared;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// Options of the coupling.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DellPmConfig {
    /// Application instructions per 8051 instruction.
    pub ap_per_pm: u32,
    /// Register 0x10FC, which the application polls before it resets the 8051: `true` reads 1 while the 8051 runs (the
    /// application then leaves it running at standby entry and on a wake), `false` reads 0 (it resets the 8051 both
    /// times). The chip's value is unmeasured; `true` is inferred, because with `false` the program no longer has the
    /// settings address the application posted and writes EEPROM byte 0 when it powers off from sleep [I].
    pub status_alive: bool,
}

impl Default for DellPmConfig {
    fn default() -> Self {
        Self { ap_per_pm: 2, status_alive: true }
    }
}

/// EEPROM accesses kept by [`DellPm::eeprom_calls`].
pub(crate) const EEPROM_LOG: usize = 256;

/// What the 8051 did to the application processor's run bit.
#[derive(Default)]
struct RunBit {
    held: Cell<bool>,
    releases: Cell<u32>,
}

struct Watch(Rc<RunBit>);

impl XdataObserver for Watch {
    fn on_write(&mut self, addr: u16, value: u8, _in_service: bool) {
        if addr == 0x38A {
            let held = value & 0x80 == 0;
            if self.0.held.replace(held) && !held {
                self.0.releases.set(self.0.releases.get() + 1);
            }
        }
    }
}

/// The HDMI 2 event latch. The program writes `0x1F` to it after it has given up on a wake, and would wake for ever if
/// that read back: its own writes clear the bits written as 1 [I].
const EVENT_LATCH: u16 = 0x38B;

struct Array(Rc<Shared>);

impl Region for Array {
    fn size(&self) -> u32 {
        0x1_0000
    }
    fn read(&mut self, offset: u32, _width: Width) -> EmuResult<u32> {
        Ok(u32::from(self.0.get(offset as u16)))
    }
    fn write(&mut self, offset: u32, _width: Width, value: u32) -> EmuResult<()> {
        let value =
            if offset == u32::from(EVENT_LATCH) { self.0.get(EVENT_LATCH) & !(value as u8) } else { value as u8 };
        self.0.set(offset as u16, value);
        Ok(())
    }
}

/// The 8051 and what it shares with the application. It outlives a machine: a wake is a new application start.
pub struct DellPm {
    shared: Rc<Shared>,
    run_bit: Rc<RunBit>,
    images: Vec<Vec<u8>>,
    core: Option<Cpu8051>,
    config: DellPmConfig,
    seen_resets: u32,
    /// `(application icount, 8051 icount)` from which the 8051's time counts.
    origin: (u64, u64),
    eeprom: Option<Rc<RefCell<GpioI2c>>>,
    eeprom_calls: Vec<PmEeprom>,
    pub(crate) delayed_seen: u64,
    error: Option<String>,
    access: Option<AccessLog>,
}

impl DellPm {
    /// Power-on: the stub has written its registers and parked. `flash` is a 16 MiB image (see [`read_holed`]).
    ///
    /// # Errors
    /// `InvalidImage` for a short image.
    pub fn new(flash: &[u8], config: DellPmConfig) -> EmuResult<Self> {
        let shared = Rc::new(Shared {
            x: RefCell::new(vec![0; 0x1_0000]),
            bridge: RefCell::new([0; 8]),
            resets: Cell::new(0),
            status: Cell::new(config.status_alive.then_some(0)),
        });
        if let Ok(s) = stub::run(flash, 1000) {
            for (a, v) in s.xdata_writes {
                shared.set(a, v);
            }
        }
        let pm = Self {
            shared,
            run_bit: Rc::default(),
            images: {
                let mut images = code_images(flash)?;
                stubs::patch(&mut images);
                images
            },
            core: None,
            config,
            seen_resets: 0,
            origin: (0, 0),
            eeprom: None,
            eeprom_calls: Vec::new(),
            delayed_seen: 0,
            error: None,
            access: None,
        };
        pm.release_keys();
        Ok(pm)
    }

    /// No button held (and no upstream host: register 0x424 stays as it is).
    pub fn release_keys(&self) {
        self.shared.set(0x442, 0xFF);
        for low in [0x3A20, 0x3A22, 0x3A24, 0x3A26] {
            self.shared.set(low, 0xFF);
            self.shared.set(low + 1, 3);
        }
    }

    /// A byte of the 8051's XDATA.
    #[must_use]
    pub fn get(&self, at: u16) -> u8 {
        self.shared.get(at)
    }

    /// Sets a byte of the 8051's XDATA.
    pub fn set(&self, at: u16, value: u8) {
        self.shared.set(at, value);
    }

    /// The whole XDATA, for a snapshot of the pair taken before the 8051 has started.
    #[must_use]
    pub fn xdata(&self) -> Vec<u8> {
        self.shared.x.borrow().clone()
    }

    /// Puts back [`DellPm::xdata`].
    pub fn set_xdata(&self, data: &[u8]) {
        let mut x = self.shared.x.borrow_mut();
        if x.len() == data.len() {
            x.copy_from_slice(data);
        }
    }

    /// The running 8051, if the application has started it.
    #[must_use]
    pub fn core(&self) -> Option<&Cpu8051> {
        self.core.as_ref()
    }

    /// Times the application has reset the 8051.
    #[must_use]
    pub fn resets(&self) -> u32 {
        self.shared.resets.get()
    }

    /// Whether the 8051 holds the application processor (register 0x38A bit 7 cleared by the program) [I].
    #[must_use]
    pub fn holds_application(&self) -> bool {
        self.run_bit.held.get()
    }

    /// Times the 8051 has released the application processor after holding it [I].
    #[must_use]
    pub fn releases(&self) -> u32 {
        self.run_bit.releases.get()
    }

    /// The error that stopped the 8051, if any.
    #[must_use]
    pub fn error(&self) -> Option<&str> {
        self.error.as_deref()
    }

    /// Starts the program if the application has reset the 8051 since the last look. Returns true if it did.
    pub(crate) fn take_reset(&mut self, ap_icount: u64) -> bool {
        let resets = self.shared.resets.get();
        if resets == self.seen_resets {
            return false;
        }
        self.seen_resets = resets;
        let mut bus = Bus::new();
        // A fresh bus with one non-overlapping mapping cannot refuse it.
        let _ = bus.add_mapped(Box::new(Array(Rc::clone(&self.shared))), Addr::new(0));
        let mut core = Cpu8051::with_xdata(self.images.clone(), bus);
        core.set_observer(Box::new(Watch(Rc::clone(&self.run_bit))));
        core.set_fence(PM_FENCE);
        self.access.iter().for_each(|l| core.set_access_log(l.clone()));
        self.core = Some(core);
        self.origin = (ap_icount, 0);
        self.error = None;
        if self.config.status_alive {
            self.shared.status.set(Some(1));
        }
        true
    }

    /// Runs `n` 8051 instructions (nothing while it is parked or stopped).
    pub fn run(&mut self, n: u64) {
        let Some(core) = self.core.as_mut() else { return };
        let target = core.icount.saturating_add(n);
        while self.error.is_none() && core.icount < target {
            match core.run_until((target - core.icount).min(4096), &stubs::ENTRIES) {
                Ok(RunEnd::Stopped) => {
                    let mut part = self.eeprom.as_ref().map(|p| p.borrow_mut());
                    let call = stubs::answer(core, part.as_deref_mut());
                    if self.eeprom_calls.len() < EEPROM_LOG {
                        self.eeprom_calls.push(call);
                    }
                    // The `RET` at the entry.
                    if let Err(e) = core.step() {
                        self.error = Some(format!("{e} (pm pc {:#06x})", core.pc));
                    }
                }
                Ok(RunEnd::Budget) => {}
                Err(e) => self.error = Some(format!("{e} (pm pc {:#06x})", core.pc)),
            }
        }
    }

    /// The program's first 256 EEPROM accesses.
    #[must_use]
    pub fn eeprom_calls(&self) -> &[PmEeprom] {
        &self.eeprom_calls
    }

    /// Brings the 8051 up to the application's instruction count, plus the ticks skipped in `delay_ms`.
    pub(crate) fn advance(&mut self, ap_icount: u64, delayed: u64, per_tick: u64) {
        let skipped = delayed.saturating_sub(self.delayed_seen);
        self.delayed_seen = delayed;
        self.take_reset(ap_icount);
        let ratio = u64::from(self.config.ap_per_pm.max(1));
        self.origin.1 = self.origin.1.saturating_add(skipped.saturating_mul(per_tick) / ratio);
        let target = self.origin.1 + ap_icount.saturating_sub(self.origin.0) / ratio;
        let done = self.core.as_ref().map_or(target, |c| c.icount);
        self.run(target.saturating_sub(done));
    }

    /// Instructions the 8051 has run since its last reset.
    #[must_use]
    pub fn icount(&self) -> u64 {
        self.core.as_ref().map_or(0, |c| c.icount)
    }

    /// Restarts the time base at a new application machine (instruction count 0).
    fn rebase(&mut self) {
        self.origin = (0, self.icount());
        self.delayed_seen = 0;
    }
}
