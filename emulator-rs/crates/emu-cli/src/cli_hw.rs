//! Argument definitions of `emu ddc` and `emu pm` (clap derive).

use crate::cli::Image;
use clap::Args;
use std::path::PathBuf;

/// `emu ddc`: each message starts from the same machine, booted to the first main-loop call (restored from a snapshot).
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct DdcArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// A message as hex digits, without the first two bytes (address, length) and the checksum; repeatable. Every
    /// message starts from the same freshly started monitor.
    #[arg(long = "msg", value_name = "HEX")]
    pub msg: Vec<String>,
    /// A file with one such message a line. `#` starts a comment.
    #[arg(long, value_name = "FILE")]
    pub file: Option<PathBuf>,
    /// Ask for a setting by its number (decimal or 0x hex), such as 0x10 for brightness; repeatable.
    #[arg(long, value_name = "CODE", value_parser = crate::cli_hw::byte)]
    pub get_vcp: Vec<u8>,
    /// Dell's message that reads a register: the register's number (decimal or 0x hex); repeatable.
    #[arg(long, value_name = "HANDLE", value_parser = crate::cli_hw::word)]
    pub read_register: Vec<u32>,
    /// Send five example messages of a Dell UP2718Q: brightness, a factory question and three register reads.
    #[arg(long)]
    pub examples: bool,
    /// The input the message arrives on, as the firmware numbers them.
    #[arg(long, default_value_t = 0)]
    pub port: u32,
    /// How often the firmware's main loop runs per message.
    #[arg(long, default_value_t = 2)]
    pub passes: u32,
    /// Treat this register bank as switched off, so that reading it hangs; repeatable.
    #[arg(long, value_name = "BANK", value_parser = crate::cli_hw::word)]
    pub absent: Vec<u32>,
    /// Give up the boot after this many instructions.
    #[arg(long, default_value_t = emu_machine::BOOT_LIMIT)]
    pub limit: u64,
    /// A JSON file that says where this firmware keeps its messages. Default: the board's own
    /// (`emulator-rs/data/ddc/`, which also shows the format).
    #[arg(long, value_name = "FILE")]
    pub ddc_map: Option<PathBuf>,
    /// Also print the registers the firmware writes to send each reply.
    #[arg(long)]
    pub tx: bool,
    /// Print one JSON line per message, with the full state of the machine.
    #[arg(long)]
    pub json: bool,
}

/// `emu edid`: the EDID the Dell firmware serves, from the model of the `SoC` EDID SRAM (read-only, offline).
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only `edid_*.bin` files in the folder given with `--out-dir`."
)]
pub struct EdidArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Give up the boot after this many instructions.
    #[arg(long, default_value_t = emu_machine::BOOT_LIMIT)]
    pub limit: u64,
    /// Write each EDID (256 bytes) as `edid_receiverN.bin` into this folder, which must exist.
    #[arg(long, value_name = "DIR")]
    pub out_dir: Option<PathBuf>,
    /// Also show the EDIDs of the HDMI inputs, which the firmware stores at the first start. The emulator opens the
    /// condition for that itself, which a normal boot does not. Needs `--eeprom-blank`, or an `--eeprom` on which
    /// this has not been done yet.
    #[arg(long)]
    pub hdmi: bool,
}

/// `emu pm`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only the file given with `--census`.")]
pub struct PmArgs {
    /// A full dump of a Dell UP2718Q.
    pub flash: PathBuf,
    /// Run only this scenario (`power`, `ladder 0`, `ladder 1`, `standby`, `wake`, `stub`); repeatable. The ladders
    /// are the two inputs the front buttons are on.
    #[arg(long = "only", value_name = "NAME")]
    pub only: Vec<String>,
    /// Shorter runs.
    #[arg(long)]
    pub short: bool,
    /// Write the memory and register addresses the button, standby and wake scenarios used to this file, as JSON.
    #[arg(long)]
    pub census: Option<PathBuf>,
    /// Print one JSON object instead of the table.
    #[arg(long)]
    pub json: bool,
}

/// Parses a decimal or `0x` hex byte.
pub fn byte(text: &str) -> Result<u8, String> {
    word(text).and_then(|v| u8::try_from(v).map_err(|e| format!("{text:?}: {e}")))
}

/// Parses a decimal or `0x` hex 32-bit number.
pub fn word(text: &str) -> Result<u32, String> {
    let t = text.trim().replace('_', "");
    let parsed = match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        Some(hex) => u32::from_str_radix(hex, 16),
        None => t.parse(),
    };
    parsed.map_err(|e| format!("{text:?} is not a number: {e}"))
}
