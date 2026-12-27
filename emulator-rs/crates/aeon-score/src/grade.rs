//! The grade function, pure and fail closed. Inputs are facts, never evidence files; a missing
//! or unreadable input arrives here already as a `Missing` rung or a `false` flag.

use aeon_confidence::Tier;

use crate::classify::Class;

/// A grade, best first.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Grade {
    /// Highest grade achievable offline.
    A,
    /// One step lower.
    B,
    /// Two steps lower.
    C,
    /// Not installable by the build chain.
    D,
}

impl Grade {
    /// The letter.
    #[must_use]
    pub const fn letter(self) -> &'static str {
        match self {
            Self::A => "A",
            Self::B => "B",
            Self::C => "C",
            Self::D => "D",
        }
    }
}

/// Why a rung is missing.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Gone {
    /// No record, or the record or its artefact could not be read.
    Input,
    /// The artefact exists but its hash is not the recorded one.
    Hash,
}

/// The state of one rung.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rung {
    /// Passed, with a verified artefact.
    Pass,
    /// Ran and failed.
    Fail,
    /// Did not run.
    NotRun,
    /// Unusable record.
    Missing(Gone),
    /// Not applicable (the record carries a reason).
    NotApplicable,
}

/// The unconfirmed flag of the build.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Flag {
    /// Default: T0 only.
    Off,
    /// `--allow-unconfirmed=T1`.
    T1,
    /// `--allow-unconfirmed=T2`.
    T2,
}

impl Flag {
    /// The worst tier the flag admits.
    #[must_use]
    pub const fn admits(self) -> Tier {
        match self {
            Self::Off => Tier::T0,
            Self::T1 => Tier::T1,
            Self::T2 => Tier::T2,
        }
    }

    /// The schema name.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Off => "off",
            Self::T1 => "T1",
            Self::T2 => "T2",
        }
    }
}

/// A reason a grade was capped or failed closed (the schema enum).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Cap {
    /// Class `mmio`.
    Mmio,
    /// Flag `T1`.
    FlagT1,
    /// Flag `T2`.
    FlagT2,
    /// An input is missing.
    InputMissing,
    /// The tiers file is not the one the build used.
    TiersStale,
    /// The class could not be determined.
    ClassUndetermined,
    /// An artefact hash does not match.
    HashMismatch,
}

impl Cap {
    /// The schema name.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Mmio => "mmio-no-model-evidence",
            Self::FlagT1 => "flag-T1",
            Self::FlagT2 => "flag-T2",
            Self::InputMissing => "input-missing",
            Self::TiersStale => "tiers-stale",
            Self::ClassUndetermined => "class-undetermined",
            Self::HashMismatch => "artifact-hash-mismatch",
        }
    }
}

/// Everything the grade depends on.
#[derive(Clone, Debug)]
pub struct Facts {
    /// The class; `None` when it could not be determined.
    pub class: Option<Class>,
    /// Callable from the manager (rung 8 applies).
    pub manager_callable: bool,
    /// Worst tier among the instructions.
    pub max_tier: Tier,
    /// Banned mnemonics used.
    pub banned_used: usize,
    /// Unseen operand shapes.
    pub unseen: usize,
    /// Of those, how many carry a reason.
    pub unseen_reasoned: usize,
    /// The build flag.
    pub flag: Flag,
    /// The tiers file differs from the one the build used.
    pub tiers_stale: bool,
    /// The instruction list and the toolchain identity were present.
    pub inputs: bool,
    /// Rungs 0 to 8.
    pub rungs: [Rung; 9],
}

fn failed_closed(f: &Facts) -> Vec<Cap> {
    let mut caps = Vec::new();
    let gone = |g: Gone| f.rungs.contains(&Rung::Missing(g));
    if !f.inputs || gone(Gone::Input) {
        caps.push(Cap::InputMissing);
    }
    if f.tiers_stale {
        caps.push(Cap::TiersStale);
    }
    if f.class.is_none() {
        caps.push(Cap::ClassUndetermined);
    }
    if gone(Gone::Hash) {
        caps.push(Cap::HashMismatch);
    }
    caps
}

fn is_d(f: &Facts) -> bool {
    let any_fail = f.rungs.contains(&Rung::Fail);
    let early = f.rungs.iter().take(4).any(|r| *r != Rung::Pass);
    any_fail || early || f.max_tier >= Tier::T3 || f.banned_used > 0 || f.flag.admits() < f.max_tier
}

/// The letter before caps (flag and class caps are applied by [`grade`]).
fn letter(f: &Facts, class: Class) -> Grade {
    let pass = |i: usize| f.rungs.get(i) == Some(&Rung::Pass);
    let rung7 = class == Class::Pure || pass(7);
    let rung8 = !f.manager_callable || pass(8);
    let required = (pass(4) || pass(5)) && rung7 && rung8;
    if f.max_tier == Tier::T2 || !required || f.unseen > 3 || f.unseen_reasoned < f.unseen {
        Grade::C
    } else if f.max_tier == Tier::T1 || f.unseen > 0 {
        Grade::B
    } else {
        Grade::A
    }
}

/// Grade a function: the letter and the caps to print next to it.
#[must_use]
pub fn grade(f: &Facts) -> (Grade, Vec<Cap>) {
    let closed = failed_closed(f);
    let Some(class) = f.class else { return (Grade::D, closed) };
    if !closed.is_empty() || is_d(f) {
        return (Grade::D, closed);
    }
    let mut g = letter(f, class);
    let mut caps = Vec::new();
    if class == Class::Mmio {
        caps.push(Cap::Mmio);
        g = g.max(Grade::B);
    }
    match f.flag {
        Flag::Off => {}
        Flag::T1 => {
            caps.push(Cap::FlagT1);
            g = g.max(Grade::B);
        }
        Flag::T2 => {
            caps.push(Cap::FlagT2);
            g = g.max(Grade::C);
        }
    }
    (g, caps)
}
