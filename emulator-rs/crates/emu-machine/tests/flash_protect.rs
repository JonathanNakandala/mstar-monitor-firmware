//! Ignored tier: the flash write protect code of the Dell UP2718Q application, called directly against the flash model,
//! and the sibling boards' protect mode byte after their own boot. Model results only; skips when an image is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_core::{Addr, Width};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::*;
use emu_testkit::repo_file;

/// Protect: by manufacturer, a status write followed by PM `0x426` low. Takes no argument.
const PROTECT: u32 = 0x24_7F69;
/// Unprotect the sector at the argument: PM `0x426` high, then status 0 if it is not 0 already.
const UNPROTECT: u32 = 0x24_808B;
const IDENTIFY: u32 = 0x24_94A3;
const MANUFACTURER: u32 = 0x46_A400;
const TYPE: u32 = 0x46_BBA2;
const PM_426: u32 = 0xA000_084C;
const PM_428: u32 = 0xA000_0850;
const LIMIT: u64 = 600_000_000;

fn pins(m: &mut Machine) -> (u32, u32) {
    let mut byte = |at| m.map.read(Addr::new(at), Width::Byte).unwrap();
    (byte(PM_426), byte(PM_428))
}

fn step(m: &mut Machine, flash: &FlashModel, name: &str, entry: u32, args: &[u32]) {
    let calls = m.call_logging_flash(flash, entry, args, LIMIT).unwrap();
    let (value, direction) = pins(m);
    println!("{name}: status {:#04x}, 0x426={value:#04x}, 0x428={direction:#04x}", flash.status());
    for c in &calls {
        println!("    {:?} pc={:#x}", c.event, c.pc);
    }
}

#[test]
#[ignore = "boots the Dell dump (about 280M instructions)"]
fn dell_protect_and_unprotect_called_directly() {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin").and_then(|p| emu_core::dump::read(p).ok())
    else {
        eprintln!("skip: no UP2718Q dump");
        return;
    };
    let mut m = Machine::from_board(&image, embedded(DELL_ID).unwrap()).unwrap();
    m.attach_eeprom(I2cEeprom::default());
    let flash = m.attach_spi_nor().unwrap();
    let main_loop = m.main_loop().unwrap();
    for _ in 0..200 {
        m.run_until(&[main_loop], LIMIT).unwrap();
    }
    assert_eq!(flash.log(), []);
    step(&mut m, &flash, "identify", IDENTIFY, &[]);
    let (maker, kind) = (m.read_memory(MANUFACTURER, 1).unwrap()[0], m.read_memory(TYPE, 1).unwrap()[0]);
    println!("maker {maker:#04x}, type {kind:#04x}");
    step(&mut m, &flash, "protect", PROTECT, &[]);
    step(&mut m, &flash, "protect again", PROTECT, &[]);
    step(&mut m, &flash, "unprotect", UNPROTECT, &[0x00A0_0000]);
}

#[test]
#[ignore = "boots the sibling images"]
fn siblings_never_enter_individual_block_protect_mode() {
    // (board, folder, name fragment, the mode byte, the driver's WriteProtect)
    let boards = [
        ("ktc-m27p20p", "ktc-m27p20p", "ktc-m27p20p", 0x4E_395C, 0x28_3354),
        ("cooler-master-gp27u", "cooler-master-gp27u", "gp27u_1.45", 0x4F_2744, 0x28_B152),
        ("samsung-odyssey-g5", "samsung-odyssey-g5-lc34g55t", "1012.1", 0x4E_F2CD, 0x2B_927D),
    ];
    for (id, dir, fragment, mode, protect) in boards {
        let Some(image) = sibling(dir, fragment) else {
            println!("{id}: skip, no image");
            continue;
        };
        let mut m = Machine::from_board(&image, embedded(id).unwrap()).unwrap();
        m.attach_eeprom(I2cEeprom::default());
        let flash = m.attach_spi_nor().unwrap();
        let main_loop = m.main_loop().unwrap();
        let ran = m.run_until(&[main_loop], LIMIT);
        let byte = m.read_memory(mode, 1).unwrap()[0];
        println!("{id}: boot {ran:?}, mode byte {byte}, boot flash log {:?}", flash.log());
        for enable in [1, 0] {
            let calls = m.call_logging_flash(&flash, protect, &[enable], LIMIT);
            println!("{id}: WriteProtect({enable}) -> {calls:?}, status {:#04x}", flash.status());
        }
    }
}

fn sibling(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    let found = std::fs::read_dir(root).ok()?.flatten().find(|e| {
        e.file_name().to_string_lossy().contains(fragment) && e.path().extension().is_some_and(|x| x == "bin")
    })?;
    emu_core::dump::read(found.path()).ok()
}
