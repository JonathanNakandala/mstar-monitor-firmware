//! The bare-program machine: a board with a `harness` group (`bare-aeon`) and nothing else, for running a freestanding
//! AEON program with no firmware.
//!
//! The machine is the ordinary [`Machine`] on a blank flash with the flash view switched off, so the low 256 MiB is RAM
//! (filled with 0x5a, as for every board). Two ports are added at the addresses the profile's `harness` group names:
//! the console port (a store appends one byte to the captured text) and the exit port (a store ends the run, the stored
//! word is the exit code). A counting read window starts [`READ_WINDOW`] bytes above the console port: what a load from
//! it returns depends on how many loads of the window came before, on its offset and on its width
//! ([`counted_value`]), so a program that prints what it read shows a dropped, repeated, reordered or resized volatile
//! load. They are harness devices, not hardware; no other board has them. Running is [`Machine::step_insn`] in a loop,
//! so the instruction count at the end is exact (the exit store is the last instruction counted).

use crate::board::{Board, Harness};
use crate::machine::Machine;
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use std::cell::RefCell;
use std::rc::Rc;

/// Offset of the counting read window from the console port.
pub const READ_WINDOW: u32 = 0x100;
/// Length of the counting read window in bytes.
pub const READ_WINDOW_LEN: u32 = 0x100;

/// What the `seq`-th load (from 0) of the counting read window returns for `size` bytes at `offset` into it.
#[must_use]
pub const fn counted_value(seq: u32, offset: u32, size: u32) -> u32 {
    let v = seq.wrapping_mul(0x9E37_79B1) ^ offset.wrapping_mul(0x0100_0193) ^ size.wrapping_mul(0x1111_1111);
    match size {
        1 => v & 0xff,
        2 => v & 0xffff,
        _ => v,
    }
}

/// What the ports have seen.
#[derive(Debug, Default)]
struct PortState {
    console: Vec<u8>,
    exit: Option<u32>,
    reads: u32,
}

struct HarnessPort {
    cfg: Harness,
    state: Rc<RefCell<PortState>>,
}

impl HarnessPort {
    const fn window_offset(&self, addr: u32) -> Option<u32> {
        let offset = addr.wrapping_sub(self.cfg.console_port.wrapping_add(READ_WINDOW));
        if offset < READ_WINDOW_LEN { Some(offset) } else { None }
    }
}

impl MmioPort for HarnessPort {
    fn owns(&self, addr: u32) -> bool {
        self.window_offset(addr).is_some()
            || [self.cfg.console_port, self.cfg.exit_port].iter().any(|p| (*p..*p + 4).contains(&addr))
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let Some(offset) = self.window_offset(addr) else { return Ok(0) };
        let mut st = self.state.borrow_mut();
        let value = counted_value(st.reads, offset, size);
        st.reads = st.reads.wrapping_add(1);
        Ok(value)
    }

    fn write(&mut self, addr: u32, _size: u32, value: u32) -> EmuResult<()> {
        if self.window_offset(addr).is_some() {
            return Ok(()); // a store to the read window does nothing
        }
        let mut st = self.state.borrow_mut();
        if addr >= self.cfg.console_port && addr < self.cfg.console_port + 4 {
            st.console.push(value.to_le_bytes()[0]);
        } else if st.exit.is_none() {
            st.exit = Some(value);
        }
        Ok(())
    }
}

/// Why a bare run ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum BareEnd {
    /// The pc reached the park address (the program returned to its caller).
    Park,
    /// A store to the exit port; the value is the exit code.
    Exit(u32),
    /// The instruction budget ran out.
    MaxInsns,
    /// The emulator refused something (unmapped access, unknown instruction, unknown register); `pc` is where it stopped.
    Fault(EmuError),
}

/// The result of [`BareMachine::run`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BareRun {
    /// Why the run ended.
    pub end: BareEnd,
    /// Instructions executed by this run.
    pub instructions: u64,
}

/// A machine of a board with a `harness` group.
pub struct BareMachine {
    /// The machine (public: registers, memory and the executed set are read through it).
    pub machine: Machine,
    state: Rc<RefCell<PortState>>,
    harness: Harness,
}

impl BareMachine {
    /// Builds the machine of `board`: blank flash, flash view off, the two ports on.
    ///
    /// # Errors
    /// `InvalidArgument` if the board has no `harness` group; whatever building the machine returns.
    pub fn new(board: Board) -> EmuResult<Self> {
        let harness = board.harness.ok_or_else(|| {
            EmuError::InvalidArgument(format!("board {}: has no $.harness group (not a bare-program board)", board.id))
        })?;
        let blank = vec![board.flash.fill; board.flash.present as usize];
        let mut machine = Machine::from_board(&blank, board)?;
        machine.map.control().set_xip(false);
        let state = Rc::new(RefCell::new(PortState::default()));
        machine.add_port(Box::new(HarnessPort { cfg: harness, state: Rc::clone(&state) }));
        Ok(Self { machine, state, harness })
    }

    /// The board's harness addresses.
    #[must_use]
    pub const fn harness(&self) -> &Harness {
        &self.harness
    }

    /// Copies `bytes` to RAM at `addr`.
    ///
    /// # Errors
    /// `BadAccess` outside RAM, `InvalidArgument` if the range wraps.
    pub fn load(&mut self, addr: u32, bytes: &[u8]) -> EmuResult<()> {
        self.machine.write_memory(addr, bytes)
    }

    /// Sets the entry state: pc, r1 = `sp`, r9 = the park address, then `args` as `(register, value)` pairs.
    ///
    /// # Errors
    /// `BadRegister` for a register of 32 or more.
    pub fn start(&mut self, entry: u32, sp: u32, args: &[(u8, u32)]) -> EmuResult<()> {
        let cpu = &mut self.machine.cpu;
        cpu.pc = entry;
        cpu.r[1] = sp;
        cpu.r[9] = self.harness.park;
        // compiled code divides: a zero divisor takes vector 2 as the vendor simulator does [I]; the other trap
        // switches stay off, so any other fault still stops the run
        cpu.traps.div_zero = true;
        for (reg, value) in args {
            *cpu.r.get_mut(usize::from(*reg)).ok_or(EmuError::BadRegister(*reg))? = *value;
        }
        Ok(())
    }

    /// Runs until the park address, an exit store, `max_insns` instructions, or a fault.
    pub fn run(&mut self, max_insns: u64) -> BareRun {
        let start = self.machine.cpu.icount;
        let end = loop {
            if let Some(code) = self.state.borrow().exit {
                break BareEnd::Exit(code);
            }
            if self.machine.cpu.pc == self.harness.park {
                break BareEnd::Park;
            }
            if self.machine.cpu.icount - start >= max_insns {
                break BareEnd::MaxInsns;
            }
            match self.machine.step_insn() {
                Ok(true) => {}
                Ok(false) => break BareEnd::Fault(EmuError::InvalidArgument("a hook asked to stop".into())),
                Err(e) => break BareEnd::Fault(e),
            }
        };
        BareRun { end, instructions: self.machine.cpu.icount - start }
    }

    /// The bytes written to the console port so far.
    #[must_use]
    pub fn console(&self) -> Vec<u8> {
        self.state.borrow().console.clone()
    }

    /// The bytes written to the console port since the last call, for a caller that passes them on during the run.
    pub fn take_console(&mut self) -> Vec<u8> {
        std::mem::take(&mut self.state.borrow_mut().console)
    }

    /// Forgets the console text and the exit code, so the machine can run another vector (`emu bare --vectors`).
    pub fn reset_ports(&mut self) {
        *self.state.borrow_mut() = PortState::default();
    }

    /// The exit code, once the exit port was written.
    #[must_use]
    pub fn exit_code(&self) -> Option<u32> {
        self.state.borrow().exit
    }

    /// `len` bytes at `addr` without side effects (register space is refused).
    ///
    /// # Errors
    /// `BadAccess` outside memory.
    pub fn dump(&self, addr: u32, len: usize) -> EmuResult<Vec<u8>> {
        self.machine.read_memory(addr, len)
    }
}
