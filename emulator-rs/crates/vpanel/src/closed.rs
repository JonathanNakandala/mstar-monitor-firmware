//! The closed loop: the booted firmware runs its own main loop while a modelled HDR source is plugged in. It reads the
//! HDR `InfoFrame`, enters HDR by itself and runs local dimming from its vsync interrupt. The harness does three things
//! per picture, as the hardware would: it publishes the picture statistics, raises the vsync interrupt and lets 1/60 s
//! of virtual time pass. The output is what goes out on the LED driver's SPI wire. No firmware function is called.
//!
//! One call is made before the loop starts: the DMA buffer getter, because the DMA engine needs the buffer's address
//! and nothing in the firmware writes it to a register. Addresses are run-time addresses unless marked as labels.

use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

use emu_aeon_exec::HookAction;
use emu_devices::ldm_dma::{LdmDma, LdmDmaPort};
use emu_devices::mspi::{Mspi, MspiPort, SharedWire, Wire};
use emu_devices::picture_stats::{Frame, PictureStats, PictureStatsPort, Shared};
use emu_machine::events::Schedule;
use emu_machine::{BOOT_LIMIT, Machine, Phase, Session, embedded};

use crate::firmware::SETTINGS_PTR;
use crate::patch::{self, Edit};

/// Label -> run-time address.
pub const RUN: u32 = 0x3800;
const DMA_BUFFER_GETTER: u32 = 0x0023_DE19;
const CALL_LIMIT: u64 = 50_000_000;
/// The XC interrupt whose status bit 4 runs `ld_tick`.
const XC_IRQ: u32 = 0x77;
const BOARD: &str = "dell-up2718q";
/// Settings bytes 0xC3B/0xC3C: bit 15 of the word Smart HDR, bit 12 Vivid.
const HDR_FLAGS_AT: u32 = 0x0C3C;
/// 1 while the firmware holds HDR.
pub const HDR_STATE: u32 = 0x0047_3650;
/// The parsed EOTF (2 PQ, 3 HLG).
pub const HDR_EOTF: u32 = 0x0047_3657;
/// Bytes of one duty frame on the wire.
pub const FRAME_LEN: usize = 794;
/// Most pictures the source may take to bring the firmware into HDR (30 s).
const HDR_LIMIT: u64 = 1800;

/// The functions counted, by label address.
pub const COUNTED: [(&str, u32); 10] = [
    ("xc_isr", 0x24_19D1),
    ("ld_tick", 0x23_A896),
    ("ld_scheduler", 0x23_A729),
    ("backlight_set_hdr_mode", 0x27_A682),
    ("hdr_enter_or_leave", 0x2B_2A65),
    ("adaptive_picture_frame_task", 0x24_DDA1),
    ("statistics_peak_step_or_dbk_frame_step", 0x24_D1A7),
    ("main_loop_dimming_tick", 0x27_B01F),
    ("dynamic_dimming_manager", 0x2D_7B28),
    ("dynamic_dimming_step", 0x2D_7387),
];

/// The cable the source is on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Link {
    /// HDMI 1.
    Hdmi,
    /// `DisplayPort`.
    Dp,
}

/// What the source signals.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Signal {
    /// HDR10 (PQ) with static metadata.
    Hdr10,
    /// No HDR metadata.
    Sdr,
}

/// The `emu.source/1` document for one plugged source.
#[must_use]
pub fn source_document(link: Link, signal: Signal) -> String {
    let (kind, port, extra) = match link {
        Link::Hdmi => ("hdmi", "hdmi1", r#","format":"ycbcr420","depth":10"#),
        Link::Dp => ("dp", "dp1", ""),
    };
    let hdr = match signal {
        Signal::Hdr10 => r#","hdr":"hdr10","colorimetry":"bt2020""#,
        Signal::Sdr => "",
    };
    format!(
        r#"{{"schema":"emu.source/1","board":"{BOARD}","devices":{{"d":{{"kind":"pc","link":"{kind}"}}}},"ports":{{"{port}":"d"}},"signals":{{"s":{{"timing":"cta:97"{extra}{hdr}}}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#
    )
}

type Counts = Rc<RefCell<BTreeMap<u32, u64>>>;

/// The parts around the machine.
pub struct Loop {
    session: Session,
    stats: Shared,
    wire: SharedWire,
    counts: Counts,
    /// Pictures presented since the source was plugged.
    pub pictures: u64,
    /// Duty frames seen on the wire.
    pub wire_frames: u64,
    /// The last duty frame.
    pub last_frame: Vec<u8>,
}

fn err<E: std::fmt::Display>(what: &str) -> impl Fn(E) -> String + '_ {
    move |e| format!("{what}: {e}")
}

/// Boots `image` to the first pass of the main loop, with the statistics block in place from the first instruction (its
/// local-dimming registers are written during the boot). `edits` go into the application as soon as it is in RAM, before
/// it starts, so a change that acts during the boot (a table copied to registers) acts here too.
///
/// # Errors
/// A wrong image or a boot that stops.
pub fn boot(image: &[u8], edits: &[Edit]) -> Result<(Machine, Shared), String> {
    let board = embedded(BOARD).map_err(err("board"))?;
    let mut m = Machine::from_board(image, board).map_err(err("image"))?;
    let stats: Shared = Rc::new(RefCell::new(PictureStats::default()));
    m.add_port(Box::new(PictureStatsPort(Rc::clone(&stats))));
    m.run_to_phase(Phase::App).map_err(err("boot"))?;
    for e in edits {
        patch::apply(&mut m, e)?;
    }
    let at = m.main_loop().map_err(err("main loop"))?;
    m.run_until(&[at], BOOT_LIMIT).map_err(err("boot"))?;
    Ok((m, stats))
}

fn smart_hdr(m: &mut Machine, vivid: bool) -> Result<(), String> {
    let base = m.read_memory(SETTINGS_PTR, 4).map_err(err("settings"))?;
    let at = u32::from_le_bytes(base.try_into().map_err(|_| "short read")?) + HDR_FLAGS_AT;
    let old = m.read_memory(at, 1).map_err(err("settings"))?.first().copied().unwrap_or(0);
    let value = (old & !0x10) | 0x80 | if vivid { 0x10 } else { 0 };
    m.write_memory(at, &[value]).map_err(err("settings"))
}

impl Loop {
    /// Attaches the hardware models to a booted machine, sets the Smart HDR choice in the settings block and plugs the
    /// source.
    ///
    /// # Errors
    /// A source the board cannot take, or the getter not returning.
    pub fn attach(m: &mut Machine, stats: Shared, link: Link, signal: Signal, vivid: bool) -> Result<Self, String> {
        let saved = (m.cpu.r, m.cpu.f, m.cpu.pc);
        let end = m.call(DMA_BUFFER_GETTER, &[], &[], CALL_LIMIT).map_err(err("DMA buffer getter"))?;
        if end != Machine::CALL_RETURN {
            return Err("the DMA buffer getter did not return".into());
        }
        let buffer = m.cpu.r[3];
        (m.cpu.r, m.cpu.f, m.cpu.pc) = saved;

        let wire = Wire::shared();
        let ldm = Rc::new(RefCell::new(LdmDma::new(Rc::clone(&wire))));
        ldm.borrow_mut().attach(m.map.dram(), buffer);
        m.add_port(Box::new(LdmDmaPort(ldm)));
        m.add_port(Box::new(MspiPort(Rc::new(RefCell::new(Mspi::new(Rc::clone(&wire)))))));

        let counts: Counts = Rc::default();
        for (_, label) in COUNTED {
            let counts = Rc::clone(&counts);
            m.cpu.add_hook(
                label + RUN,
                Box::new(move |_, _| {
                    *counts.borrow_mut().entry(label).or_insert(0) += 1;
                    Ok(HookAction::Run)
                }),
            );
        }

        let session = Session::attach(m, true).map_err(err("session"))?;
        m.enable_irq_controller();
        smart_hdr(m, vivid)?;
        let file = emu_source::SourceFile::parse(&source_document(link, signal)).map_err(err("source"))?;
        let map = emu_source::embedded_map(BOARD).map_err(err("source map"))?.ok_or("no source map")?;
        let lowered = emu_source::lower_events(&file, &map).map_err(err("source"))?;
        let b = m.board();
        let schedule = Schedule::parse(&lowered.events_json(&map.board), &b.id, &b.events).map_err(err("events"))?;
        m.attach_events(&schedule).map_err(err("events"))?;
        Ok(Self { session, stats, wire, counts, pictures: 0, wire_frames: 0, last_frame: Vec::new() })
    }

    /// One 60 Hz period: the statistics of the picture, one vsync, then 1/60 s of the firmware's own execution.
    ///
    /// # Errors
    /// The firmware stops, or enters the standby routine.
    pub fn picture(&mut self, m: &mut Machine, frame: Frame) -> Result<(), String> {
        {
            let mut s = self.stats.borrow_mut();
            s.publish(frame);
            s.vsync();
        }
        m.raise_irq(XC_IRQ).map_err(err("vsync"))?;
        // 16 or 17 ms from here (a main-loop pass is not cut short, so the time can end a little later).
        let ticks = (self.pictures + 1) * 1000 / 60 - self.pictures * 1000 / 60;
        self.pictures += 1;
        self.session.run(m, u32::try_from(ticks).map_err(err("time"))?).map_err(err("run"))?;
        m.lower_irq(XC_IRQ).map_err(err("vsync"))?;
        let frames = std::mem::take(&mut self.wire.borrow_mut().frames);
        for f in frames {
            if f.bytes.len() == FRAME_LEN {
                self.wire_frames += 1;
                self.last_frame = f.bytes;
            }
        }
        Ok(())
    }

    /// Presents `frame` until the firmware holds HDR.
    ///
    /// # Errors
    /// As [`Loop::picture`], or no HDR after 30 s.
    pub fn until_hdr(&mut self, m: &mut Machine, frame: Frame) -> Result<u64, String> {
        while m.read_memory(HDR_STATE, 1).map_err(err("state"))? != [1] {
            if self.pictures >= HDR_LIMIT {
                return Err("the firmware did not enter HDR".into());
            }
            self.picture(m, frame)?;
        }
        Ok(self.pictures)
    }

    /// The statistics model.
    #[must_use]
    pub fn stats(&self) -> &Shared {
        &self.stats
    }

    /// Times each of [`COUNTED`] was entered since the source was plugged.
    #[must_use]
    pub fn counts(&self) -> Vec<(&'static str, u64)> {
        let c = self.counts.borrow();
        COUNTED.iter().map(|&(name, label)| (name, c.get(&label).copied().unwrap_or(0))).collect()
    }

    /// The count of one of [`COUNTED`].
    #[must_use]
    pub fn count(&self, name: &str) -> u64 {
        self.counts().into_iter().find(|&(n, _)| n == name).map_or(0, |(_, c)| c)
    }
}
