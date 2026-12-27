//! Serving an EDID to a host through the emulator's own models (S5): a `DisplayPort` port through the `SoC` EDID SRAM
//! write window (`emu-devices` `edid_sram`, programmed the way the firmware programs it, read back block by block), an HDMI
//! port through the 24C02-class EEPROM part over the I2C bus model. Nothing here touches a device; the bytes are the
//! synthetic ones a source file or an `edid_change` presents. `emu run --source` uses this same code.

use emu_devices::ddc_eeprom::{ADDRESS, Eeprom24c02, SIZE};
use emu_devices::edid_sram::{BLOCK, CTRL, DATA, EdidSram, OFFSET, SELECT, STROBE, select_of};
use emu_devices::hdmi_edid::{HDR, HdmiEdid};
use emu_devices::i2c_bus::I2cBus;

/// The number at the end of a port name (`dp1` is 1, `hdmi2` is 2), 0 without one.
fn number(port: &str) -> u8 {
    port.trim_start_matches(|c: char| c.is_ascii_alphabetic()).parse().unwrap_or(0)
}

/// The model that serves a port: `"SoC EDID SRAM"` for `DisplayPort`, `"HDMI EEPROM part"` for HDMI.
#[must_use]
pub fn model_of(port: &str) -> &'static str {
    if port.starts_with("hdmi") { "HDMI EEPROM part over the I2C bus model" } else { "SoC EDID SRAM window" }
}

fn through_sram(port: &str, edid: &[u8], blocks: &[u8]) -> Result<Vec<u8>, String> {
    let mut sram = EdidSram::new();
    for (b, chunk) in (0u8..).zip(edid.chunks(BLOCK)) {
        sram.write(SELECT, select_of(number(port), b));
        for (i, byte) in (0u8..).zip(chunk) {
            sram.write(OFFSET, i);
            sram.write(DATA, *byte);
            sram.write(CTRL, STROBE);
        }
    }
    let mut out = Vec::new();
    for b in blocks {
        let block = sram.block(select_of(number(port), *b));
        out.extend_from_slice(&block.ok_or_else(|| format!("port {port}: the EDID has no block {b}"))?);
    }
    Ok(out)
}

fn through_bus(port: &str, edid: &[u8], blocks: &[u8]) -> Result<Vec<u8>, String> {
    let pads = HdmiEdid::new();
    let eeprom = pads.part(usize::from(number(port).saturating_sub(1)), HDR);
    let mut image = [0xFFu8; SIZE];
    image.iter_mut().zip(edid).for_each(|(d, s)| *d = *s);
    *eeprom.borrow_mut() = Eeprom24c02::with_image(image);
    let mut bus = I2cBus::new();
    bus.attach(Box::new(eeprom.borrow().clone()));
    let fault = |_| "the bus model faulted".to_owned();
    let mut out = Vec::new();
    for b in blocks {
        if usize::from(*b) * BLOCK >= SIZE {
            return Err(format!(
                "port {port}: block {b} is beyond the 256 byte part (the E-DDC segment pointer is not modelled)"
            ));
        }
        bus.start();
        bus.write(ADDRESS << 1).map_err(fault)?;
        bus.write(b * 128).map_err(fault)?;
        bus.start();
        bus.write(ADDRESS << 1 | 1).map_err(fault)?;
        for _ in 0..BLOCK {
            out.push(bus.read().map_err(fault)?);
        }
        bus.stop();
    }
    Ok(out)
}

/// The bytes of `blocks` of `edid` as a host reads them from `port` (`DisplayPort`: the SRAM window; HDMI: the EEPROM part).
///
/// # Errors
/// A block the EDID does not have, or (HDMI) beyond the 256 byte part.
pub fn serve(port: &str, edid: &[u8], blocks: &[u8]) -> Result<Vec<u8>, String> {
    if port.starts_with("hdmi") { through_bus(port, edid, blocks) } else { through_sram(port, edid, blocks) }
}
