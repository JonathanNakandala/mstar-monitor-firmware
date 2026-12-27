//! The flash side: the fail-safe loader image with a healthy module boots, loads it, survives the trial and power
//! cycles; and a stale-CRC image stays in stage 2 (the control the first-flash safety argument rests on).

use crate::obs::Obs;
use crate::perturb::Change;
use crate::scenario::{MAIN, World};
use anyhow::{Context, Result};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{DdcHost, EffectsConfig, Machine};
use serde_json::Value;
use std::sync::atomic::Ordering::SeqCst;

const PREFIX_AT: u32 = 0x3_0080;
const STATE: u32 = 0x0053_24F0;
const RECORD: usize = 0x1_FF00;
const CRC_PASSED: u32 = 0x0100_28E8;
const PASS: u64 = 40_000_000;

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).filter_map(|i| s.get(2 * i..2 * i + 2).and_then(|b| u8::from_str_radix(b, 16).ok())).collect()
}

pub(crate) struct Images {
    good: Vec<u8>,
    stale: Vec<u8>,
}

impl Images {
    pub(crate) fn new(world: &World) -> Result<Self> {
        let read = |p: &str| emu_core::dump::read(world.repo.join(p)).with_context(|| p.to_owned());
        let manifest: Value = serde_json::from_slice(&read("fwtool/patches/safe_loader.json")?)?;
        let mut out = world.scratch.clone();
        for p in manifest.get("patches").and_then(Value::as_array).context("patches")? {
            let at = PREFIX_AT + u32::try_from(p["offset"].as_u64().context("offset")?)?;
            out.put(at, &unhex(p["replacement"].as_str().context("replacement")?))?;
        }
        let mut stale = out.clone();
        out.stamp_boot_crc()?;
        let area = u32::try_from(manifest.get("module_area").and_then(Value::as_u64).context("module_area")?)?;
        let module = read("firmware/loader/out/healthy.module").context("run firmware/loader/build_test_modules.py")?;
        out.place_high(area, &module)?;
        stale.place_high(area, &module)?;
        Ok(Self { good: out.image().to_vec(), stale: stale.image().to_vec() })
    }
}

fn power_on(world: &World, images: &Images, eeprom: Option<&[u8]>, change: &Change) -> Result<Machine> {
    let mut m = world.machine(&images.good, change)?;
    if let Some(e) = eeprom {
        m.attach_eeprom(I2cEeprom::with_image(e)?);
    }
    m.cpu.traps.bus_error = true;
    m.cpu.traps.alignment = true;
    m.cpu.traps.illegal = true;
    Ok(m)
}

fn word(m: &Machine, at: u32) -> u32 {
    m.read_memory(at, 4).ok().and_then(|b| <[u8; 4]>::try_from(b).ok()).map_or(u32::MAX, u32::from_le_bytes)
}

fn session(m: &mut Machine, boot: u64) -> Result<()> {
    m.run_until(&[MAIN], boot)?;
    let passes = |m: &mut Machine, n| (0..n).try_for_each(|_| m.run_until(&[MAIN], PASS).map(|_| ()));
    passes(m, 1)?;
    m.advance(30_000)?;
    passes(m, 3)?;
    m.advance(60_000)?;
    passes(m, 5)?;
    Ok(())
}

/// Whether each image gets past the stage 2 CRC compare: `(good, stale)`.
pub(crate) fn crc_verdicts(world: &World, images: &Images, change: &Change) -> Result<(String, String)> {
    let verdict = |image: &[u8]| -> Result<String> {
        let mut m = world.machine(image, change)?;
        Ok(match m.run_until(&[CRC_PASSED], 1_000_000) {
            Ok(_) => "passed".to_owned(),
            Err(emu_core::EmuError::CrcLoop(_)) => "CRC loop".to_owned(),
            Err(e) => e.to_string(),
        })
    };
    Ok((verdict(&images.good)?, verdict(&images.stale)?))
}

/// Two power-ons with the EEPROM carried over, then the stale-CRC control.
pub(crate) fn run(
    world: &World,
    images: &Images,
    change: &Change,
    log: Option<&mut dyn FnMut(&Machine)>,
) -> Result<Obs> {
    let mut o = Obs::default();
    let mut carried: Option<Vec<u8>> = None;
    let mut log = log;
    for n in 0..2 {
        let mut m = power_on(world, images, carried.as_deref(), change)?;
        if n == 0 {
            m.start_effects(&EffectsConfig { devices: m.eeprom_data().is_some(), ..EffectsConfig::default() })?;
            if log.is_some() {
                m.set_register_log(true);
            }
        }
        let ran = session(&mut m, world.boot_limit.load(SeqCst));
        let failed = ran.is_err();
        o.note(&format!("loader{n}.result"), ran.map_or_else(|e| e.to_string(), |()| "ran".to_owned()));
        o.note(
            &format!("loader{n}.phase"),
            format!("phase={} calls>0={}", word(&m, STATE + 4), word(&m, STATE + 8) > 0),
        );
        let data = m.eeprom_data();
        let record = data.as_deref().and_then(|d| d.get(RECORD..RECORD + 6));
        o.note(&format!("loader{n}.record"), format!("{record:02x?}"));
        let ddc = DdcHost::new(&mut m, &[]).get_vcp(0x10, 0).map(|r| format!("{} {:02x?}", r.ended, r.reply));
        o.note(&format!("loader{n}.ddc"), ddc.unwrap_or_else(|e| e.to_string()));
        if n == 0 {
            if let Some(e) = m.effects_json() {
                o.effects(&e);
            }
            o.icount = m.cpu.icount;
            if let Some(f) = log.take() {
                f(&m);
            }
        }
        carried = data;
        if failed {
            break;
        }
    }
    let control = crc_verdicts(world, images, change)?.1;
    o.note("stale_crc.result", control);
    Ok(o)
}
