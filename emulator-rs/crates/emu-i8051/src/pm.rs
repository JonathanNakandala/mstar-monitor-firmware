//! The standby CPU's program: the 8051 core on the two Keil-banked images of the flash, with the button
//! inputs as XDATA registers and a log of what the program writes.
//!
//! Assumed, as in Python and none of it measured: the program starts at its reset vector with bank 0; every register
//! reads as last written and 0 before that, except the button inputs, which read as released; only the timers raise
//! interrupts.

use crate::{Cpu8051, XdataObserver};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

/// The two banks as flash ranges (`pm.IMAGES`).
pub const IMAGES: [(usize, usize); 2] = [(0x10080, 0x20080), (0x20080, 0x30000)];
/// Registers live below this XDATA address.
pub const XRAM: u16 = 0x4000;
/// The key byte published for the main CPU.
pub const KEY_BYTE: u16 = 0x5F80;
/// 0 running, 2 "going to standby" (main CPU), 3 in standby.
pub const POWER_STATE: u16 = 0x5F8B;
/// The main CPU keeps 0xAA 0x55 here.
pub const HEARTBEAT: [u16; 2] = [0x5F84, 0x5F85];
/// Why the 8051 woke.
pub const WAKE_CAUSE: u16 = 0x5553;
/// Watchdog registers.
pub const WATCHDOG: std::ops::Range<u16> = 0x3000..0x3100;
/// Bit 2 low: power pressed.
pub const POWER_GPIO: u16 = 0x0442;
/// 10-bit resistor-ladder inputs, low byte first; high means released.
pub const ADC: [u16; 4] = [0x3A20, 0x3A22, 0x3A24, 0x3A26];
/// Waits for a wake, then hands over to the main CPU.
pub const STANDBY_WAIT: u16 = 0xABE0;
/// Reached after the wake hand-over.
pub const MAIN_WOKEN: u16 = 0x2725;
/// Instructions of the boot.
pub const BOOT: u64 = 3_000_000;

/// What a window of running showed.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Seen {
    /// Label.
    pub name: String,
    /// Instructions executed in the window.
    pub instructions: u64,
    /// Values published for the main CPU.
    pub key_bytes: Vec<u8>,
    /// Registers written outside interrupts with a value not written in the idle window before.
    pub new_writes: Vec<(u16, u8)>,
    /// The power state byte at the end.
    pub power_state: u8,
    /// The wake cause byte at the end.
    pub wake_cause: u8,
    /// The main CPU's heartbeat was read (ever).
    pub heartbeat_read: bool,
    /// The watchdog was written (ever).
    pub watchdog_written: bool,
}

/// What the observer records.
#[derive(Default)]
pub(crate) struct Log {
    pub(crate) writes: BTreeMap<(u16, u8), u64>,
    pub(crate) keys: BTreeSet<u8>,
    pub(crate) heartbeat_read: bool,
    pub(crate) watchdog_written: bool,
}

struct Observer(Rc<RefCell<Log>>);

impl XdataObserver for Observer {
    fn on_read(&mut self, addr: u16) {
        self.0.borrow_mut().heartbeat_read |= HEARTBEAT.contains(&addr);
    }

    fn on_write(&mut self, addr: u16, value: u8, in_service: bool) {
        let mut log = self.0.borrow_mut();
        log.watchdog_written |= WATCHDOG.contains(&addr);
        if addr == KEY_BYTE {
            log.keys.insert(value);
        }
        if addr < XRAM && !in_service {
            *log.writes.entry((addr, value)).or_default() += 1;
        }
    }
}

/// The 8051 with its button inputs and its log.
pub struct Pm {
    /// The core.
    pub core: Cpu8051,
    log: Rc<RefCell<Log>>,
}

impl Pm {
    /// The PM CPU on a 16 MiB flash image.
    ///
    /// # Errors
    /// `InvalidImage` if the image is shorter than 0x30000 bytes.
    pub fn new(flash: &[u8]) -> EmuResult<Self> {
        let mut images = Vec::new();
        for (from, to) in IMAGES {
            let part =
                flash.get(from..to).ok_or_else(|| EmuError::InvalidImage("flash shorter than 0x30000".into()))?;
            images.push(part.to_vec());
        }
        let mut core = Cpu8051::new(images);
        let log = Rc::new(RefCell::new(Log::default()));
        core.set_observer(Box::new(Observer(Rc::clone(&log))));
        let mut pm = Self { core, log };
        pm.release()?;
        Ok(pm)
    }

    /// Sets an XDATA byte directly (not seen by the observer).
    ///
    /// # Errors
    /// A bus error.
    pub fn poke(&mut self, addr: u16, value: u8) -> EmuResult<()> {
        self.core.xdata_mut().write(Addr::new(u32::from(addr)), Width::Byte, u32::from(value))
    }

    /// Reads an XDATA byte directly.
    ///
    /// # Errors
    /// A bus error.
    pub fn peek(&mut self, addr: u16) -> EmuResult<u8> {
        Ok(self.core.xdata_mut().read(Addr::new(u32::from(addr)), Width::Byte)? as u8)
    }

    /// Runs `instructions`, then leaves any interrupt service so the main program is in control.
    ///
    /// # Errors
    /// Whatever the core stops with.
    pub fn boot(&mut self, instructions: u64) -> EmuResult<()> {
        self.core.run(instructions)?;
        while self.core.in_service {
            self.core.run(1)?;
        }
        Ok(())
    }

    /// Presses `power`, `ladder 0` or `ladder 1`.
    ///
    /// # Errors
    /// `InvalidArgument` for another name.
    pub fn press(&mut self, button: &str) -> EmuResult<()> {
        let writes: Vec<(u16, u8)> = match button {
            "power" => vec![(POWER_GPIO, 0xFB)],
            "ladder 0" => vec![(ADC[0], 0), (ADC[0] + 1, 0)],
            "ladder 1" => vec![(ADC[1], 0), (ADC[1] + 1, 0)],
            other => return Err(EmuError::InvalidArgument(format!("unknown button {other:?}"))),
        };
        writes.into_iter().try_for_each(|(a, v)| self.poke(a, v))
    }

    /// Releases every button (the initial state).
    ///
    /// # Errors
    /// A bus error.
    pub fn release(&mut self) -> EmuResult<()> {
        self.poke(POWER_GPIO, 0xFF)?;
        for low in ADC {
            self.poke(low, 0xFF)?;
            self.poke(low + 1, 0x03)?;
        }
        Ok(())
    }

    /// The (address, value) pairs written outside interrupts since the last [`Pm::watch`] began.
    #[must_use]
    pub fn writes(&self) -> BTreeSet<(u16, u8)> {
        self.log.borrow().writes.keys().copied().collect()
    }

    /// Runs up to `instructions` (or to a `stop` pc) with fresh write and key logs and reports.
    /// `known`: writes that are not news.
    ///
    /// # Errors
    /// Whatever the core stops with.
    pub fn watch(
        &mut self,
        name: &str,
        instructions: u64,
        known: Option<&BTreeSet<(u16, u8)>>,
        stop: &[u16],
    ) -> EmuResult<Seen> {
        {
            let mut log = self.log.borrow_mut();
            log.writes.clear();
            log.keys.clear();
        }
        let start = self.core.icount;
        self.core.run_until(instructions, stop)?;
        let new_writes = known.map_or_else(Vec::new, |k| self.writes().difference(k).copied().collect());
        let (power_state, wake_cause) = (self.peek(POWER_STATE)?, self.peek(WAKE_CAUSE)?);
        let log = self.log.borrow();
        Ok(Seen {
            name: name.to_owned(),
            instructions: self.core.icount - start,
            key_bytes: log.keys.iter().copied().collect(),
            new_writes,
            power_state,
            wake_cause,
            heartbeat_read: log.heartbeat_read,
            watchdog_written: log.watchdog_written,
        })
    }
}
