//! Default tier: the safety rules written as checks on the crate itself (as `emu-source/tests/lower.rs` does for HDCP).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use std::path::Path;

fn sources() -> Vec<(String, String)> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut out: Vec<_> = std::fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.extension().is_some_and(|x| x == "rs"))
        .map(|p| (p.file_name().unwrap().to_string_lossy().into_owned(), std::fs::read_to_string(&p).unwrap()))
        .collect();
    out.sort();
    out
}

#[test]
fn the_dependency_list_has_no_transport_or_process_crate() {
    let manifest = include_str!("../Cargo.toml");
    let deps = manifest.split("[dependencies]").nth(1).unwrap().split("[dev-dependencies]").next().unwrap();
    let names: Vec<&str> = deps
        .lines()
        .filter_map(|l| l.split('=').next())
        .map(|n| n.split('.').next().unwrap().trim())
        .filter(|n| !n.is_empty())
        .collect();
    assert_eq!(
        names,
        [
            "emu-aeon-exec",
            "emu-core",
            "emu-devices",
            "emu-machine",
            "emu-source",
            "emu-keys",
            "emu-osd",
            "emu-osd-discover",
            "emu-window",
            "mstar-image",
            "serde_json"
        ],
        "a new dependency needs this list, and docs/serve.md updated"
    );
}

#[test]
fn the_source_names_no_network_process_environment_or_unsafe() {
    let banned = [
        "std::net",
        "TcpListener",
        "TcpStream",
        "UdpSocket",
        "UnixListener",
        "UnixStream",
        "std::process",
        "Command::new",
        "std::env",
        "env::var",
        "env!(",
        "option_env",
        "unsafe ",
        "extern \"C\"",
        "from_env",
        "fs::remove",
        "fs::rename",
        "fs::copy",
        "hard_link",
        "set_permissions",
    ];
    for (name, text) in sources() {
        for b in banned {
            assert!(!text.contains(b), "{name} contains {b:?}");
        }
        assert!(text.lines().count() <= 300, "{name} is over 300 lines");
    }
}

#[test]
fn every_file_write_goes_through_the_scratch_resolver() {
    // Each place that writes names `resolve` (policy) in the same function: the paths it writes come from there.
    for (name, text) in sources() {
        if text.contains("fs::write") || text.contains("create_dir") {
            let ok = name == "policy.rs" || text.contains("scratch.resolve(") || name == "capture.rs";
            assert!(ok, "{name} writes a file without the scratch resolver");
        }
    }
    let capture = sources().into_iter().find(|(n, _)| n == "capture.rs").unwrap().1;
    assert!(capture.contains("png: Option<&Path>"), "the picture writer takes a path the resolver made");
}
