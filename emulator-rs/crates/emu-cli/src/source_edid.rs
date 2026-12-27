//! `emu source edid`: print and validate an EDID (S5): a synthetic preset or a file. Counts, checksum status, the timings
//! it declares and the CTA-861 blocks a source cares about; never a manufacturer id, product code, serial or name.

use crate::errors::usage;
use crate::load::read_file;
use crate::source_serve::{model_of, serve};
use emu_source::{build_edid, inspect, preset, preset_names};
use std::path::Path;

/// Prints the report for a preset or a raw EDID file; an invalid EDID is a usage error (exit 2) after the report.
pub fn run(preset_name: Option<&str>, file: Option<&Path>, port: Option<&str>, blocks: &[u8]) -> anyhow::Result<()> {
    let (label, bytes) = match (preset_name, file) {
        (Some(name), None) => {
            let spec = preset(name).ok_or_else(|| {
                usage(format!("unknown EDID preset {name:?} (presets: {})", preset_names().join(", ")))
            })?;
            (format!("preset {name} (synthetic)"), build_edid(&spec).map_err(|e| usage(e.to_string()))?)
        }
        (None, Some(path)) => (format!("file {}", path.display()), read_file(path)?),
        _ => return Err(usage("give exactly one of --preset NAME or a FILE (a raw EDID, 128 bytes per block)")),
    };
    let info = inspect(&bytes);
    println!("{label}");
    info.lines().iter().for_each(|l| println!("  {l}"));
    if info.valid() {
        println!("  valid");
        read_back(&bytes, port, blocks)
    } else {
        Err(usage(format!("{label}: not a valid EDID (see the header, extension count and checksum lines above)")))
    }
}

/// Reads blocks back through the port's model and checks they equal the source bytes.
fn read_back(edid: &[u8], port: Option<&str>, blocks: &[u8]) -> anyhow::Result<()> {
    let Some(port) = port else { return Ok(()) };
    let all: Vec<u8> = (0..u8::try_from(edid.len() / 128).unwrap_or(0)).collect();
    let wanted = if blocks.is_empty() { &all[..] } else { blocks };
    let got = serve(port, edid, wanted)?;
    let want: Vec<u8> =
        wanted.iter().flat_map(|b| edid.chunks(128).nth(usize::from(*b)).unwrap_or(&[]).to_vec()).collect();
    if got != want {
        return Err(usage(format!("port {port}: the model served different bytes than the EDID holds")));
    }
    println!("  port {port}: {} bytes served, identical, through the {}", got.len(), model_of(port));
    Ok(())
}
