//! `ddc-validate`: checks of DDC/CI messages, code lists, recordings and saved `ddcutil` output, and offline emulator
//! runs. Never opens a device.

mod commands;

use ddc_validate::board::known_ids;
use ddc_validate::cli::{self, Spec};
use std::process::ExitCode;

const HELP: &str = "ddc-validate: checks DDC/CI messages. It works on text and files and never talks to a monitor.

  ddc-validate ddcutil FILE         check saved output of `ddcutil capabilities --verbose` or `ddcutil getvcp`
  ddc-validate caps TEXT            check a list of supported codes (capability string), or --file FILE
  ddc-validate frame HEX...         check messages, one in each argument
      --reply                       they are answers from the monitor
  ddc-validate trace FILE           check a recording: `ms > HEX` to the monitor, `ms < HEX` from it
  ddc-validate emu --emu PROGRAM --image FIRMWARE
                                    send messages to a firmware in the emulator and check its answers
      --msg HEX                     one message without address, length and checksum; can be repeated
      --fuzz N                      about 1900 fixed messages and N random ones; takes minutes
      --seed S                      another set of random ones (1)
      --chunk N                     messages for each start of the emulator (200)
      --limit N                     most instructions until the firmware waits for messages
      --ddc-map FILE                where the firmware keeps received messages
      -v                            list every finding, not the first of each kind
  ddc-validate corpus frames|payloads
                                    print broken test messages (--seed S, --count N)
                                    NEVER SEND THEM TO A MONITOR: some save settings, erase the flash or stop it

Options for all checks:
  --board ID        use what is known about this monitor; without it, only the general rules apply
  --family F        frame, trace, emu: how to read the maker's own messages (standard, dell, mstar), not with --board
  --json            print everything as one JSON object
  -h, --help        this text

FILE can be - for standard input.
Exit code: 0 no fault (notes are not faults), 1 faults found, 2 wrong use, or the check could not be done.";

const COMMANDS: [&str; 6] = ["ddcutil", "caps", "frame", "trace", "emu", "corpus"];

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if cli::wants_help(&args) {
        println!("{HELP}\nMonitors for --board: {}", known_ids().join(", "));
        return ExitCode::SUCCESS;
    }
    match run(&args) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("error: {e}\n`ddc-validate --help` shows the commands and options.");
            ExitCode::from(2)
        }
    }
}

const fn spec(valued: &'static [&'static str], switches: &'static [&'static str], max_bare: usize) -> Spec {
    Spec { valued, switches, max_bare }
}

fn run(args: &[String]) -> Result<u8, String> {
    let (command, rest) = args.split_first().ok_or("no command")?;
    let with = |s: Spec| cli::parse(rest, s);
    match command.as_str() {
        "ddcutil" => commands::ddcutil(&with(spec(&["--board"], &["--json"], 1))?),
        "caps" => commands::caps(&with(spec(&["--board", "--file"], &["--json"], 1))?),
        "frame" => commands::frame(&with(spec(&["--board", "--family"], &["--reply", "--json"], usize::MAX))?),
        "trace" => commands::trace(&with(spec(&["--board", "--family"], &["--json"], 1))?),
        "emu" => commands::emu(&with(spec(
            &[
                "--emu",
                "--image",
                "--ddc-map",
                "--limit",
                "--family",
                "--board",
                "--msg",
                "--fuzz",
                "--seed",
                "--chunk",
            ],
            &["-v", "--json"],
            0,
        ))?),
        "corpus" => commands::corpus(&with(spec(&["--seed", "--count"], &[], 1))?),
        other => {
            let hint = cli::nearest(other, COMMANDS.into_iter()).map(|c| format!("; did you mean {c}?"));
            Err(format!("unknown command {other}{}", hint.unwrap_or_default()))
        }
    }
}
