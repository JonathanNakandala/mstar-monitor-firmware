//! Shared helpers: the real repository root and throwaway synthetic roots.
#![allow(dead_code)]
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::doc_markdown)]

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

pub(crate) fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").canonicalize().unwrap()
}

const TARGETS: &str = "compiler/targets";

/// A temporary repository root holding copies of the real core, SoC, Dell overlay and Dell profile.
pub(crate) struct Fixture {
    pub(crate) root: PathBuf,
}

impl Fixture {
    pub(crate) fn new() -> Self {
        static N: AtomicU32 = AtomicU32::new(0);
        let root = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!(
            "synthetic-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        let _ = fs::remove_dir_all(&root);
        let real = repo_root();
        for rel in [
            format!("{TARGETS}/cores/aeon-r2.json"),
            format!("{TARGETS}/socs/mst9u4.json"),
            format!("{TARGETS}/socs/mst9u5.json"),
            format!("{TARGETS}/boards/dell-up2718q.json"),
            "emulator-rs/data/boards/dell-up2718q.json".to_owned(),
            "emulator-rs/data/isa/aeon_r2_confidence.json".to_owned(),
        ] {
            let to = root.join(&rel);
            fs::create_dir_all(to.parent().unwrap()).unwrap();
            fs::copy(real.join(&rel), to).unwrap();
        }
        Self { root }
    }

    pub(crate) fn write(&self, rel: &str, text: &str) {
        let to = self.root.join(rel);
        fs::create_dir_all(to.parent().unwrap()).unwrap();
        fs::write(to, text).unwrap();
    }

    pub(crate) fn board(&self, id: &str, text: &str) {
        self.write(&format!("{TARGETS}/boards/{id}.json"), text);
    }

    /// A minimal `emu.board/1` profile for a synthetic board.
    pub(crate) fn profile(&self, id: &str, soc: &str, flash: u64) {
        let text = format!(r#"{{"schema":"emu.board/1","id":"{id}","soc":"{soc}","flash":{{"size":{flash}}}}}"#);
        self.write(&format!("emulator-rs/data/boards/{id}.json"), &text);
    }
}
