//! The output of every check: a plain summary first, the technical detail after it, or all of it as JSON.

use crate::explain::{self, Plain};
use crate::{Finding, Severity};
use serde_json::{Value, json};
use std::fmt::Write;

/// How much a problem matters to somebody who uses the monitor.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Level {
    /// Worth knowing; not a fault.
    Note,
    /// A fault with little effect, or one that is not certain.
    Minor,
    /// Breaks a rule in a way that matters.
    Important,
}

impl Level {
    /// The word in the output.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Note => "note",
            Self::Minor => "minor",
            Self::Important => "important",
        }
    }
}

impl From<Severity> for Level {
    fn from(s: Severity) -> Self {
        match s {
            Severity::Info => Self::Note,
            Severity::Warn => Self::Minor,
            Severity::Error => Self::Important,
        }
    }
}

/// One entry of the summary: everything found for the same reason.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Problem {
    /// How much it matters.
    pub level: Level,
    /// The words for it.
    pub plain: Plain,
    /// Rule or check ids behind it.
    pub ids: Vec<String>,
    /// How often it was seen.
    pub count: usize,
}

/// A finished check.
#[derive(Clone, Debug, Default)]
pub struct Report {
    /// What was checked, in one line.
    pub checked: String,
    /// Which rules were used, in one line.
    pub rules: String,
    /// Set when nothing can be said, with the reason.
    pub not_judged: Option<String>,
    /// The problems, most important first after [`Report::sort`].
    pub problems: Vec<Problem>,
    /// Remarks under the result.
    pub remarks: Vec<String>,
    /// The technical lines.
    pub details: Vec<String>,
    /// Everything for `--json`: added to the common fields.
    pub data: serde_json::Map<String, Value>,
}

impl Report {
    /// Adds a finding to the problems and the details (`place` says where it was found).
    pub fn add(&mut self, place: &str, finding: &Finding) {
        self.details.push(format!("{place}: {finding}"));
        self.count(finding);
        let row = json!({"where": place, "rule": finding.rule, "severity": finding.severity.to_string(), "message": finding.message});
        if let Some(list) = self.data.entry("findings").or_insert_with(|| Value::Array(Vec::new())).as_array_mut() {
            list.push(row);
        }
    }

    fn count(&mut self, finding: &Finding) {
        let level = Level::from(finding.severity);
        let same = |p: &&mut Problem| p.level == level && p.ids.iter().any(|i| i == finding.rule);
        if let Some(p) = self.problems.iter_mut().find(same) {
            p.count += 1;
            return;
        }
        let unknown = Plain { title: finding.rule, meaning: "See the details.", action: "See the details." };
        let plain = explain::rule(finding.rule).unwrap_or(unknown);
        self.problems.push(Problem { level, plain, ids: vec![finding.rule.to_owned()], count: 1 });
    }

    /// Puts the most important problems first.
    pub fn sort(&mut self) {
        self.problems.sort_by_key(|p| std::cmp::Reverse(p.level));
    }

    /// The exit code: 0 no fault, 1 faults, 2 nothing could be judged. A note is not a fault.
    #[must_use]
    pub fn exit_code(&self) -> u8 {
        if self.not_judged.is_some() { 2 } else { u8::from(self.problems.iter().any(|p| p.level > Level::Note)) }
    }

    fn result(&self) -> String {
        let n = |level| self.problems.iter().filter(|p| p.level == level).count();
        let (important, minor, notes) = (n(Level::Important), n(Level::Minor), n(Level::Note));
        if let Some(why) = &self.not_judged {
            return format!("could not be judged. {why}");
        }
        let notes = if notes == 0 { String::new() } else { format!("; {notes} to note") };
        match important + minor {
            0 => format!("no fault found{notes}"),
            1 => format!("1 fault, {}{notes}", if important == 1 { "important" } else { "minor" }),
            all => format!("{all} different faults: {important} important, {minor} minor{notes}"),
        }
    }

    /// The text: summary, then details.
    #[must_use]
    pub fn text(&self) -> String {
        let mut out =
            format!("SUMMARY\nChecked: {}\nRules:   {}\nResult:  {}\n", self.checked, self.rules, self.result());
        for r in &self.remarks {
            let _ = writeln!(out, "         {r}");
        }
        for (i, p) in self.problems.iter().enumerate() {
            let times = if p.count > 1 { format!(", {} times", p.count) } else { String::new() };
            let _ = write!(
                out,
                "\n{}. {} [{}{times}]\n   Meaning: {}\n   To do:   {}\n",
                i + 1,
                p.plain.title,
                p.level.word(),
                p.plain.meaning,
                p.plain.action
            );
        }
        if !self.details.is_empty() {
            let _ = write!(out, "\nDETAILS\n{}\n", self.details.join("\n"));
        }
        out
    }

    /// Everything as one JSON object.
    #[must_use]
    pub fn json(&self) -> Value {
        let problems: Vec<Value> = self
            .problems
            .iter()
            .map(|p| {
                json!({"level": p.level.word(), "ids": p.ids, "count": p.count, "title": p.plain.title,
                       "meaning": p.plain.meaning, "to_do": p.plain.action})
            })
            .collect();
        let mut out = json!({
            "schema": "ddc-validate.report/1", "checked": self.checked, "rules": self.rules, "result": self.result(),
            "exit_code": self.exit_code(), "not_judged": self.not_judged, "problems": problems,
            "remarks": self.remarks, "findings": [],
        });
        if let Some(o) = out.as_object_mut() {
            o.extend(self.data.clone());
        }
        out
    }

    /// Sorts and prints, and gives the exit code.
    #[must_use]
    pub fn print(mut self, as_json: bool) -> u8 {
        self.sort();
        if as_json {
            println!("{}", self.json());
        } else {
            print!("{}", self.text());
        }
        self.exit_code()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn report(findings: &[(&'static str, Severity)]) -> Report {
        let mut r = Report::default();
        for (rule, s) in findings {
            r.add("x", &Finding::new(rule, *s, "m"));
        }
        r.sort();
        r
    }

    #[test]
    fn a_note_is_not_a_fault() {
        assert_eq!(report(&[]).exit_code(), 0);
        assert_eq!(report(&[("vendor", Severity::Info)]).exit_code(), 0);
        assert_eq!(report(&[("vendor", Severity::Info), ("null-reply", Severity::Warn)]).exit_code(), 1);
        let r = Report { not_judged: Some("why".into()), ..report(&[("checksum", Severity::Error)]) };
        assert_eq!(r.exit_code(), 2);
    }

    #[test]
    fn the_summary_comes_first_and_counts_each_fault_once() {
        let r =
            report(&[("null-reply", Severity::Warn), ("checksum", Severity::Error), ("null-reply", Severity::Warn)]);
        let text = r.text();
        assert!(text.starts_with("SUMMARY\n") && text.contains("2 different faults: 1 important, 1 minor"), "{text}");
        let at = |s: &str| text.find(s).unwrap();
        assert!(at("The checksum is wrong [important]") < at("[minor, 2 times]"));
        assert!(at("[minor, 2 times]") < at("DETAILS") && at("DETAILS") < at("error checksum: m"));
        let j = r.json();
        assert_eq!((j["findings"].as_array().unwrap().len(), j["problems"].as_array().unwrap().len()), (3, 2));
    }
}
