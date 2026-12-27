//! One file per command; [`dispatch`] picks the file. Every command returns its exit code (0 or 1) or an error
//! (see `errors`: an emulation stop is 1, usage 2).

mod bare;
mod board;
mod boot;
mod boot_guess;
mod call;
mod compare;
mod ddc;
mod decode;
mod discover;
mod edid;
mod hash;
mod info;
mod insn_check;
mod insn_prog;
mod insn_run;
mod learn;
mod menu;
mod pm;
mod program;
mod restore;
mod run;
mod scenario;
mod smt;
mod snapshot;
mod step;
mod trace;
mod watch;

pub use bare::BareArgs;
pub use call::CallArgs;
pub use discover::DiscoverArgs;
pub use insn_run::InsnRunArgs;
pub use learn::LearnArgs;
pub use menu::MenuArgs;
pub use run::RunArgs;
pub use smt::SmtArgs;
pub use trace::TraceArgs;
pub use watch::WatchArgs;

use crate::cli::Command;

/// Runs the command; the value is the exit code of a normal return.
pub fn dispatch(command: Command) -> anyhow::Result<u8> {
    match command {
        Command::Run(a) => run::run(&a),
        Command::Boot(a) => boot::run(&a),
        Command::Step(a) => step::run(&a),
        Command::Hash(a) => hash::run(&a),
        Command::Compare(a) => compare::run(&a),
        Command::Snapshot(a) => snapshot::run(&a),
        Command::Restore(a) => restore::run(&a),
        Command::Decode(a) => decode::run(&a),
        Command::Edid(a) => edid::run(&a),
        Command::Info(a) => info::run(&a),
        Command::Ddc(a) => ddc::run(&a),
        Command::Pm(a) => pm::run(&a),
        Command::Scenario(a) => scenario::run(&a),
        Command::Watch(a) => watch::run(&a),
        Command::Trace(a) => trace::run(&a),
        Command::Menu(a) => menu::run(&a),
        Command::Learn(a) => learn::run(&a),
        Command::Discover(a) => discover::run(&a),
        Command::Call(a) => call::run(&a),
        Command::Board(a) => board::run(&a),
        Command::Smt(a) => smt::run(&a),
        Command::InsnRun(a) => insn_run::run(&a),
        Command::Bare(a) => bare::run(&a),
        Command::Keys(a) => crate::keys::run(&a),
        Command::Osd(a) => crate::osd::run(&a),
        Command::Source(a) => crate::source_cmd::run(&a),
        Command::Serve(a) => crate::serve_cmd::run(&a),
        Command::Test(a) => crate::test_cmd::run_all(&a),
    }
}
