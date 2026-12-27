//! The 8051 on a shared 64 KiB register and RAM array, with a log of the registers it writes.

use super::code_images;
use emu_bus::{Bus, Region};
use emu_core::{Addr, EmuResult, Width};
use emu_i8051::{Cpu8051, XdataObserver};
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// XDATA of the 8051; the application's side of the shared registers is the same array.
pub type Shared = Rc<RefCell<Vec<u8>>>;
/// XDATA address -> (writes, last value).
pub type Writes = Rc<RefCell<BTreeMap<u16, (u64, u8)>>>;

/// Top of the main loop (bank 0).
pub const LOOP_TOP: u16 = 0xAA2E;
pub const KEY_BYTE: usize = 0x5F80;
pub const POWER_MODE: usize = 0x5535;
pub const SUB_STATE: usize = 0x5536;

pub fn shared() -> Shared {
    let s = Rc::new(RefCell::new(vec![0_u8; 0x1_0000]));
    release(&s);
    s
}

/// No button held, no upstream host.
pub fn release(s: &Shared) {
    let mut x = s.borrow_mut();
    x[0x442] = 0xFF;
    for low in [0x3A20, 0x3A22, 0x3A24, 0x3A26] {
        x[low] = 0xFF;
        x[low + 1] = 3;
    }
}

struct Array(Shared);

impl Region for Array {
    fn size(&self) -> u32 {
        0x1_0000
    }
    fn read(&mut self, offset: u32, _width: Width) -> EmuResult<u32> {
        Ok(u32::from(self.0.borrow()[offset as usize]))
    }
    fn write(&mut self, offset: u32, _width: Width, value: u32) -> EmuResult<()> {
        self.0.borrow_mut()[offset as usize] = value as u8;
        Ok(())
    }
    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        out.copy_from_slice(&self.0.borrow()[offset as usize..][..out.len()]);
        Ok(())
    }
}

struct Log(Writes);

impl XdataObserver for Log {
    fn on_write(&mut self, addr: u16, value: u8, _in_service: bool) {
        let mut log = self.0.borrow_mut();
        let e = log.entry(addr).or_default();
        *e = (e.0 + 1, value);
    }
}

pub fn core_on(images: Vec<Vec<u8>>, s: &Shared) -> (Cpu8051, Writes) {
    let mut bus = Bus::new();
    bus.add_mapped(Box::new(Array(Rc::clone(s))), Addr::new(0)).unwrap();
    let mut core = Cpu8051::with_xdata(images, bus);
    let writes = Writes::default();
    core.set_observer(Box::new(Log(Rc::clone(&writes))));
    (core, writes)
}

/// The 8051 program of a flash image, from its reset vector (what the application's reset sequence starts).
pub struct Pm {
    pub core: Cpu8051,
    pub x: Shared,
    pub writes: Writes,
    /// Set once the core stops with an error; it runs no more.
    pub dead: Option<String>,
}

impl Pm {
    pub fn new(image: &[u8], x: &Shared) -> Self {
        let (core, writes) = core_on(code_images(image), x);
        Self { core, x: Rc::clone(x), writes, dead: None }
    }

    pub fn run(&mut self, instructions: u64) {
        if self.dead.is_none() {
            self.dead = self.core.run(instructions).err().map(|e| format!("{e}"));
        }
    }

    pub fn get(&self, at: usize) -> u8 {
        self.x.borrow()[at]
    }

    pub fn set(&self, at: usize, value: u8) {
        self.x.borrow_mut()[at] = value;
    }

    /// Passes of the main loop seen within `budget` instructions, up to `want`.
    pub fn passes(&mut self, budget: u64, want: u32) -> u32 {
        let end = self.core.icount + budget;
        let mut seen = 0;
        while seen < want && self.core.icount < end && self.dead.is_none() {
            match self.core.run_until(end - self.core.icount, &[LOOP_TOP]) {
                Ok(emu_i8051::RunEnd::Stopped) if self.core.code().active() == 0 => seen += 1,
                Ok(_) => {}
                Err(e) => self.dead = Some(format!("{e}")),
            }
        }
        seen
    }

    pub fn wrote(&self, at: u16) -> u64 {
        self.writes.borrow().get(&at).map_or(0, |e| e.0)
    }
}

/// What the running program does when probed. Each field is compared with the stock program's.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Health {
    /// Keeps passing its main loop with the application state "running".
    pub main_loop: bool,
    /// Key byte published for power, ladder 0 and ladder 1.
    pub keys: [u8; 3],
    /// Power mode after a standby request.
    pub standby_mode: u8,
    /// Hub power bits (0x42c bits 5 and 2) in standby with "USB during standby" off and no host, pins high before.
    pub hub_off: u8,
    /// Power mode and sub-state after the power key in standby.
    pub wake: (u8, u8),
    /// The core stopped.
    pub dead: bool,
}

pub fn health(image: &[u8]) -> Health {
    let x = shared();
    let mut pm = Pm::new(image, &x);
    pm.run(3_000_000);
    let main_loop = pm.passes(2_000_000, 20) == 20 && pm.get(SUB_STATE) == 3 && pm.get(POWER_MODE) == 0;
    let mut keys = [0; 3];
    for (i, press) in [(0x442, 0xFB), (0x3A21, 0), (0x3A23, 0)].into_iter().enumerate() {
        pm.set(press.0, press.1);
        if press.0 != 0x442 {
            pm.set(press.0 - 1, 0);
        }
        pm.run(2_000_000);
        keys[i] = pm.get(KEY_BYTE);
        release(&x);
        pm.run(2_000_000);
    }
    pm.set(0x42C, 0x24);
    // Request word 555A = 1 (standby), as the block copy delivers it.
    pm.set(0x5559, 0);
    pm.set(0x555A, 1);
    pm.run(10_000_000);
    let (standby_mode, hub_off) = (pm.get(POWER_MODE), pm.get(0x42C) & 0x24);
    pm.set(0x442, 0xFB);
    pm.run(30_000_000);
    release(&x);
    let wake = (pm.get(POWER_MODE), pm.get(SUB_STATE));
    Health { main_loop, keys, standby_mode, hub_off, wake, dead: pm.dead.is_some() }
}
