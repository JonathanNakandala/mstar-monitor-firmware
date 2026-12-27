//! `emu edid`: the EDID block pairs the Dell firmware hands to the `DisplayPort` receivers.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, scratch, stdout};
use emu_testkit::{repo_file, skip_unless};

#[test]
fn the_command_is_listed_and_documents_its_options() {
    let o = emu(&["edid", "--help"]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    assert!(text.contains("--out-dir") && text.contains("--eeprom-blank") && text.contains("--hdmi"), "{text}");
}

#[test]
#[ignore = "needs the flash dump; cold boot, about 20 s"]
fn a_blank_eeprom_boot_shows_the_smart_hdr_defaults_and_writes_the_pairs() {
    let dump = skip_unless!(repo_file("firmware-library/UP2718Q-full-1.bin"));
    let dir = scratch("edid");
    let o = emu(&["edid", dump.to_str().unwrap(), "--eeprom-blank", "--out-dir", dir.to_str().unwrap()]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    let text = stdout(&o);
    assert!(text.contains("product 0x4119") && text.contains("product 0x411a"), "{text}");
    assert!(text.contains("built-in default id 0x37") && text.contains("built-in default id 0x41"), "{text}");
    for port in 0..2 {
        let bin = emu_core::dump::read(dir.join(format!("edid_receiver{port}.bin"))).unwrap();
        assert_eq!((bin.len(), bin[..8].to_vec()), (256, vec![0, 255, 255, 255, 255, 255, 255, 0]));
    }
}

#[test]
#[ignore = "needs the flash dump; cold boot, about 20 s"]
fn the_hdmi_view_shows_the_six_programmed_banks_and_the_flag() {
    let dump = skip_unless!(repo_file("firmware-library/UP2718Q-full-1.bin"));
    let dir = scratch("edid_hdmi");
    let o = emu(&["edid", dump.to_str().unwrap(), "--eeprom-blank", "--hdmi", "--out-dir", dir.to_str().unwrap()]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    let text = stdout(&o);
    assert!(text.contains("= 0x5e (programmed)"), "{text}");
    for product in ["0x4116", "0x4115", "0x411d", "0x4118", "0x4117", "0x411e"] {
        assert!(text.contains(&format!("product {product}")), "{product} in {text}");
    }
    assert!(text.contains("32 page writes") && !text.contains("erased"), "{text}");
    let bin = emu_core::dump::read(dir.join("edid_hdmi1_smart-hdr.bin")).unwrap();
    assert_eq!((bin.len(), bin[..8].to_vec()), (256, vec![0, 255, 255, 255, 255, 255, 255, 0]));
}
