//! Ignored tier: the Dell UP2718Q application against the opt-in flash model. Its own (otherwise unreached) NOR write
//! routine is called directly, then a settings save, a factory reset and a soft power-off are run and must leave the
//! flash alone. Model results on an in-memory copy; skips when the dump is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_devices::eeprom::I2cEeprom;
use emu_machine::*;
use emu_testkit::repo_file;

/// `(source, destination, length, code)`; code 16 is DRAM to NOR.
const COPY: u32 = 0x29_E9D7;
const CODE_DRAM_TO_NOR: u32 = 16;
const IDENTIFY: u32 = 0x24_94A3;
const SAVE_ALL_SETTINGS: u32 = 0x26_5DAA;
const FACTORY_RESET: u32 = 0x27_0B92;
const SOFT_POWER_OFF: u32 = 0x27_16F3;
const SOURCE: u32 = 0x0170_0000;
/// The pointer to the settings block, and the first Preset Mode byte in it (`settings.rs`).
const SETTINGS_POINTER: u32 = 0x3B_FD70;
const PRESET_AT: u32 = 0x1CF4;
/// Unused flash, below the protected top blocks.
const TARGET: u32 = 0x00A0_3F80;
const LIMIT: u64 = 600_000_000;

#[test]
#[ignore = "boots the Dell dump (about 280M instructions)"]
fn the_dell_application_writes_flash_only_when_its_write_routine_is_called() {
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
    println!("boot: {} transactions, status {:#04x}, log {:?}", flash.transactions(), flash.status(), flash.log());
    assert_eq!(flash.log(), [], "the boot chain neither erases nor writes");
    let snapshot = m.snapshot();

    for (name, entry) in
        [("save_all_settings", SAVE_ALL_SETTINGS), ("factory reset", FACTORY_RESET), ("soft power-off", SOFT_POWER_OFF)]
    {
        m.restore(&snapshot).unwrap();
        // Positive control: a changed setting that only a save puts into the EEPROM.
        let settings = u32::from_le_bytes(m.read_memory(SETTINGS_POINTER, 4).unwrap().try_into().unwrap());
        m.write_memory(settings + PRESET_AT, &[2]).unwrap();
        let eeprom = m.eeprom_data();
        assert!(eeprom.is_some());
        let before = flash.transactions();
        let calls = m.call_logging_flash(&flash, entry, &[], LIMIT);
        let changed = m.eeprom_data() != eeprom;
        println!("{name}: {calls:?}, {} flash transactions, eeprom changed {changed}", flash.transactions() - before);
        assert_eq!(calls.unwrap(), [], "{name}");
        assert!(changed, "{name} wrote the EEPROM, so the routine did run its save");
    }

    m.restore(&snapshot).unwrap();
    let id = m.call_logging_flash(&flash, IDENTIFY, &[], LIMIT).unwrap();
    println!("identify: {id:?}, status {:#04x}", flash.status());
    let pattern: Vec<u8> = (0..512u32).map(|i| (i * 7 + 3) as u8).collect();
    m.write_memory(SOURCE, &pattern).unwrap();
    let calls = m.call_logging_flash(&flash, COPY, &[SOURCE, TARGET, 512, CODE_DRAM_TO_NOR], LIMIT).unwrap();
    for c in &calls {
        println!("{:?} pc={:#x} callers={:x?}", c.event, c.pc, c.callers);
    }
    println!("status after {:#04x}, pending {:?}", flash.status(), flash.pending());
    let after = m.read_memory_flash(TARGET, 512);
    assert_eq!(after, pattern, "the firmware reads back what it wrote");
    let (low, high) = (TARGET as usize & !0xFFF, (TARGET as usize + 512 + 0xFFF) & !0xFFF);
    let mut expected = image[low..high].to_vec();
    expected[TARGET as usize - low..][..512].copy_from_slice(&pattern);
    assert_eq!(m.read_memory_flash(low as u32, high - low), expected, "the rest of both sectors is put back");
    assert_eq!(flash.status(), 0, "this path writes no protection");
    assert!(calls.iter().all(|c| c.event.outcome == FlashOutcome::Applied), "{calls:?}");
    let erased: Vec<u32> =
        calls.iter().filter(|c| c.event.op == FlashOp::SectorErase4K).map(|c| c.event.address).collect();
    assert_eq!(erased, [0xA0_3000, 0xA0_4000]);
    assert!(calls.iter().all(|c| !c.callers.is_empty()), "every erase and write names its caller");
}

trait FlashView {
    fn read_memory_flash(&self, offset: u32, length: usize) -> Vec<u8>;
}

impl FlashView for Machine {
    fn read_memory_flash(&self, offset: u32, length: usize) -> Vec<u8> {
        self.map.shared_flash().with(|f| f[offset as usize..offset as usize + length].to_vec())
    }
}
