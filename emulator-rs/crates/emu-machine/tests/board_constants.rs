//! Every board constant the machine used to take from the Dell is a profile field. A profile with each constant
//! moved changes the behaviour of a made-up board (nop-sled flash, no firmware needed); missing and invalid fields give
//! errors that name the field. Skipped only if `registers.json` cannot be found.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::{
    ASSERT, Board, DELAY_BUSY, DELAY_MS, FLASH_READ, MODULE_LOAD, Machine, PM_READ, STANDBY, Session, TICK_HANDLER,
    registers_path,
};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const FLASH: usize = 0x0100_0000;
/// `bt.jr r9`.
const JR_R9: [u8; 2] = [0x85, 0x29];
const BDMA: u32 = 0xA020_1200;

fn dell() -> Value {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// The Dell profile with every address-like constant moved to 0x30xxxx and the DMA and fixed reads changed.
fn moved() -> Value {
    let mut v = dell();
    v["interrupt"]["handler"] = json!("0x300000");
    v["interrupt"]["tick_word"] = json!("0x300100");
    v["interrupt"]["instructions_per_tick"] = json!(500);
    for (i, key) in ["delay_busy", "delay_ms", "assert", "flash_read", "main_loop", "standby", "pm_read", "module_load"]
        .into_iter()
        .enumerate()
    {
        v["hooks"][key] = json!(0x30_0200 + 0x100 * i as u32);
    }
    v["hooks"]["pm_key_xdata"] = json!("0x1234");
    v["dma"]["withheld"] = json!([["0x1040", "0x1080"]]);
    v["dma"]["noop_modes"] = json!(["0x2845"]);
    v["fixed_reads"]["entries"][0]["value"] = json!("0x7");
    v
}

fn machine(profile: &Value, handler: bool) -> Option<Machine> {
    registers_path()?;
    let board = Board::parse(&profile.to_string()).unwrap();
    let mut image = vec![0xABu8; FLASH];
    if handler {
        image[0x30_0000..0x30_0002].copy_from_slice(&JR_R9);
    }
    Some(Machine::from_board(&image, board).unwrap())
}

macro_rules! machine {
    ($v:expr) => {
        match machine(&$v, true) {
            Some(m) => m,
            None => return,
        }
    };
}

fn bad(v: &Value) -> String {
    Board::parse(&v.to_string()).unwrap_err().to_string()
}

#[test]
fn moved_tick_handler_word_and_period_drive_the_tick() {
    let mut m = machine!(moved());
    m.map.control().set_xip(false);
    assert_eq!(m.cpu.next_event, 500);
    m.cpu.sprs.set(SR, 3);
    m.step(600).unwrap();
    assert!(m.interrupts() >= 1, "the handler at the profile's address ran");
    m.map.write(Addr::new(0x30_0100), Width::Word, 41).unwrap();
    assert_eq!(m.now(), Ok(41), "virtual time reads the profile's tick word");
    assert!(!m.has_hook(TICK_HANDLER));
}

#[test]
fn moved_hooks_are_installed_at_the_profile_addresses_only() {
    let mut m = machine!(moved());
    for (i, dell_address) in [DELAY_BUSY, DELAY_MS, ASSERT, FLASH_READ].into_iter().enumerate() {
        assert!(m.has_hook(0x30_0200 + 0x100 * i as u32), "hook {i} at the profile address");
        assert!(!m.has_hook(dell_address), "hook {i} is not at the Dell address");
    }
    assert_eq!(m.main_loop(), Ok(0x30_0600));
    m.map.control().set_xip(false);
    m.map.write(Addr::new(0x30_0100), Width::Word, 0).unwrap();
    let session = Session::attach(&mut m, true).unwrap();
    assert!(m.has_hook(0x30_0700) && m.has_hook(0x30_0800) && m.has_hook(0x30_0900));
    assert!(![STANDBY, PM_READ, MODULE_LOAD].into_iter().any(|a| m.has_hook(a)));
    session.close(&mut m);
    assert!(!m.has_hook(0x30_0700) && !m.has_hook(0x30_0800) && !m.has_hook(0x30_0900));
}

#[test]
fn an_absent_address_installs_nothing_and_names_the_field() {
    let mut v = moved();
    for key in ["main_loop", "standby", "pm_read", "pm_key_xdata", "module_load", "flash_read"] {
        v["hooks"][key] = Value::Null;
    }
    let mut m = machine!(v);
    assert!(m.main_loop().unwrap_err().to_string().contains("$.hooks.main_loop"));
    m.map.control().set_xip(false);
    m.map.write(Addr::new(0x30_0100), Width::Word, 0).unwrap();
    Session::attach(&mut m, true).unwrap();
    assert!(!m.has_hook(0x30_0700) && !m.has_hook(0x30_0900));
}

fn start_copy(m: &mut Machine, mode: u32, (source, destination, length): (u32, u32, u32)) {
    let write = |m: &mut Machine, offset: u32, value: u32| {
        m.map.write(Addr::new(BDMA + offset), Width::Half, value & 0xFFFF).unwrap();
        m.map.write(Addr::new(BDMA + offset + 4), Width::Half, value >> 16).unwrap();
    };
    write(m, 0x10, source);
    write(m, 0x18, destination);
    write(m, 0x20, length);
    m.map.write(Addr::new(BDMA + 8), Width::Half, mode).unwrap();
    m.map.write(Addr::new(BDMA), Width::Half, 1).unwrap();
    m.map.control().set_xip(false);
}

#[test]
fn moved_withheld_range_zeroes_exactly_that_range() {
    let mut m = machine!(moved());
    start_copy(&mut m, 0x4045, (0x1000, 0x20_0000, 0x100));
    let out = m.read_memory(0x20_0000, 0x100).unwrap();
    assert!(out[..0x40].iter().all(|b| *b == 0xAB) && out[0x80..].iter().all(|b| *b == 0xAB));
    assert!(out[0x40..0x80].iter().all(|b| *b == 0), "the profile's range is zeroed");
    assert_eq!(m.dma_log()[0], (0, 0x1040, 0x20_0000, 0x40));
    let mut dell = machine!(dell());
    start_copy(&mut dell, 0x4045, (0x1000, 0x20_0000, 0x100));
    assert!(dell.read_memory(0x20_0000, 0x100).unwrap().iter().all(|b| *b == 0xAB), "Dell range is elsewhere");
}

#[test]
fn a_noop_mode_of_the_profile_moves_nothing_and_an_unlisted_mode_is_refused() {
    let mut m = machine!(moved());
    m.map.control().set_xip(false);
    let before = m.read_memory(0x20_0000, 0x100).unwrap();
    start_copy(&mut m, 0x2845, (0x1000, 0x20_0000, 0x100));
    assert_eq!(m.dma_log(), vec![(3, 0x1000, 0x20_0000, 0x100)]);
    assert_eq!(m.read_memory(0x20_0000, 0x100).unwrap(), before, "a no-op mode moves nothing");
    assert!(before.iter().all(|b| *b != 0xAB));
    let mut dell = machine!(dell());
    let r = dell.map.write(Addr::new(BDMA + 8), Width::Half, 0x2845);
    assert!(r.is_ok());
    dell.map.write(Addr::new(BDMA), Width::Half, 1).expect_err("0x2845 is not a Dell mode");
}

#[test]
fn a_fixed_read_value_comes_from_the_profile() {
    let mut m = machine!(moved());
    assert_eq!(m.map.read(Addr::new(0xA000_5844), Width::Word), Ok(7));
    let mut stock = machine!(dell());
    assert_eq!(stock.map.read(Addr::new(0xA000_5844), Width::Word), Ok(1));
}

#[test]
fn missing_and_invalid_fields_name_the_field() {
    let mut v = dell();
    v["hooks"]["pm_read"] = json!("0x2112e6");
    v["hooks"]["pm_key_xdata"] = Value::Null;
    assert!(bad(&v).contains("$.hooks.pm_read"), "pm_read needs pm_key_xdata");
    let mut v = dell();
    v["hooks"]["standby"] = json!("not a number");
    assert!(bad(&v).contains("$.hooks.standby"));
    let mut v = dell();
    v["hooks"]["module_loud"] = json!(1);
    assert!(bad(&v).contains("module_loud"));
    for (group, key) in [("interrupt", "sr_mask"), ("interrupt", "budget"), ("boot", "reset"), ("hooks", "status")] {
        let mut v = dell();
        v[group].as_object_mut().unwrap().remove(key);
        assert!(bad(&v).contains(&format!("{key:?}")) || bad(&v).contains(key), "{group}.{key}");
    }
    let mut v = dell();
    v["interrupt"]["instructions_per_tick"] = json!(0);
    assert!(bad(&v).contains("$.interrupt"));
    let mut v = dell();
    v["dma"]["noop_modes"] = json!(["zz"]);
    assert!(bad(&v).contains("$.dma.noop_modes"));
    let mut v = dell();
    v["fixed_reads"]["entries"][0]["value"] = json!("x");
    assert!(bad(&v).contains("$.fixed_reads"));
}

#[test]
fn a_profile_without_the_new_keys_still_loads_as_the_dell_without_session_hooks() {
    let mut v = dell();
    for key in ["standby", "pm_read", "pm_key_xdata", "module_load"] {
        v["hooks"].as_object_mut().unwrap().remove(key);
    }
    let b = Board::parse(&v.to_string()).unwrap();
    assert_eq!((b.hooks.standby, b.hooks.pm_read, b.hooks.pm_key_xdata, b.hooks.module_load), (None, None, None, None));
    assert_eq!(b.hooks.main_loop, Some(0x26_4BC1));
}
