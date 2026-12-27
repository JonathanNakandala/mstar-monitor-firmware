//! Capture of the hardware writes behind the KTC and GP27U OSD: every store to MMIO made while a phase of a key walk runs,
//! through a write watch (no hook changes the machine). Keys are tapped closed loop: held until the UI state, focus or
//! key-index byte changes, then released, so a menu's auto-repeat cannot move the focus twice.

use emu_machine::{BOOT_LIMIT, Board, Decision, Machine, Session, WATCH_WRITE, WatchAction, embedded};
pub use emu_osd::cell::{MMIO, Write};

/// Length of the MMIO window that is watched.
pub const MMIO_LEN: u32 = 0x0100_0000;

/// A machine at power-on for the board that the image matches. `learn` latches unknown registers instead of failing.
///
/// # Errors
/// No board, or the machine could not be built.
pub fn cold_machine(flash: &[u8], learn: bool) -> Result<Machine, String> {
    let board: Board = match Board::detect_embedded(flash).map_err(|e| e.to_string())? {
        Decision::Matched(m) => embedded(&m.board).map_err(|e| e.to_string())?,
        _ => return Err("no single board profile matches".into()),
    };
    let table = board.load_table().map_err(|e| e.to_string())?;
    Machine::with_board(flash, table, learn, board).map_err(|e| e.to_string())
}

/// A recording session.
pub struct Recorder {
    session: Option<Session>,
    observe: Vec<u32>,
}

impl Recorder {
    /// Starts watching MMIO stores on a machine at power-on. `observe` are the bytes a tap waits on.
    ///
    /// # Errors
    /// The emulator's error text.
    pub fn start(m: &mut Machine, observe: &[u32]) -> Result<Self, String> {
        m.set_watch_cap(8_000_000);
        m.add_watch(MMIO, MMIO_LEN, WATCH_WRITE, WatchAction::Log).map_err(|e| e.to_string())?;
        Ok(Self { session: None, observe: observe.to_vec() })
    }

    /// Runs to the first main-loop call and attaches the key session.
    ///
    /// # Errors
    /// The emulator's error text.
    pub fn boot(&mut self, m: &mut Machine) -> Result<(), String> {
        m.main_loop().and_then(|at| m.run_until(&[at], BOOT_LIMIT)).map_err(|e| format!("boot: {e}"))?;
        self.session = Some(Session::attach(m, true).map_err(|e| e.to_string())?);
        Ok(())
    }

    fn seen(&self, m: &Machine) -> Vec<u8> {
        self.observe.iter().map(|&a| m.read_memory(a, 1).map_or(0, |b| b[0])).collect()
    }

    /// Runs `ticks` virtual ticks.
    ///
    /// # Errors
    /// The emulator's error text.
    pub fn wait(&mut self, m: &mut Machine, ticks: u32) -> Result<(), String> {
        let s = self.session.as_mut().ok_or("not booted")?;
        s.run(m, ticks).map(drop).map_err(|e| e.to_string())
    }

    /// Presses `key` until an observed byte changes (at most `max` ticks), releases it and waits `settle` ticks.
    /// Returns true if a change was seen.
    ///
    /// # Errors
    /// The emulator's error text.
    pub fn tap(&mut self, m: &mut Machine, key: &str, max: u32, settle: u32) -> Result<bool, String> {
        let before = self.seen(m);
        m.post_event(&format!("key_press_{key}")).map_err(|e| e.to_string())?;
        let mut spent = 0;
        let mut changed = false;
        while spent < max && !changed {
            self.wait(m, 20)?;
            spent += 20;
            changed = self.seen(m) != before;
        }
        m.post_event("key_release_all").map_err(|e| e.to_string())?;
        self.wait(m, settle)?;
        Ok(changed)
    }

    /// The stores since the last call.
    pub fn take(&mut self, m: &mut Machine) -> Vec<Write> {
        let v = m.watch_hits().iter().map(Write::from).collect();
        m.clear_watch_hits();
        v
    }

    /// Detaches.
    pub fn close(&self, m: &mut Machine) {
        if let Some(s) = &self.session {
            s.close(m);
        }
    }
}
