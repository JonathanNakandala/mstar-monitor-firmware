//! Ignored tier: discovery on the Dell UP2718Q and KTC M27P20P images with their register tables REMOVED (the real table
//! files are only read as the answer key, never written), then compared with those tables and the profiles' hooks.
//! Skips cleanly when the image is absent. Run with `--run-ignored all` / `-- --ignored --nocapture`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

use emu_discover::{Config, Options, compare_hooks, compare_rows, discover};
use emu_machine::{Board, embedded};
use emu_testkit::repo_file;

fn image(dir: &str, contains: &str, ext: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    let hit = std::fs::read_dir(root).ok()?.flatten().find(|e| {
        let n = e.file_name().to_string_lossy().into_owned();
        n.contains(contains) && n.ends_with(ext)
    })?;
    emu_core::dump::read(hit.path()).ok()
}

struct Case {
    id: &'static str,
    image: Option<Vec<u8>>,
    table: &'static str,
    steps: u64,
}

fn run_case(c: &Case) -> Option<(emu_discover::Report, emu_discover::Comparison, Board)> {
    let Some(img) = &c.image else {
        eprintln!("skip {}: image not present", c.id);
        return None;
    };
    let board = embedded(c.id).unwrap();
    // The answer key is the table the profile really boots with (its own file plus the Dell rows it extends), read only.
    let real = board.load_table().unwrap();
    assert!(repo_file(c.table).is_some(), "{} missing", c.table);
    let opts = Options {
        cfg: Config { steps: c.steps, poll_stop: u64::MAX },
        use_board_table: false,
        borrow_from: Some(Vec::new()),
        skip_boards: Vec::new(),
        start_table: None,
    };
    let r = discover(img, board.clone(), &emu_discover::Overlay::default(), &opts).unwrap();
    let cmp = compare_rows(&r.proposals, &real);
    println!(
        "{}",
        emu_discover::text(&r)
            .lines()
            .filter(|l| l.starts_with("discover") || l.starts_with("progress") || l.starts_with("candidate"))
            .collect::<Vec<_>>()
            .join("\n")
    );
    println!(
        "{}: real read rows {}, found {}, extra {}, missed {}, access differs {}, precision {:.3}, recall {:.3}",
        c.id,
        cmp.real_read_rows,
        cmp.found.len(),
        cmp.extra.len(),
        cmp.missed.len(),
        cmp.access_differs.len(),
        cmp.precision(),
        cmp.recall()
    );
    println!("  extra: {:x?}", &cmp.extra[..cmp.extra.len().min(20)]);
    let known: Vec<(&'static str, u32)> = [
        ("main_loop", board.hooks.main_loop),
        ("standby", board.hooks.standby),
        ("pm_read", board.hooks.pm_read),
        ("pm_key_xdata", board.hooks.pm_key_xdata),
    ]
    .into_iter()
    .filter_map(|(h, v)| v.map(|v| (h, v)))
    .collect();
    for (h, a, ok) in compare_hooks(&r.candidates, &known) {
        println!("  profile hook {h} {a:#x}: {}", if ok { "among the candidates" } else { "NOT among the candidates" });
    }
    Some((r, cmp, board))
}

#[test]
#[ignore = "needs the Dell full dump"]
fn dell_up2718q_without_its_table() {
    let c = Case {
        id: "dell-up2718q",
        image: image("dell-up2718q", "full-dump", ".bin"),
        table: "emulator-rs/data/boards/dell-up2718q/registers.json",
        steps: std::env::var("DISC_STEPS").ok().and_then(|s| s.parse().ok()).unwrap_or(30_000_000),
    };
    let Some((r, cmp, _)) = run_case(&c) else { return };
    assert!(cmp.recall() > 0.0 && !r.proposals.is_empty());
}

#[test]
#[ignore = "needs the KTC update image"]
fn ktc_m27p20p_without_its_table() {
    let c = Case {
        id: "ktc-m27p20p",
        image: image("ktc-m27p20p", "update-image", ".bin"),
        table: "emulator-rs/data/boards/registers/ktc-m27p20p.registers.json",
        steps: std::env::var("DISC_STEPS").ok().and_then(|s| s.parse().ok()).unwrap_or(30_000_000),
    };
    let Some((r, cmp, _)) = run_case(&c) else { return };
    assert!(cmp.recall() > 0.0 && !r.proposals.is_empty());
}
