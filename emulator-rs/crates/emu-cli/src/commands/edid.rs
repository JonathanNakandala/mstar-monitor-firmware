//! `emu edid`: boot the Dell application with the `SoC` EDID SRAM write window attached and print which EDID block pair
//! the firmware handed to each `DisplayPort` receiver. Offline and read-only: nothing is sent anywhere, no
//! EDID is edited, serial values are not printed.

mod hdmi;

use crate::cli::EdidArgs;
use crate::errors::usage;
use crate::{exec, load};
use emu_devices::edid_sram::{BLOCK, select_of};
use emu_machine::{DELL_ID, EDID_DEFAULT_IDS};

/// Runs the command.
pub fn run(a: &EdidArgs) -> anyhow::Result<u8> {
    let mut m = load::machine(&a.image)?;
    if m.board().id != DELL_ID {
        return Err(usage(format!("emu edid models the Dell UP2718Q only (board {})", m.board().id)));
    }
    let sram = m.attach_edid_sram();
    let pads = a.hdmi.then(|| hdmi::attach(&mut m));
    m.main_loop().and_then(|at| m.run_until(&[at], a.limit)).map_err(|e| exec::stop(&m, e))?;
    let sram = sram.borrow();
    if let Some(pads) = &pads {
        hdmi::report(&m, pads, a.out_dir.as_deref())?;
    }
    println!("EDID SRAM: {} strobes, {} overwrites, blocks {:02x?}", sram.strobes, sram.overwrites, sram.selects());
    let mut seen = 0;
    for port in 0..8u8 {
        let Some(edid) = sram.edid(select_of(port, 0), 2) else { continue };
        seen += 1;
        let sums: Vec<bool> = edid.chunks(BLOCK).map(|b| b.iter().fold(0u8, |s, x| s.wrapping_add(*x)) == 0).collect();
        let header = edid.starts_with(&[0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0]);
        let product = edid.iter().skip(10).take(2).rev().fold(0u16, |acc, b| acc << 8 | u16::from(*b));
        println!(
            "receiver {port}: blocks {:#04x}-{:#04x} product {:#06x} header {} sums {sums:?}",
            select_of(port, 0),
            select_of(port, 1),
            product,
            if header { "ok" } else { "BAD" },
        );
        println!("  {}", source(&m, &edid));
        if let Some(dir) = &a.out_dir {
            let path = dir.join(format!("edid_receiver{port}.bin"));
            std::fs::write(&path, &edid).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))?;
            println!("  wrote {} (256 bytes)", path.display());
        }
    }
    if seen == 0 {
        println!(
            "no complete EDID block pair was written (is an EEPROM attached? use --eeprom-blank or --eeprom FILE)"
        );
        return Ok(1);
    }
    Ok(0)
}

/// Whether the pair is a built-in default (up to the run-time patched fields) or something else (a stored copy).
fn source(m: &emu_machine::Machine, edid: &[u8]) -> String {
    let patched = |i: usize| matches!(i, 0x0c..=0x11 | 0x4d..=0x59 | 0x7f | 0xff);
    for id in EDID_DEFAULT_IDS {
        let Some(default) = m.edid_default(id) else { continue };
        let diff: Vec<usize> =
            (0..).zip(default.iter().zip(edid)).filter(|(_, (a, b))| a != b).map(|(i, _)| i).collect();
        if diff.iter().all(|i| patched(*i)) {
            return format!("= built-in default id {id:#04x}, {} run-time patched byte(s)", diff.len());
        }
    }
    "is not a built-in default (a stored copy from the settings EEPROM, or an unknown source)".into()
}
