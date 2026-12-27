//! And the boot snapshot cache: whether the PM peer is attached is part of the cache key (the board profile's
//! content, which the opt-out and the evidence-only switch change) and of the cached snapshot (its link footer), so a
//! boot with the peer is never served for a boot without it and the other way round. Needs the KTC image of the
//! git-ignored firmware library (a short boot of one million instructions); skips with a message when it is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{BootTarget, Cache, Source};
use emu_machine::embedded;
use emu_testkit::repo_file;

fn image(id: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{id}"))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains("update-image") && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image of {id}");
    None
}

#[test]
fn the_peer_attach_state_is_in_the_cache_key_and_the_cached_snapshot() {
    for id in ["ktc-m27p20p", "cooler-master-gp27u"] {
        one(id);
    }
}

fn one(id: &str) {
    let Some(img) = image(id) else { return };
    let dir = std::env::temp_dir().join(format!("emu-cache-mbx4-{id}-{}", std::process::id()));
    let cache = Cache::at(&dir, 1 << 30);
    let t = BootTarget::Steps(1_000_000);
    let on = embedded(id).unwrap();
    let boot = |b: &emu_machine::Board| cache.boot(&img, b, &t).unwrap();

    let first = boot(&on);
    assert_eq!(first.source, Source::Booted);
    assert!(first.machine.pm_status().is_some(), "attached by default");
    // The same switch positions are a hit, with the link in the restored machine.
    let again = boot(&on);
    assert_eq!(again.source, Source::Restored);
    assert!(again.machine.pm_status().is_some(), "the cached snapshot carries the link");
    assert_eq!(again.machine.snapshot(), first.machine.snapshot());
    // Each other position is a miss and has the machine it names.
    let (off_board, evidence_board) = (on.clone().without_pm_peer(), on.clone().pm_peer_evidence_only());
    let off = boot(&off_board);
    assert_eq!(off.source, Source::Booted, "the opt-out is another key");
    assert!(off.machine.pm_status().is_none());
    let evidence = boot(&evidence_board);
    if !on.pm_peer().unwrap().acks.is_empty() {
        assert_eq!(evidence.source, Source::Booted, "{id}: the evidence-only variant is another key");
    }
    assert!(evidence.machine.pm_status().is_some());
    assert_eq!(boot(&off_board).source, Source::Restored);
    let _ = std::fs::remove_dir_all(&dir);
}
