//! What the reference emulator did (documented registers of the main-menu path, the DDC wire model and
//! the strict-mode runs). The seven fast tests need only `registers.json` and the goldens of
//! the reference emulator's `export_accuracy_goldens`; the three `#[ignore]`d ones need the flash dump (and the reference emulator's
//! `patched_diff.json`) and skip without them.
//! `cargo test --release -p emu-machine --test ddc_accuracy -- --include-ignored --nocapture`
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::float_cmp,
    clippy::format_push_string
)]

mod common;

use common::{patched_image, stock_image};
use emu_bus::{DocumentedData, Kind, RegisterFile, StrictTable};
use emu_core::EmuError;
use emu_devices::ddcwire::{WireConfig, WireEngine, WireMode, repeat_passes_checksum, repeat_rate};
use emu_devices::inputsignal::displayport_4k60;
use emu_machine::cache::{self, BootTarget};
use emu_machine::{MAIN_LOOP, Session, registers_path};
use emu_testkit::skip_unless;
use serde_json::Value;
use std::cell::RefCell;
use std::rc::Rc;

fn goldens() -> Value {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/accuracy_goldens.json");
    let g: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    g
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        out.push_str(&format!("{b:02x}"));
        out
    })
}

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

/// Python `Bus(table=RegisterTable.load())`: the strict table alone, no boot rules.
fn strict_bus() -> Option<RegisterFile> {
    Some(RegisterFile::new(StrictTable::load_file(&registers_path()?).unwrap(), false, Vec::new()))
}

fn hex_key(address: u32) -> String {
    format!("{address:#x}")
}

// -- fast ---------------------------------------------------------------------------------------------------------

#[test]
fn menu_window_registers_are_documented_and_strict() {
    let g = goldens();
    let mut bus = skip_unless!(strict_bus());
    let reads = &g["bus"]["reads"];
    for (address, size) in [(0xA020_3810_u32, 2), (0xA020_3815, 1)] {
        let want = reads[format!("{}/{size}", hex_key(address))].as_u64().unwrap();
        assert_eq!(u64::from(bus.read_at(address, size).unwrap()), want);
        assert_eq!(want, 0);
    }
    bus.write_at(0xA020_38CC, 2, 0x1234).unwrap();
    let after_write = reads["0xa02038d0/1 after write 0xa02038cc"].as_u64().unwrap();
    assert_eq!(u64::from(bus.read_at(0xA020_38D0, 1).unwrap()), after_write); // the masked write reads it first
    bus.write_at(0xA020_38D0, 1, 3).unwrap();
    assert_eq!(u64::from(bus.read_at(0xA020_38D0, 1).unwrap()), reads["0xa02038d0/1 after write 3"].as_u64().unwrap());
    // write-only: a read still stops
    let docs = DocumentedData::embedded();
    let allows = |kind| docs.ranges.iter().any(|d| d.allows(0xA020_38CC, kind, 0));
    assert_eq!(allows(Kind::Write), g["bus"]["lookup_w"].as_bool().unwrap());
    assert_eq!(allows(Kind::Read), g["bus"]["lookup_r"].as_bool().unwrap());
    assert!(g["bus"]["write_only_read_raises"].as_bool().unwrap());
    assert!(matches!(bus.read_at(0xA020_38CC, 2), Err(EmuError::UnknownRegister(_))));
}

#[test]
fn service_routine_status_registers_are_documented() {
    let g = goldens();
    let mut bus = skip_unless!(strict_bus());
    for (address, size) in [(0xA000_7DD4_u32, 1), (0xA000_7D8C, 2)] {
        let want = g["bus"]["status"][format!("{}/{size}", hex_key(address))].as_u64().unwrap();
        assert_eq!(u64::from(bus.read_at(address, size).unwrap()), want);
        assert_eq!(want, 0);
    }
}

#[test]
fn preloaded_reply_never_repeats_whatever_the_latency() {
    let g = goldens();
    let reply: Vec<u8> = (1..=32).collect();
    for latency in [0.0, 20.0, 1000.0] {
        let config = WireConfig {
            mode: WireMode::Preloaded,
            byte_time_us: 22.5,
            latency_us: latency,
            jitter_us: latency,
            ..WireConfig::default()
        };
        assert_eq!(repeat_rate(config, &reply, 200), 0.0, "latency {latency}");
        assert_eq!(g["wire"]["preloaded_rates"][format!("{latency:?}")].as_f64().unwrap(), 0.0);
    }
}

#[test]
fn a_long_reply_refill_can_be_late_but_only_past_the_first_block() {
    let g = goldens();
    let reply: Vec<u8> = (1..=100).collect();
    let late = WireEngine::new(WireConfig { latency_us: 1000.0, byte_time_us: 22.5, ..WireConfig::default() })
        .transmit(&reply, None);
    assert_eq!(late[..64], reply[..64]);
    assert_ne!(late, reply);
    assert_eq!(hex(&late), g["wire"]["long_late_hex"].as_str().unwrap()); // jitter 0: identical to Python
    let on_time = WireEngine::new(WireConfig { latency_us: 0.0, ..WireConfig::default() }).transmit(&reply, None);
    assert_eq!(on_time == reply, g["wire"]["long_on_time_equals_reply"].as_bool().unwrap());
    assert_eq!(on_time, reply);
}

#[test]
fn byte_fed_rate_is_set_by_the_latency_not_by_the_firmware() {
    let g = goldens();
    let reply: Vec<u8> = (1..=32).collect();
    let config = |byte_time_us| WireConfig {
        mode: WireMode::ByteFed,
        byte_time_us,
        latency_us: 22.5,
        jitter_us: 22.5,
        ..WireConfig::default()
    };
    let (slow, fast) = (repeat_rate(config(22.5), &reply, 400), repeat_rate(config(90.0), &reply, 400));
    assert!(slow > 0.5, "half the delays exceed the byte time: {slow}"); // as Python
    assert_eq!(fast, 0.0, "the same CPU at 100 kHz never is late");
    // Python's Mersenne Twister is not reproduced: the same rates only statistically
    assert!((slow - g["wire"]["byte_fed_rate_400khz"].as_f64().unwrap()).abs() < 0.05);
    assert_eq!(g["wire"]["byte_fed_rate_100khz"].as_f64().unwrap(), 0.0);
}

#[test]
fn stale_window_after_a_shorter_reply() {
    let g = goldens();
    let mut engine = WireEngine::new(WireConfig::default());
    engine.transmit(&(1..=20).collect::<Vec<u8>>(), None);
    let out = engine.transmit(&[0xAA; 5], Some(10));
    let mut want = vec![0xAA; 5];
    want.extend(6..=10);
    assert_eq!(out, want);
    assert_eq!(hex(&out), g["wire"]["stale_hex"].as_str().unwrap());
}

#[test]
fn repeated_byte_passes_the_checksum_only_if_it_equals_the_checksum() {
    let g = goldens();
    let seed = 0x50_u8;
    let data = unhex(g["wire"]["checksum"]["data"].as_str().unwrap());
    assert_eq!(data, [0x88, 0x02, 0x00, 0x10, 0x00, 0x00, 0x64, 0x00, 0x4B]);
    let check = data.iter().fold(seed, |c, b| c ^ b);
    let golden = g["wire"]["checksum"]["passes"].as_array().unwrap();
    for (k, want) in golden.iter().enumerate() {
        let got = repeat_passes_checksum(seed, &data, k).unwrap();
        assert_eq!(got, data[k] == check, "index {k}");
        assert_eq!(got, want.as_bool().unwrap(), "index {k} against Python");
    }
    assert_eq!(golden.len(), data.len());
    // a message whose checksum equals one of its bytes passes when that byte repeats
    let data2 = [1_u8, 2, 3];
    let c2 = seed ^ 1 ^ 2 ^ 3;
    let pos = data2.iter().position(|b| *b == c2);
    assert!(pos.is_none_or(|i| repeat_passes_checksum(seed, &data2, i) == Some(true)));
    let golden2 = g["wire"]["checksum2"]["passes"].as_array().unwrap();
    for (k, want) in golden2.iter().enumerate() {
        assert_eq!(repeat_passes_checksum(seed, &data2, k).unwrap(), want.as_bool().unwrap());
    }
}

// -- the runs (flash dump) ----------------------------------------------------------------------------------------

/// Overwrites `image` with the golden's byte runs `[offset, hex]`.
fn apply_runs(image: &mut [u8], runs: &Value) {
    for run in runs.as_array().unwrap() {
        let bytes = unhex(run[1].as_str().unwrap());
        let at = usize::try_from(run[0].as_u64().unwrap()).unwrap();
        image[at..at + bytes.len()].copy_from_slice(&bytes);
    }
}

fn patched() -> Option<Vec<u8>> {
    patched_image(&stock_image()?)
}

#[test]
#[ignore = "needs the flash dump; boots the application"]
#[allow(clippy::too_many_lines)] // one scripted run
fn strict_menu_path_with_signal_runs_to_the_end() {
    const PATH: [(&str, u32); 7] = [
        ("main-loop handler", 0x25_A608),
        ("key scan", 0x26_66EF),
        ("window key lookup", 0x28_4958),
        ("lock filter", 0x25_9C5D),
        ("key down", 0x28_4A73),
        ("key code map", 0x28_4BE2),
        ("message pump", 0x28_4B2C),
    ];
    let g = goldens();
    let base = skip_unless!(patched());
    let mut image = base.clone();
    apply_runs(&mut image, &g["menu"]["module_diff"]); // the patched image with the noop module installed
    let mut m = cache::booted(&base, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap(); // strict register table
    m.set_flash(&image).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    m.attach_signal(&displayport_4k60());
    let seen: Rc<RefCell<Vec<(usize, u32)>>> = Rc::default();
    for (n, (_, address)) in PATH.iter().enumerate() {
        let seen = Rc::clone(&seen);
        m.cpu.add_hook(
            *address,
            Box::new(move |c, _| {
                seen.borrow_mut().push((n, c.r[3]));
                Ok(emu_aeon_exec::HookAction::Run)
            }),
        );
    }
    session.run(&mut m, 2000).unwrap();
    let keys = [("menu", 0x10), ("menu", 0x10), ("button 2", 0x04), ("exit", 0x02)];
    let golden = g["menu"]["presses"].as_array().unwrap();
    assert_eq!(golden.len(), keys.len());
    for ((name, key), want) in keys.iter().zip(golden) {
        seen.borrow_mut().clear();
        session.set_key(*key);
        let mut ended = session.run(&mut m, 300); // no UnknownRegister anywhere: the run returns Ok
        session.set_key(0);
        if ended.is_ok() {
            ended = session.run(&mut m, 3000);
        }
        assert!(ended.is_ok(), "{name}: {ended:?}");
        let mut ran: Vec<&str> = Vec::new();
        for (n, _) in seen.borrow().iter() {
            if !ran.contains(&PATH[*n].0) {
                ran.push(PATH[*n].0);
            }
        }
        let mut indexes: Vec<u32> =
            seen.borrow().iter().filter(|(n, _)| PATH[*n].0 == "key code map").map(|p| p.1).collect();
        indexes.sort_unstable();
        indexes.dedup();
        let ui = m.read_memory(0x46_E088, 1).unwrap()[0];
        eprintln!("menu {name}: ui={ui:#x} ran={ran:?} indexes={indexes:?}");
        assert_eq!(want["button"].as_str().unwrap(), *name);
        assert_eq!(want["ended"].as_str().unwrap(), "time");
        assert_eq!(u64::from(ui), want["ui_state"].as_u64().unwrap(), "{name}: UI state");
        let want_ran: Vec<&str> = want["ran"].as_array().unwrap().iter().map(|v| v.as_str().unwrap()).collect();
        assert_eq!(ran, want_ran, "{name}: functions entered");
        let want_idx: Vec<u32> = want["key_indexes"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| u32::try_from(v.as_u64().unwrap()).unwrap())
            .collect();
        assert_eq!(indexes, want_idx, "{name}: key indexes");
    }
    // the run ended in "time" four times; the first press opens the window (0x12), the last returns to 0x10
    assert_eq!(golden[0]["ui_state"], 0x12);
    assert_eq!(golden[3]["ui_state"], 0x10);
}

#[test]
#[ignore = "needs the flash dump; boots the stock image"]
fn stock_image_boots_to_the_main_loop_in_strict_mode() {
    let stock = skip_unless!(stock_image());
    let m = cache::booted(&stock, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap(); // Python: outcome.result == "main-loop"
    assert_eq!(m.cpu.pc, MAIN_LOOP);
}
