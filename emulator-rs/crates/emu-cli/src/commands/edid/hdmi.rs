//! The HDMI view of `emu edid`: what the firmware's first-boot programmer bit-banged into the modelled
//! external DDC EEPROMs of the two HDMI ports. Offline and read-only; no serial value is printed.

use crate::errors::usage;
use emu_devices::hdmi_edid::{HDR, HdmiEdid, PBP, SDR};
use emu_machine::Machine;
use std::cell::RefCell;
use std::path::Path;
use std::rc::Rc;

/// Programs recorded in the settings EEPROM at this address (0x5E = done) [C].
const FLAG_AT: usize = 0x0D4A;

/// Attaches the pads with the gate override [A] (both cable-detect inputs read 1: a first boot with no source cable).
pub fn attach(m: &mut Machine) -> Rc<RefCell<HdmiEdid>> {
    let pads = m.attach_hdmi_edid();
    pads.borrow_mut().set_no_cable(true);
    pads
}

/// Prints one line group per part and writes `edid_hdmiN_BANK.bin` files if `out_dir` is given.
pub fn report(m: &Machine, pads: &RefCell<HdmiEdid>, out_dir: Option<&Path>) -> anyhow::Result<()> {
    let flag = m.eeprom_data().and_then(|e| e.get(FLAG_AT).copied());
    let flag = flag.map_or("no settings EEPROM".to_owned(), |f| {
        format!("{f:#04x} ({})", if f == 0x5E { "programmed" } else { "not programmed" })
    });
    let pads = pads.borrow();
    println!("HDMI EEPROMs (harness gate override [A]: no source cable): flag at EEPROM {FLAG_AT:#06x} = {flag}");
    for port in 0..2usize {
        for (bank, name) in [(HDR, "smart-hdr"), (SDR, "sdr"), (PBP, "pbp")] {
            let part = pads.part(port, bank);
            let part = part.borrow();
            let data = part.data();
            let head = format!(
                "HDMI {} {name}: {} page writes, {} refused addresses",
                port + 1,
                part.writes.len(),
                part.refused
            );
            if data.iter().all(|b| *b == 0xFF) {
                println!("{head}; erased");
                continue;
            }
            let sums: Vec<bool> =
                data.chunks(128).map(|b| b.iter().fold(0u8, |s, x| s.wrapping_add(*x)) == 0).collect();
            let header = data.starts_with(&[0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0]);
            let product = u16::from_le_bytes([data[10], data[11]]);
            println!("{head}; product {product:#06x} header {} sums {sums:?}", if header { "ok" } else { "BAD" });
            println!("  {}", super::source(m, data));
            if let Some(dir) = out_dir {
                let path = dir.join(format!("edid_hdmi{}_{name}.bin", port + 1));
                std::fs::write(&path, data).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))?;
                println!("  wrote {} (256 bytes)", path.display());
            }
        }
    }
    Ok(())
}
