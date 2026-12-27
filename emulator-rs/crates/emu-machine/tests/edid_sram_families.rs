//! The same `SoC` EDID SRAM window on the other `MStar` families (KTC M27P20P, Cooler Master GP27U, Samsung G5 1005.3
//! and 1012.1, LG 28MQ780), seen from the emulator. Images come from the firmware library (git-ignored); each test skips
//! when its image is absent. Ignored tier (cold boots, 300 to 450 M instructions, `ci` profile about 60 s each):
//! `cargo test --profile ci -p emu-machine --test edid_sram_families -- --ignored --nocapture`
//! Only structure is checked and printed (block tags, sums, addresses): no EDID content, no partition 010F is read by the
//! test; the KTC/GP27U sources are application read-only data, compared with themselves at the application entry.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use emu_aeon_exec::HookAction;
use emu_devices::edid_sram::{EdidSram, select_of};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{Machine, Phase, WATCH_WRITE, WatchAction, embedded};
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::rc::Rc;

fn image(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(fragment) && name.contains("update-image") && e.path().extension().is_some_and(|x| x == "bin")
        {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image {dir}/{fragment}");
    None
}

fn sum(b: &[u8]) -> u8 {
    b.iter().fold(0, |a, x| a.wrapping_add(*x))
}

fn machine(img: &[u8], board: &str) -> (Machine, Rc<RefCell<EdidSram>>) {
    let mut m = Machine::from_board(img, embedded(board).unwrap()).unwrap();
    let sram = m.attach_edid_sram();
    m.attach_eeprom(I2cEeprom::default());
    (m, sram)
}

fn run(m: &mut Machine, steps: u64) {
    let mut done = 0;
    while done < steps {
        m.step(50_000_000).unwrap();
        done += 50_000_000;
    }
}

/// Every port that got blocks: base header, CTA tag at block 1, `DisplayID` tag at block 2, all three summing to 0; block
/// 3 present. Returns the ports.
fn structure(sram: &EdidSram) -> Vec<u8> {
    let mut ports = Vec::new();
    for port in 0..8u8 {
        let first = select_of(port, 0);
        let Some(edid) = sram.edid(first, 4) else { continue };
        assert_eq!(edid[..8], [0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0], "port {port}: base header");
        assert_eq!((edid[128], edid[256]), (0x02, 0x70), "port {port}: CTA-861 then DisplayID extension tags");
        assert!(edid.chunks(128).take(3).all(|b| sum(b) == 0), "port {port}: sums");
        ports.push(port);
    }
    ports
}

/// KTC and GP27U: one routine with no arguments writes three ports from three 0x180-byte tables in application data (block
/// 3 stays 0 from a zeroed stack buffer); nothing is read from an EEPROM or flash by it. The tables of ports 0 and 1 hold other bytes
/// at the call than at the application entry, so something rewrites them first (port 2 keeps its table) (not traced: D16 puts partition 010F, the
/// suspected source, off limits). Asserts print no EDID bytes.
fn table_family(dir: &str, frag: &str, board: &str, entry: u32, sources: [u32; 3]) {
    let Some(img) = image(dir, frag) else { return };
    let (mut m, sram) = machine(&img, board);
    m.run_to_phase(Phase::App).unwrap();
    let at_entry: Vec<Vec<u8>> = sources.iter().map(|a| m.read_memory(*a, 0x180).unwrap()).collect();
    let calls = Rc::new(RefCell::new(0u32));
    let c = Rc::clone(&calls);
    m.cpu.add_hook(
        entry,
        Box::new(move |_, _| {
            *c.borrow_mut() += 1;
            Ok(HookAction::Run)
        }),
    );
    run(&mut m, 300_000_000);
    let s = sram.borrow();
    assert_eq!((*calls.borrow(), s.strobes, s.overwrites), (1, 12 * 128, 0), "{board}: one pass, 3 ports x 4 blocks");
    assert_eq!(structure(&s), [0, 1, 2], "{board}");
    for (port, src) in (0u8..).zip(sources) {
        let served = s.edid(select_of(port, 0), 4).unwrap();
        let now = m.read_memory(src, 0x180).unwrap();
        assert!(served[..0x180] == now[..], "{board} port {port}: the served bytes are the table at {src:#x}");
        let rewritten = now != at_entry[usize::from(port)];
        assert_eq!(rewritten, port < 2, "{board} port {port}: tables 0 and 1 are rewritten after the entry, 2 is not");
        assert!(served[0x180..].iter().all(|b| *b == 0), "{board} port {port}: block 3 is zero");
    }
}

#[test]
#[ignore = "needs the firmware library; cold boot"]
fn ktc_serves_three_ports_from_tables_the_application_rewrites() {
    table_family("ktc-m27p20p", "ktc-m27p20p", "ktc-m27p20p", 0x21_4010, [0x35_9142, 0x35_92c2, 0x35_9442]);
}

#[test]
#[ignore = "needs the firmware library; cold boot"]
fn gp27u_serves_three_ports_from_tables_the_application_rewrites() {
    table_family(
        "cooler-master-gp27u",
        "gp27u_1.45",
        "cooler-master-gp27u",
        0x21_33f3,
        [0x36_1ce2, 0x36_1e62, 0x36_1fe2],
    );
}

/// Samsung: a loader `(port, pointer, length)` with the Dell's register protocol; both receivers get the same RAM buffer,
/// length 0x180, and the length test `> 0x17f` also writes a fourth block, the 128 bytes after the buffer.
fn samsung(frag: &str, entry: u32) {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t", frag) else { return };
    let (mut m, sram) = machine(&img, "samsung-odyssey-g5");
    let calls = Rc::new(RefCell::new(Vec::new()));
    let c = Rc::clone(&calls);
    m.cpu.add_hook(
        entry,
        Box::new(move |cpu, _| {
            c.borrow_mut().push((cpu.r[3], cpu.r[4], cpu.r[5]));
            Ok(HookAction::Run)
        }),
    );
    run(&mut m, 450_000_000);
    let calls = calls.borrow();
    let ports: Vec<u32> = calls.iter().map(|c| c.0).collect();
    assert_eq!(ports, [1, 0], "{frag}: receivers 1 then 0");
    assert!(calls.iter().all(|c| c.1 == calls[0].1 && c.2 == 0x180), "{frag}: one RAM buffer, 0x180 bytes: {calls:x?}");
    let s = sram.borrow();
    assert_eq!((s.strobes, s.overwrites, structure(&s)), (8 * 128, 0, vec![0, 1]), "{frag}");
    let buffer = m.read_memory(calls[0].1, 0x200).unwrap();
    for port in 0..2u8 {
        assert!(s.edid(select_of(port, 0), 4).unwrap() == buffer, "{frag}: the buffer, over-read included");
    }
    eprintln!("{frag}: loader {entry:#x}, buffer {:#x}", calls[0].1);
}

#[test]
#[ignore = "needs the firmware library; cold boot"]
fn samsung_1005_3_hands_one_buffer_to_both_receivers() {
    samsung("1005.3", 0x28_c6d1);
}

#[test]
#[ignore = "needs the firmware library; cold boot"]
fn samsung_1012_1_hands_one_buffer_to_both_receivers() {
    samsung("1012.1", 0x28_cd8f);
}

/// LG 28MQ780 never reaches its loader in 300 M instructions with no signal and an erased EEPROM [C run]; here the
/// loader found by static decode (label-form run-time address 0x21540c) is called with a synthetic buffer to show it uses
/// the same register protocol (its arguments are port, length, pointer; ports 0 to 2 copy the buffer in).
#[test]
#[ignore = "needs the firmware library; cold boot"]
fn lg_28mq780_loader_uses_the_same_registers_when_called() {
    let Some(img) = image("lg-28mq780", "lg-28mq780") else { return };
    let (mut m, sram) = machine(&img, "lg-28mq780");
    run(&mut m, 300_000_000);
    assert_eq!(sram.borrow().strobes, 0, "not reached by the boot");
    let buf = 0x0600_0000;
    let data: Vec<u8> = (0..0x200u32).map(|i| (i * 7 + 3) as u8).collect();
    m.write_memory(buf, &data).unwrap();
    m.call(0x21_540c, &[1, 0x200, buf], &[], 5_000_000).unwrap();
    let s = sram.borrow();
    assert_eq!(s.selects(), [0x14, 0x15, 0x16, 0x17], "port 1: select = port * 4 + 0x10 + block");
    assert!(s.edid(0x14, 4).unwrap() == data, "the 0x200 bytes pass through unchanged");
    assert_eq!((s.strobes, s.overwrites), (512, 0));
}

/// Samsung 1005.3: what the instruction-level watch sees of the buffer the loader later hands out (0x432830, 0x200 bytes):
/// the start-up clear (0x200 stores from the boot code at 0x1001d22) and the application's serial patch (6 bytes at +0xc,
/// 10 at +0x71, the sum at +0x7f, from 0x2897a6 to 0x289809); no DMA targets it. The 512 content bytes arrive in a way
/// neither the watch nor the DMA log sees (the machine's hooked copy routines or the flash window) [U].
#[test]
#[ignore = "needs the firmware library"]
fn the_watch_sees_only_the_clear_and_the_serial_patch_of_the_samsung_buffer() {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t", "1005.3") else { return };
    let (mut m, _) = machine(&img, "samsung-odyssey-g5");
    m.add_watch(0x43_2830, 0x200, WATCH_WRITE, WatchAction::Log).unwrap();
    run(&mut m, 150_000_000);
    let pcs: std::collections::BTreeSet<u32> = m.watch_hits().iter().map(|h| h.pc).collect();
    assert_eq!((m.watch_hit_count(), pcs.len()), (0x200 + 6 + 10 + 1, 5), "{pcs:x?}");
    assert!(pcs.contains(&0x100_1d22) && pcs.contains(&0x28_97a6), "{pcs:x?}");
    assert!(m.dma_log().iter().all(|e| e.2 + e.3 <= 0x43_2830 || e.2 >= 0x43_2a30), "a DMA entry reaches the buffer");
}
