//! The CPU state, construction, XDATA access (with bank switching) and the run loop.

use crate::access::AccessLog;
use crate::code::CodeBanks;
use crate::hooks::{SfrDevice, XdataObserver};
use crate::regs::SP;
use crate::timers::TICK_EVERY;
use emu_bus::{Bus, Ram};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// Why [`Cpu8051::run_until`] returned.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RunEnd {
    /// The instruction budget was used up.
    Budget,
    /// The program counter reached one of the stop addresses.
    Stopped,
}

/// Everything that identifies the CPU state apart from XDATA and code (compared by the differential tests).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Snapshot {
    /// Program counter.
    pub pc: u16,
    /// Instructions executed.
    pub icount: u64,
    /// Internal RAM.
    pub iram: Vec<u8>,
    /// SFR file (0x80..0xFF).
    pub sfr: Vec<u8>,
    /// An interrupt is being serviced.
    pub in_service: bool,
    /// Selected code bank.
    pub bank: usize,
}

/// The 8051 core.
pub struct Cpu8051 {
    /// Program counter.
    pub pc: u16,
    /// Instructions executed.
    pub icount: u64,
    /// Internal RAM (0x00..0xFF; the upper half is reached by indirect addressing only).
    pub iram: [u8; 256],
    /// SFR file for 0x80..0xFF; `SP` starts at 7, the rest at 0.
    pub sfr: [u8; 128],
    /// An interrupt is in service (cleared by `RETI`).
    pub in_service: bool,
    /// Which internal-RAM bytes an instruction (or an interrupt push) has written since this was last cleared: how a
    /// test tells a routine that touched only its declared IDATA from one that did not. Direct pokes by the caller
    /// through `iram` are not recorded.
    pub iram_written: [bool; 256],
    pub(crate) code: CodeBanks,
    xdata: Bus,
    bank_register: u16,
    observer: Option<Box<dyn XdataObserver>>,
    pub(crate) access: Option<AccessLog>,
    pub(crate) sfr_device: Option<Box<dyn SfrDevice>>,
    pub(crate) hardware_parity: bool,
    fence: std::ops::Range<u16>,
    pub(crate) serial: Option<Box<crate::serial::Serial>>,
}

impl Cpu8051 {
    /// A CPU with the given code images (one per bank) and 64 KiB of plain XDATA that reads 0 until written.
    /// Writing XDATA `0x1019` selects the bank with that number when there is more than one.
    #[must_use]
    pub fn new(images: Vec<Vec<u8>>) -> Self {
        let mut xdata = Bus::new();
        // A fresh bus with one non-overlapping mapping cannot refuse it.
        let _ = xdata.add_mapped(Box::new(Ram::new(0x1_0000, 0)), Addr::new(0));
        Self::with_xdata(images, xdata)
    }

    /// As [`Cpu8051::new`] with a caller-built XDATA bus (addresses 0..0xFFFF), for PM peripherals.
    #[must_use]
    pub fn with_xdata(images: Vec<Vec<u8>>, xdata: Bus) -> Self {
        let mut cpu = Self {
            pc: 0,
            icount: 0,
            iram: [0; 256],
            sfr: [0; 128],
            in_service: false,
            iram_written: [false; 256],
            code: CodeBanks::new(images),
            xdata,
            bank_register: 0x1019,
            observer: None,
            access: None,
            sfr_device: None,
            hardware_parity: false,
            fence: 0..0,
            serial: None,
        };
        cpu.set_s(SP, 7);
        cpu
    }

    /// Selects the code bank directly (as a write of the bank register would); false and no change if there is no such bank.
    pub fn select_bank(&mut self, bank: usize) -> bool {
        self.code.select(bank)
    }

    /// Changes the XDATA address whose write selects the code bank.
    pub fn set_bank_register(&mut self, addr: u16) {
        self.bank_register = addr;
    }

    /// Installs an observer of `MOVX` accesses.
    pub fn set_observer(&mut self, observer: Box<dyn XdataObserver>) {
        self.observer = Some(observer);
    }

    /// Installs the SFR peripherals.
    pub fn set_sfr_device(&mut self, device: Box<dyn SfrDevice>) {
        self.sfr_device = Some(device);
    }

    /// Makes `PSW.P` read as the parity of the accumulator, as silicon does. Off by default because the Python
    /// reference never maintains the bit [C].
    pub fn set_hardware_parity(&mut self, on: bool) {
        self.hardware_parity = on;
    }

    /// Code addresses that must not be executed: fetching an instruction there is an error. Empty by default.
    pub fn set_fence(&mut self, fence: std::ops::Range<u16>) {
        self.fence = fence;
    }

    /// The XDATA bus (for loading registers and inspecting memory).
    #[must_use]
    pub fn xdata(&self) -> &Bus {
        &self.xdata
    }

    /// The XDATA bus, mutable: how the machine presses buttons or maps a device.
    pub fn xdata_mut(&mut self) -> &mut Bus {
        &mut self.xdata
    }

    /// The code images.
    #[must_use]
    pub fn code(&self) -> &CodeBanks {
        &self.code
    }

    pub(crate) fn x_read(&mut self, addr: u16) -> EmuResult<u8> {
        if let Some(o) = self.observer.as_mut() {
            o.on_read(addr);
        }
        self.note_access(addr, false);
        Ok(self.xdata.read(Addr::new(u32::from(addr)), Width::Byte)? as u8)
    }

    pub(crate) fn x_write(&mut self, addr: u16, value: u8) -> EmuResult<()> {
        self.note_access(addr, true);
        self.xdata.write(Addr::new(u32::from(addr)), Width::Byte, u32::from(value))?;
        if addr == self.bank_register && self.code.len() > 1 && !self.code.select(usize::from(value)) {
            return Err(EmuError::InvalidArgument(format!("8051 bank {value} selected at {:#06x}", self.pc)));
        }
        if let Some(o) = self.observer.as_mut() {
            o.on_write(addr, value, self.in_service);
        }
        Ok(())
    }

    /// Executes one instruction. Does not tick the timers (that is [`Cpu8051::run`]'s job).
    ///
    /// # Errors
    /// `UnknownInstruction` for the undefined opcode `0xA5`; a bus error from an XDATA access; an invalid bank.
    /// The state at an error is as the Python core leaves it: `icount` counted and `pc` already advanced.
    pub fn step(&mut self) -> EmuResult<()> {
        if self.fence.contains(&self.pc) {
            return Err(EmuError::InvalidArgument(format!("8051 entered fenced code at {:#06x}", self.pc)));
        }
        let at = usize::from(self.pc);
        let (op, a1, a2) = (self.code.byte(at), self.code.byte(at + 1), self.code.byte(at + 2));
        self.icount += 1;
        self.pc = self.pc.wrapping_add(u16::from(LENGTH[usize::from(op)]));
        let handled = self.exec_branch(op, a1, a2)
            || self.exec_arith(op, a1)
            || self.exec_logic(op, a1, a2)
            || self.exec_bit(op, a1)
            || self.exec_move(op, a1, a2)
            || self.exec_external(op)?;
        if handled {
            Ok(())
        } else {
            Err(EmuError::UnknownInstruction { pc: Addr::new(at as u32), raw: u32::from(op) })
        }
    }

    /// Runs `budget` instructions; every 16th (by the absolute instruction count) ticks the timers and may
    /// deliver an interrupt.
    ///
    /// # Errors
    /// As [`Cpu8051::step`].
    pub fn run(&mut self, budget: u64) -> EmuResult<RunEnd> {
        self.run_until(budget, &[])
    }

    /// As [`Cpu8051::run`], returning early (after the instruction and its tick) when `pc` is in `stop`.
    ///
    /// # Errors
    /// As [`Cpu8051::step`].
    pub fn run_until(&mut self, budget: u64, stop: &[u16]) -> EmuResult<RunEnd> {
        let end = self.icount + budget;
        while self.icount < end {
            self.step()?;
            if self.icount.is_multiple_of(TICK_EVERY) {
                self.tick_timers(TICK_EVERY as u32);
                self.deliver_interrupt();
            }
            if stop.contains(&self.pc) {
                return Ok(RunEnd::Stopped);
            }
        }
        Ok(RunEnd::Budget)
    }

    /// The CPU state for comparison.
    #[must_use]
    pub fn snapshot(&self) -> Snapshot {
        Snapshot {
            pc: self.pc,
            icount: self.icount,
            iram: self.iram.to_vec(),
            sfr: self.sfr.to_vec(),
            in_service: self.in_service,
            bank: self.code.active(),
        }
    }
}

/// Instruction length by opcode.
const LENGTH: [u8; 256] = {
    let mut t = [1u8; 256];
    let mut op = 0;
    while op < 256 {
        let (hi, lo) = (op >> 4, op & 0xF);
        t[op] = if lo == 1 {
            2
        } else if matches!(
            op,
            0x02 | 0x10 | 0x12 | 0x20 | 0x30 | 0x43 | 0x53 | 0x63 | 0x75 | 0x85 | 0x90 | 0xB4 | 0xB5 | 0xD5
        ) || (hi == 0xB && lo >= 6)
        {
            3
        } else if matches!(
            op,
            0x05 | 0x15
                | 0x24
                | 0x25
                | 0x34
                | 0x35
                | 0x40
                | 0x42
                | 0x44
                | 0x45
                | 0x50
                | 0x52
                | 0x54
                | 0x55
                | 0x60
                | 0x62
                | 0x64
                | 0x65
                | 0x70
                | 0x72
                | 0x74
                | 0x80
                | 0x82
                | 0x92
                | 0x94
                | 0x95
                | 0xA0
                | 0xA2
                | 0xB0
                | 0xB2
                | 0xC0
                | 0xC2
                | 0xC5
                | 0xD0
                | 0xD2
                | 0xE5
                | 0xF5
        ) || (lo >= 6 && (hi == 7 || hi == 8 || hi == 0xA))
            || (lo >= 8 && hi == 0xD)
        {
            2
        } else {
            1
        };
        op += 1;
    }
    t
};
