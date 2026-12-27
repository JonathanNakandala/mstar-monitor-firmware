//! A board of the user's own, from a folder: found, loaded with the files beside it, and held to the rules.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use emu_machine::{Board, DdcMap, embedded, embedded_ids};
use std::fs;
use std::path::{Path, PathBuf};

const DATA: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../../data");

/// A folder `name` in a new temporary directory, holding the KTC's profile under that name.
fn folder(test: &str, name: &str) -> (PathBuf, PathBuf) {
    let root = std::env::temp_dir().join(format!("emu-board-folder-{}-{test}", std::process::id()));
    let _ = fs::remove_dir_all(&root);
    let dir = root.join(name);
    fs::create_dir_all(dir.join("registers")).unwrap();
    copy("boards/ktc-m27p20p.json", &dir.join("emulator.json"), name);
    (root, dir)
}

fn copy(from: &str, to: &Path, id: &str) {
    let text = fs::read_to_string(Path::new(DATA).join(from)).unwrap();
    fs::write(to, text.replace("\"ktc-m27p20p\"", &format!("\"{id}\""))).unwrap();
}

#[test]
fn a_folder_is_found_by_path_and_by_name_and_equals_the_built_in_board() {
    let (root, dir) = folder("find", "my-ktc");
    let by_path = Board::find_in(dir.to_str().unwrap(), &[]).unwrap();
    let by_name = Board::find_in("my-ktc", &[root.join("empty"), root.clone()]).unwrap();
    let ktc = embedded("ktc-m27p20p").unwrap();
    for b in [&by_path, &by_name] {
        assert!(b.in_folder() && b.id == "my-ktc");
        let mut same = (*b).clone();
        same.id.clone_from(&ktc.id);
        assert_eq!((&same.hooks, &same.boot, &same.fixed_reads), (&ktc.hooks, &ktc.boot, &ktc.fixed_reads));
        assert_eq!(b.load_table().unwrap().len(), ktc.load_table().unwrap().len());
    }
    assert!(Board::find_in("my-ktc", &[]).unwrap_err().to_string().contains("MSTAR_BOARDS"));
}

#[test]
fn the_ddc_map_comes_from_the_folder_and_never_from_the_dell() {
    let (_root, dir) = folder("ddc", "my-ktc");
    let bare = Board::load_dir(&dir).unwrap();
    assert_eq!(DdcMap::for_board(&bare).unwrap(), None);
    assert!(DdcMap::for_run(&bare).unwrap_err().contains("my-ktc has no DDC map yet: add ddc.json"));
    copy("ddc/ktc-m27p20p.json", &dir.join("ddc.json"), "my-ktc");
    let ktc = DdcMap::for_board(&embedded("ktc-m27p20p").unwrap()).unwrap();
    assert!(ktc.is_some() && ktc != Some(DdcMap::default()));
    assert_eq!(DdcMap::for_board(&bare).unwrap(), ktc);
    fs::write(dir.join("ddc.json"), "{").unwrap();
    assert!(DdcMap::for_board(&bare).is_err());
}

#[test]
fn every_built_in_board_has_its_own_map_or_none() {
    let dell = DdcMap::default();
    for id in embedded_ids() {
        let map = DdcMap::for_board(&embedded(id).unwrap()).unwrap();
        assert_eq!(map.as_ref() == Some(&dell), id.starts_with("dell-up2718q"), "{id}");
    }
    assert!(DdcMap::for_run(&embedded("lg-28mq780").unwrap()).unwrap_err().contains("emu ddc"));
    assert!(DdcMap::for_run(&embedded("hp-u28").unwrap()).unwrap_err().contains("has no DDC map yet"));
}

#[test]
fn a_folder_cannot_take_a_built_in_id_or_read_outside_itself() {
    let (_root, dir) = folder("rules", "ktc-m27p20p");
    assert!(Board::load_dir(&dir).unwrap_err().to_string().contains("built-in"));
    let (root, dir) = folder("outside", "my-ktc");
    let profile = dir.join("emulator.json");
    let text = fs::read_to_string(&profile).unwrap();
    let table = "registers/ktc-m27p20p.registers.json";
    assert!(text.contains(table));
    for outside in ["../table.json", "/etc/hosts", "registers/../../table.json"] {
        fs::write(&profile, text.replace(table, outside)).unwrap();
        assert!(Board::load_dir(&dir).unwrap_err().to_string().contains("outside the folder"), "{outside}");
    }
    assert!(Board::find_in("../my-ktc", &[root.join("my-ktc")]).is_err());
}

#[test]
fn a_table_in_the_folder_goes_before_the_built_in_one_of_the_same_name() {
    let (_root, dir) = folder("table", "my-ktc");
    let built_in = Board::load_dir(&dir).unwrap().load_table().unwrap().len();
    fs::copy(
        Path::new(DATA).join("boards/registers/bare-aeon.registers.json"),
        dir.join("registers/ktc-m27p20p.registers.json"),
    )
    .unwrap();
    assert!(Board::load_dir(&dir).unwrap().load_table().unwrap().len() < built_in);
}
