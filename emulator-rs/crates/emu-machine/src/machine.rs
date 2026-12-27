//! The machine: the AEON core on the memory map with the register file, and the accessors scenarios use.

use crate::board::Board;
use crate::consts::Phase;
use crate::dma::{DmaEntry, DmaState};
use crate::observe::Observers;
use crate::ports::GpioPort;
use crate::shared::Shared;
use emu_aeon_exec::Cpu;
use emu_bus::{MemoryMap, MmioPort, RegisterFile};
use emu_core::{Addr, EmuResult, Width};
use emu_devices::eeprom::I2cEeprom;
use emu_devices::gpio_i2c::GpioI2c;
use emu_devices::inputsignal::{Row, SignalOverlay};
use emu_devices::scenario::ScenarioHandle;
use std::cell::RefCell;
use std::rc::Rc;

/// One emulated monitor. Not `Send`: the shared handles
/// are `Rc`.
pub struct Machine {
    /// The AEON core.
    pub cpu: Cpu,
    /// The address map (flash/DRAM, SRAM, window, registers).
    pub map: MemoryMap,
    pub(crate) regs: Rc<RefCell<RegisterFile>>,
    pub(crate) shared: Rc<Shared>,
    pub(crate) dma: Rc<RefCell<DmaState>>,
    pub(crate) dma_guard: crate::dma::FlashGuard,
    pub(crate) eeprom: Option<Rc<RefCell<GpioI2c>>>,
    pub(crate) scenario: Option<ScenarioHandle>,
    pub(crate) events: Option<crate::events::EventRuntime>,
    /// The `sequence` registers of the events: shared with their register-file port.
    pub(crate) seqs: crate::events::SeqCell,
    /// The input-signal rows attached by [`Machine::attach_signal`] (the overlay the register file reads is these plus
    /// the level bytes of the events).
    pub(crate) signal_rows: std::collections::BTreeMap<u32, u8>,
    /// The key byte the PM read hook answers (`Session::set_key`, `key` effects of events).
    pub(crate) key: Rc<std::cell::Cell<u32>>,
    pub(crate) obs: Observers,
    /// The interrupt controller, once [`Machine::enable_irq_controller`] has been called.
    pub(crate) irq: Option<crate::irq::IrqCell>,
    /// The received DDC message the bridge read answers from, and who holds the read hook.
    pub(crate) bridge: crate::shared::Bridge,
    pub(crate) wild_allowed: Vec<u32>,
    pub(crate) board: Rc<Board>,
    /// The PM 8051 with its front-end peer, once [`Machine::attach_pm_peer`] has built it.
    pub(crate) pm_link: Option<crate::pm_link::PmLink>,
    /// The Dell's 8051, once [`Machine::attach_dell_pm`] has put it next to the application.
    pub(crate) dell_pm: Option<crate::dell_pm::DellPm>,
    /// One line saying whether the PM link is attached and why (`Machine::pm_peer_note`).
    pub(crate) pm_note: Option<String>,
    /// Opt-in schedule jitter ([`Machine::set_jitter`]).
    pub(crate) jitter: Option<crate::jitter::Jitter>,
    /// The opt-in timer model ([`Machine::attach_timer`]).
    pub(crate) timer: Option<crate::timer::Timer>,
    /// Writes of the Secure R2 release register (boards with a `release-log` device). Not part of a snapshot.
    pub(crate) release: emu_devices::release_log::ReleaseLog,
    /// The stubbed Secure R2 (boards with an `r2-stub` device). Not part of a snapshot.
    pub(crate) stub_r2: Option<emu_devices::stub_r2::StubR2>,
}

impl Machine {
    /// The board profile this machine was built with.
    #[must_use]
    pub fn board(&self) -> &Board {
        &self.board
    }

    /// The board's main-loop address (`hooks.main_loop`): where one pass of the application ends.
    ///
    /// # Errors
    /// `InvalidArgument` naming the board and the field if the profile has none.
    pub fn main_loop(&self) -> EmuResult<u32> {
        self.board.hooks.main_loop.ok_or_else(|| {
            emu_core::EmuError::InvalidArgument(format!("board {}: $.hooks.main_loop is not set", self.board.id))
        })
    }

    pub(crate) fn tick_word(&self) -> EmuResult<Addr> {
        self.board.interrupt.tick_word.map(Addr::new).ok_or_else(|| {
            emu_core::EmuError::InvalidArgument(format!(
                "board {} has no tick word (virtual time is not modelled)",
                self.board.id
            ))
        })
    }

    /// The boot phase reached so far.
    #[must_use]
    pub fn phase(&self) -> Phase {
        match self.shared.phase.borrow().as_str() {
            "stage2" => Phase::Stage2,
            "prefix" => Phase::Prefix,
            "app" => Phase::App,
            _ => Phase::Stage1,
        }
    }

    /// The logged writes of the Secure R2 release register, in order. Nothing is behind the register: see
    /// [`emu_devices::release_log`]. Like the quirk log this is not part of a snapshot.
    #[must_use]
    pub fn release_writes(&self) -> Vec<emu_devices::release_log::ReleaseWrite> {
        self.release.writes()
    }

    /// `(phase, icount)` of each phase entered, starting with `("stage1", 0)`.
    #[must_use]
    pub fn milestones(&self) -> Vec<(String, u64)> {
        self.shared.milestones.borrow().clone()
    }

    /// Stock delay routines skipped so far.
    #[must_use]
    pub fn skipped_delays(&self) -> u64 {
        self.shared.skipped.get()
    }

    /// Ticks delivered to the handler (not the ones skipped because SR[TEE] was clear).
    #[must_use]
    pub fn interrupts(&self) -> u64 {
        self.shared.interrupts.get()
    }

    /// `(flash offset, RAM destination, length)` of each stock flash read the application made.
    #[must_use]
    pub fn flash_reads(&self) -> Vec<(u32, u32, u32)> {
        self.shared.flash_reads.borrow().clone()
    }

    /// The DMA engine's log.
    #[must_use]
    pub fn dma_log(&self) -> Vec<DmaEntry> {
        self.dma.borrow().log.clone()
    }

    /// Arms the flash-source guard of the DMA engine: from now on a transfer reads zeros for every flash byte outside
    /// `allowed` (`(start, end)` offsets), on top of the board's withheld ranges. Arming again replaces the list; there is no
    /// way back (a snapshot restore does not disarm it). Nothing changes for a machine that never calls this.
    pub fn guard_flash_dma(&mut self, allowed: Vec<(u32, u32)>) {
        *self.dma_guard.borrow_mut() = Some(allowed);
    }

    /// True once [`Machine::guard_flash_dma`] has been called.
    #[must_use]
    pub fn flash_dma_guarded(&self) -> bool {
        self.dma_guard.borrow().is_some()
    }

    /// True while 0..16 MiB is flash (before the loader remaps it).
    #[must_use]
    pub fn xip(&self) -> bool {
        self.map.control().xip()
    }

    /// Virtual time: the tick counter word of the application.
    ///
    /// # Errors
    /// A failed load (the word is outside memory).
    pub fn now(&mut self) -> EmuResult<u32> {
        let word = self.tick_word()?;
        self.map.read(word, Width::Word)
    }

    /// Skips forward in virtual time without executing anything.
    ///
    /// # Errors
    /// A failed load or store of the tick word.
    pub fn advance(&mut self, ticks: u32) -> EmuResult<()> {
        let now = self.now()?;
        let word = self.tick_word()?;
        self.map.write(word, Width::Word, now.wrapping_add(ticks))
    }

    /// Side-effect-free read of `len` bytes.
    ///
    /// # Errors
    /// `BadAccess` outside memory.
    pub fn read_memory(&self, addr: u32, len: usize) -> EmuResult<Vec<u8>> {
        let mut out = vec![0u8; len];
        self.map.read_block(Addr::new(addr), &mut out)?;
        Ok(out)
    }

    /// Writes `data` at `addr` byte by byte through the bus (strict rules and register rules apply as for a firmware
    /// store; flash is read-only). On an error the bytes before the failing one stay written.
    ///
    /// # Errors
    /// `InvalidArgument` if the range wraps past 4 GiB; `BadAccess`, `ReadOnlyStore` or a register rule's error.
    pub fn write_memory(&mut self, addr: u32, data: &[u8]) -> EmuResult<()> {
        if u64::from(addr) + data.len() as u64 > 1 << 32 {
            return Err(emu_core::EmuError::InvalidArgument(format!(
                "{} bytes at {addr:#x} wrap past 4 GiB",
                data.len()
            )));
        }
        for (offset, byte) in (0u32..).zip(data) {
            self.map.write(Addr::new(addr + offset), Width::Byte, u32::from(*byte))?;
        }
        Ok(())
    }

    /// Sets r0..r31 (and the pc if `pc` is given). No other state changes (flags, SPRs, `icount`).
    pub fn set_registers(&mut self, regs: &[u32; 32], pc: Option<u32>) {
        self.cpu.r = *regs;
        if let Some(pc) = pc {
            self.cpu.pc = pc;
        }
    }

    /// Puts an I2C EEPROM on the GPIO bit-bang port; without one the bus
    /// reads as stuck low and the firmware sees no device.
    pub fn attach_eeprom(&mut self, eeprom: I2cEeprom) {
        let port = Rc::new(RefCell::new(GpioI2c::new(eeprom)));
        self.regs.borrow_mut().add_port(Box::new(GpioPort(Rc::clone(&port))));
        self.eeprom = Some(port);
    }

    /// Adds a behaviour model that owns whole register addresses; the first port that owns
    /// an address serves it, before the strict table, the latch and the rules. Ports are build configuration: snapshots
    /// do not hold them.
    pub fn add_port(&mut self, port: Box<dyn MmioPort>) {
        self.regs.borrow_mut().add_port(port);
    }

    /// Takes off the ports a caller added (callback devices); the machine's own stay. Returns how many.
    pub fn remove_caller_ports(&mut self) -> usize {
        self.regs.borrow_mut().remove_removable_ports()
    }

    /// Swaps the flash chip under the running machine: the state stays as it is, the low
    /// memory view, the flash window and the DMA engine read the new image from now on, and a cached block is
    /// re-translated if its bytes changed. Only meaningful if nothing read so far differs.
    ///
    /// # Errors
    /// `InvalidImage` if the image is not 16 MiB (the machine is left as it was).
    pub fn set_flash(&mut self, image: &[u8]) -> EmuResult<()> {
        self.map.shared_flash().replace(image)
    }

    /// The EEPROM contents, if one is attached.
    #[must_use]
    pub fn eeprom_data(&self) -> Option<Vec<u8>> {
        self.eeprom.as_ref().map(|p| p.borrow().slave().data().to_vec())
    }

    /// Turns the input signal model on: these bytes override reads of the latch.
    pub fn attach_signal(&mut self, rows: &[Row]) {
        let mut overlay = SignalOverlay::new();
        overlay.attach(rows);
        self.signal_rows = overlay.iter().collect();
        self.refresh_overlay();
    }

    /// Turns it off.
    pub fn detach_signal(&mut self) {
        self.signal_rows.clear();
        self.refresh_overlay();
    }
}
