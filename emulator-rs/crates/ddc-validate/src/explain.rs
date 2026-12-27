//! Every rule in plain words: what is wrong, what it means, what to do. The technical text of a finding stays beside it.

/// A rule for a reader who does not know the standard.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Plain {
    /// What is wrong, in a few words.
    pub title: &'static str,
    /// What that leads to.
    pub meaning: &'static str,
    /// What to do about it.
    pub action: &'static str,
}

const BUILD: &str =
    "If you wrote the message by hand, build it again; if a program made it, that program has the fault.";
const LIST: &str =
    "The list is part of the monitor's firmware. If a program shows no controls, name the codes there yourself.";
const WAIT: &str = "Let the program wait longer. If it cannot, ignore odd answers and ask again.";
const FIRMWARE: &str = "Ask again. If it stays, the monitor's firmware does it: do not rely on this answer.";

const RULES: &[(&str, [&str; 3])] = &[
    (
        "addressing",
        [
            "The message does not start with the right address",
            "A monitor ignores it, or takes it for something else.",
            BUILD,
        ],
    ),
    (
        "truncated",
        ["The message ends too early", "There is nothing to judge after its first bytes.", "Copy the whole message."],
    ),
    ("length-flag", ["The length byte is not marked as one", "A strict receiver ignores the message.", BUILD]),
    (
        "length-mismatch",
        [
            "The stated length does not fit the bytes",
            "Bytes are missing or left over, by a copying mistake or a disturbance on the cable.",
            BUILD,
        ],
    ),
    (
        "checksum",
        [
            "The checksum is wrong",
            "The message was damaged on the way or built wrongly. A monitor should ignore it; several obey it.",
            BUILD,
        ],
    ),
    ("empty-request", ["The message holds no request", "The monitor has nothing to answer.", BUILD]),
    (
        "long-request",
        [
            "The message is longer than the monitor's receive buffer",
            "The end may be lost, or overwrite something else.",
            "Do not send it.",
        ],
    ),
    (
        "opcode-length",
        [
            "The message has the wrong number of bytes for its kind",
            "A strict receiver ignores it. Some monitors fill the gap with old bytes.",
            BUILD,
        ],
    ),
    (
        "vcp-access",
        [
            "The code cannot be used this way",
            "It can only be read, or only be set.",
            "Look the code up before you use it.",
        ],
    ),
    (
        "vcp-range",
        [
            "The code is not in the table of standard codes",
            "It may still work; its meaning is not checked here.",
            "Look it up for your model.",
        ],
    ),
    (
        "vendor",
        [
            "A message of the maker, not of the standard",
            "What it does depends on the model. Some save settings, some can erase the flash, and some that look like a read write.",
            "Do not send it unless you know what it does on exactly your model.",
        ],
    ),
    (
        "vcp-result",
        ["The answer has a result that does not exist", "Programs may take the value for a good one.", FIRMWARE],
    ),
    ("vcp-type", ["The answer has a value type that does not exist", "Most programs ignore this.", FIRMWARE]),
    (
        "vcp-unsupported-values",
        [
            "A \"not supported\" answer carries values",
            "Harmless for programs that look at the result first.",
            "Nothing.",
        ],
    ),
    (
        "vcp-over-max",
        ["The value is above the monitor's own maximum", "A slider in a program can show nonsense.", FIRMWARE],
    ),
    (
        "vcp-zero-max",
        [
            "The maximum is 0 for a setting with a range",
            "A program cannot work out a percentage.",
            "Set the maximum by hand in your program, if it can do that.",
        ],
    ),
    (
        "pair-code",
        [
            "The answer is for another code than the one asked for",
            "A program takes the value of one setting for another.",
            FIRMWARE,
        ],
    ),
    (
        "pair-opcode",
        [
            "The answer is of another kind than the question",
            "The monitor answered an older question, or cannot do this.",
            FIRMWARE,
        ],
    ),
    (
        "pair-offset",
        [
            "The answer is for another position than the one asked for",
            "A long text can be put together wrongly.",
            FIRMWARE,
        ],
    ),
    (
        "missing-reply",
        [
            "A question got no answer",
            "The monitor was busy, or never saw the question.",
            "Ask again. If nothing is ever answered, this run or recording says nothing about the monitor.",
        ],
    ),
    (
        "null-reply",
        [
            "The monitor answered \"nothing to say\"",
            "It was not ready, or uses this for codes it does not support.",
            "Ask again after a pause.",
        ],
    ),
    (
        "unexpected-reply",
        [
            "An answer to a message that has none",
            "It can be taken for the answer to the next question.",
            "Read and drop it before the next question.",
        ],
    ),
    (
        "unsolicited-reply",
        [
            "An answer without a question",
            "The recording begins too late, or a question is missing.",
            "Record again from the start.",
        ],
    ),
    (
        "timing-early-read",
        ["The answer was read too early", "The monitor may not have it ready: empty or damaged answers.", WAIT],
    ),
    ("timing-gap", ["Two messages came too close together", "The monitor may lose the second one.", WAIT]),
    (
        "timing-save",
        [
            "The next message came too soon after \"save settings\"",
            "The monitor may still be writing its memory.",
            "Wait 200 ms after a save.",
        ],
    ),
    (
        "hang",
        [
            "The firmware got stuck on this message",
            "On a real monitor this could need a power cycle. The emulator can also be the reason.",
            "Do not send the message. Look at the address in the details.",
        ],
    ),
    (
        "dropped",
        [
            "The message never reached the program that reads it",
            "The emulated firmware was not ready.",
            "Nothing can be said about the monitor. Try a higher --limit.",
        ],
    ),
    (
        "caps-grammar",
        [
            "The list of codes is badly formed",
            "Strict programs show no controls, or say that the monitor is not supported.",
            LIST,
        ],
    ),
    ("caps-padding", ["Zero bytes follow the list", "Harmless for most programs.", "Nothing."]),
    ("caps-case", ["A name in the list is not in lower case", "A strict program may not find that part.", LIST]),
    ("caps-tag", ["The list has a part that is not in the standard", "Programs skip it.", "Nothing."]),
    ("caps-duplicate", ["A part of the list is there twice", "Programs may use only one of the two.", LIST]),
    (
        "caps-missing",
        ["A part that the list must have is missing", "Programs cannot tell what the monitor supports.", LIST],
    ),
    (
        "caps-cmds",
        [
            "The list names a question without its answer, or the other way round",
            "Most programs do not look at this.",
            "Nothing.",
        ],
    ),
    (
        "caps-values",
        ["A setting with a range lists single values", "A program may show a menu in place of a slider.", LIST],
    ),
    ("caps-vcp-duplicate", ["A code is in the list twice", "Programs may use only one of the two.", LIST]),
    (
        "caps-vcp-range",
        [
            "The list has a code that is not in the table of standard codes",
            "Its meaning is not checked here.",
            "Look it up for your model.",
        ],
    ),
    ("caps-unterminated", ["The end of the list is missing", "Programs may wait for more, or use half a list.", LIST]),
    (
        "caps-no-text",
        [
            "The list itself is not in the file",
            "Only the codes were checked, not how the list is written.",
            "Save it again with: ddcutil capabilities --verbose",
        ],
    ),
    (
        "listed-unsupported",
        [
            "The monitor lists a code that it then does not support",
            "Programs show a control that does nothing.",
            "Leave that control alone, or hide it.",
        ],
    ),
    (
        "answers-unlisted",
        [
            "The monitor answers a code that is not in its list",
            "Often left over from another model. It may do nothing.",
            "Look the code up for your model before you set it.",
        ],
    ),
    (
        "value-unlisted",
        [
            "The current value is not one the monitor lists",
            "A program may show the wrong choice, or none.",
            "Compare with what the monitor's own menu says.",
        ],
    ),
    (
        "read-failed",
        [
            "ddcutil could not read a code",
            "The connection was disturbed, or the monitor was busy.",
            "Run ddcutil again; check the cable and leave out docks.",
        ],
    ),
];

/// The plain words for a rule id; `None` for an id without an entry.
#[must_use]
pub fn rule(id: &str) -> Option<Plain> {
    RULES.iter().find(|(r, _)| *r == id).map(|(_, [title, meaning, action])| Plain { title, meaning, action })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_unique_and_every_text_is_there() {
        for (i, (id, texts)) in RULES.iter().enumerate() {
            assert!(RULES.iter().skip(i + 1).all(|(other, _)| other != id), "{id} twice");
            assert!(texts.iter().all(|t| !t.is_empty()), "{id}");
        }
        assert_eq!(rule("no-such-rule"), None);
    }
}
