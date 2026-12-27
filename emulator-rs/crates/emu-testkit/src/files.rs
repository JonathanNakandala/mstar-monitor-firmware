//! Where the repository's own files and the user's firmware files are, and the skip macro.
use std::path::PathBuf;

/// Repository root (the parent of `emulator-rs/`).
#[must_use]
pub fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

/// Path of a file under the repository, if it exists. Tests use this and skip when `None`: firmware images are never part
/// of this project.
#[must_use]
pub fn repo_file(relative: &str) -> Option<PathBuf> {
    let p = repo_root().join(relative);
    p.exists().then_some(p)
}

/// Unwraps an `Option` or prints a skip message and returns from the test.
#[macro_export]
macro_rules! skip_unless {
    ($e:expr) => {
        match $e {
            Some(v) => v,
            None => {
                eprintln!("SKIP: {} is absent (it needs a file that is not part of this project)", stringify!($e));
                return;
            }
        }
    };
}
