//! The KTC's files copied to a folder under another name give the same runs as the built-in board, with no rebuild: a DDC
//! message, the menu walk's states and a video source (ignored tier: boots the KTC image; skips with a message without it).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use emu_testkit::repo_file;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const DATA: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../../data");
const FILES: [(&str, &str); 4] = [
    ("boards/ktc-m27p20p.json", "emulator.json"),
    ("ddc/ktc-m27p20p.json", "ddc.json"),
    ("osd/ktc-m27p20p.json", "osd.json"),
    ("boards/ktc-m27p20p.source.json", "sources.json"),
];
const KEYS: &str = include_str!("../../emu-keys/scripts/ktc_menu_walk.keys");
const SOURCE: &str = r#"{"schema":"emu.source/1","board":"BOARD","devices":{"pc":{"kind":"pc","link":"dp"}},"ports":{"dp1":"pc"},
"signals":{"s":{"timing":"cta:97"}},"timeline":[{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"s"}]}"#;

fn image() -> Option<PathBuf> {
    let found = fs::read_dir(repo_file("firmware-library/mstar/mst9u4/ktc-m27p20p")?).ok()?.flatten().map(|e| e.path());
    found.into_iter().find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains("M2720"))
}

fn emu(roots: &Path, args: &[&str]) -> (bool, String, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_emu")).args(args).env("MSTAR_BOARDS", roots).output().unwrap();
    let text = |b: &[u8]| String::from_utf8_lossy(b).into_owned();
    (out.status.success(), text(&out.stdout), text(&out.stderr))
}

#[test]
#[ignore = "boots the KTC image six times"]
fn a_copied_ktc_folder_runs_like_the_built_in_board() {
    let Some(image) = image() else {
        eprintln!("skip: no KTC image");
        return;
    };
    let image = image.to_str().unwrap();
    let root = std::env::temp_dir().join(format!("emu-cli-board-folder-{}", std::process::id()));
    let dir = root.join("my-ktc");
    fs::create_dir_all(&dir).unwrap();
    for (from, to) in FILES {
        let text = fs::read_to_string(Path::new(DATA).join(from)).unwrap();
        fs::write(dir.join(to), text.replace("\"ktc-m27p20p\"", "\"my-ktc\"")).unwrap();
    }
    let keys = root.join("walk.keys");
    fs::write(&keys, KEYS).unwrap();
    let run = |board: &str| {
        let source = root.join(format!("{board}.source"));
        fs::write(&source, SOURCE.replace("BOARD", board)).unwrap();
        let pictures = root.join(format!("{board}-pictures")).to_str().unwrap().to_owned();
        let (source, keys) = (source.to_str().unwrap(), keys.to_str().unwrap());
        [
            vec!["ddc", image, "--board", board, "--get-vcp", "0x10"],
            vec!["keys", image, "--board", board, "--script", keys, "--osd-render", &pictures],
            vec!["run", image, "--board", board, "--ticks", "20000", "--source", source],
        ]
        .map(|args| {
            let (ok, out, err) = emu(&root, &args);
            assert!(ok, "{args:?}: {err}");
            assert!(!out.trim().is_empty(), "{args:?} printed nothing");
            out.replace(board, "BOARD")
        })
    };
    let pictures = |board: &str| {
        let files = fs::read_dir(root.join(format!("{board}-pictures"))).unwrap().map(|e| e.unwrap().path());
        let mut all: Vec<_> = files.map(|p| (p.file_name().unwrap().to_owned(), fs::read(&p).unwrap())).collect();
        all.sort();
        all
    };
    let (own, built_in) = std::thread::scope(|s| {
        let own = s.spawn(|| run("my-ktc"));
        (run("ktc-m27p20p"), own.join().unwrap())
    });
    let drawn = pictures("my-ktc");
    assert!(drawn.iter().any(|f| f.1.starts_with(b"\x89PNG")), "no picture was drawn");
    assert!(drawn == pictures("ktc-m27p20p"), "the pictures differ");
    assert!(own.first().unwrap().contains("ended replied"), "{own:?}");
    assert_eq!(own, built_in);
    fs::remove_file(dir.join("ddc.json")).unwrap();
    let (ok, _, err) = emu(&root, &["ddc", image, "--board", "my-ktc", "--get-vcp", "0x10"]);
    assert!(!ok && err.contains("my-ktc has no DDC map yet"), "{err}");
    fs::remove_dir_all(&root).unwrap();
}
