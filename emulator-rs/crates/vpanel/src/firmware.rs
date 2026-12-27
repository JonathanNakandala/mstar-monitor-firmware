//! The firmware side: the Dell UP2718Q image booted in the emulator, with its own per-vsync local-dimming routine
//! (`ld_tick` -> scheduler -> frame routine -> LED packet builder) run once per picture on injected zone statistics.
//!
//! What is stood in for in the direct mode: the scaler's statistics hardware (the per-zone average and maximum are written
//! into its DRAM buffer), the vsync interrupt (the tick flag is set and `ld_tick` is called) and HDR mode entry (the
//! firmware's `backlight_set_hdr_mode` is called directly). The closed loop (`closed`) calls none of these. Addresses
//! are listing labels.

use emu_bus::StrictTable;
use emu_devices::picture_stats::Frame;
use emu_machine::Machine;
use fald_core::Grid;
use fald_core::params::{ZONES_X, ZONES_Y};

use crate::closed::{self, Link, Loop, RUN, Signal};
use crate::patch::{self, Edit};

const BOOT_PC: u32 = 0x0026_4BC1;
const BOOT_LIMIT: u64 = 600_000_000;
const CALL_LIMIT: u64 = 50_000_000;
const LD_TICK: u32 = 0x0023_A896;
const HDR_MODE: u32 = 0x0027_A682;
const CONFIG_TO_REGISTERS: u32 = 0x002D_A300;
const RIU_READ: u32 = 0x0023_EC02;
const GET_STRENGTH: u32 = 0x0023_82EF;

/// The statistics block's DRAM buffer, through the uncached alias.
const DRAM_STATS: u32 = 0x8000_0000 + 0x0CFC_2000;
const STATS_ROW: usize = 64;
const PACKET: u32 = 0x003B_E35A;
const PACKET_MAP: u32 = 0x003B_E6EE;
const PACKET_LEN: usize = 800;
const TICK_FLAG: u32 = 0x0046_BA06;
const LEVEL_WORD: u32 = 0x003B_EA76;
const CONFIG: u32 = 0x003B_DF6C;
/// Pointers to the output curve tables.
const CURVE_TABLE: u32 = 0x003B_DF2C;
/// Pointer to the settings block, and the HDR flag byte inside it (bit 7 Smart HDR, bit 4 Vivid).
pub(crate) const SETTINGS_PTR: u32 = 0x003B_FD70;
const HDR_FLAGS_AT: u32 = 0x0C3C;
/// Updates of the driver start-up state machine.
const STARTUP_TICKS: usize = 24;

/// Register entries `ld_tick` needs that the repository table does not have (the two SPI latches).
const EXTRA_REGISTERS: &str = "  \"0xa0202010\": {\"access\":\"rw\",\"phase\":\"app\",\"assumed_zero\":true},\n  \"0xa020237c\": {\"access\":\"rw\",\"phase\":\"app\",\"assumed_zero\":true}\n}\n";
const REGISTERS: &str = include_str!("../../../data/boards/dell-up2718q/registers.json");

/// The OSD's Smart HDR choice.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// Smart HDR Normal.
    Normal,
    /// Smart HDR Vivid.
    Vivid,
}

/// What the machine holds after set-up, read back from it.
#[derive(Clone, Copy, Debug, Default)]
pub struct Settings {
    /// `2E:4A`.
    pub strength: u32,
    /// `2E:3E` after the last update (the scheduler rewrites it: 0 Normal, 8 Vivid).
    pub blend: u32,
    /// The LED level word (0xFFFF in HDR mode).
    pub level: u16,
    /// Temporal filter rise constant (config +0x34).
    pub rise: u8,
    /// Temporal filter fall constant (config +0x35).
    pub fall: u8,
}

/// One booted firmware with the backlight running.
pub struct Panel {
    machine: Machine,
    offsets: Vec<usize>,
    /// Settings read back from the machine.
    pub settings: Settings,
    closed: Option<Loop>,
    /// The statistics of the picture of the next update (closed loop).
    frame: Frame,
}

fn err<E: std::fmt::Display>(what: &str) -> impl Fn(E) -> String + '_ {
    move |e| format!("{what}: {e}")
}

fn table_text() -> String {
    let body = REGISTERS.trim_end().strip_suffix('}').unwrap_or(REGISTERS).trim_end();
    format!("{body},\n{EXTRA_REGISTERS}")
}

impl Panel {
    /// Boots `image`, applies the application `edits` to the RAM copy, enters HDR backlight mode in `mode` and runs
    /// the LED driver start-up.
    ///
    /// # Errors
    /// A wrong image, an edit whose old bytes do not match, or a firmware call that stops.
    pub fn boot(image: &[u8], edits: &[Edit], mode: Mode) -> Result<Self, String> {
        let table = StrictTable::load(&table_text()).map_err(err("register table"))?;
        let machine = Machine::with_table(image, table, false).map_err(err("image"))?;
        let mut p =
            Self { machine, offsets: Vec::new(), settings: Settings::default(), closed: None, frame: Frame::default() };
        p.machine.run_until(&[BOOT_PC], BOOT_LIMIT).map_err(err("boot"))?;
        for e in edits {
            patch::apply(&mut p.machine, e)?;
        }
        p.call(CONFIG_TO_REGISTERS, &[])?;
        p.call(HDR_MODE, &[1])?;
        let flags = p.word(SETTINGS_PTR)? + HDR_FLAGS_AT;
        let old = p.read(flags, 1)?.first().copied().unwrap_or(0);
        let vivid = if mode == Mode::Vivid { 0x10 } else { 0 };
        p.write(flags, &[(old & !0x10) | 0x80 | vivid])?;
        for _ in 0..STARTUP_TICKS {
            p.tick()?;
        }
        p.offsets = p.packet_map()?;
        p.read_settings()?;
        Ok(p)
    }

    /// Boots the closed loop: the firmware's own main loop, a source on `link`, and pictures of `first` until the
    /// firmware has entered HDR by itself (with an SDR `signal`, one picture only).
    ///
    /// # Errors
    /// A wrong image, an edit whose old bytes do not match, a firmware stop, or no HDR.
    pub fn boot_closed(
        image: &[u8],
        edits: &[Edit],
        mode: Mode,
        link: Link,
        signal: Signal,
        first: (&Grid, &Grid, Frame),
    ) -> Result<Self, String> {
        let (machine, stats) = closed::boot(image, edits)?;
        let mut p = Self { machine, offsets: Vec::new(), settings: Settings::default(), closed: None, frame: first.2 };
        p.closed = Some(Loop::attach(&mut p.machine, stats, link, signal, mode == Mode::Vivid)?);
        p.write_zones(first.0, first.1)?;
        if signal == Signal::Sdr {
            p.update(first.0, first.1)?;
        } else if let Some(l) = &mut p.closed {
            l.until_hdr(&mut p.machine, first.2)?;
        }
        Ok(p)
    }

    /// Writes one byte of the settings block in RAM: an intervention a test names, not something the firmware did.
    ///
    /// # Errors
    /// A bad settings pointer.
    pub fn poke_setting(&mut self, offset: u32, value: u8) -> Result<(), String> {
        let at = self.word(SETTINGS_PTR)? + offset;
        self.write(at, &[value])
    }

    /// The closed loop, if this panel runs one.
    #[must_use]
    pub fn closed(&self) -> Option<&Loop> {
        self.closed.as_ref()
    }

    /// The statistics the closed loop publishes with the next update (no effect in the direct mode).
    pub fn publish(&mut self, frame: Frame) {
        self.frame = frame;
    }

    /// Calls a firmware function and puts the registers back, so that a call between two passes of a running main loop
    /// does not disturb it.
    fn call(&mut self, label: u32, args: &[u32]) -> Result<u32, String> {
        let saved = (self.machine.cpu.r, self.machine.cpu.f, self.machine.cpu.pc);
        let at = label + RUN;
        let end = self.machine.call(at, args, &[], CALL_LIMIT).map_err(err("firmware call"))?;
        if end != Machine::CALL_RETURN {
            return Err(format!("firmware call {label:#x} did not return (stopped at {end:#x})"));
        }
        let result = self.machine.cpu.r[3];
        (self.machine.cpu.r, self.machine.cpu.f, self.machine.cpu.pc) = saved;
        Ok(result)
    }

    fn read(&self, at: u32, len: usize) -> Result<Vec<u8>, String> {
        self.machine.read_memory(at, len).map_err(err("read"))
    }

    fn write(&mut self, at: u32, data: &[u8]) -> Result<(), String> {
        self.machine.write_memory(at, data).map_err(err("write"))
    }

    fn word(&self, at: u32) -> Result<u32, String> {
        let b = self.read(at, 4)?;
        Ok(u32::from_le_bytes(b.try_into().map_err(|_| "short read".to_string())?))
    }

    fn tick(&mut self) -> Result<(), String> {
        self.write(TICK_FLAG, &[1])?;
        self.call(LD_TICK, &[]).map(|_| ())
    }

    fn packet_map(&self) -> Result<Vec<usize>, String> {
        let tab = self.read(PACKET_MAP, ZONES_X * ZONES_Y * 2)?;
        let offsets: Vec<usize> = tab
            .as_chunks::<2>()
            .0
            .iter()
            .map(|&[lo, hi]| ((usize::from(hi) << 4) + usize::from(lo)).wrapping_sub(0x11) * 2 + 3)
            .collect();
        if offsets.iter().any(|&o| o + 1 >= PACKET_LEN) {
            return Err("LED packet map points outside the packet (driver start-up did not finish?)".into());
        }
        Ok(offsets)
    }

    fn read_settings(&mut self) -> Result<(), String> {
        let cfg = self.read(CONFIG, 0x50)?;
        let at = |i: usize| cfg.get(i).copied().unwrap_or(0);
        let level = self.read(LEVEL_WORD, 2)?;
        self.settings = Settings {
            strength: self.call(GET_STRENGTH, &[])? & 0xFF,
            blend: self.call(RIU_READ, &[0x2E90_2F3E])? & 0x0F,
            level: u16::from_le_bytes(<[u8; 2]>::try_from(level.as_slice()).unwrap_or_default()),
            rise: at(0x34),
            fall: at(0x35),
        };
        Ok(())
    }

    /// Output curve `index` of the running firmware (2 is used in Normal, 1 in Vivid).
    ///
    /// # Errors
    /// A pointer outside memory.
    pub fn output_curve(&self, index: u32) -> Result<Vec<i64>, String> {
        let at = self.word(CURVE_TABLE + 4 * index)?;
        Ok(self.read(at, 256)?.into_iter().map(i64::from).collect())
    }

    /// Instructions executed so far.
    #[must_use]
    pub fn instructions(&self) -> u64 {
        self.machine.cpu.icount
    }

    /// One vsync: the statistics go in, the firmware's routine runs, and the duty of every zone (0..1600, from the
    /// LED packet, which carries `duty >> 4`) comes out.
    ///
    /// # Errors
    /// A firmware call that stops.
    pub fn update(&mut self, avg: &Grid, peak: &Grid) -> Result<Grid, String> {
        self.write_zones(avg, peak)?;
        let packet = if let Some(l) = &mut self.closed {
            l.picture(&mut self.machine, self.frame)?;
            l.last_frame.clone()
        } else {
            self.tick()?;
            self.read(PACKET, PACKET_LEN)?
        };
        // The map is written by the driver start-up, which in the closed loop is over once duty frames go out.
        if self.offsets.is_empty() && !packet.is_empty() {
            self.offsets = self.packet_map()?;
        }
        let byte = |o: usize| i64::from(packet.get(o).copied().unwrap_or(0));
        Ok(Grid::from_fn(ZONES_X, ZONES_Y, |x, y| {
            self.offsets.get(y * ZONES_X + x).map_or(0, |&o| (byte(o) | (byte(o + 1) << 8)) * 16)
        }))
    }

    fn write_zones(&mut self, avg: &Grid, peak: &Grid) -> Result<(), String> {
        let mut rows = vec![0_u8; ZONES_Y * STATS_ROW];
        for (y, row) in rows.chunks_mut(STATS_ROW).enumerate() {
            for x in 0..ZONES_X {
                let pair = [avg.at(x, y) as u8, peak.at(x, y) as u8];
                if let Some(d) = row.get_mut(2 * x..2 * x + 2) {
                    d.copy_from_slice(&pair);
                }
            }
        }
        self.write(DRAM_STATS, &rows)
    }

    /// Re-reads the settings (the scheduler may rewrite registers on every update).
    ///
    /// # Errors
    /// A firmware call that stops.
    pub fn refresh_settings(&mut self) -> Result<(), String> {
        self.read_settings()
    }
}
