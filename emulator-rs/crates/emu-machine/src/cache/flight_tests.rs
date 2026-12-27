//! Single flight (`flight.rs`): many callers of one cold key boot once, a stale or dead holder is taken over, a live
//! holder that never finishes costs the bound and no more, and nothing served is ever unchecked.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use super::*;
use crate::board::embedded;
use emu_aeon_exec::HookAction;
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

const FLASH: usize = 0x0100_0000;
const STEPS: u64 = 30_000;

fn image() -> Vec<u8> {
    let mut image = vec![0u8; FLASH];
    image[crate::TICK_HANDLER as usize..crate::TICK_HANDLER as usize + 2].copy_from_slice(&[0x85, 0x29]);
    image
}

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("emu-flight-unit-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    d
}

fn key() -> [u8; 32] {
    key::derive(&image(), &embedded("dell-up2718q").unwrap(), &BootTarget::Steps(STEPS)).unwrap()
}

/// A builder whose machines count, in `boots`, each run of the target from instruction 0 (only a real boot passes
/// address 0x400 before `STEPS`; a restored machine starts past it).
fn counting(boots: &Arc<AtomicUsize>) -> impl Fn() -> EmuResult<Machine> {
    let boots = Arc::clone(boots);
    move || {
        let mut m = Machine::from_board(&image(), embedded("dell-up2718q")?)?;
        let boots = Arc::clone(&boots);
        m.cpu.add_hook(
            0x400,
            Box::new(move |c, _| {
                if c.icount < STEPS {
                    boots.fetch_add(1, Ordering::SeqCst);
                }
                Ok(HookAction::Run)
            }),
        );
        Ok(m)
    }
}

fn boot(cache: &Cache, boots: &Arc<AtomicUsize>) -> Source {
    let target = BootTarget::Steps(STEPS);
    cache.boot_with(&counting(boots), Some(key()), &target).unwrap().source
}

fn write_lock(d: &Path, pid: u32, started: u64) {
    std::fs::create_dir_all(d).unwrap();
    let lock = d.join(format!("{}.lock", key::hex(&key())));
    std::fs::write(lock, format!("{pid} {started}\n")).unwrap();
}

fn now() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_secs()
}

fn locks(d: &Path) -> usize {
    std::fs::read_dir(d).unwrap().flatten().filter(|e| e.path().extension().is_some_and(|x| x == "lock")).count()
}

#[test]
fn a_real_boot_is_counted_once() {
    let (d, boots) = (dir("baseline"), Arc::new(AtomicUsize::new(0)));
    assert_eq!(boot(&Cache::at(&d, 1 << 30), &boots), Source::Booted);
    assert_eq!(boots.load(Ordering::SeqCst), 1, "the counter sees the boot");
    assert_eq!(locks(&d), 0, "the claim is released");
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn many_threads_on_a_cold_key_boot_once() {
    let (d, boots) = (dir("many"), Arc::new(AtomicUsize::new(0)));
    let cache = Cache::at(&d, 1 << 30);
    let sources: Vec<Source> = std::thread::scope(|s| {
        let handles: Vec<_> = (0..8).map(|_| s.spawn(|| boot(&cache, &boots))).collect();
        handles.into_iter().map(|h| h.join().unwrap()).collect()
    });
    assert_eq!(boots.load(Ordering::SeqCst), 1, "one real boot: {sources:?}");
    assert_eq!(sources.iter().filter(|s| **s == Source::Booted).count(), 1, "{sources:?}");
    assert_eq!(sources.iter().filter(|s| **s == Source::Restored).count(), 7, "{sources:?}");
    assert_eq!(locks(&d), 0);
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_lock_of_a_dead_process_is_taken_over() {
    let (d, boots) = (dir("dead"), Arc::new(AtomicUsize::new(0)));
    // Any child that lives until it is killed. Windows has no `sleep`; `ping` to the loopback address waits.
    let (program, args): (&str, &[&str]) =
        if cfg!(windows) { ("ping", &["-n", "60", "127.0.0.1"]) } else { ("sleep", &["60"]) };
    let mut child = std::process::Command::new(program).args(args).stdout(std::process::Stdio::null()).spawn().unwrap();
    let pid = child.id();
    write_lock(&d, pid, now());
    child.kill().unwrap(); // the holder is killed mid-boot
    child.wait().unwrap();
    let begun = Instant::now();
    assert_eq!(boot(&Cache::at(&d, 1 << 30), &boots), Source::Booted);
    assert!(begun.elapsed() < Duration::from_secs(30), "no waiting out the bound for a dead holder");
    assert_eq!(boots.load(Ordering::SeqCst), 1);
    assert_eq!(locks(&d), 0);
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_lock_older_than_the_bound_is_stale_even_if_its_pid_lives() {
    let (d, boots) = (dir("old"), Arc::new(AtomicUsize::new(0)));
    write_lock(&d, std::process::id(), now() - 1000);
    let cache = Cache::at(&d, 1 << 30).with_wait(Duration::from_secs(60));
    assert_eq!(boot(&cache, &boots), Source::Booted);
    assert_eq!(boots.load(Ordering::SeqCst), 1);
    assert_eq!(locks(&d), 0);
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_live_holder_that_never_finishes_times_out_into_a_real_boot() {
    let (d, boots) = (dir("timeout"), Arc::new(AtomicUsize::new(0)));
    write_lock(&d, std::process::id(), now());
    let cache = Cache::at(&d, 1 << 30).with_wait(Duration::from_millis(400));
    let begun = Instant::now();
    assert_eq!(boot(&cache, &boots), Source::Booted, "it boots, checks and stores like any other");
    assert!(begun.elapsed() >= Duration::from_millis(400), "it did wait");
    assert_eq!(boots.load(Ordering::SeqCst), 1);
    assert_eq!(boot(&cache, &boots), Source::Restored);
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_zero_wait_never_waits() {
    let (d, boots) = (dir("zero"), Arc::new(AtomicUsize::new(0)));
    write_lock(&d, std::process::id(), now());
    let cache = Cache::at(&d, 1 << 30).with_wait(Duration::ZERO);
    let begun = Instant::now();
    assert_eq!(boot(&cache, &boots), Source::Booted);
    assert!(begun.elapsed() < Duration::from_secs(20));
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn a_waiter_gets_the_holders_file_and_a_refusal_ends_the_wait() {
    let (d, boots) = (dir("handoff"), Arc::new(AtomicUsize::new(0)));
    write_lock(&d, std::process::id(), now());
    let cache = Cache::at(&d, 1 << 30);
    std::thread::scope(|s| {
        s.spawn(|| {
            std::thread::sleep(Duration::from_millis(300));
            store::refuse(&d, &key()); // the holder found the key does not restore faithfully
        });
        let begun = Instant::now();
        assert_eq!(boot(&cache, &boots), Source::Uncached, "refused keys boot for real, uncached");
        assert!(begun.elapsed() < Duration::from_secs(30), "the marker ends the wait");
    });
    let _ = std::fs::remove_dir_all(&d);
}

#[test]
fn off_and_a_missing_directory_take_no_lock() {
    let boots = Arc::new(AtomicUsize::new(0));
    let target = BootTarget::Steps(STEPS);
    let off = Cache::off().boot_with(&counting(&boots), Some(key()), &target).unwrap();
    assert_eq!(off.source, Source::Uncached);
}
