//! Calibration on the Dell UP2718Q: the map is found from the image alone (the known map is only read to compare). Ignored tier:
//! it needs the local dump, which is not in the repository.

use emu_osd::OsdMap;
use emu_osd_discover::pipeline::{Options, discover};
use emu_osd_discover::{Grade, report};
use std::path::PathBuf;

fn dump() -> Option<Vec<u8>> {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    emu_core::dump::read(p).ok()
}

#[test]
#[ignore = "needs firmware-library/UP2718Q-full-1.bin and a boot (about 15 s)"]
fn the_dell_map_is_rediscovered_from_scratch() {
    let Some(flash) = dump() else { return };
    let o = discover(&flash, &Options::default()).unwrap();
    let rows = report::calibrate(&o, &OsdMap::for_board("dell-up2718q").unwrap());
    let wrong: Vec<_> = rows.iter().filter(|r| !r.equal).collect();
    assert!(wrong.is_empty(), "{wrong:?}");
    assert_eq!(report::precision(&rows), (11, 11, 11));
    // The draw primitive and ShowWindow are confirmed by the run, not only by their instruction pattern.
    assert_eq!((o.candidate.draw_pc.grade, o.candidate.show_pc.grade), (Grade::C, Grade::C));
}

#[test]
#[ignore = "needs firmware-library/UP2718Q-full-1.bin"]
fn the_static_stage_alone_ranks_the_dell_primitive_first_and_reads_its_registers() {
    let Some(flash) = dump() else { return };
    let o = discover(&flash, &Options { walk: false, ..Options::default() }).unwrap();
    let c = &o.candidate;
    assert_eq!((c.draw_pc.value, c.draw_pc.grade), (Some(0x29_5da8), Grade::I));
    assert_eq!(
        (c.kind_reg.value, c.record_reg.value, c.dc_reg.value, c.rect_reg.value),
        (Some(3), Some(4), Some(5), Some(6))
    );
    assert!(o.parts.as_ref().is_ok_and(|p| emu_osd_discover::parts::renderer_ready(p)));
}
