//! The Dell scenarios: cold boot with a `DisplayPort` source, a menu walk, DDC get and set, unplug to standby, the power
//! key. Each runs under one [`Change`]; the first error ends the sequence and is part of the observation.

use crate::obs::Obs;
use crate::perturb::{Change, Eeprom};
use anyhow::{Context, Result};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{Board, DdcHost, EffectsConfig, Machine, ScratchFlash, Session, Settings, embedded, settings_store};
use emu_session::Capture;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering::SeqCst};

pub(crate) const MAIN: u32 = 0x26_4BC1;

pub(crate) struct World {
    pub image: Vec<u8>,
    pub store: Vec<u8>,
    pub repo: PathBuf,
    pub scratch: ScratchFlash,
    /// Instructions a boot may take: generous for the baseline, then twice what the baseline needed.
    pub boot_limit: AtomicU64,
    pub learn: bool,
}

impl World {
    pub(crate) fn new(repo: &Path) -> Result<Self> {
        let path = repo.join("firmware-library/UP2718Q-full-1.bin");
        let image = emu_core::dump::read(&path).with_context(|| path.display().to_string())?;
        let scratch = ScratchFlash::new(&image)?;
        let seed = Machine::from_flash(&image)?;
        let store = settings_store(seed, &Settings::default())?;
        Ok(Self { image, store, repo: repo.to_owned(), scratch, boot_limit: AtomicU64::new(900_000_000), learn: false })
    }

    pub(crate) fn board() -> Result<Board> {
        Ok(embedded("dell-up2718q")?)
    }

    fn eeprom(&self, which: Eeprom) -> Result<Option<I2cEeprom>> {
        Ok(match which {
            Eeprom::Initialised => Some(I2cEeprom::with_image(&self.store)?),
            Eeprom::Erased => Some(I2cEeprom::default()),
            Eeprom::Zero => Some(I2cEeprom::with_image(&vec![0; self.store.len()])?),
            Eeprom::Absent => None,
        })
    }

    pub(crate) fn machine(&self, image: &[u8], change: &Change) -> Result<Machine> {
        let mut board = Self::board()?;
        change.board(&mut board);
        let table = board.load_table()?;
        let mut m = Machine::with_board(image, table, self.learn, board)?;
        if let Some(e) = self.eeprom(change.eeprom())? {
            m.attach_eeprom(e);
        }
        change.machine(&mut m);
        Ok(m)
    }
}

struct Run {
    m: Machine,
    s: Session,
    capture: Capture,
    arrivals: usize,
}

fn byte(m: &Machine, at: u32, n: usize) -> String {
    m.read_memory(at, n)
        .map_or_else(|e| e.to_string(), |b| b.iter().fold(String::new(), |s, x| s + &format!("{x:02x}")))
}

impl Run {
    /// UI state, page, focus, the OSD picture, and whether the standby routine was reached since the last look (the
    /// number of arrivals depends on timing and is not compared).
    fn snap(&mut self, world: &World, o: &mut Obs, label: &str) {
        let map = self.capture.map();
        let (page_var, focus_word) = map.map_or((None, None), |m| (m.page_var, m.focus_word));
        let read = |m: &Machine, a: Option<u32>, n| a.map_or_else(String::new, |a| byte(m, a, n));
        let ui = byte(&self.m, 0x46_e088, 1);
        let (page, focus) = (read(&self.m, page_var, 4), read(&self.m, focus_word, 2));
        let u = u32::from_str_radix(&ui, 16).ok();
        let pic = self.capture.picture(&world.image, (0, u, None), 0, None);
        let pic = pic.map_or_else(|e| format!("{e:?}"), |p| p.digest.chars().take(16).collect());
        o.note(&format!("{label}.ui"), format!("ui={ui} page={page} focus={focus}"));
        o.note(&format!("{label}.picture"), pic);
        let arrivals = self.s.standby_calls().len();
        let new = arrivals > std::mem::replace(&mut self.arrivals, arrivals);
        o.note(&format!("{label}.standby"), format!("entered={new} req={}", byte(&self.m, 0x46_bae0, 4)));
    }

    /// `Session::run` with a ceiling on instructions: with ticks not delivered, it would never return.
    fn wait(&mut self, ticks: u32) -> Result<()> {
        let until = self.s.elapsed(&mut self.m)?.wrapping_add(ticks);
        let most = self.m.cpu.icount + u64::from(ticks) * 8000 + 100_000_000;
        while self.s.elapsed(&mut self.m)? < until {
            anyhow::ensure!(self.m.cpu.icount < most, "virtual time does not advance");
            self.s.pass(&mut self.m)?;
        }
        Ok(())
    }

    fn tap(&mut self, key: u32) -> Result<()> {
        self.s.set_key(key);
        self.wait(250)?;
        self.s.set_key(0);
        self.wait(500)
    }
}

fn steps(world: &World, r: &mut Run, o: &mut Obs, change: &Change) -> Result<()> {
    r.m.post_event("source_plug_dp1")?;
    change.plugged(&mut r.m);
    r.wait(10_000)?;
    r.snap(world, o, "settled");
    // ok = menu button, down = button 3, back = exit (emu-keys).
    for (i, key) in [0x10, 0x10, 0x08, 0x10, 0x02, 0x02, 0x02].into_iter().enumerate() {
        r.tap(key)?;
        r.snap(world, o, &format!("key{i}"));
    }
    for (name, code, value) in [("get", 0x10, None), ("set", 0x10, Some(40)), ("get2", 0x10, None)] {
        let mut host = DdcHost::new(&mut r.m, &[]);
        let reply = match value {
            Some(v) => host.set_vcp(code, v, 0)?,
            None => host.get_vcp(code, 0)?,
        };
        o.note(&format!("ddc.{name}"), format!("{} {:02x?}", reply.ended, reply.reply));
        r.wait(if value.is_some() { 6000 } else { 100 })?;
    }
    r.m.post_event("source_unplug_dp1")?;
    r.wait(22_000)?;
    r.snap(world, o, "unplug");
    r.m.post_event("source_plug_dp1")?;
    change.plugged(&mut r.m);
    r.wait(10_000)?;
    r.snap(world, o, "replug");
    r.tap(0x01)?;
    r.wait(2000)?;
    r.snap(world, o, "power");
    Ok(())
}

/// The stock image from reset through every scenario.
pub(crate) fn stock(world: &World, change: &Change, log: Option<&mut dyn FnMut(&Machine)>) -> Result<Obs> {
    let mut o = Obs::default();
    let mut m = world.machine(&world.image, change)?;
    m.start_effects(&EffectsConfig { devices: change.eeprom() != Eeprom::Absent, ..EffectsConfig::default() })?;
    if log.is_some() {
        m.set_register_log(true);
    }
    match m.run_until(&[MAIN], world.boot_limit.load(SeqCst)) {
        Ok(_) => o.note("boot.result", "main loop"),
        Err(e) => o.note("boot.result", e.to_string()),
    }
    o.boot_icount = m.cpu.icount;
    if o.state.last().is_some_and(|s| s.1 == "main loop") {
        match Capture::install(&mut m).map_err(|e| anyhow::anyhow!("{e:?}"))? {
            Some(capture) => {
                let s = Session::attach(&mut m, true)?;
                let mut run = Run { m, s, capture, arrivals: 0 };
                match steps(world, &mut run, &mut o, change) {
                    Ok(()) => o.note("app.result", "ran"),
                    Err(e) => o.note("app.result", e.to_string()),
                }
                m = run.m;
            }
            None => o.note("app.result", "no OSD map"),
        }
    }
    o.note("quirks", m.quirk_log().join(";"));
    // Without the instruction number, which is timing.
    let writes: Vec<String> = m
        .release_writes()
        .iter()
        .map(|w| format!("{w}").split(", instruction").next().unwrap_or("").to_owned())
        .collect();
    o.note("release", writes.join(";"));
    o.icount = m.cpu.icount;
    if let Some(e) = m.effects_json() {
        o.effects(&e);
    }
    if let Some(f) = log {
        f(&m);
    }
    Ok(o)
}
