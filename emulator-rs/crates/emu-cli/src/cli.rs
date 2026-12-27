//! Argument definitions (clap derive). One struct per command; the commands live in `commands/`.

use clap::{Args, Parser, Subcommand, ValueEnum};
use std::path::PathBuf;

pub use crate::cli_board::{BoardArgs, BoardCommand};
pub use crate::cli_hw::{DdcArgs, EdidArgs, PmArgs};
pub use crate::commands::{
    BareArgs, CallArgs, InsnRunArgs, LearnArgs, MenuArgs, RunArgs, SmtArgs, TraceArgs, WatchArgs,
};
pub use crate::{cached::BootArgs, cli_restore::RestoreArgs, cli_scenario::ScenarioArgs};

/// Parses a decimal or `0x` hexadecimal 32-bit number.
fn number(text: &str) -> Result<u32, String> {
    let t = text.trim().replace('_', "");
    let parsed = match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        Some(hex) => u32::from_str_radix(hex, 16),
        None => t.parse(),
    };
    parsed.map_err(|e| format!("{text:?} is not a 32-bit number: {e}"))
}

/// The emulator command line.
#[derive(Parser, Debug)]
#[command(
    name = "emu",
    version,
    about = "Run a monitor's firmware on this computer. Works on files only, never on a real monitor"
)]
pub struct Cli {
    /// What to do.
    #[command(subcommand)]
    pub command: Command,
    #[command(flatten)]
    pub pm_peer: crate::pm_flags::PmPeerArgs,
    #[command(flatten)]
    pub models: crate::timer_flag::ModelArgs,
}

/// The verbs.
#[derive(Subcommand, Debug)]
pub enum Command {
    /// Run a firmware for a time (`--ticks`), for a number of instructions (`--steps`) or up to an address
    /// (`--until-pc`). A program (`program.elf`) runs to its end and needs none of these.
    Run(RunArgs),
    /// Start a firmware and show when it reaches each boot stage.
    Boot(BootArgs),
    /// Run a number of instructions from the reset address, and list them if asked.
    Step(StepArgs),
    /// Run, then print a short record of the machine's state, for comparing two runs.
    Hash(HashArgs),
    /// Compare two records made with `--json` and name what differs. Exit status 1 if something does.
    Compare(CompareArgs),
    /// Run, then save the whole machine to a file. Without a stop condition it stops when the main program starts.
    Snapshot(SnapshotArgs),
    /// Continue from a file saved with `emu snapshot`.
    Restore(RestoreArgs),
    /// Disassemble machine code: hex digits, or a file.
    Decode(DecodeArgs),
    /// Show the size and first words of a firmware file and whether its standby processor would run too.
    Info(InfoArgs),
    /// Show the EDID a Dell UP2718Q would present on each `DisplayPort` input. Other boards are refused.
    Edid(EdidArgs),
    /// Send control messages (DDC/CI) to the emulated firmware and print its replies.
    Ddc(DdcArgs),
    /// Run the standby processor's program (8051) of a Dell UP2718Q through fixed scenarios: buttons, standby,
    /// waking.
    Pm(PmArgs),
    /// Show the firmware an HDMI or `DisplayPort` signal by setting the registers it reads, from a built-in list of
    /// rows. The list was made for the Dell UP2718Q; `emu source` is the easier way to plug something in.
    Scenario(ScenarioArgs),
    /// Run and list every access to chosen memory or registers, or stop at the first one.
    Watch(WatchArgs),
    /// Run and record register accesses and executed instructions in files.
    Trace(TraceArgs),
    /// Press buttons on a Dell UP2718Q and show which of its functions handle them. For pictures of a menu use `emu
    /// keys`.
    Menu(MenuArgs),
    /// Run without stopping at unknown registers, and write down every register the firmware used.
    Learn(LearnArgs),
    /// Find what an unknown firmware needs in order to boot, and propose answers for the registers it reads.
    Discover(crate::commands::DiscoverArgs),
    /// Start a firmware, call one of its functions and print what it returned.
    Call(CallArgs),
    /// Board profiles, which describe one monitor each: list them, find the one for a file, check one.
    Board(BoardArgs),
    /// For checking the emulator itself: write its arithmetic as formulas for a solver.
    Smt(SmtArgs),
    /// For checking the emulator itself: run single instructions from a table of cases, one per line.
    InsnRun(InsnRunArgs),
    /// Run your own AEON program without any firmware, on a made-up board with a text output.
    Bare(BareArgs),
    /// Press buttons from a script or from standard input, and save pictures of the menus.
    Keys(crate::keys::KeysArgs),
    /// Menu tools: draw a recorded menu, replay the menu window from a script, show or find where a firmware draws.
    Osd(crate::osd::OsdArgs),
    /// Files that describe a plugged-in video source (`emu.source/1`): check one, and see what the firmware would
    /// notice.
    Source(crate::source_cmd::SourceArgs),
    /// Let another program drive the emulator: one JSON request a line in, one JSON answer a line out. See
    /// `emulator-rs/docs/serve.md`.
    Serve(crate::serve_cmd::ServeArgs),
    /// Run test files with expected results and print a JSON report. Exit status: 0 pass, 1 fail, 2 a file could
    /// not run.
    Test(crate::test_cmd::TestArgs),
}

/// Which image and which strict register table.
#[derive(Args, Debug, Clone)]
pub struct Image {
    /// The firmware: an update file or a full dump. It is never changed.
    pub flash: PathBuf,
    /// Use this table of known registers instead of the board's own. A run stops at a register the table does not
    /// list.
    #[arg(long)]
    pub registers: Option<PathBuf>,
    /// Change bytes before starting, in memory only: a JSON file `[[offset, "hex"], ...]`, with offsets into the
    /// firmware file.
    #[arg(long)]
    pub patch: Option<PathBuf>,
    /// Attach a settings memory (EEPROM) with these contents: a file of 0x20000 bytes. It is not changed.
    #[arg(long, conflicts_with = "eeprom_blank")]
    pub eeprom: Option<PathBuf>,
    /// Attach an empty settings memory, as in a new monitor.
    #[arg(long)]
    pub eeprom_blank: bool,
    /// Start with chosen saved settings, such as Smart HDR off (`emu.settings/1`,
    /// `emulator-rs/docs/settings_profiles.md`). Dell UP2718Q only.
    #[arg(long, value_name = "FILE", conflicts_with_all = ["eeprom", "eeprom_blank"])]
    pub settings: Option<PathBuf>,
    /// Board profile: `auto` finds it from the file and refuses an unknown one, or give an id (`emu board list`) or
    /// a profile file. `generic-mstar` tries guesses.
    #[arg(long, default_value = "auto", value_name = "ID|FILE|auto")]
    pub board: String,
    /// Does nothing; kept for old scripts.
    #[arg(long)]
    pub require_board: bool,
}

/// The input signal models.
#[derive(ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum Signal {
    /// No source.
    None,
    /// A steady 3840x2160 60 Hz source on the first `DisplayPort` input.
    Dp4k60,
}

/// Where to stop. At most one of the first three; with none, `run` is an error and `hash`/`snapshot` use their own default.
#[derive(Args, Debug, Clone, Default)]
pub struct Target {
    /// Stop after this many instructions. The count can end a little later, at the end of a block.
    #[arg(long, conflicts_with_all = ["until_pc", "ticks"])]
    pub steps: Option<u64>,
    /// Stop when the program reaches this address (decimal or 0x hex).
    #[arg(long, value_parser = number, conflicts_with_all = ["steps", "ticks"])]
    pub until_pc: Option<u32>,
    /// Boot, then run for this many ticks. A tick is one millisecond of the monitor's time.
    #[arg(long, conflicts_with_all = ["steps", "until_pc"])]
    pub ticks: Option<u32>,
    /// Plug in a simple source after the boot (needs `--ticks`).
    #[arg(long, value_enum, requires = "ticks")]
    pub signal: Option<Signal>,
    /// Press buttons, plug and unplug at set times, from an `emu.events/1` file (needs `--ticks`). `emu board
    /// events` lists the names.
    #[arg(long, value_name = "FILE", requires = "ticks")]
    pub events: Option<PathBuf>,
    /// Plug in the sources of an `emu.source/1` file (needs `--ticks`; not with `--signal` or `--events`).
    #[arg(long, value_name = "FILE", requires = "ticks", conflicts_with_all = ["signal", "events"])]
    pub source: Option<PathBuf>,
    /// Give up after this many instructions, with `--until-pc` and during the boot before `--ticks`.
    #[arg(long, default_value_t = 600_000_000)]
    pub limit: u64,
}

/// `emu step`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct StepArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// How many instructions to run.
    pub count: u64,
    /// Print one line per block (a run of instructions without a jump): count so far, address, first instruction,
    /// length.
    #[arg(long)]
    pub trace: bool,
    /// Print one line per instruction as well. Those of the timer interrupt are not shown.
    #[arg(long)]
    pub trace_insn: bool,
}

/// `emu hash`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct HashArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Run this many instructions first (this or `--boot` is needed). The count can end a little later, at the end
    /// of a block.
    #[arg(long, required_unless_present = "boot", conflicts_with = "boot")]
    pub steps: Option<u64>,
    /// Run until the main program starts, instead of a number of instructions.
    #[arg(long)]
    pub boot: bool,
    /// Print the record as one line of JSON.
    #[arg(long)]
    pub json: bool,
    /// Leave out the checksum of the 256 MiB of memory, which is slow. `emu compare` then ignores memory.
    #[arg(long)]
    pub no_dram: bool,
    /// Switch a processor detail on or off, `NAME=on|off` (repeatable), such as `mul_sets_high=off`.
    #[arg(long = "quirk", value_name = "NAME=on|off")]
    pub quirks: Vec<String>,
}

/// `emu compare`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct CompareArgs {
    /// First record: one JSON object, or one a line.
    pub a: PathBuf,
    /// Second record. Of several, the one with the first file's instruction count is used.
    pub b: PathBuf,
}

/// `emu snapshot`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only the file given with `--out`.")]
pub struct SnapshotArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Stop condition (default: the application entry).
    #[command(flatten)]
    pub target: Target,
    /// File to write. It holds the maker's firmware in memory form: do not share it.
    #[arg(short, long)]
    pub out: PathBuf,
}

/// `emu decode`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct DecodeArgs {
    /// Hex digits (`85 29` or `8529`), or the name of a file.
    pub input: String,
    /// Address of the first byte (decimal or 0x hex), so that jumps show where they go. Without it a file counts
    /// from its start, and hex digits from 0.
    #[arg(long, value_parser = number)]
    pub pc: Option<u32>,
    /// Skip this many bytes of a file first.
    #[arg(long, value_parser = number, default_value = "0")]
    pub offset: u32,
    /// Stop after this many instructions.
    #[arg(long, default_value_t = 64)]
    pub count: usize,
    /// Which instruction names to print.
    #[arg(long, value_enum, default_value = "repo")]
    pub names: NameSet,
}

/// Mnemonic spellings of `emu decode --names`.
#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum NameSet {
    /// This project's names.
    Repo,
    /// The names the chip maker's disassembler prints.
    Vendor,
}

/// `emu info`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct InfoArgs {
    /// The firmware file.
    pub flash: PathBuf,
}
