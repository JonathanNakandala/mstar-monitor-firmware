//! Building a machine from a flash image.

use crate::board::Board;
use crate::dma::{DmaState, MachineDma};
use crate::hooks;
use crate::machine::Machine;
use crate::observe::Observers;
use crate::ports::SharedRegs;
use crate::shared::Shared;
use emu_aeon_exec::Cpu;
use emu_bus::rules::{FixedRead, RegisterRule, boot_rules_with};
use emu_bus::{DocumentedData, MemoryMap, RegisterFile, StrictTable};
use emu_core::{Addr, EmuError, EmuResult};
use emu_devices::release_log::ReleaseLog;
use emu_devices::stub_r2::StubR2;
use std::cell::RefCell;
use std::path::PathBuf;
use std::rc::Rc;

const WINDOW: u32 = 0xC000_0000;

/// Where `registers.json` (the strict table, `data/boards/dell-up2718q/` in this repository) is looked for: the environment variable
/// `EMU_REGISTERS_JSON`, then the repository path relative to this crate, then relative to the current directory.
#[must_use]
pub fn registers_path() -> Option<PathBuf> {
    let from_env = std::env::var_os("EMU_REGISTERS_JSON").map(PathBuf::from);
    let relative = "emulator-rs/data/boards/dell-up2718q/registers.json";
    let from_crate = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..").join(relative);
    let from_cwd = std::env::current_dir().ok().map(|d| d.join(relative));
    [from_env, Some(from_crate), from_cwd].into_iter().flatten().find(|p| p.is_file())
}

fn word(image: &[u8], at: usize) -> u32 {
    image.get(at..at + 4).and_then(|b| <[u8; 4]>::try_from(b).ok()).map_or(0, u32::from_le_bytes)
}

/// `Machine._allow_second_slot_read`: with no second image in the descriptor, stage 2 takes the 8051 code at flash 0 as
/// a descriptor and reads four bytes from an address made of it; the value cannot change the outcome [C].
fn second_slot_probe(image: &[u8], descriptor: usize) -> Vec<u32> {
    if word(image, descriptor + 0x18) != 0 {
        return Vec::new();
    }
    let base = WINDOW.wrapping_add(word(image, 0)).wrapping_add(0x2008);
    (0..4).map(|i| base.wrapping_add(i)).collect()
}

/// The rules of the profile's `boot-stub`, `release-log`, `r2-stub` and `r2-ready` devices; returns the release record and
/// the stub.
fn add_device_rules(
    board: &Board,
    map: &MemoryMap,
    rules: &mut Vec<Box<dyn RegisterRule>>,
) -> (ReleaseLog, Option<StubR2>) {
    let release = ReleaseLog::default();
    let mut stub = None;
    for d in board.devices.iter().filter(|d| d.present != Some(false)) {
        if d.kind == "release-log" {
            rules.push(release.rule());
        } else if d.kind == "r2-stub" {
            rules.push(stub.get_or_insert_with(StubR2::default).rule());
        } else if d.kind == "r2-ready" {
            // The ready signal only: no doorbell rule, so no request is recorded or answered.
            stub.get_or_insert_with(StubR2::default);
        } else if d.kind != "boot-stub" {
        } else if d.model == "dram-low-zero" {
            // Board-scoped stubs: answers derived from the application's own code, tagged [I] in the profile.
            emu_devices::boot_stubs::seed_low_dram(&map.dram(), 0x1000);
        } else if let Some(rule) = emu_devices::boot_stubs::rule_for(&d.model) {
            rules.push(rule);
        }
    }
    (release, stub)
}

/// The core at the board's reset address with the machine's hooks installed.
fn reset_core(shared: &Rc<Shared>, regs: &Rc<RefCell<RegisterFile>>, board: &Board) -> Cpu {
    let mut cpu = Cpu::new();
    cpu.pc = board.boot.reset;
    cpu.exec_tag.clone_from(&board.id);
    cpu.next_event = board.interrupt.instructions_per_tick;
    hooks::install(&mut cpu, shared, regs, board);
    cpu
}

impl Machine {
    /// A machine on a 16 MiB flash image with the strict register table of `data/boards/dell-up2718q/registers.json`
    /// (see [`registers_path`]). The core is at the reset address, nothing has run.
    ///
    /// # Errors
    /// `InvalidImage` if the image is not 16 MiB or `registers.json` cannot be found or parsed.
    pub fn from_flash(image: &[u8]) -> EmuResult<Self> {
        let path = registers_path().ok_or_else(|| {
            EmuError::InvalidImage(
                "registers.json not found: expected emulator-rs/data/boards/dell-up2718q/registers.json (set EMU_REGISTERS_JSON or run inside the repository)".into(),
            )
        })?;
        Self::with_table(image, StrictTable::load_file(&path)?, false)
    }

    /// As [`Machine::from_flash`] with an explicit strict table; with `learn` an unknown register is recorded instead of
    /// stopping the run.
    ///
    /// # Errors
    /// `InvalidImage` if the image is not 16 MiB.
    pub fn with_table(image: &[u8], table: StrictTable, learn: bool) -> EmuResult<Self> {
        Self::with_board(image, table, learn, Board::dell()?)
    }

    /// The machine of a board profile: strict with the board's own register table (see [`Board::load_table`]). An image
    /// shorter than 16 MiB but as long as the profile's `flash.present` is padded with the profile's fill byte.
    ///
    /// # Errors
    /// `InvalidImage` for a wrong image length or a register table that cannot be found or parsed.
    pub fn from_board(image: &[u8], board: Board) -> EmuResult<Self> {
        let table = board.load_table()?;
        Self::with_board(image, table, false, board)
    }

    /// A machine of a board profile in learn mode on an EMPTY table (the documented ranges and rules still apply).
    ///
    /// # Errors
    /// `InvalidImage` for a wrong image length.
    pub fn learning_on_board(image: &[u8], board: Board) -> EmuResult<Self> {
        Self::with_board(image, StrictTable::load("")?, true, board)
    }

    /// As [`Machine::with_table`] on the given board profile.
    ///
    /// # Errors
    /// `InvalidImage` if the image is neither 16 MiB nor exactly the profile's `flash.present` length.
    pub fn with_board(image: &[u8], table: StrictTable, learn: bool, board: Board) -> EmuResult<Self> {
        let padded = board.padded(image);
        let image = padded.as_deref().unwrap_or(image);
        let needs_image = board.status("identify") == Some(crate::board::Status::Guess);
        let board = if board.builds.is_empty() && board.boot.app_entry_from_prefix.is_none() && !needs_image {
            board
        } else {
            board.for_image(image)?
        };
        let mut map = MemoryMap::new(image.to_vec())?;
        let dma_state = Rc::new(RefCell::new(DmaState::default()));
        let dma_cfg = (
            board.withheld_ranges(image)?,
            board.dma.noop_modes.clone(),
            board.dma.destination_mask.unwrap_or(u32::MAX),
        );
        let (engine, dma_guard) = MachineDma::new(map.shared_flash(), map.dram(), Rc::clone(&dma_state), dma_cfg);
        let fixed = FixedRead::from_pairs(&board.fixed_reads);
        let mut rules = boot_rules_with(map.control(), Box::new(engine), &DocumentedData::embedded(), fixed);
        let (release, stub_r2) = add_device_rules(&board, &map, &mut rules);
        let regs = Rc::new(RefCell::new(RegisterFile::new(table, learn, rules)));
        map.map_mmio(Box::new(SharedRegs(Rc::clone(&regs))))?;
        for w in &board.memory_windows {
            map.bus_mut().add_mapped(Box::new(emu_bus::Ram::new(w.size, w.fill)), Addr::new(w.base))?;
        }
        let wild_allowed = second_slot_probe(image, board.identify.descriptor_offset as usize);
        for a in &wild_allowed {
            map.allow_wild(Addr::new(*a), "stage 2 second-slot probe");
        }
        let shared = Rc::new(Shared::new());
        let board = Rc::new(board);
        let cpu = reset_core(&shared, &regs, &board);
        let mut machine = Self {
            cpu,
            map,
            regs,
            shared,
            dma: dma_state,
            dma_guard,
            eeprom: None,
            scenario: None,
            events: None,
            seqs: std::rc::Rc::default(),
            signal_rows: std::collections::BTreeMap::new(),
            key: std::rc::Rc::default(),
            obs: Observers::default(),
            irq: None,
            bridge: crate::shared::Bridge::default(),
            wild_allowed,
            board,
            pm_link: None,
            dell_pm: None,
            jitter: None,
            pm_note: None,
            timer: None,
            release,
            stub_r2,
        };
        machine.attach_default_pm_peer(image);
        Ok(machine)
    }
}
