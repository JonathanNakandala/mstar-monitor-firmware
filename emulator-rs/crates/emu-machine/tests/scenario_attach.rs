//! `Machine::attach_scenario` on a made-up flash image (no firmware): strict mode accepts the bytes a scenario owns, loads
//! are answered before the latch, ticks drive the timeline, the access log names what was served. Every row is `proposed`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, EmuError, Width};
use emu_devices::scenario::{Options, Scenario};
use emu_machine::{Machine, TICK_HANDLER, TICK_WORD, registers_path};

const CLK_COUNT: u32 = 0xA02E_04F0;
const CABLE: u32 = 0xA000_0904;

fn machine() -> Option<Machine> {
    registers_path()?;
    let mut image = vec![0u8; 0x0100_0000];
    image[TICK_HANDLER as usize..TICK_HANDLER as usize + 2].copy_from_slice(&[0x85, 0x29]);
    Some(Machine::from_flash(&image).unwrap())
}

fn read(m: &mut Machine, addr: u32, width: Width) -> Result<u32, EmuError> {
    m.map.read(Addr::new(addr), width)
}

#[test]
fn an_unlisted_register_stops_a_strict_run_until_a_scenario_owns_it() {
    let Some(mut m) = machine() else { return };
    assert!(matches!(read(&mut m, CLK_COUNT, Width::Half), Err(EmuError::UnknownRegister(_))));
    m.attach_scenario(Scenario::from_embedded(&["hdmi_1080p60_rgb"], &Options::default()).unwrap());
    assert_eq!(read(&mut m, CLK_COUNT, Width::Half).unwrap(), 0x0630);
    assert_eq!(read(&mut m, CABLE, Width::Byte).unwrap(), 0);
}

#[test]
fn the_log_names_the_proposed_row_and_register() {
    let Some(mut m) = machine() else { return };
    m.attach_scenario(Scenario::from_embedded(&["hdmi_1080p60_rgb"], &Options::default()).unwrap());
    read(&mut m, CLK_COUNT, Width::Half).unwrap();
    let log = m.scenario_log();
    let e = &log[&CLK_COUNT];
    assert_eq!(
        (e.origin.register.as_str(), e.origin.row.as_str(), e.status),
        ("hdmi.rx_clk_count", "hdmi_1080p60_rgb", "proposed")
    );
    assert_eq!(e.reads, 1);
}

#[test]
fn delivered_ticks_move_the_timeline_by_the_guest_tick_word() {
    let Some(mut m) = machine() else { return };
    // DRAM instead of the flash alias, with the tick handler (`bt.jr r9`) copied there and the tick word zeroed: ticks
    // are delivered by hand.
    m.map.control().set_xip(false);
    m.map.write(Addr::new(TICK_HANDLER), Width::Half, 0x2985).unwrap();
    m.map.write(Addr::new(TICK_WORD), Width::Word, 0).unwrap();
    let opts = Options { phase_ticks: vec![100, 200], ..Options::default() };
    m.attach_scenario(Scenario::from_embedded(&["hdmi_unplug_replug"], &opts).unwrap());
    m.cpu.sprs.set(SR, 3);
    assert_eq!(read(&mut m, CABLE, Width::Byte).unwrap(), 0);
    m.advance(150).unwrap();
    m.tick().unwrap();
    assert_eq!(m.interrupts(), 1);
    assert_eq!(read(&mut m, CABLE, Width::Byte).unwrap(), 1, "unplugged after 100 ticks");
    m.advance(100).unwrap();
    m.tick().unwrap();
    assert_eq!(read(&mut m, CABLE, Width::Byte).unwrap(), 0, "replugged after 200 ticks");
}

#[test]
fn a_machine_without_a_scenario_is_unchanged() {
    let Some(m) = machine() else { return };
    assert!(m.scenario().is_none());
    assert!(m.scenario_log().is_empty());
}
