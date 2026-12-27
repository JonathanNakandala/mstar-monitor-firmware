//! Unit tests of the cache on a made-up image (nop sled, no firmware): keys, the checked file, atomic and concurrent
//! writes, eviction, and a boot that is restored the second time with the same bytes as the real one.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use super::*;
use crate::board::embedded;
use emu_core::EmuResult;
use std::time::{Duration, SystemTime};

const FLASH: usize = 0x0100_0000;
const JR_R9: [u8; 2] = [0x85, 0x29];

fn image() -> Vec<u8> {
    let mut image = vec![0u8; FLASH];
    image[crate::TICK_HANDLER as usize..crate::TICK_HANDLER as usize + 2].copy_from_slice(&JR_R9);
    image
}

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("emu-cache-unit-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    d
}

fn target() -> BootTarget {
    BootTarget::Steps(30_000)
}

fn key_of(image: &[u8], id: &str, t: &BootTarget) -> [u8; 32] {
    key::derive(image, &embedded(id).unwrap(), t).unwrap()
}

#[test]
fn the_key_follows_every_input_and_nothing_else() {
    let (img, base) = (image(), key_of(&image(), "dell-up2718q", &target()));
    assert_eq!(base, key_of(&img, "dell-up2718q", &target()), "same inputs, same key");
    let mut other = image();
    other[12345] ^= 1;
    assert_ne!(base, key_of(&other, "dell-up2718q", &target()), "one image byte");
    assert_ne!(base, key_of(&img, "ktc-m27p20p", &target()), "the board");
    assert_ne!(base, key_of(&img, "dell-up2718q", &BootTarget::Steps(30_001)), "the steps");
    assert_ne!(base, key_of(&img, "dell-up2718q", &BootTarget::Phase(Phase::App)), "the target kind");
    let limit = |limit| BootTarget::Pc { stops: vec![0x26_4bc1], limit };
    assert_ne!(key_of(&img, "dell-up2718q", &limit(1)), key_of(&img, "dell-up2718q", &limit(2)), "the budget");
}

#[test]
fn a_board_with_a_different_content_has_a_different_digest() {
    let a = embedded("dell-up2718q").unwrap();
    let mut b = a.clone();
    b.hooks.main_loop = Some(0x1234);
    assert_ne!(key::board_digest(&a).unwrap(), key::board_digest(&b).unwrap());
    assert_eq!(key::board_digest(&a).unwrap(), key::board_digest(&embedded("dell-up2718q").unwrap()).unwrap());
}

#[test]
fn the_file_checks_length_checksum_key_format_and_magic() {
    let key = [7u8; 32];
    let good = store::encode(&key, b"payload bytes");
    assert_eq!(store::check(&good, &key), Some(&b"payload bytes"[..]));
    assert_eq!(store::check(&good, &[8u8; 32]), None, "another key");
    assert_eq!(store::check(&good[..good.len() - 1], &key), None, "truncated");
    assert_eq!(store::check(&[good.clone(), vec![0]].concat(), &key), None, "extended");
    let mut flipped = good.clone();
    *flipped.last_mut().unwrap() ^= 1;
    assert_eq!(store::check(&flipped, &key), None, "payload bit");
    let mut format = good.clone();
    format[8] = format[8].wrapping_add(1);
    assert_eq!(store::check(&format, &key), None, "format number bumped");
    let mut magic = good;
    magic[0] = b'X';
    assert_eq!(store::check(&magic, &key), None, "magic");
    assert_eq!(store::check(&[], &key), None, "empty");
}

#[test]
fn a_corrupted_file_is_a_miss_removed_and_replaced_by_a_real_boot() {
    let d = dir("corrupt");
    let cache = Cache::at(&d, 1 << 30);
    let (img, board) = (image(), embedded("dell-up2718q").unwrap());
    assert_eq!(cache.boot(&img, &board, &target()).unwrap().source, Source::Booted);
    let path = store::path_of(&d, &key_of(&img, "dell-up2718q", &target()));
    let mut bytes = emu_core::dump::read(&path).unwrap();
    let mid = bytes.len() / 2;
    bytes[mid] ^= 0xFF;
    std::fs::write(&path, &bytes).unwrap();
    let again = cache.boot(&img, &board, &target()).unwrap();
    assert_eq!(again.source, Source::Booted, "a bad file is not restored");
    assert_eq!(cache.boot(&img, &board, &target()).unwrap().source, Source::Restored, "and was overwritten");
    assert_eq!(again.machine.cpu.icount, cache.boot(&img, &board, &target()).unwrap().machine.cpu.icount);
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn restored_equals_booted_byte_for_byte_and_after_more_steps() {
    let d = dir("equal");
    let cache = Cache::at(&d, 1 << 30);
    let (img, board) = (image(), embedded("dell-up2718q").unwrap());
    let mut fresh = Cache::off().boot(&img, &board, &target()).unwrap();
    assert_eq!(fresh.source, Source::Uncached);
    assert_eq!(cache.boot(&img, &board, &target()).unwrap().source, Source::Booted);
    let mut restored = cache.boot(&img, &board, &target()).unwrap();
    assert_eq!(restored.source, Source::Restored);
    assert_eq!(fresh.machine.snapshot(), restored.machine.snapshot());
    fresh.machine.step(20_000).unwrap();
    restored.machine.step(20_000).unwrap();
    assert_eq!(fresh.machine.snapshot(), restored.machine.snapshot());
    assert_eq!(fresh.machine.state_fields_with(true, true), restored.machine.state_fields_with(true, true));
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn concurrent_writers_leave_one_valid_file_and_no_temporaries() {
    let d = dir("threads");
    let (key, payload) = ([9u8; 32], vec![0xA5u8; 300_000]);
    std::thread::scope(|s| {
        for _ in 0..8 {
            s.spawn(|| {
                for _ in 0..5 {
                    store::write(&d, &key, &payload, 1 << 30).unwrap();
                    if let Some(read) = store::read(&d, &key) {
                        assert_eq!(read, payload, "a reader never sees a partial file");
                    }
                }
            });
        }
    });
    assert_eq!(store::read(&d, &key).unwrap(), payload);
    let names: Vec<String> =
        std::fs::read_dir(&d).unwrap().flatten().map(|e| e.file_name().to_string_lossy().into_owned()).collect();
    assert!(names.iter().all(|n| !n.starts_with(".tmp-")), "{names:?}");
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn eviction_removes_the_least_recently_used_and_keeps_the_new_file() {
    let d = dir("evict");
    let payload = vec![1u8; 1000];
    let keys: Vec<[u8; 32]> = (0..4u8).map(|i| [i; 32]).collect();
    for (i, key) in keys.iter().take(3).enumerate() {
        store::write(&d, key, &payload, u64::MAX).unwrap();
        let age = Duration::from_secs(1000 - 100 * i as u64);
        let file = std::fs::File::options().write(true).open(store::path_of(&d, key)).unwrap();
        file.set_modified(SystemTime::now() - age).unwrap();
    }
    let size = std::fs::metadata(store::path_of(&d, &keys[0])).unwrap().len();
    store::write(&d, &keys[3], &payload, size * 2 + size / 2).unwrap();
    let present: Vec<bool> = keys.iter().map(|k| store::path_of(&d, k).exists()).collect();
    assert_eq!(present, [false, false, true, true], "the two oldest went, the written one stayed");
    store::write(&d, &keys[0], &payload, 1).unwrap();
    assert!(store::path_of(&d, &keys[0]).exists(), "even over the cap the written file stays");
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_hit_refreshes_the_modification_time() {
    let d = dir("lru");
    let key = [3u8; 32];
    store::write(&d, &key, b"x", u64::MAX).unwrap();
    let path = store::path_of(&d, &key);
    let old = SystemTime::now() - Duration::from_secs(5000);
    std::fs::File::options().write(true).open(&path).unwrap().set_modified(old).unwrap();
    assert!(store::read(&d, &key).is_some());
    assert!(std::fs::metadata(&path).unwrap().modified().unwrap() > old + Duration::from_secs(4000));
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn the_cache_directory_ignores_itself_and_the_default_one_is_git_ignored() {
    let d = dir("ignore");
    store::write(&d, &[1u8; 32], b"x", u64::MAX).unwrap();
    assert!(std::fs::read_to_string(d.join(".gitignore")).unwrap().lines().any(|l| l == "*"));
    let _ = std::fs::remove_dir_all(&d);
    let Some(default) = store::default_dir().filter(|_| std::env::var_os("EMU_CACHE_DIR").is_none()) else { return };
    assert!(default.ends_with(".emu-cache"), "{default:?}");
    let root = default.parent().unwrap();
    let probe = std::process::Command::new("git")
        .arg("-C")
        .arg(root)
        .args(["check-ignore", "-q"])
        .arg(default.join("x.emsc"))
        .status();
    if let Ok(status) = probe {
        assert_ne!(status.code(), Some(1), "git must ignore {}", default.display());
    }
    let text = std::fs::read_to_string(root.join(".gitignore")).unwrap();
    assert!(
        text.lines().any(|l| l.trim().trim_start_matches('/') == ".emu-cache/"),
        "root .gitignore lists .emu-cache/"
    );
}

/// A machine whose behaviour depends on state the snapshot does not hold: a hook counts its calls, a later hook loads
/// the count into r3. Booted (the early hook ran) and restored (it did not) machines differ after the later hook.
fn hidden_state_machine() -> EmuResult<Machine> {
    use emu_aeon_exec::HookAction;
    let count = std::rc::Rc::new(std::cell::Cell::new(0u32));
    let mut m = Machine::from_board(&image(), embedded("dell-up2718q")?)?;
    let early = std::rc::Rc::clone(&count);
    m.cpu.add_hook(
        0x400,
        Box::new(move |_, _| {
            early.set(early.get() + 1);
            Ok(HookAction::Run)
        }),
    );
    m.cpu.add_hook(
        crate::TICK_HANDLER,
        Box::new(move |c, _| {
            c.r[3] = count.get();
            Ok(HookAction::Run)
        }),
    );
    Ok(m)
}

#[test]
fn state_outside_the_snapshot_is_caught_marked_and_never_served() {
    let d = dir("hidden");
    let cache = Cache::at(&d, 1 << 30);
    let target = BootTarget::Steps(30_000);
    let key = key_of(&image(), "dell-up2718q", &target);
    let first = cache.boot_with(&hidden_state_machine, Some(key), &target).unwrap();
    assert_eq!(first.source, Source::Uncached, "the check refuses it");
    assert!(store::refused(&d, &key), "and says so");
    assert!(!store::path_of(&d, &key).exists(), "nothing was stored");
    let second = cache.boot_with(&hidden_state_machine, Some(key), &target).unwrap();
    assert_eq!(second.source, Source::Uncached, "later calls boot for real without the check");
    assert_eq!(first.machine.snapshot(), second.machine.snapshot());
    let honest = cache.boot(&image(), &embedded("dell-up2718q").unwrap(), &BootTarget::Steps(30_001)).unwrap();
    assert_eq!(honest.source, Source::Booted, "an ordinary boot passes the check");
    let _ = std::fs::remove_dir_all(&d);
}
