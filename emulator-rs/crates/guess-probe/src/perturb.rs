//! One change to one assumption, applied to the board before the machine is built or to the machine before it runs.

use emu_bus::Region;
use emu_devices::inputsignal::displayport_4k60;
use emu_machine::{Board, Delivery, Machine};

/// Which EEPROM the machine finds.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Eeprom {
    Initialised,
    Erased,
    Zero,
    Absent,
}

#[derive(Clone, Debug)]
pub(crate) enum Change {
    /// Value of register bytes before the firmware touches them: `(address, byte)`.
    Reset(Vec<(u32, u8)>),
    /// Loads of these access addresses always give the value, whatever was written.
    Fixed(Vec<(u32, u32)>),
    /// One byte of the source model (`inputsignal.rs`, the rows a plug event attaches) reads differently.
    Signal(u32, u8),
    /// Removes one of the profile's status constants (the register then latches).
    Unfix(u32),
    /// Removes a `boot-stub` device rule.
    DropDevice(String),
    DramFill(u8),
    SramFill(u8),
    CpuRegs(u32),
    Tick(u64),
    SrMask(u32),
    Vector,
    Budget(u64),
    NoDelayHooks,
    Quirk(&'static str),
    Eeprom(Eeprom),
    /// Nothing changes (determinism check).
    None,
}

impl Change {
    pub(crate) fn board(&self, b: &mut Board) {
        match self {
            Self::Fixed(list) => {
                for (a, v) in list {
                    b.fixed_reads.retain(|(x, _)| x != a);
                    b.fixed_reads.push((*a, *v));
                }
            }
            Self::Unfix(a) => b.fixed_reads.retain(|(x, _)| x != a),
            Self::DropDevice(id) => b.devices.retain(|d| &d.id != id),
            Self::Tick(n) => b.interrupt.instructions_per_tick = *n,
            Self::SrMask(m) => b.interrupt.sr_mask = *m,
            Self::Vector => b.interrupt.delivery = Delivery::Vector,
            Self::Budget(n) => b.interrupt.budget = *n,
            Self::NoDelayHooks => (b.hooks.delay_ms, b.hooks.delay_busy) = (None, None),
            _ => {}
        }
    }

    pub(crate) fn machine(&self, m: &mut Machine) {
        match self {
            Self::Reset(list) => {
                for (a, v) in list {
                    m.preset_register(*a, 1, u32::from(*v));
                }
            }
            // The first MiB from 0 is left alone below the reset path: flash is mapped there until the remap.
            // The strict table has no row for a register only the profile's constant served.
            Self::Unfix(a) => {
                let _ = m.table_add_if_absent(*a, "rw", "guess");
            }
            Self::DramFill(byte) => {
                let block = vec![*byte; 1 << 20];
                m.map.dram().with(|ram| {
                    for i in 0..256u32 {
                        let _ = ram.write_block(i << 20, &block);
                    }
                });
            }
            Self::SramFill(byte) => {
                for i in 0..0x1_0000u32 {
                    let _ = m.write_memory(0xb000_0000 + i, &[*byte]);
                }
            }
            Self::CpuRegs(v) => {
                let mut r = [*v; 32];
                r[0] = 0;
                m.set_registers(&r, None);
            }
            Self::Quirk(name) => {
                let on = m.cpu.quirks.get(name).unwrap_or(false);
                m.cpu.quirks.set(name, !on);
            }
            _ => {}
        }
    }

    /// After a plug event: the same source rows with the changed byte.
    pub(crate) fn plugged(&self, m: &mut Machine) {
        if let Self::Signal(address, value) = self {
            let mut rows = displayport_4k60();
            rows.iter_mut().filter(|r| r.address == *address).for_each(|r| r.value = *value);
            m.attach_signal(&rows);
        }
    }

    pub(crate) fn eeprom(&self) -> Eeprom {
        match self {
            Self::Eeprom(e) => *e,
            _ => Eeprom::Initialised,
        }
    }
}
