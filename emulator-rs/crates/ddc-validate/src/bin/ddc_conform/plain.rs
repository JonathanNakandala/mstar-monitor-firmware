//! The table of checks in plain words. Several checks can fail for one fault, so they are grouped.

use super::session::Line;
use ddc_validate::board::Rules;
use ddc_validate::explain::Plain;
use ddc_validate::summary::{Level, Problem, Report};
use serde_json::json;

const NONE: &str = "Nothing to do for normal programs.";
const PATCH: &str = "Only a changed firmware can repair it. Use programs that build their messages correctly.";

/// `(start of the check's name, level, [title, meaning, what to do])`. The first row that fits counts.
const GROUPS: &[(&[&str], Level, [&str; 3])] = &[
    (
        &["rx-bad-checksum"],
        Level::Important,
        [
            "It obeys messages with a wrong checksum",
            "After a disturbance on the cable, a setting can change to something nobody asked for.",
            "Use a good, short cable. Only a changed firmware can repair it.",
        ],
    ),
    (
        &["rx-no-length-flag", "rx-length-too-"],
        Level::Minor,
        ["It obeys messages whose length byte is wrong", "A damaged message can change a setting.", PATCH],
    ),
    (
        &["rx-set-without-value", "rx-set-half-value", "rx-get-without-code", "rx-caps-without-offset"],
        Level::Important,
        [
            "It fills up messages that are too short with old bytes",
            "Brightness can jump, or a program gets the value of another setting.",
            PATCH,
        ],
    ),
    (
        &["rx-unknown-opcode"],
        Level::Minor,
        ["It answers a message it does not know", "A program can take the answer for a real one.", PATCH],
    ),
    (
        &["caps-"],
        Level::Important,
        [
            "The list of supported codes is badly formed or incomplete",
            "Strict programs show no controls, or say that the monitor is not supported.",
            "Name the codes yourself in the program you use.",
        ],
    ),
    (
        &["timing-report"],
        Level::Minor,
        ["It does not report the picture timing properly", "Hardly any program asks for it.", NONE],
    ),
    (
        &["get-advertised"],
        Level::Minor,
        [
            "The list names codes that do not answer",
            "Programs show controls that do nothing.",
            "Leave those controls alone. The codes are in the details.",
        ],
    ),
    (
        &["get-no-reply", "reply-framing"],
        Level::Important,
        [
            "Some answers are missing or damaged",
            "Programs report errors or ask again and again.",
            "Look at the details: the emulator can be the reason.",
        ],
    ),
    (
        &["get-current-within-max"],
        Level::Minor,
        ["A value is above the monitor's own maximum", "A slider in a program can show nonsense.", NONE],
    ),
    (
        &["set-readback-"],
        Level::Minor,
        [
            "A setting does not read back as it was set",
            "A program that reads, adds a step and writes back does not get where it should.",
            "Let your program set fixed values.",
        ],
    ),
    (
        &["set-out-of-range-", "set-unlisted-"],
        Level::Important,
        [
            "It accepts values that do not exist",
            "Such a value becomes 0 or something else, in place of being ignored.",
            "Never set more than the maximum, or a value that is not in the list.",
        ],
    ),
    (
        &["set-listed-"],
        Level::Minor,
        [
            "Values from its own list do not take effect",
            "For an input this can be normal here: no source is connected in the emulator.",
            "Try the value on the monitor's own menu first.",
        ],
    ),
    (
        &["input-60-"],
        Level::Minor,
        [
            "It names the wrong input, or one that is not in its list",
            "A script that switches inputs believes that it worked, or was not needed.",
            "Do not rely on reading code 60.",
        ],
    ),
];

const OTHER: (Level, [&str; 3]) = (Level::Minor, ["Another check failed", "See the details.", "See the details."]);

fn group(check: &str) -> (Level, [&'static str; 3]) {
    GROUPS.iter().find(|(names, ..)| names.iter().any(|n| check.starts_with(n))).map_or(OTHER, |(_, l, t)| (*l, *t))
}

/// The report of a finished run. `with_data` counts the answers that held anything.
pub(crate) fn report(log: &[Line], with_data: usize, rules: &Rules) -> Report {
    let count = |v: &str| log.iter().filter(|l| l.counted && l.verdict == v).count();
    let (pass, fail, note, skip) = (count("PASS"), count("FAIL"), count("NOTE"), count("SKIP"));
    let mut r = Report {
        checked: format!(
            "the firmware's own handling of messages, {} checks in the emulator",
            pass + fail + note + skip
        ),
        rules: rules.describe(),
        ..Report::default()
    };
    if with_data == 0 {
        r.not_judged =
            Some("The firmware gave no real answer to any question, so nothing can be said about the monitor.".into());
    }
    // Without answers a FAIL says nothing either; it stays in the details.
    for line in log.iter().filter(|l| l.verdict == "FAIL" && with_data > 0) {
        let (level, [title, meaning, action]) = group(&line.check);
        match r.problems.iter_mut().find(|p| p.plain.title == title) {
            Some(p) => {
                p.count += 1;
                p.ids.push(line.check.clone());
            }
            None => r.problems.push(Problem {
                level,
                plain: Plain { title, meaning, action },
                ids: vec![line.check.clone()],
                count: 1,
            }),
        }
    }
    r.remarks.push("From the emulator, not from a real monitor. The number of FAILs is not a score.".into());
    if rules.length_checks_unfair && log.iter().any(|l| l.verdict == "FAIL" && l.check.starts_with("rx-length-too-")) {
        r.remarks.push("rx-length-too-long and -short: on this board the receiver drops such messages first.".into());
    }
    r.details = log.iter().map(|l| format!("{}\t{}\t{}", l.check, l.verdict, l.detail)).collect();
    r.details.push(format!("total\t{pass} pass, {fail} fail\t{note} note, {skip} skip"));
    let rows: Vec<_> =
        log.iter().map(|l| json!({"check": l.check, "verdict": l.verdict, "detail": l.detail})).collect();
    r.data.insert("checks".into(), rows.into());
    r.data.insert("totals".into(), json!({"pass": pass, "fail": fail, "note": note, "skip": skip}));
    r
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(check: &str, verdict: &'static str) -> Line {
        Line { check: check.into(), verdict, detail: "d".into(), counted: true }
    }

    #[test]
    fn a_fail_gives_exit_code_1_and_a_note_does_not() {
        let rules = Rules::default();
        assert_eq!(
            report(&[line("rx-bad-checksum", "PASS"), line("get-write-only", "NOTE")], 5, &rules).exit_code(),
            0
        );
        assert_eq!(report(&[line("rx-bad-checksum", "FAIL")], 5, &rules).exit_code(), 1);
    }

    #[test]
    fn a_firmware_that_never_answers_is_not_judged() {
        let r = report(&[line("rx-unknown-opcode", "PASS"), line("caps-readout", "FAIL")], 0, &Rules::default());
        assert_eq!(r.exit_code(), 2);
        assert!(r.text().contains("could not be judged"));
        assert_eq!((r.problems.len(), r.details.len()), (0, 3));
    }

    #[test]
    fn checks_that_fail_for_one_reason_are_one_problem() {
        let log = [
            line("rx-set-without-value", "FAIL"),
            line("rx-set-half-value", "FAIL"),
            line("rx-length-too-long", "FAIL"),
        ];
        let r = report(&log, 5, &Rules::default());
        assert_eq!(r.problems.iter().map(|p| p.count).collect::<Vec<_>>(), [2, 1]);
        assert_eq!(r.remarks.len(), 1);
        let dell = Rules::for_id("dell-up2718q").unwrap();
        assert!(report(&log, 5, &dell).remarks.iter().any(|m| m.contains("rx-length-too-long")));
        assert_eq!(r.json()["totals"]["fail"], 3);
        assert_eq!(r.json()["checks"].as_array().unwrap().len(), 3);
    }
}
