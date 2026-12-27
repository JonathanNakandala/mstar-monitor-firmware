//! The second rule family (hardware graphics windows) on the KTC and the GP27U: the same rules find the geometry setter, the
//! register writer, the focus setter and the UI byte on both images, with no per-board edit. Ignored tier: needs the local
//! firmware library; the GP27U walk runs in learn mode (it stops on an unknown register with a source plugged).

use emu_osd_discover::gopwalk::run;
use std::path::PathBuf;

fn image(rel: &str) -> Option<Vec<u8>> {
    emu_core::dump::read(
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4").join(rel),
    )
    .ok()
}

#[test]
#[ignore = "needs the firmware library image"]
fn ktc_gop_family() {
    let Some(flash) = image("ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin") else { return };
    let o = run(&flash, None, false, 6).unwrap();
    assert_eq!(o.walk_error, None);
    assert_eq!(
        (o.geom.value, o.regw.value, o.focus.value, o.ui_state.value, o.focus_byte.value),
        (Some(0x28_8667), Some(0x28_b62d), Some(0x25_dadf), Some(0x44_18a4), Some(0x44_18a5))
    );
    assert_eq!(o.regs.value, Some([6, 5, 3]));
}

#[test]
#[ignore = "needs the firmware library image"]
fn gp27u_gop_family() {
    let Some(flash) = image("cooler-master-gp27u/cooler-master-gp27u_1.45_update-image_b9695ae252f7.bin") else {
        return;
    };
    let o = run(&flash, None, true, 6).unwrap();
    assert_eq!(o.walk_error, None);
    assert_eq!(
        (o.geom.value, o.regw.value, o.focus.value, o.ui_state.value),
        (Some(0x29_0465), Some(0x29_342b), Some(0x25_d298), Some(0x45_068c))
    );
    assert_eq!(o.regs.value, Some([6, 5, 3]));
}
