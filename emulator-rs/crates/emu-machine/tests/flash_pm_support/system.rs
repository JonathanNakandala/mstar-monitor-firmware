//! Both processors from power-on: the parked stub, the AEON from reset, and the 8051 reset the application performs.

use super::pm::{Pm, Shared, shared};
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use emu_i8051::stub;
use emu_machine::{Machine, ScratchFlash};
use std::cell::Cell;
use std::rc::Rc;

pub const MAIN: u32 = 0x26_4BC1;
/// Application key scan: last raw key byte and key index.
pub const AP_KEY_RAW: u32 = 0x46_E0C9;
const PM_PER_PASS: u64 = 20_000;
const LIMIT: u64 = 600_000_000;

/// Register numbers both processors reach.
fn shared_register(r: u32) -> bool {
    matches!(r, 0x38A | 0x398 | 0x399 | 0x39D | 0x424 | 0x42C | 0x42E | 0x10F4 | 0x10F6..=0x10F9)
        || matches!(r, 0x10_181A | 0x10_181E | 0x10_181F | 0x10_3380..=0x10_338F)
        || (0x3C00..=0x3C07).contains(&r)
}

/// The register number of the AEON byte address.
fn register(addr: u32) -> Option<u32> {
    let o = addr.checked_sub(0xA000_0000)?;
    let r = match o % 4 {
        0 => o / 2,
        1 => o.div_ceil(2),
        _ => return None,
    };
    shared_register(r).then_some(r)
}

struct Port {
    x: Shared,
    bridge: [u8; 8],
    resets: Rc<Cell<u32>>,
}

impl Port {
    fn get(&self, r: u32) -> u8 {
        if (0x3C00..=0x3C07).contains(&r) {
            self.bridge[(r - 0x3C00) as usize]
        } else {
            self.x.borrow()[(r & 0xFFFF) as usize]
        }
    }

    fn set(&mut self, r: u32, value: u8) {
        if (0x3C00..=0x3C07).contains(&r) {
            self.bridge[(r - 0x3C00) as usize] = value;
            if r == 0x3C06 {
                let at = 0x4000 + usize::from(u16::from_le_bytes([self.bridge[2], self.bridge[3]]));
                if value & 1 != 0 {
                    self.x.borrow_mut()[at & 0xFFFF] = self.bridge[0];
                }
                if value & 2 != 0 {
                    self.bridge[1] = self.x.borrow()[at & 0xFFFF];
                }
                // The request bits and the busy bit read back clear.
                self.bridge[6] = 0;
            }
            return;
        }
        let old = self.get(r);
        self.x.borrow_mut()[(r & 0xFFFF) as usize] = value;
        let password = (self.get(0x398), self.get(0x399)) == (0x9F, 0x82);
        if r == 0x39D && password && old & 0x40 == 0 && value & 0x40 != 0 {
            self.resets.set(self.resets.get() + 1);
        }
    }
}

impl MmioPort for Port {
    fn owns(&self, addr: u32) -> bool {
        register(addr).is_some()
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        Ok((0..size.min(4)).fold(0, |a, k| a | u32::from(register(addr + k).map_or(0, |r| self.get(r))) << (8 * k)))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        for k in 0..size.min(4) {
            if let Some(r) = register(addr + k) {
                self.set(r, (value >> (8 * k)) as u8);
            }
        }
        Ok(())
    }
}

/// How the AEON ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Ap {
    MainLoop,
    CrcLoop,
    Stops(String),
}

pub struct System {
    pub ap: Ap,
    pub machine: Machine,
    pub x: Shared,
    /// The 8051 program, once the application has reset the 8051 onto it. `None`: it is still parked in the stub.
    pub pm: Option<Pm>,
    pub resets: Rc<Cell<u32>>,
    image: Vec<u8>,
    seen: u32,
}

impl System {
    /// Power on: the stub parks the 8051, then the AEON boots up to its main loop.
    pub fn power_on(flash: &ScratchFlash) -> Self {
        Self::power_on_observed(flash, |_| {})
    }

    /// [`System::power_on`] with `observe` run on the machine before its first instruction.
    pub fn power_on_observed(flash: &ScratchFlash, observe: impl FnOnce(&mut Machine)) -> Self {
        let image = flash.image().to_vec();
        let x = shared();
        if let Ok(s) = stub::run(&image, 1000) {
            for (a, v) in s.xdata_writes {
                x.borrow_mut()[usize::from(a)] = v;
            }
        }
        let resets = Rc::new(Cell::new(0));
        let mut machine = Machine::from_board(&image, emu_machine::embedded(emu_machine::DELL_ID).unwrap()).unwrap();
        machine.add_port(Box::new(Port { x: Rc::clone(&x), bridge: [0; 8], resets: Rc::clone(&resets) }));
        observe(&mut machine);
        let mut out = Self { ap: Ap::MainLoop, machine, x, pm: None, resets, image, seen: 0 };
        out.pass();
        out
    }

    /// One pass of the AEON main loop (the first: the whole boot), then the 8051's share of the time.
    pub fn pass(&mut self) {
        if self.ap == Ap::MainLoop {
            self.ap = match self.machine.run_until(&[MAIN], LIMIT) {
                Ok(_) => Ap::MainLoop,
                Err(EmuError::CrcLoop(_)) => Ap::CrcLoop,
                Err(e) => Ap::Stops(e.to_string()),
            };
        }
        if self.resets.get() != self.seen {
            self.seen = self.resets.get();
            self.pm = Some(Pm::new(&self.image, &self.x));
        }
        if let Some(pm) = self.pm.as_mut() {
            pm.run(PM_PER_PASS);
        }
    }

    pub fn passes(&mut self, n: u32) {
        for _ in 0..n {
            self.pass();
        }
    }

    pub fn ap_byte(&self, at: u32) -> u8 {
        self.machine.read_memory(at, 1).unwrap()[0]
    }

    /// Presses the power key at the 8051's pin and says whether the application's key scan saw it.
    pub fn power_key_reaches_application(&mut self) -> bool {
        self.x.borrow_mut()[0x442] = 0xFB;
        let mut seen = false;
        for _ in 0..200 {
            self.pass();
            seen |= self.ap == Ap::MainLoop && self.ap_byte(AP_KEY_RAW) == 1;
            if seen {
                break;
            }
        }
        self.x.borrow_mut()[0x442] = 0xFF;
        seen
    }
}
