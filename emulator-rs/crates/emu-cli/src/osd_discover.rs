//! `emu osd discover IMAGE [options]`: the OSD map discovery of the `emu-osd-discover` crate under the
//! `emu` binary. The options are that tool's own and are passed through unchanged; it writes only under `.mstarfw/`.

use crate::errors::usage;
use clap::Args;

/// Arguments of `emu osd discover`: everything after the verb goes to the tool (`--board`, `--out`, `--calibrate`, ...).
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the firmware. Writes only a folder under `.mstarfw/`: the one given with `--out`, or `.mstarfw/discover/BOARD`."
)]
pub struct DiscoverOsdArgs {
    /// The firmware, then any of `--board ID`, `--out DIR`, `--calibrate`, `--no-walk`, `--no-validate`,
    /// `--draw-top N` and `--family auto|a|b`. See `emulator-rs/docs/osd.md`.
    #[arg(trailing_var_arg = true, allow_hyphen_values = true, value_name = "IMAGE [OPTIONS]")]
    pub args: Vec<String>,
}

/// Runs the discovery; an error of the tool (bad option, unreadable image, output outside `.mstarfw/`) is a usage error.
pub fn run(a: &DiscoverOsdArgs) -> anyhow::Result<u8> {
    emu_osd_discover::cli::run(&a.args).map_err(usage)?;
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_image_is_a_usage_error_naming_the_tool_usage() {
        let e = run(&DiscoverOsdArgs { args: vec![] }).unwrap_err();
        assert!(format!("{e:#}").contains("usage: osd-discover IMAGE"), "{e:#}");
        assert_eq!(crate::errors::exit_code(&e), 2);
    }

    #[test]
    fn an_unknown_option_and_an_unreadable_image_are_usage_errors() {
        let e = run(&DiscoverOsdArgs { args: vec!["--frobnicate".into()] }).unwrap_err();
        assert!(format!("{e:#}").contains("unknown option --frobnicate"));
        let e = run(&DiscoverOsdArgs { args: vec!["/nonexistent/image.bin".into()] }).unwrap_err();
        assert!(format!("{e:#}").contains("/nonexistent/image.bin"));
    }

    #[test]
    fn the_verb_is_registered_and_passes_options_through() {
        use clap::Parser;
        let cli = crate::cli::Cli::try_parse_from(["emu", "osd", "discover", "img.bin", "--board", "x", "--no-walk"])
            .unwrap();
        let crate::cli::Command::Osd(o) = cli.command else { panic!("not osd") };
        let crate::osd::OsdCommand::Discover(d) = o.command else { panic!("not discover") };
        assert_eq!(d.args, ["img.bin", "--board", "x", "--no-walk"]);
    }
}
