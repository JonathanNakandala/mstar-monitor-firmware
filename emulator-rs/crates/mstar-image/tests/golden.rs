//! Golden rows `tests/golden/layout.tsv`, produced by the Python reference; pytest reads the same file.
//! Rows whose image is absent or different (size or hash prefix) are skipped. Offsets, lengths and ids only.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_image::locate;
use sha2::{Digest, Sha256};
use std::path::PathBuf;

fn repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn render(data: &[u8]) -> String {
    match locate(data) {
        Ok(l) => {
            let words: Vec<String> = l.desc.iter().map(|w| format!("{w:08x}")).collect();
            let ents: Vec<String> = l
                .entries
                .iter()
                .map(|e| format!("{:04x}:{:x}:{:x}:{:x}", e.ident, e.address, e.length, e.flags))
                .collect();
            format!("ok\t{}\t{}\t{}\t{}\t{}", l.table_at, l.prefix, l.descriptor_at, words.join(","), ents.join(","))
        }
        // The Python class name is `BoundsError` or `FormatError`.
        Err(e) => format!("err\t{}\t{e}", if e.is_bounds() { "BoundsError" } else { "FormatError" }),
    }
}

#[test]
fn golden_layout_rows() {
    let text =
        std::fs::read_to_string(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/golden/layout.tsv")).unwrap();
    let (mut checked, mut skipped) = (0, 0);
    for line in text.lines().filter(|l| !l.starts_with('#') && !l.is_empty()) {
        let (head, expected) = {
            let cols: Vec<&str> = line.splitn(4, '\t').collect();
            ((cols[0], cols[1], cols[2]), cols[3])
        };
        let Ok(data) = emu_core::dump::read(repo().join(head.0)) else {
            skipped += 1;
            continue;
        };
        let digest = Sha256::digest(&data);
        let prefix = format!("{:016x}", u64::from_be_bytes(digest[..8].try_into().unwrap()));
        if data.len().to_string() != head.1 || prefix != head.2 {
            skipped += 1;
            continue;
        }
        assert_eq!(render(&data), expected, "{}", head.0);
        checked += 1;
    }
    eprintln!("golden layout rows: {checked} checked, {skipped} skipped");
}
