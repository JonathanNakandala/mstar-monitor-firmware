//! Ignored tier: the golden transcript on the Dell UP2718Q stock dump (`firmware-library/UP2718Q-full-1.bin`; skips with a
//! message when it is absent). The keys are the walk (shortcut bar, then the main menu) and the digests are the
//! renderer's own; the report text is vendor code, so only its size goes into the golden file.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, check_golden, transcript_with};
use emu_testkit::repo_file;
use serde_json::Value;

/// Replaces the text of a report by its line count.
fn without_report_text(line: &str) -> String {
    let mut v: Value = serde_json::from_str(line).unwrap();
    if v["op"] == "report" {
        let n = v["result"]["text"].as_str().map_or(0, |t| t.lines().count());
        v["result"]["text"] = Value::from(format!("({n} lines)"));
    }
    v.to_string()
}

#[test]
#[ignore = "boots the Dell stock dump (cached boot) and runs about 40,000 ticks"]
fn the_dell_transcript_matches_the_golden_file() {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let cache = image.parent().and_then(|p| p.parent()).map(|r| r.join(".emu-cache"));
    let dir = Dir::new("dell");
    let input = include_str!("golden/dell.in.jsonl");
    let got = transcript_with(input, &dir.0.join("scratch"), cache, &[("{IMAGE}", image.to_str().unwrap())]);
    let got: Vec<String> = got.iter().map(|l| without_report_text(l)).collect();
    assert!(dir.0.join("scratch/frames/settled.png").is_file(), "the picture is written below the scratch folder");
    check_golden("dell.out.jsonl", &got);
}

#[test]
#[ignore = "boots the Dell stock dump (cached boot) and runs about 20,000 ticks"]
fn the_dell_phase_2_transcript_matches_the_golden_file() {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let cache = image.parent().and_then(|p| p.parent()).map(|r| r.join(".emu-cache"));
    let dir = Dir::new("dell2");
    let input = include_str!("golden/dell2.in.jsonl");
    let got = transcript_with(input, &dir.0.join("scratch"), cache, &[("{IMAGE}", image.to_str().unwrap())]);
    check_golden("dell2.out.jsonl", &got);
}
