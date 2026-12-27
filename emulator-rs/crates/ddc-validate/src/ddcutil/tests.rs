use super::*;

const VERBOSE: &str = include_str!("../../tests/ddcutil/capabilities_verbose.txt");
const BAD: &str = include_str!("../../tests/ddcutil/capabilities_bad.txt");
const PLAIN: &str = include_str!("../../tests/ddcutil/capabilities_plain.txt");
const VALUES: &str = include_str!("../../tests/ddcutil/getvcp.txt");
const TERSE: &str = include_str!("../../tests/ddcutil/getvcp_terse.txt");

fn found(text: &str) -> Vec<(usize, &'static str)> {
    check(&parse(text).unwrap()).1.iter().map(|(line, f)| (*line, f.rule)).collect()
}

#[test]
fn the_unparsed_string_is_what_counts() {
    let saved = parse(VERBOSE).unwrap();
    let (caps, f) = check(&saved);
    assert_eq!((caps.vcp.len(), f), (6, vec![]));
    assert_eq!(found(BAD), [(1, "caps-case"), (1, "caps-tag"), (1, "caps-missing"), (1, "caps-grammar")]);
}

#[test]
fn a_file_without_the_string_still_gives_the_codes() {
    let saved = parse(PLAIN).unwrap();
    assert_eq!((saved.listing.cmds.len(), saved.listing.vcp.len()), (2, 4));
    let values = |i: usize| saved.listing.vcp[i].values.as_ref().unwrap().iter().map(|v| v.code).collect::<Vec<_>>();
    assert_eq!((values(2), values(3)), (vec![0x0F, 0x11], vec![0, 1, 2]));
    assert_eq!(found(PLAIN), [(1, "caps-cmds"), (1, "caps-vcp-duplicate"), (1, "caps-no-text")]);
}

#[test]
fn values_are_compared_with_the_list() {
    let want = [
        (9, "vcp-over-max"),
        (11, "value-unlisted"),
        (12, "listed-unsupported"),
        (13, "answers-unlisted"),
        (14, "read-failed"),
    ];
    assert_eq!(found(VALUES), want);
}

#[test]
fn terse_lines() {
    let states: Vec<State> = parse(TERSE).unwrap().values.iter().map(|v| v.2).collect();
    let want = [
        State::Range { current: 50, max: 100 },
        State::Range { current: 5, max: 0 },
        State::Choice(Some(0x0F)),
        State::Choice(Some(2)),
        State::Failed,
    ];
    assert_eq!(states, want);
    assert_eq!(found(TERSE), [(2, "vcp-over-max"), (2, "vcp-zero-max"), (5, "read-failed")]);
}

#[test]
fn nothing_usable_and_two_monitors_are_refused() {
    assert!(parse("Display not found\n").unwrap_err().contains("ddcutil capabilities --verbose"));
    assert!(parse("").is_err());
    assert!(parse(&format!("{BAD}{BAD}")).unwrap_err().contains("one file for each monitor"));
}
