//! The help texts as data, for `docs/reference/emu.md`. The test compares `tests/golden/help.json` with the program, so
//! `scripts/gen_cli_reference.py` can make the page without Rust. After a change of a help text:
//!
//! `UPDATE_EMU_HELP=1 cargo test -p emu-cli --bin emu reference`, then `poetry run python scripts/gen_cli_reference.py`.

use crate::cli::Cli;
use clap::{Arg, ArgAction, Command, CommandFactory, builder::StyledStr};
use serde_json::{Value, json};
use std::any::TypeId;
use std::path::PathBuf;

/// How the last line of a command's help starts: which files it reads and writes.
const ACCESS: &str = "Access: ";

fn text(short: Option<&StyledStr>, long: Option<&StyledStr>) -> String {
    long.or(short).map(ToString::to_string).unwrap_or_default()
}

/// What an argument takes: `flag`, `path`, `number`, or the name the help gives its value.
fn kind(arg: &Arg) -> String {
    let flags = [ArgAction::SetTrue, ArgAction::SetFalse, ArgAction::Count];
    if flags.iter().any(|f| std::mem::discriminant(f) == std::mem::discriminant(arg.get_action())) {
        return "flag".into();
    }
    let parser = arg.get_value_parser().type_id();
    let numbers = [
        TypeId::of::<u8>(),
        TypeId::of::<u16>(),
        TypeId::of::<u32>(),
        TypeId::of::<u64>(),
        TypeId::of::<usize>(),
        TypeId::of::<i32>(),
        TypeId::of::<i64>(),
    ];
    if parser == TypeId::of::<PathBuf>() {
        "path".into()
    } else if numbers.iter().any(|n| parser == *n) {
        "number".into()
    } else {
        let own = arg.get_id().as_str().to_uppercase();
        let named = arg.get_value_names().and_then(|n| n.first()).map(ToString::to_string);
        named.filter(|n| *n != own).unwrap_or_else(|| "text".into())
    }
}

fn argument(arg: &Arg) -> Value {
    let choices: Vec<Value> = arg
        .get_possible_values()
        .iter()
        .filter(|v| !v.is_hide_set() && kind(arg) != "flag")
        .map(|v| json!([v.get_name(), v.get_help().map(ToString::to_string).unwrap_or_default()]))
        .collect();
    json!({
        "id": arg.get_id().as_str(),
        "short": arg.get_short(),
        "long": arg.get_long(),
        "kind": kind(arg),
        "choices": choices,
        "default": arg.get_default_values().iter().map(|v| v.to_string_lossy()).collect::<Vec<_>>(),
        "required": arg.is_required_set(),
        "repeatable": matches!(arg.get_action(), ArgAction::Append),
        "help": text(arg.get_help(), arg.get_long_help()),
    })
}

fn command(cmd: &Command) -> Value {
    json!({
        "name": cmd.get_name(),
        "help": text(cmd.get_about(), cmd.get_long_about()),
        "access": text(cmd.get_after_help(), None).trim_start_matches(ACCESS),
        "arguments": cmd.get_arguments().filter(|a| !a.is_hide_set()).map(argument).collect::<Vec<_>>(),
        "commands": cmd.get_subcommands().filter(|c| !c.is_hide_set()).map(command).collect::<Vec<_>>(),
    })
}

/// Commands without an access line, and arguments without a help text.
fn gaps(cmd: &Command, path: &str) -> Vec<String> {
    let here = format!("{path} {}", cmd.get_name());
    let mut missing: Vec<String> = cmd
        .get_arguments()
        .filter(|a| !a.is_hide_set() && text(a.get_help(), a.get_long_help()).is_empty())
        .map(|a| format!("{here}: {} has no help", a.get_id()))
        .collect();
    if cmd.get_subcommands().next().is_none() && !text(cmd.get_after_help(), None).starts_with(ACCESS) {
        missing.push(format!("{here}: no line that starts with {ACCESS:?}"));
    }
    missing.extend(cmd.get_subcommands().flat_map(|c| gaps(c, &here)));
    missing
}

#[test]
fn every_command_says_what_it_touches_and_every_option_has_help() {
    assert_eq!(gaps(&Cli::command(), ""), Vec::<String>::new());
}

#[test]
fn the_reference_data_matches_the_program() {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/golden/help.json");
    let now = serde_json::to_string_pretty(&command(&Cli::command())).unwrap() + "\n";
    if std::env::var_os("UPDATE_EMU_HELP").is_some() {
        std::fs::write(path, &now).unwrap();
    }
    let kept = std::fs::read_to_string(path).unwrap_or_default();
    let line = now.lines().zip(kept.lines()).position(|(a, b)| a != b);
    assert!(
        now == kept,
        "{path} is out of date (first difference: line {:?}). After a change of a help text run\n  \
         UPDATE_EMU_HELP=1 cargo test -p emu-cli --bin emu reference\n  poetry run python scripts/gen_cli_reference.py",
        line.map(|l| l + 1)
    );
}
