//! The monitor with both processors, from mains on: the application boots, starts the 8051, goes to standby, is held by
//! the 8051 and starts again on a wake. The EEPROM and the shared registers survive an application restart; its
//! registers and DRAM do not [I].

use super::inputs::{Inputs, Link};
use super::{DellPm, DellPmConfig, Input, code_images};
use crate::board::{DELL_ID, embedded};
use crate::events::Schedule;
use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_core::EmuResult;
use emu_devices::eeprom::I2cEeprom;
use std::cell::Cell;
use std::rc::Rc;

/// The `bt.j` to itself that ends the application's standby routine.
pub const STANDBY_SPIN: u32 = 0x21_13BC;
/// Application instructions per step (one default tick).
const CHUNK: u64 = 2000;

/// What the application processor is doing.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ApState {
    /// Executing.
    Running,
    /// In the loop at the end of the standby routine.
    Halted,
    /// Held by the 8051 [I].
    Held,
    /// Stopped with an emulator error.
    Stopped(String),
}

/// A front button as the 8051 sees it. Which register input gives which key byte was measured against the program in
/// the model (register 0x442 bits and the two ladder ADCs, low and middle level).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Button {
    /// Power (key byte 0x01).
    Power,
    /// Button 1 (0x20).
    One,
    /// Button 2 (0x04).
    Two,
    /// Button 3 (0x08).
    Three,
    /// Menu (0x10).
    Menu,
    /// Exit (0x02).
    Exit,
}

/// Both processors.
pub struct DellSystem {
    flash: Vec<u8>,
    /// The application machine; replaced at each application start.
    pub machine: Machine,
    /// The application processor's state.
    pub ap: ApState,
    /// Application starts since mains on (1 after [`DellSystem::power_on`]).
    pub boots: u32,
    /// Time since mains on, in steps of 2000 instructions (about 1 ms each by both programs' own counts).
    pub now: u64,
    /// 8051 instructions per step while the application is halted or held.
    pub pm_per_step: u64,
    /// Whether the application has a source on its port `dp1` (Mini `DisplayPort`); `None` until the first [`DellSystem::source`].
    source: Option<bool>,
    pub(super) inputs: Inputs,
    /// Arrivals at the application's main loop since its last start.
    passes: Rc<Cell<u64>>,
    learn: bool,
    releases_seen: u32,
}

fn build(flash: &[u8], eeprom: Option<&[u8]>, learn: bool) -> EmuResult<(Machine, Rc<Cell<u64>>)> {
    let board = embedded(DELL_ID)?;
    let table = board.load_table()?;
    let mut m = Machine::with_board(flash, table, learn, board)?;
    m.attach_eeprom(match eeprom {
        Some(data) => I2cEeprom::with_image(data)?,
        None => I2cEeprom::default(),
    });
    m.cpu.traps.bus_error = true;
    m.cpu.traps.alignment = true;
    m.cpu.traps.illegal = true;
    let passes = Rc::new(Cell::new(0));
    let (main, counter) = (m.main_loop()?, Rc::clone(&passes));
    m.cpu.add_hook(
        main,
        Box::new(move |_, _| {
            counter.set(counter.get() + 1);
            Ok(HookAction::Run)
        }),
    );
    Ok((m, passes))
}

impl DellSystem {
    /// Mains on. `eeprom` `None` is an erased EEPROM; `learn` lets registers outside the strict table read 0.
    ///
    /// # Errors
    /// An image the machine or the 8051 refuses.
    pub fn power_on(flash: Vec<u8>, eeprom: Option<&[u8]>, config: DellPmConfig, learn: bool) -> EmuResult<Self> {
        code_images(&flash)?;
        let (mut machine, passes) = build(&flash, eeprom, learn)?;
        machine.attach_dell_pm(DellPm::new(&flash, config)?)?;
        let pm_per_step = CHUNK / u64::from(config.ap_per_pm.max(1));
        Ok(Self {
            flash,
            machine,
            ap: ApState::Running,
            boots: 1,
            now: 0,
            learn,
            releases_seen: 0,
            source: None,
            inputs: Inputs::default(),
            passes,
            pm_per_step,
        })
    }

    /// The 8051.
    ///
    /// # Panics
    /// Never: the system always has one.
    #[must_use]
    #[allow(clippy::expect_used)]
    pub fn pm(&self) -> &DellPm {
        self.machine.dell_pm().expect("attached at power on")
    }

    /// Presses (and holds) a button. Buttons on different inputs can be held together.
    pub fn press(&self, button: Button) {
        let pm = self.pm();
        let low = |bit: u8| pm.set(0x442, pm.get(0x442) & !(1 << bit));
        let ladder = |at: u16, level: u16| {
            let [l, h] = level.to_le_bytes();
            pm.set(at, l);
            pm.set(at + 1, h);
        };
        match button {
            Button::Power => low(2),
            Button::One => low(3),
            Button::Two => ladder(0x3A22, 0),
            Button::Exit => ladder(0x3A22, 0x120),
            Button::Three => ladder(0x3A20, 0),
            Button::Menu => ladder(0x3A20, 0x120),
        }
    }

    /// Releases every button.
    pub fn release(&self) {
        self.pm().release_keys();
    }

    /// Connects a sending source on Mini `DisplayPort` (the board's port `dp1`), or removes it:
    /// [`DellSystem::connect`] with [`Link::Video`] or [`Link::Unplugged`].
    ///
    /// # Errors
    /// A board without the events.
    pub fn source(&mut self, plugged: bool) -> EmuResult<()> {
        self.connect(Input::MiniDisplayPort, if plugged { Link::Video } else { Link::Unplugged })
    }

    /// The application's side of the Mini `DisplayPort` source (the board's `source_plug_dp1` events). It stays across
    /// application starts.
    pub(super) fn application_source(&mut self, plugged: bool) -> EmuResult<()> {
        self.source = Some(plugged);
        let event = if plugged { "source_plug_dp1" } else { "source_unplug_dp1" };
        let text = format!(r#"{{"schema":"emu.events/1","events":[{{"at":{{"ticks":1}},"event":"{event}"}}]}}"#);
        let board = self.machine.board();
        let schedule = Schedule::parse(&text, &board.id, &board.events)?;
        self.machine.attach_events(&schedule)
    }

    /// One step: up to 2000 application instructions with the 8051's share of the time, then the hand-overs.
    ///
    /// # Errors
    /// An application start that cannot be built.
    pub fn step(&mut self) -> EmuResult<()> {
        self.now += 1;
        if let Some(pm) = self.machine.dell_pm() {
            self.inputs.drive(pm);
        }
        if self.ap == ApState::Running
            && let Err(e) = self.machine.step(CHUNK)
        {
            self.ap = ApState::Stopped(e.to_string());
        }
        let running = self.ap == ApState::Running;
        let Some(pm) = self.machine.dell_pm_mut() else { return Ok(()) };
        if !running {
            pm.take_reset(0);
            pm.run(self.pm_per_step);
        }
        let (held, releases) = (pm.holds_application(), pm.releases());
        if releases != self.releases_seen {
            self.releases_seen = releases;
            return self.restart_application();
        }
        if held {
            self.ap = ApState::Held;
        } else if self.ap == ApState::Running && self.machine.cpu.pc == STANDBY_SPIN {
            self.ap = ApState::Halted;
        }
        Ok(())
    }

    /// Runs `steps` steps.
    ///
    /// # Errors
    /// As [`DellSystem::step`].
    pub fn run(&mut self, steps: u64) -> EmuResult<()> {
        (0..steps).try_for_each(|_| self.step())
    }

    /// Steps until `done` says so, at most `limit` steps. Returns whether it did.
    ///
    /// # Errors
    /// As [`DellSystem::step`].
    pub fn run_to(&mut self, limit: u64, mut done: impl FnMut(&Self) -> bool) -> EmuResult<bool> {
        for _ in 0..limit {
            if done(self) {
                return Ok(true);
            }
            self.step()?;
        }
        Ok(done(self))
    }

    /// Whether the application has reached its main loop since its last start.
    #[must_use]
    pub fn at_main_loop(&self) -> bool {
        self.passes.get() > 0
    }

    /// Arrivals at the application's main loop since its last start.
    #[must_use]
    pub fn passes(&self) -> u64 {
        self.passes.get()
    }

    fn restart_application(&mut self) -> EmuResult<()> {
        let eeprom = self.machine.eeprom_data();
        let Some(mut pm) = self.machine.dell_pm.take() else { return Ok(()) };
        (self.machine, self.passes) = build(&self.flash, eeprom.as_deref(), self.learn)?;
        pm.rebase();
        self.machine.attach_dell_pm(pm)?;
        self.ap = ApState::Running;
        self.boots += 1;
        if self.source == Some(true) {
            self.application_source(true)?;
        }
        Ok(())
    }
}
