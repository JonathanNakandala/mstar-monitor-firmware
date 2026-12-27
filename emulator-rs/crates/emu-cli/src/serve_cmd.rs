//! `emu serve`: the automation server of `emu-session` on stdin and stdout (`docs/serve.md`). No socket, no network.

use crate::errors::usage;
use clap::Args;
use emu_session::{Server, serve};
use std::path::PathBuf;

/// `emu serve`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only under the folder given with `--scratch`, and starts in the one given with `--cache-dir`. No network."
)]
pub struct ServeArgs {
    /// The folder for everything the server writes. It is made if missing. Pictures and saved states hold the
    /// maker's data, so they are only written if it is under `.mstarfw/` or a temporary folder.
    #[arg(long, value_name = "DIR")]
    pub scratch: PathBuf,
    /// Where a `load` with `"cache": true` keeps started machines (default: `boot-cache` in the scratch folder).
    #[arg(long, value_name = "DIR")]
    pub cache_dir: Option<PathBuf>,
    /// Saved settings for every `load` that names none (`emulator-rs/docs/settings_profiles.md`). Dell UP2718Q
    /// only.
    #[arg(long, value_name = "FILE")]
    pub settings: Option<PathBuf>,
    /// Record which modelled or guessed hardware the code at `LO:HI` relies on (repeatable). The `trust` request
    /// reads it.
    #[arg(long, value_name = "LO:HI")]
    pub trust: Vec<String>,
}

/// Runs the server until `shutdown` or the end of input.
pub fn run(a: &ServeArgs) -> anyhow::Result<u8> {
    let settings = crate::load::settings(a.settings.as_deref())?;
    let mut server = Server::new(&a.scratch, a.cache_dir.clone()).map_err(usage)?.with_settings(settings);
    server = server.with_trust(crate::trust_flags::config(&a.trust)?);
    let stdin = std::io::stdin();
    let mut out = std::io::stdout().lock();
    serve(&mut server, &mut stdin.lock(), &mut out)?;
    Ok(0)
}
