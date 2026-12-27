//! The UI state byte of the KTC and the GP27U, found from the image and compared with the bytes earlier work found by hand (0x4418a4,
//! 0x45068c). Ignored tier: needs the local firmware library and a boot of about 30 s each. The GP27U stops on an unknown
//! register when a source is plugged, so its walk runs in learn mode (as the command line does after that stop).

use emu_osd_discover::pipeline::{Options, discover};
use std::path::PathBuf;

fn image(rel: &str) -> Option<Vec<u8>> {
    emu_core::dump::read(
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4").join(rel),
    )
    .ok()
}

#[test]
#[ignore = "needs the firmware library image"]
fn ktc_ui_byte() {
    let Some(flash) = image("ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin") else { return };
    let o = discover(&flash, &Options::default()).unwrap();
    assert_eq!(o.walk_error, None);
    assert_eq!(o.candidate.ui_state.value, Some(0x44_18a4));
}

#[test]
#[ignore = "needs the firmware library image"]
fn gp27u_ui_byte() {
    let Some(flash) = image("cooler-master-gp27u/cooler-master-gp27u_1.45_update-image_b9695ae252f7.bin") else {
        return;
    };
    let o = discover(&flash, &Options { learn: true, ..Options::default() }).unwrap();
    assert_eq!(o.walk_error, None);
    assert_eq!(o.candidate.ui_state.value, Some(0x45_068c));
}
