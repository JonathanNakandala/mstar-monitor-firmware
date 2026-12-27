//! Test support: finding the user's firmware files (tests skip when they are absent), a seeded random generator, and the
//! reader of the machine-state records that `emu compare` takes. Depends on `emu-core` only, so any crate can use it.

mod files;
mod json;
mod rng;
mod state;

pub use files::{repo_file, repo_root};
pub use json::RecordError;
pub use rng::XorShift64;
pub use state::{StateReader, StateRecord, load_states};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repo_root_holds_the_workspace() {
        assert!(repo_file("emulator-rs/Cargo.toml").is_some());
    }
}
