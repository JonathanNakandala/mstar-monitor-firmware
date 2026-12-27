//! Board profiles: validation of every shipped profile, Dell parity with the former constants, auto-detection on
//! synthetic and library images, the robustness of the parser, and the 27GL850 boot through the profile.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::XcLatch;
use emu_bus::rules::{FixedRead, RegisterRule, RuleCtx};
use emu_devices::bdma::{SECURITY_END, SECURITY_START};
use emu_machine::*;
use emu_testkit::repo_file;

fn all() -> Vec<Board> {
    embedded_ids().into_iter().map(|id| embedded(id).unwrap()).collect()
}

fn dell_text() -> String {
    std::fs::read_to_string(repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap()).unwrap()
}

#[test]
fn every_shipped_profile_validates_and_has_unique_ids() {
    let boards = all();
    assert!(boards.len() >= 2);
    let mut ids: Vec<&str> = boards.iter().map(|b| b.id.as_str()).collect();
    ids.sort_unstable();
    ids.dedup();
    assert_eq!(ids.len(), boards.len());
    for b in &boards {
        for group in ["identify", "flash", "registers", "boot", "interrupt", "hooks", "dma", "fixed_reads"] {
            assert!(b.status(group).is_some(), "{}: no status for {group}", b.id);
        }
        for d in &b.devices {
            assert!(b.status(&format!("device:{}", d.id)).is_some());
        }
        assert!(b.load_table().is_ok(), "{}: register table", b.id);
        assert_eq!(b.flash.size, 0x0100_0000);
    }
}

#[test]
fn files_on_disk_equal_the_embedded_ones() {
    for b in all() {
        let path = repo_file(&format!("emulator-rs/data/boards/{}.json", b.id)).unwrap();
        let file = Board::load_file(&path).unwrap();
        assert_eq!(format!("{:?}", file.boot), format!("{:?}", b.boot));
        assert_eq!(file.fixed_reads, b.fixed_reads);
    }
}

#[test]
fn the_dell_profile_is_the_former_constants() {
    let b = Board::dell().unwrap();
    assert_eq!(b.boot.reset, 0x100);
    assert_eq!((b.boot.stage2, b.boot.prefix, b.boot.app_entry), (Some(STAGE2), Some(PREFIX_ENTRY), Some(APP_ENTRY)));
    let i = b.interrupt;
    assert_eq!((i.handler, i.tick_word), (Some(TICK_HANDLER), Some(TICK_WORD)));
    assert_eq!(
        (i.sr_mask, i.instructions_per_tick, i.return_address, i.budget),
        (SR_TICK_ENABLE, INSTRUCTIONS_PER_TICK, RETURN_FROM_INTERRUPT, TICK_BUDGET)
    );
    let h = &b.hooks;
    assert_eq!(h.delay_busy, Some(DELAY_BUSY));
    assert_eq!(
        (h.delay_ms, h.assert_trap, h.flash_read, h.main_loop),
        (Some(DELAY_MS), Some(ASSERT), Some(FLASH_READ), Some(MAIN_LOOP))
    );
    assert_eq!(
        (h.standby, h.pm_read, h.pm_key_xdata, h.module_load),
        (Some(STANDBY), Some(PM_READ), Some(KEY_XDATA), Some(MODULE_LOAD))
    );
    assert_eq!(b.dma.withheld, vec![(SECURITY_START, SECURITY_END)]);
    assert!(b.dma.noop_modes.is_empty());
    assert_eq!(b.identify.descriptor_offset as usize, DESCRIPTOR);
    let latch = XcLatch::new();
    let cx = RuleCtx { latch: &latch, phase: "app" };
    let mut stock = FixedRead::boot();
    assert_eq!(stock.special().len(), b.fixed_reads.len());
    for (addr, value) in &b.fixed_reads {
        assert_eq!(stock.read(*addr, 4, &cx), Ok(Some(*value)), "{addr:#x}");
    }
}

#[test]
fn the_default_constructors_are_the_dell_board() {
    let Some(stock) = emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin").unwrap_or_default()).ok()
    else {
        return;
    };
    let mut a = Machine::from_flash(&stock).unwrap();
    let mut b = Machine::from_board(&stock, Board::dell().unwrap()).unwrap();
    a.step(3_000_000).unwrap();
    b.step(3_000_000).unwrap();
    assert_eq!(digest(&a.state_fields_with(false, true)), digest(&b.state_fields_with(false, true)));
    assert_eq!(b.board().id, DELL_ID);
}

fn synthetic(board: &Board, len: usize) -> Vec<u8> {
    let mut image = vec![0u8; len];
    for c in &board.identify.checks {
        image[c.at as usize..c.at as usize + c.bytes.len()].copy_from_slice(&c.bytes);
    }
    image
}

#[test]
fn detection_on_synthetic_images() {
    let (dell, lg) = (embedded("dell-up2718q").unwrap(), embedded("lg-27gl850").unwrap());
    let one = |image: &[u8]| Board::detect_embedded(image).unwrap();
    assert!(matches!(one(&synthetic(&dell, 0x0100_0000)), Decision::Matched(m) if m.board == "dell-up2718q"));
    assert!(matches!(one(&synthetic(&lg, 0x20_0000)), Decision::Matched(m) if m.board == "lg-27gl850"));
    assert!(matches!(one(&synthetic(&lg, 0x0100_0000)), Decision::Matched(m) if m.board == "lg-27gl850"));
    assert!(matches!(one(&vec![0u8; 0x0100_0000]), Decision::Unknown(_)));
    assert!(matches!(one(&[]), Decision::Unknown(_)));
    assert!(matches!(one(&synthetic(&lg, 0x10_0000)), Decision::Unknown(_)), "shorter than the dump");
    let image = synthetic(&dell, 0x0100_0000);
    assert!(matches!(detect(&image, &[dell.clone(), dell.clone()]), Decision::Ambiguous(ids) if ids.len() == 2));
    let Decision::Unknown(why) = one(&[1, 2, 3]) else { panic!() };
    assert!(why.contains("no board profile") && why.contains("application-only"));
}

#[test]
fn padding_follows_the_profile() {
    let lg = embedded("lg-27gl850").unwrap();
    let padded = lg.padded(&synthetic(&lg, 0x20_0000)).unwrap();
    assert_eq!(padded.len(), 0x0100_0000);
    assert!(padded[0x20_0000..].iter().all(|b| *b == 0xFF));
    assert!(lg.padded(&[0u8; 100]).is_none());
    let longer = lg.padded(&synthetic(&lg, 0x28_0000)).unwrap();
    assert_eq!((longer.len(), longer[0x28_0000]), (0x0100_0000, 0xFF), "any length from present up is padded");
    assert!(Board::dell().unwrap().padded(&vec![0u8; 0x20_0000]).is_none(), "the Dell dump is full size only");
    assert!(Machine::from_board(&vec![0u8; 0x20_0000], Board::dell().unwrap()).is_err());
}

#[test]
fn library_update_images_are_never_ambiguous() {
    let Some(root) = repo_file("firmware-library/mstar") else { return };
    let mut seen = 0;
    let mut stack = vec![root];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).unwrap().flatten() {
            let path = e.path();
            if path.is_dir() {
                stack.push(path);
            } else if path.to_string_lossy().contains("update-image") {
                let image = emu_core::dump::read(&path).unwrap();
                let d = Board::detect_embedded(&image).unwrap();
                assert!(!matches!(d, Decision::Ambiguous(_)), "{} -> {d:?}", path.display());
                seen += 1;
            }
        }
    }
    eprintln!(
        "{seen} library update images checked: matched or unknown, never ambiguous (board_library.rs pins which)"
    );
}

#[test]
fn the_dell_dumps_select_the_dell_profile() {
    for name in ["UP2718Q-full-1.bin", "UP2718Q-full-2.bin"] {
        let Some(path) = repo_file(&format!("firmware-library/{name}")) else { return };
        let d = Board::detect_embedded(&emu_core::dump::read(path).unwrap()).unwrap();
        assert!(matches!(d, Decision::Matched(m) if m.board == DELL_ID), "{name}");
    }
}

fn bad(text: &str) -> String {
    Board::parse(text).unwrap_err().to_string()
}

#[test]
fn malformed_profiles_are_refused_with_a_path() {
    let good = dell_text();
    assert!(Board::parse(&good).is_ok());
    assert!(bad("").contains("board profile"));
    assert!(bad("[]").contains("expected an object"));
    assert!(bad(&good.replace("emu.board/1", "emu.board/2")).contains("$.schema"));
    assert!(bad(&good.replace("\"descriptor_offset\"", "\"descriptor_ofset\"")).contains("unknown key"));
    assert!(bad(&good.replace("\"measured\"", "\"guessed\"")).contains("status"));
    assert!(bad(&good.replace("\"0x15e478\"", "\"0x17e480\"")).contains("start must be below end"));
    assert!(bad(&good.replace("\"0x2df175\"", "\"zzz\"")).contains("$.interrupt.handler"));
    assert!(bad(&good.replace("\"0x2df175\"", "5000000000")).contains("32-bit"));
    assert!(bad(&good.replace("16777216", "8388608")).contains("16 MiB"));
    assert!(bad(&good.replace("\"id\": \"dell-up2718q\"", "\"id\": \"Dell Up\"")).contains("$.id"));
    assert!(bad(&good.replace("\"hex\": \"80000300\"", "\"hex\": \"8000030\"")).contains("hex"));
    assert!(bad(&good.replace("\"tick_word\": \"0x483770\"", "\"tick_word\": null")).contains("tick_word"));
    assert!(bad(&good.replace("\"id\": \"pm8051\"", "\"id\": \"delay-timer\"")).contains("listed twice"));
    let mut v: serde_json::Value = serde_json::from_str(&good).unwrap();
    v["fixed_reads"]["entries"][1]["addr"] = v["fixed_reads"]["entries"][0]["addr"].clone();
    assert!(bad(&v.to_string()).contains("listed twice"));
}

#[test]
fn overlapping_withheld_ranges_are_refused() {
    let mut v: serde_json::Value = serde_json::from_str(&dell_text()).unwrap();
    v["dma"]["withheld"] = serde_json::json!([["0x100", "0x300"], ["0x200", "0x400"]]);
    assert!(bad(&v.to_string()).contains("overlap"));
    v["dma"]["withheld"] = serde_json::json!([["0x100", "0x200"], ["0x200", "0x400"]]);
    assert!(Board::parse(&v.to_string()).is_ok(), "touching ranges are fine");
}

/// Deterministic mutations of a good profile: truncation at every position, one byte replaced, one token deleted.
/// Nothing may panic; the answer is Ok or Err.
#[test]
fn the_parser_survives_mutated_profiles() {
    let good = dell_text();
    let bytes = good.as_bytes();
    let mut seed = 0x9E37_79B9_u32;
    let mut next = || {
        seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        seed >> 8
    };
    for cut in (0..bytes.len()).step_by(7) {
        let _ = Board::parse(&String::from_utf8_lossy(&bytes[..cut]));
    }
    for _ in 0..3000 {
        let mut m = bytes.to_vec();
        let i = next() as usize % m.len();
        m[i] = b"{}[]\":,0x-9 ntf\\\xff"[next() as usize % 17];
        let _ = Board::parse(&String::from_utf8_lossy(&m));
    }
    for _ in 0..300 {
        let a = next() as usize % bytes.len();
        let b = (a + 1 + next() as usize % 40).min(bytes.len());
        let mut m = bytes[..a].to_vec();
        m.extend_from_slice(&bytes[b..]);
        let _ = Board::parse(&String::from_utf8_lossy(&m));
    }
    for junk in ["null", "{}", "{\"schema\":\"emu.board/1\"}", "[[[[[[[[[[", "\u{0}", "{\"schema\":1}", "-1", "1e999"] {
        assert!(Board::parse(junk).is_err());
    }
}

fn lg_image() -> Option<Vec<u8>> {
    emu_core::dump::read(repo_file("firmware-library/lg-27gl850-first-2mb.bin")?).ok()
}

#[test]
fn the_27gl850_dump_boots_to_the_application_startup_strictly() {
    let Some(image) = lg_image() else { return };
    let Decision::Matched(m) = Board::detect_embedded(&image).unwrap() else { panic!("not detected") };
    assert_eq!(m.board, "lg-27gl850");
    let board = embedded(&m.board).unwrap();
    let mut machine = Machine::from_board(&image, board).unwrap();
    assert!(!machine.is_learning());
    machine.run_to_phase(Phase::Stage2).unwrap();
    assert_eq!(machine.cpu.icount, 11_836_903);
    machine.run_to_phase(Phase::Prefix).unwrap();
    machine.run_to_phase(Phase::App).unwrap();
    assert_eq!(machine.cpu.pc, 0x2d_0ca3);
    // The application is inflated bit-exactly up to the stream tail: the tail bytes are not zero.
    assert_ne!(machine.read_memory(0x20_3800 + 0x2d_2b40 - 64, 64).unwrap(), vec![0u8; 64]);
    let end = machine.run_until(&[0x25_d6c6], 300_000_000).unwrap();
    assert_eq!(end, 0x25_d6c6);
    assert_eq!(machine.phase(), Phase::App);
    // Earlier work found the application's interrupt dispatcher: ticks are delivered, delays skipped from here on.
    assert!(machine.interrupts() > 0 && machine.now().is_ok(), "the board has a tick handler and tick word");
    assert!(
        machine.dma_log().iter().any(|e| e.0 == 3 && e.1 == 0x1a_0008 && e.3 == 0x1_0000),
        "mode 0x2845 logged as a no-op"
    );
    assert!(machine.dma_log().iter().all(|e| e.0 != 0), "no copy touches the withheld range");
    // With the tick delivered the application leaves its spin (no tick: it stayed there for ever).
    // The serial flash controller answers "done", so the settings are read without waiting out every limit. The start
    // then ends where the application hands key records to another processor: not modelled on purpose.
    let end = machine.run_until(&[0x2a_e667], 600_000_000).unwrap_err().to_string();
    assert!(end.contains("no memory at 0x9000181e"), "{end}");
    assert_eq!(machine.cpu.icount, 95_237_873);
}
