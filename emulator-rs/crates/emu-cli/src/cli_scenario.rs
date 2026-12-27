//! Argument definitions of `emu scenario` (clap derive).

use crate::cli::Image;
use clap::{Args, Subcommand};
use std::path::PathBuf;

/// `emu scenario`: HDMI and input scenario rows of the spec, run on a booted machine. Emulator only: nothing is sent
/// to a device.
#[derive(Args, Debug)]
pub struct ScenarioArgs {
    /// What to do.
    #[command(subcommand)]
    pub command: ScenarioCommand,
}

/// The `emu scenario` verbs.
#[derive(Subcommand, Debug)]
pub enum ScenarioCommand {
    /// List the rows: what each one is, and which registers it sets.
    List(ListArgs),
    /// Boot, apply one row and report what the firmware did.
    Run(RowArgs),
    /// The same with several rows one after the other: plug, unplug, plug in again, switch.
    Sequence(SequenceArgs),
    /// Show what the list knows about one register.
    Explain(ExplainArgs),
}

/// `emu scenario list`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads no files, writes none.")]
pub struct ListArgs {
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
}

/// `emu scenario explain`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads no files, writes none.")]
pub struct ExplainArgs {
    /// The register: its address (`0xa02e04c8`) or its number (`0x170264`), decimal or 0x hex.
    #[arg(value_parser = crate::cli_hw::word)]
    pub addr: u32,
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
}

/// `emu scenario run`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct RowArgs {
    /// Name of the row (`emu scenario list`).
    pub row: String,
    /// Image, boot and run options.
    #[command(flatten)]
    pub opts: RunOptions,
}

/// `emu scenario sequence`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct SequenceArgs {
    /// Names of the rows, in order. If the first is not a complete signal, a basic one is put before it.
    #[arg(required = true, num_args = 1..)]
    pub rows: Vec<String>,
    /// Image, boot and run options.
    #[command(flatten)]
    pub opts: RunOptions,
}

/// Everything a run needs.
#[derive(Args, Debug)]
#[allow(clippy::struct_excessive_bools)] // command-line flags
pub struct RunOptions {
    /// The firmware: an update file or a full dump. It is never changed.
    #[arg(long)]
    pub flash: PathBuf,
    /// Board profile: `auto` finds it from the file and refuses an unknown one, or give an id (`emu board list`) or
    /// a profile file.
    #[arg(long, default_value = "auto", value_name = "ID|FILE|auto")]
    pub board: String,
    /// Ticks (milliseconds of the monitor's time) to run after the signal is there. Default: 14,000, and 16,000 for
    /// `sequence`.
    #[arg(long)]
    pub ticks: Option<u32>,
    /// Stop at the first unknown register and end with exit status 1. This is the default.
    #[arg(long, conflicts_with = "learn")]
    pub strict: bool,
    /// Go on at unknown registers and list them.
    #[arg(long)]
    pub learn: bool,
    /// Use this table of known registers instead of the board's own. A run stops at a register the table does not
    /// list.
    #[arg(long)]
    pub registers: Option<PathBuf>,
    /// Change bytes before starting, in memory only: a JSON file `[[offset, "hex"], ...]`, with offsets into the
    /// firmware file.
    #[arg(long)]
    pub patch: Option<PathBuf>,
    /// Contents of the settings memory: a file of 0x20000 bytes. Without it one is made and the input is chosen by
    /// `--rx`.
    #[arg(long, conflicts_with = "eeprom_blank")]
    pub eeprom: Option<PathBuf>,
    /// Start with an empty settings memory and let the firmware choose the input.
    #[arg(long)]
    pub eeprom_blank: bool,
    /// The input stored in the settings memory: 0 `DisplayPort`, 1 HDMI 1, 2 HDMI 2. Default: the one of `--rx`.
    #[arg(long)]
    pub source: Option<u8>,
    /// HDMI input the rows apply to: 0 is HDMI 1, 1 is HDMI 2.
    #[arg(long, default_value_t = 0)]
    pub rx: u32,
    /// Report the new signal to the firmware once instead of all the time. It then never locks on.
    #[arg(long)]
    pub one_shot_event: bool,
    /// Also press buttons, plug and unplug at set times, from an `emu.events/1` file. Time counts from when the
    /// signal is there.
    #[arg(long, value_name = "FILE")]
    pub events: Option<PathBuf>,
    /// Give up a boot after this many instructions.
    #[arg(long, default_value_t = emu_machine::BOOT_LIMIT)]
    pub limit: u64,
    /// Also list what each register answered. The JSON always has this.
    #[arg(long)]
    pub log: bool,
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
}

impl RunOptions {
    /// The image arguments in the shape the shared loader takes.
    pub fn image(&self) -> Image {
        Image {
            flash: self.flash.clone(),
            registers: self.registers.clone(),
            patch: self.patch.clone(),
            eeprom: self.eeprom.clone(),
            eeprom_blank: self.eeprom_blank,
            settings: None,
            board: self.board.clone(),
            require_board: false,
        }
    }
}

/// Scenario rows of the spec used as the input signal of `emu menu`, `emu learn` and `emu call`: the rows are attached
/// after the boot reached the main loop, as `emu scenario run` does. Emulator only: nothing is sent to a device.
#[derive(Args, Debug, Default)]
pub struct SignalRows {
    /// Apply these rows of `emu scenario list` as the source; comma separated or repeated.
    #[arg(long = "signal-row", value_name = "ROW", value_delimiter = ',')]
    pub rows: Vec<String>,
    /// HDMI input the rows apply to: 0 is HDMI 1, 1 is HDMI 2.
    #[arg(long, default_value_t = 0)]
    pub rx: u32,
}

impl SignalRows {
    /// Checks the arguments (so a typo fails before a boot of minutes); nothing is attached.
    pub fn check(&self) -> anyhow::Result<()> {
        self.build().map(|_| ())
    }

    fn build(&self) -> anyhow::Result<Option<(emu_devices::scenario::Scenario, bool)>> {
        use crate::errors::usage;
        use emu_devices::scenario::{Options, Scenario, Spec};
        if self.rows.is_empty() {
            return Ok(None);
        }
        if self.rx > 1 {
            return Err(usage("--rx is 0 (HDMI 1) or 1 (HDMI 2)"));
        }
        let spec = Spec::embedded().map_err(|e| usage(format!("spec: {e}")))?;
        for id in &self.rows {
            if spec.scenario(id).is_none() {
                return Err(usage(format!("unknown row {id:?} (see `emu scenario list`)")));
            }
        }
        let ids: Vec<&str> = self.rows.iter().map(String::as_str).collect();
        let options = Options { rx: self.rx, level_event: true, ..Options::default() };
        let scenario = Scenario::new(&spec, &ids, &options).map_err(|e| usage(format!("{e}")))?;
        let dp = ids.iter().any(|r| r.starts_with("dp_") || r.starts_with("source_switch"));
        Ok(Some((scenario, dp)))
    }

    /// Attaches the rows (and the `DisplayPort` signal the DP rows run on) to a machine at the main loop; nothing for no rows.
    pub fn attach(&self, m: &mut emu_machine::Machine) -> anyhow::Result<()> {
        if let Some((scenario, dp)) = self.build()? {
            if dp {
                m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
            }
            m.attach_scenario(scenario);
        }
        Ok(())
    }
}
