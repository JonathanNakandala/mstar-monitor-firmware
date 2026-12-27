//! The appended fields of `emu.board/1`: `extends`, `builds`, `flash.prefix_only`, `dma.withheld_partitions`,
//! `dma.destination_mask`, `fixed_reads.add_entries`, `registers.extra`, `memory_windows`, `boot.app_entry_from_prefix`.
//! Synthetic profiles and images only; the shipped profiles are covered by `board.rs` and `board_library.rs`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::*;

/// A child of the Dell profile with the given extra JSON members (already comma-terminated).
fn child(id: &str, extra: &str) -> String {
    format!(
        r#"{{"schema":"emu.board/1","extends":"dell-up2718q","id":"{id}","name":"t","family":"t","soc":"MST9U4","monitor":"t",{extra}"notes":"x"}}"#
    )
}

fn err(text: &str) -> String {
    Board::parse(text).unwrap_err().to_string()
}

#[test]
fn a_child_inherits_everything_it_does_not_override() {
    let dell = Board::dell().unwrap();
    let b = Board::parse(&child("t-1", r#""flash":{"status":"measured","present":1000000},"#)).unwrap();
    assert_eq!(b.extends.as_deref(), Some("dell-up2718q"));
    assert_eq!(b.flash.present, 1_000_000);
    assert_eq!((b.flash.size, b.flash.fill), (dell.flash.size, dell.flash.fill), "unspecified keys come from the base");
    assert_eq!(format!("{:?}", b.hooks), format!("{:?}", dell.hooks));
    assert_eq!(b.fixed_reads, dell.fixed_reads);
    assert_eq!(b.registers.file, dell.registers.file);
    assert_eq!(b.devices.len(), dell.devices.len());
}

#[test]
fn extends_is_checked() {
    assert!(err(&child("t-2", "").replace("dell-up2718q", "nope")).contains("no embedded profile"));
    assert!(err(&child("t-3", "").replace(r#""extends":"dell-up2718q""#, r#""extends":5"#)).contains("$.extends"));
    // A child cannot say something a plain profile could not: the merged result is validated as a whole.
    assert!(err(&child("t-4", r#""flash":{"status":"measured","size":4096},"#)).contains("16 MiB"));
    assert!(err(&child("T_5", "")).contains("$.id"));
}

#[test]
fn prefix_only_keeps_full_dumps_out() {
    let update =
        Board::parse(&child("t-6", r#""flash":{"status":"measured","present":2000000,"prefix_only":true},"#)).unwrap();
    let dell = Board::dell().unwrap();
    let mut image = vec![0u8; 3_000_000];
    for c in &dell.identify.checks {
        image[c.at as usize..c.at as usize + c.bytes.len()].copy_from_slice(&c.bytes);
    }
    assert!(update.check_image(&image).is_ok());
    assert!(dell.check_image(&image).is_err(), "the Dell profile still wants a full dump");
    let mut full = vec![0u8; 0x0100_0000];
    full[..image.len()].copy_from_slice(&image);
    assert!(update.check_image(&full).unwrap_err().contains("update images"));
    assert!(dell.check_image(&full).is_ok());
}

#[test]
fn withheld_partitions_come_from_the_images_own_table() {
    let b = Board::parse(&child("t-7", r#""dma":{"status":"measured","noop_modes":[],"withheld":[["0x100","0x180"]],"withheld_partitions":["010f","0109"]},"#)).unwrap();
    let at = b.identify.partition_table_offset as usize;
    let mut image = vec![0u8; 0x10_0000];
    image[at..at + 8].copy_from_slice(&[0x54, 0x45, 0x4c, 0x09, 0x58, 0x33, 0x69, 0x00]);
    image[at + 12..at + 14].copy_from_slice(&3u16.to_be_bytes());
    for (i, (id, addr, len)) in
        [(0x0110u16, 0x5000u32, 0x20u32), (0x0109, 0x170, 0x40), (0x010f, 0x9000, 0x100)].into_iter().enumerate()
    {
        let e = at + 14 + 11 * i;
        image[e..e + 2].copy_from_slice(&id.to_be_bytes());
        image[e + 2..e + 6].copy_from_slice(&addr.to_be_bytes());
        image[e + 6..e + 10].copy_from_slice(&len.to_be_bytes());
    }
    // 0110 is not named; 0109 overlaps the static range and merges with it; 010f stands alone.
    assert_eq!(b.withheld_ranges(&image).unwrap(), vec![(0x100, 0x1b0), (0x9000, 0x9100)]);
    assert!(b.withheld_ranges(&vec![0u8; 0x10_0000]).unwrap_err().to_string().contains("no partition table"));
    assert!(Board::dell().unwrap().withheld_ranges(&[]).is_ok(), "no partitions named: nothing to find");
    assert!(
        err(&child(
            "t-8",
            r#""dma":{"status":"measured","noop_modes":[],"withheld":[],"withheld_partitions":["zz"]},"#
        ))
        .contains("withheld_partitions")
    );
}

#[test]
fn builds_select_by_image_bytes_and_overlay_only_their_groups() {
    let dell = Board::dell().unwrap();
    let builds = r#""builds":[
        {"id":"a","checks":[{"at":"0x40","hex":"aa"}],"interrupt":{"handler":"0x2000","tick_word":"0x3000"}},
        {"id":"b","checks":[{"at":"0x40","hex":"bb"}],"hooks":{"delay_busy":"0x4000"}}],"#;
    let b = Board::parse(&child("t-9", builds)).unwrap();
    let mut image = vec![0u8; 0x100];
    image[0x40] = 0xaa;
    let a = b.for_image(&image).unwrap();
    assert_eq!(
        (a.build_id.as_deref(), a.interrupt.handler, a.interrupt.tick_word),
        (Some("a"), Some(0x2000), Some(0x3000))
    );
    assert_eq!(a.hooks.delay_ms, dell.hooks.delay_ms, "groups the build does not name are the board's");
    image[0x40] = 0xbb;
    let c = b.for_image(&image).unwrap();
    assert_eq!(
        (c.build_id.as_deref(), c.hooks.delay_busy, c.interrupt.handler),
        (Some("b"), Some(0x4000), dell.interrupt.handler)
    );
    image[0x40] = 0xcc;
    let none = b.for_image(&image).unwrap();
    assert_eq!((none.build_id, none.interrupt.handler), (None, dell.interrupt.handler), "unlisted build: the defaults");
    let twice = builds.replace(r#""hex":"bb""#, r#""hex":"aa""#);
    let ambiguous = Board::parse(&child("t-10", &twice)).unwrap();
    image[0x40] = 0xaa;
    assert!(ambiguous.for_image(&image).unwrap_err().to_string().contains("both match"));
    let bad = builds.replace(r#""id":"b""#, r#""id":"a""#);
    assert!(err(&child("t-11", &bad)).contains("listed twice"));
    let wrong = r#""builds":[{"id":"a","checks":[{"at":"0x1","hex":"aa"}],"dma":{}}],"#;
    assert!(err(&child("t-12", wrong)).contains("unknown key"));
}

#[test]
fn fixed_reads_and_tables_can_be_added_to_the_base() {
    let dell = Board::dell().unwrap();
    let add = r#""fixed_reads":{"status":"learned","add_entries":[{"addr":"0xa0206781","value":"0x1","role":"t"}]},"#;
    let b = Board::parse(&child("t-13", add)).unwrap();
    assert_eq!(b.fixed_reads.len(), dell.fixed_reads.len() + 1);
    assert_eq!(b.fixed_reads.last(), Some(&(0xa020_6781, 1)));
    let twice = add.replace("0xa0206781", &format!("{:#x}", dell.fixed_reads[0].0));
    assert!(err(&child("t-14", &twice)).contains("listed twice"));
    let reg = r#""registers":{"status":"learned","table":"registers/ktc-m27p20p.registers.json","extra":["registers/hp-u28.registers.json"]},"#;
    let r = Board::parse(&child("t-15", reg)).unwrap();
    assert!(r.embedded_table().is_some() && r.registers.extra.len() == 1);
    let (own, base) = (r.load_table().unwrap(), embedded("ktc-m27p20p").unwrap().load_table().unwrap());
    assert!(own.len() >= base.len().min(1), "the extra table is merged without loss");
}

#[test]
fn memory_windows_and_boot_options_are_validated() {
    let ok = r#""memory_windows":[{"base":"0xe0000000","size":"0x1000","fill":"0x60","role":"t"}],"dma":{"status":"measured","noop_modes":[],"withheld":[],"destination_mask":"0x7fffffff"},"#;
    let b = Board::parse(&child("t-16", ok)).unwrap();
    assert_eq!(
        (b.memory_windows.len(), b.memory_windows[0].fill, b.dma.destination_mask),
        (1, 0x60, Some(0x7fff_ffff))
    );
    for bad in ["0x1000", "0xa0000000", "0xb0008000", "0xc0000000", "0x80000000"] {
        let w = ok.replace("0xe0000000", bad);
        assert!(err(&child("t-17", &w)).contains("memory_windows"), "{bad}");
    }
    let two = ok.replace("}],", r#"},{"base":"0xe0000800","size":"0x1000"}],"#);
    assert!(err(&child("t-18", &two)).contains("overlaps"));
    assert!(
        err(&child("t-19", r#""boot":{"status":"measured","app_entry_from_prefix":"0x1ffffff0x"},"#))
            .contains("app_entry_from_prefix")
    );
}

#[test]
fn the_application_milestone_is_read_from_the_prefix_jump() {
    let b = Board::parse(&child(
        "t-20",
        r#""boot":{"status":"measured","app_entry":null,"app_entry_from_prefix":"0x2001c4"},"#,
    ))
    .unwrap();
    let desc = b.identify.descriptor_offset as usize;
    let mut image = vec![0u8; 0x40_0000];
    image[desc..desc + 4].copy_from_slice(&0x30080u32.to_le_bytes());
    // `bg.j 0x29dd5b` as it stands at prefix + 0x1c4 in the Dell dump.
    image[0x30080 + 0x1c4..0x30080 + 0x1c8].copy_from_slice(&[0xe4, 0x13, 0xb7, 0x2f]);
    assert_eq!(b.for_image(&image).unwrap().boot.app_entry, Some(0x29_dd5b));
    image[0x30080 + 0x1c4] = 0;
    assert_eq!(b.for_image(&image).unwrap().boot.app_entry, None, "not a jump: no milestone, no guess");
}

#[test]
fn mutated_children_never_panic() {
    let text = child(
        "t-21",
        r#""builds":[{"id":"a","checks":[{"at":"0x40","hex":"aa"}],"interrupt":{"handler":"0x2000","tick_word":"0x3000"}}],"memory_windows":[{"base":"0xe0000000","size":"0x1000"}],"#,
    );
    let bytes = text.as_bytes();
    let mut seed = 0x1234_5678_u32;
    for _ in 0..2000 {
        seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        let mut m = bytes.to_vec();
        let i = (seed >> 8) as usize % m.len();
        m[i] = b"{}[]\":,0x-9 ntf\\\xff"[(seed >> 4) as usize % 17];
        let _ = Board::parse(&String::from_utf8_lossy(&m));
    }
    for cut in (0..bytes.len()).step_by(5) {
        let _ = Board::parse(&String::from_utf8_lossy(&bytes[..cut]));
    }
}

#[test]
fn boot_blob_partition_is_the_key_and_r2_partition_the_deprecated_alias() {
    let dma = |key: &str| {
        let text = format!(r#""dma":{{"status":"measured","noop_modes":[],"withheld":[],"{key}":"010f"}},"#);
        Board::parse(&child("t-bbp", &text)).unwrap().dma.boot_blob_partition
    };
    assert_eq!(dma("boot_blob_partition"), "010f");
    assert_eq!(dma("r2_partition"), "010f");
}

/// (finding 7): `extends` strips the prose (`notes`, `evidence`) of the base, but not the `evidence` that each
/// `hooks.pm_xdata` row requires: a child that does not replace the list parses and keeps the base's rows.
#[test]
fn a_child_keeps_the_pm_xdata_rows_of_its_base() {
    let base = embedded("dell-up3218k-m2t102").unwrap();
    assert!(!base.hooks.pm_xdata.is_empty(), "the base lists rows");
    let text = child("t-pm", "").replace("dell-up2718q", "dell-up3218k-m2t102");
    let b = Board::parse(&text).unwrap();
    assert_eq!(b.hooks.pm_xdata, base.hooks.pm_xdata);
}

/// A sidecar row the base table lacks keeps its own `assumed_zero` flag and phase when the tables are
/// merged (reporting only: the access union was already right).
#[test]
fn a_sidecar_row_keeps_its_assumed_zero_flag_and_phase() {
    let Some(side) = emu_testkit::repo_file("emulator-rs/data/boards/registers/cooler-master-gp27u.registers.json")
    else {
        return;
    };
    let sidecar = emu_bus::StrictTable::load(&std::fs::read_to_string(side).unwrap()).unwrap();
    let board = embedded("cooler-master-gp27u").unwrap();
    let mut bare = board.clone();
    bare.registers.extra.clear();
    let (stock, merged) = (bare.load_table().unwrap(), board.load_table().unwrap());
    let mut checked = 0;
    for addr in sidecar.addresses().filter(|a| stock.get(*a).is_none()) {
        let (want, got) = (sidecar.get(addr).unwrap(), merged.get(addr).unwrap());
        assert_eq!((got.assumed_zero, &got.phase), (want.assumed_zero, &want.phase), "{addr:#x}");
        checked += usize::from(want.assumed_zero);
    }
    assert!(checked > 0, "the sidecar has assumed-zero rows the base lacks");
}

/// The update file holds the same program as the dump, so it has the Dell's events; other children have none of them.
#[test]
fn only_a_profile_of_the_same_program_takes_over_the_events() {
    let names = |id: &str| embedded(id).unwrap().events.events.keys().cloned().collect::<Vec<_>>();
    assert!(names("dell-up2718q").iter().any(|n| n.starts_with("key_press")));
    assert_eq!(names("dell-up2718q-update"), names("dell-up2718q"));
    assert_ne!(names("ktc-m27p20p"), names("dell-up2718q"));
    assert!(names("hp-u28").iter().all(|n| !n.starts_with("key_press")));
}
