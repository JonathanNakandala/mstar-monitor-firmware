//! Shared driver of the HDMI scenario tests: boot snapshots, running a row, observing the firmware state.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use emu_bus::{Kind, StrictTable};
use emu_core::EmuError;
use emu_devices::eeprom::I2cEeprom;
use emu_devices::inputsignal::displayport_4k60;
use emu_devices::scenario::{Options, Scenario};
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine, Session, registers_path};
use std::collections::BTreeSet;
use std::fmt::Write as _;

pub const UI_STATE: u32 = 0x46_E088;
pub const WINDOW_PORT: u32 = 0x4E_D994;
pub const PORT_RECORDS: u32 = 0x3B_EF14;
pub const SOURCE_AT: usize = 0x0C58;

pub fn word(m: &Machine, addr: u32) -> u32 {
    let b = m.read_memory(addr, 4).unwrap();
    u32::from_le_bytes([b[0], b[1], b[2], b[3]])
}

pub struct Boot {
    pub snapshot: Vec<u8>,
    pub eeprom: Vec<u8>,
}

pub fn machine(image: &[u8], learn: bool, eeprom: &[u8]) -> Machine {
    let table = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    let mut m = Machine::with_table(image, table, learn).unwrap();
    m.attach_eeprom(I2cEeprom::with_image(eeprom).unwrap());
    m
}

/// Boots to the first main-loop pass with `eeprom` (blank when `None`) and snapshots there.
pub fn boot(image: &[u8], eeprom: Option<&[u8]>) -> Boot {
    let blank = I2cEeprom::default().data().to_vec();
    // Learn mode: the boot itself touches registers the table lacks once the EEPROM is attached (0xA0261424 first).
    let mut m = machine(image, true, eeprom.unwrap_or(&blank));
    m.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    Boot { snapshot: m.snapshot(), eeprom: m.eeprom_data().unwrap() }
}

#[derive(Debug)]
pub struct Obs {
    pub label: String,
    pub ticks: u32,
    pub passes: u64,
    pub ui: u8,
    pub window_port: u32,
    pub record_state: Vec<u32>,
    pub record_flags: Vec<u32>,
    pub stopped: Option<String>,
    pub served: usize,
    pub unread: usize,
    pub never_read: Vec<(u32, String)>,
    pub unlisted: BTreeSet<(u32, bool, bool)>,
    pub served_log: String,
}

pub fn observe(
    m: &mut Machine,
    label: &str,
    ticks: u32,
    passes: u64,
    stopped: Option<String>,
    table: &StrictTable,
) -> Obs {
    let record = |p: u32, off: u32| word(m, PORT_RECORDS + 0x60 * p + off);
    let owned: BTreeSet<u32> = m.scenario().map(|s| s.borrow().owned().into_iter().collect()).unwrap_or_default();
    let unlisted = m
        .registers_used()
        .into_iter()
        .filter(|(a, (r, w))| {
            !owned.contains(a)
                && ((*r && !table.allows(*a, Kind::Read, 0)) || (*w && !table.allows(*a, Kind::Write, 0)))
        })
        .map(|(a, (r, w))| (a, r, w))
        .collect();
    Obs {
        label: label.to_owned(),
        ticks,
        passes,
        ui: m.read_memory(UI_STATE, 1).unwrap()[0],
        window_port: word(m, WINDOW_PORT),
        record_state: (0..4).map(|p| record(p, 8)).collect(),
        record_flags: (0..4).map(|p| record(p, 0x1C)).collect(),
        stopped,
        served: m.scenario_log().len(),
        unread: owned_unserved(m).len(),
        never_read: m.scenario().map(|s| s.borrow().never_read()).unwrap_or_default(),
        unlisted,
        served_log: m.scenario().map(|s| s.borrow().log().report()).unwrap_or_default(),
    }
}

pub enum Input<'a> {
    None,
    Dp4k60,
    Rows(&'a [&'a str], Options),
}

pub fn run(image: &[u8], boot: &Boot, learn: bool, input: &Input<'_>, label: &str, ticks: u32) -> Obs {
    let table = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    let mut m = machine(image, learn, &boot.eeprom);
    m.restore(&boot.snapshot).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    match input {
        Input::None => {}
        Input::Dp4k60 => m.attach_signal(&displayport_4k60()),
        Input::Rows(ids, opts) => {
            if ids.iter().any(|i| i.starts_with("dp_")) {
                m.attach_signal(&displayport_4k60());
            }
            m.attach_scenario(Scenario::from_embedded(ids, opts).unwrap());
        }
    }
    let stopped = match session.run(&mut m, ticks) {
        Ok(_) => None,
        Err(EmuError::UnknownRegister(a)) => Some(format!("UnknownRegister {a}")),
        Err(e) => Some(format!("{e}")),
    };
    let elapsed = session.elapsed(&mut m).unwrap();
    observe(&mut m, label, elapsed, session.passes, stopped, &table)
}

pub fn describe(o: &Obs) -> String {
    let mut s = format!(
        "{}: ui={:#04x} window_port={} states={:?} flags={:#x?} ticks={} passes={} served_bytes={} stop={} never_read_served={}\n",
        o.label,
        o.ui,
        o.window_port,
        o.record_state,
        o.record_flags,
        o.ticks,
        o.passes,
        o.served,
        o.stopped.as_deref().unwrap_or("none"),
        o.unread
    );
    for (a, r, w) in &o.unlisted {
        let _ = writeln!(s, "  unlisted {a:#010x} {}{}", if *r { "r" } else { "" }, if *w { "w" } else { "" });
    }
    s
}

pub fn owned_unserved(m: &Machine) -> Vec<u32> {
    let log = m.scenario_log();
    m.scenario().map(|s| s.borrow().owned().into_iter().filter(|a| !log.contains_key(a)).collect()).unwrap_or_default()
}
