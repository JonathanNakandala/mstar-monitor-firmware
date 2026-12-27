//! Exploration helpers for the HDMI scenarios: one row on its own, and its firmware state over time. `#[ignore]`d; run in release with the env vars of each test.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code,
    clippy::many_single_char_names,
    clippy::too_many_lines,
    clippy::default_trait_access,
    clippy::semicolon_if_nothing_returned
)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_bus::StrictTable;
use emu_devices::scenario::{Options, Scenario};
use emu_machine::{Session, registers_path};
use emu_testkit::skip_unless;
use hdmi_support::{Input, SOURCE_AT, boot, describe, machine, observe, run};

/// One row on its own (a fast loop for finding what the firmware reads): `HDMI_ROW=hdmi_1080p60_rgb HDMI_TICKS=3000`,
/// optional `HDMI_REARM=50`, `HDMI_RX=1`. Prints the observation, the served log and the owned bytes nobody read.
#[test]
#[ignore = "boots 68 million instructions twice; run in release with HDMI_ROW set"]
fn explore_one_row() {
    let Ok(row) = std::env::var("HDMI_ROW") else { return };
    let num = |k: &str, d: u32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let a = boot(&image, None);
    let rx = num("HDMI_RX", 0);
    let mut e = a.eeprom.clone();
    e[SOURCE_AT] = (rx + 1) as u8;
    let b = boot(&image, Some(&e));
    let rearm = num("HDMI_REARM", 0);
    let opts = Options {
        rx,
        rearm_ticks: (rearm > 0).then_some(rearm),
        rearm_events: num("HDMI_EVENTS", 0) == 1,
        ..Options::default()
    };
    let ids = [row.as_str()];
    let o = run(&image, &b, true, &Input::Rows(&ids, opts), &row, num("HDMI_TICKS", 3000));
    eprintln!("{}{}", describe(&o), o.served_log);
    for (a, name) in &o.never_read {
        eprintln!("never read {a:#010x} {name}");
    }
}

/// As `explore_one_row`, sampling the firmware state every `HDMI_STEP` ticks (default 250).
#[test]
#[ignore = "boots 68 million instructions twice; run in release with HDMI_ROW set"]
fn timeline_of_one_row() {
    let Ok(row) = std::env::var("HDMI_ROW") else { return };
    let num = |k: &str, d: u32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let a = boot(&image, None);
    let rx = num("HDMI_RX", 0);
    let mut e = a.eeprom.clone();
    e[SOURCE_AT] = (rx + 1) as u8;
    let b = boot(&image, Some(&e));
    let rearm = num("HDMI_REARM", 0);
    let opts = Options {
        rx,
        rearm_ticks: (rearm > 0).then_some(rearm),
        rearm_events: num("HDMI_EVENTS", 0) == 1,
        ..Options::default()
    };
    let ids = [row.as_str()];
    let table = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    let mut m = machine(&image, true, &b.eeprom);
    m.restore(&b.snapshot).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    m.attach_scenario(Scenario::from_embedded(&ids, &opts).unwrap());
    // Function entries (index labels, run-time address = label + 0x3800) counted per step: HDMI_HITS=230338,230025,...
    let hits: Vec<(u32, std::rc::Rc<std::cell::Cell<u32>>)> = std::env::var("HDMI_HITS")
        .unwrap_or_default()
        .split(',')
        .filter_map(|h| u32::from_str_radix(h.trim(), 16).ok())
        .map(|label| (label, std::rc::Rc::new(std::cell::Cell::new(0))))
        .collect();
    for (label, count) in &hits {
        let count = std::rc::Rc::clone(count);
        m.cpu.add_hook(
            label + 0x3800,
            Box::new(move |_, _| {
                count.set(count.get() + 1);
                Ok(emu_aeon_exec::HookAction::Run)
            }),
        );
    }
    let step = num("HDMI_STEP", 250);
    for n in 1..=num("HDMI_TICKS", 3000) / step {
        session.run(&mut m, step).unwrap();
        let o = observe(&mut m, &row, n * step, session.passes, None, &table);
        let eeprom = m.eeprom_data().unwrap()[SOURCE_AT];
        eprintln!(
            "t={:5} ui={:#04x} port={} states={:?} flags2={:#x} src={} served={}",
            n * step,
            o.ui,
            o.window_port & 0xFF,
            o.record_state,
            o.record_flags[2],
            eeprom,
            o.served
        );
        let rec = m.read_memory(0x48_82DC + 0x7C * rx, 0x7C).unwrap();
        eprintln!(
            "  hdmi record rx{rx}: kind={} rate={} enabled={} mask+24={:#x} +2b={} +4b={} +41={} +3c={}",
            rec[0],
            rec[4],
            rec[0x18],
            u32::from_le_bytes([rec[0x24], rec[0x25], rec[0x26], rec[0x27]]),
            rec[0x2b],
            rec[0x4b],
            rec[0x41],
            rec[0x3c]
        );
        if !hits.is_empty() {
            let line: Vec<String> = hits.iter().map(|(l, c)| format!("{l:x}:{}", c.replace(0))).collect();
            eprintln!("  hits {}", line.join(" "));
        }
    }
}
