//! Discovery tooling for firmware images that have a board profile stub: run the image in learn mode with a step budget,
//! find the register reads the table has no row for, classify each from the code around it, and propose table rows and
//! hook candidates with evidence. Nothing is applied automatically; `Overlay` is the one place accepted rows go.
//! Evidence tags: [C] confirmed, [I] inferred (from the firmware's own code or a known board), [U] unknown.

// A decoder-driven analysis: short register names (rd, ra, rb) and index arithmetic on decoded words are the domain's
// own vocabulary, report text is built with push_str, and ratios of counts are display only.
#![allow(
    clippy::similar_names,
    clippy::many_single_char_names,
    clippy::struct_excessive_bools,
    clippy::too_many_lines,
    clippy::format_push_string,
    clippy::indexing_slicing,
    clippy::cast_precision_loss,
    clippy::default_trait_access,
    clippy::unnecessary_cast,
    clippy::semicolon_if_nothing_returned,
    clippy::manual_ilog2,
    clippy::collapsible_if
)]

mod align;
mod borrow;
mod classify;
mod closed;
mod context;
mod flow;
mod hooks;
mod model;
mod overlay;
mod regress;
mod report;
mod run;
mod session;
mod summary;
mod tail;
mod testexpr;
mod track;
mod words;

pub use borrow::{Known, apply as apply_known, load_known};
pub use classify::{class_of, propose};
pub use closed::is_closed;
pub use context::{analyze, analyze_from};
pub use flow::{CallStat, Flow};
pub use hooks::{Candidate, LoopSeen, candidates};
pub use model::{Borrowed, Class, Model, Proposal, UnknownRead};
pub use overlay::{History, Overlay, Row, SCHEMA as OVERLAY_SCHEMA};
pub use regress::{Comparison, compare_hooks, compare_rows};
pub use report::{SCHEMA, text, to_json};
pub use run::{Config, End, Run, UnknownWrite, run};
pub use session::{Facts, Options, Report, discover, next_poll_stop};
pub use summary::{Limits, MainLoop, Place, Step, Stop, Summary, summarize};
pub use tail::{State as TailState, Tail};
pub use testexpr::{BranchUse, Test, Use, holds};
pub use words::{number, summary_json, summary_text};
