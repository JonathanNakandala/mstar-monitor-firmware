//! On the real images (ignored tier; skips when the firmware library image is absent): the embedded maps' text source reads
//! the booted application's memory, and the digest equals the one the independent reference emulator (the reference emulator's `gop_text`,
//! which reads an extracted application copy) computes. Asserts hashes and glyph ids only.

#![allow(clippy::unwrap_used)]

use emu_osd::OsdMap;
use emu_osd::textsrc::TextSource;
use emu_osd_discover::walk;
use std::path::PathBuf;

fn image(rel: &str) -> Option<Vec<u8>> {
    emu_core::dump::read(
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4").join(rel),
    )
    .ok()
}

fn text(flash: &[u8], board: &str, learn: bool) -> TextSource {
    let b = walk::boot(flash, None, learn).unwrap();
    let spec = OsdMap::embedded_gop(board).unwrap().text_source.unwrap();
    TextSource::load(&b.machine, spec).unwrap()
}

#[test]
#[ignore = "needs the firmware library image"]
fn ktc_text_source_digest_equals_the_oracle() {
    let Some(flash) = image("ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin") else { return };
    let t = text(&flash, "ktc-m27p20p", false);
    assert_eq!(t.digest(0), "4b6468901dc051db9eeb51f3951a4dabd836dedbc0e306049c13fc1c72758042");
    // page of UI state 0x18, string 0, English: the glyph ids that spell the first input label (letters A..Z are ids 12..37)
    assert_eq!(t.page_strings(0x18, 0).unwrap()[0], [12, 58, 57, 52, 1, 30, 42, 49, 42, 40, 57]);
}

#[test]
#[ignore = "needs the firmware library image"]
fn gp27u_text_source_digest_equals_the_oracle() {
    let Some(flash) = image("cooler-master-gp27u/cooler-master-gp27u_1.45_update-image_b9695ae252f7.bin") else {
        return;
    };
    let t = text(&flash, "cooler-master-gp27u", true);
    assert_eq!(t.digest(0), "6c60620abbe43c041f00fd0f17b305cd35a565a0cb80144ba091e05827b060d5");
}
