//! Single flight: of the processes that miss the same key at once, one boots and stores, the others wait for its file.
//!
//! The claim is an advisory file `<key hex>.lock`, created with `create_new` (`O_EXCL`), holding the holder's pid and
//! start time. A waiter polls for the stored file (or the refusal marker). It takes the claim over if the lock is stale
//! (its pid is gone, or it is older than the wait bound) and boots for real if the wait runs out. The lock only saves
//! work: the checksum and the canary still decide what is served, and a boot nobody waited for is never wrong.

use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const POLL: Duration = Duration::from_millis(50);
/// How often a waiter asks whether the holder's process is still there (it starts a process, so not every poll).
const ALIVE_EVERY: Duration = Duration::from_secs(1);

/// The default wait bound, also the age after which a lock counts as stale.
pub(super) const DEFAULT_WAIT: Duration = Duration::from_secs(120);

/// What a caller that missed the key gets.
pub(super) enum Flight {
    /// This caller holds the claim and must boot and store; dropping the claim releases it.
    Claimed(Claim),
    /// Another holder finished or gave up (a file or a refusal marker is there): look again.
    Ready,
    /// The wait ran out: boot for real.
    TimedOut,
}

/// A held lock file, removed on drop (also when the boot panics).
pub(super) struct Claim(PathBuf);

impl Drop for Claim {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}

fn lock_path(dir: &Path, key: &[u8; 32]) -> PathBuf {
    dir.join(format!("{}.lock", super::key::hex(key)))
}

fn now_secs() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}

fn try_create(path: &Path) -> std::io::Result<()> {
    use std::io::Write;
    let mut file = std::fs::File::options().write(true).create_new(true).open(path)?;
    let _ = writeln!(file, "{} {}", std::process::id(), now_secs());
    Ok(())
}

fn pid_alive(pid: u32) -> bool {
    if pid == std::process::id() {
        return true;
    }
    probe(pid)
}

#[cfg(not(windows))]
fn probe(pid: u32) -> bool {
    std::process::Command::new("kill")
        .arg("-0")
        .arg(pid.to_string())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .status()
        .is_ok_and(|s| s.success())
}

/// Windows has no `kill`: `tasklist` prints the pid in quotes when the process exists, a note otherwise.
#[cfg(windows)]
fn probe(pid: u32) -> bool {
    std::process::Command::new("tasklist")
        .args(["/FI", &format!("PID eq {pid}"), "/NH", "/FO", "CSV"])
        .stderr(std::process::Stdio::null())
        .output()
        .is_ok_and(|o| String::from_utf8_lossy(&o.stdout).contains(&format!("\"{pid}\"")))
}

/// The holder's pid and start (unix seconds) from the lock, with the file's age as the start if the content is missing
/// or unreadable (a lock just created and not yet written).
fn holder(path: &Path) -> (Option<u32>, Option<u64>) {
    let text = std::fs::read_to_string(path).unwrap_or_default();
    let mut parts = text.split_whitespace();
    let pid = parts.next().and_then(|p| p.parse().ok());
    let started = parts.next().and_then(|s| s.parse().ok());
    (pid, started)
}

fn age_of(path: &Path, started: Option<u64>) -> Duration {
    let from_file = || std::fs::metadata(path).and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok());
    match started {
        Some(s) => Duration::from_secs(now_secs().saturating_sub(s)),
        None => from_file().unwrap_or_default(),
    }
}

/// Claims `key` or waits for whoever has. `wait` zero never waits: a held lock is a timeout.
pub(super) fn claim(dir: &Path, key: &[u8; 32], wait: Duration) -> Flight {
    if std::fs::create_dir_all(dir).is_err() {
        return Flight::TimedOut;
    }
    let (lock, begun) = (lock_path(dir, key), Instant::now());
    let mut last_alive_check = None::<Instant>;
    loop {
        match try_create(&lock) {
            Ok(()) => return Flight::Claimed(Claim(lock)),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(_) => return Flight::TimedOut,
        }
        if wait.is_zero() {
            return Flight::TimedOut;
        }
        if super::store::path_of(dir, key).is_file() || super::store::refused(dir, key) {
            return Flight::Ready;
        }
        let (pid, started) = holder(&lock);
        let old = age_of(&lock, started) > wait;
        let due = last_alive_check.is_none_or(|t| t.elapsed() >= ALIVE_EVERY);
        let dead = due && pid.is_some_and(|p| !pid_alive(p));
        if due {
            last_alive_check = Some(Instant::now());
        }
        if old || dead {
            let _ = std::fs::remove_file(&lock); // stale: another waiter may race us, a double boot is harmless
            continue;
        }
        if begun.elapsed() >= wait {
            return Flight::TimedOut;
        }
        std::thread::sleep(POLL);
    }
}
