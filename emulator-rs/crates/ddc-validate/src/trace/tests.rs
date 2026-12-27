use super::*;

fn rules(t: &str) -> Vec<&'static str> {
    check(&parse(t).unwrap(), &Rules::default()).iter().map(|(_, f)| f.rule).collect()
}

#[test]
fn clean_trace() {
    let t = "0 > 51 82 01 10 AC\n45 < 88 02 00 10 00 00 64 00 4B 8B\n";
    // reply checksum of the data above is computed by the validator; use a real one
    let ev = parse(t).unwrap();
    assert_eq!(ev.len(), 2);
    let good = crate::frame::build_reply(&[2, 0, 0x10, 0, 0, 100, 0, 75]);
    let t = format!(
        "0 > 51 82 01 10 AC\n45 < {}\n100 > 51 82 01 10 AC\n150 < {}\n",
        crate::report::hex(&good),
        crate::report::hex(&good)
    );
    assert_eq!(rules(&t), Vec::<&str>::new());
}

#[test]
fn timing_and_pairs() {
    let null = crate::report::hex(&crate::frame::build_reply(&[]));
    assert_eq!(rules(&format!("0 > 51 82 01 10 AC\n10 < {null}\n")), ["null-reply", "timing-early-read"]);
    assert_eq!(rules("0 > 51 82 01 10 AC\n20 > 51 82 01 10 AC\n"), ["missing-reply", "timing-gap", "missing-reply"]);
    assert_eq!(rules("5 < 80 BE\n"), ["unsolicited-reply"]);
    assert_eq!(rules("- > 51 82 01 10 00\n"), ["checksum", "missing-reply"]);
}

#[test]
fn save_settings_needs_a_longer_wait() {
    let after = |ms: u32| format!("0 > 51 81 0C B2\n{ms} > 51 84 03 10 00 32 9A\n");
    assert_eq!(rules(&after(55)), ["timing-save"]);
    assert_eq!(rules(&after(200)), Vec::<&str>::new());
}

#[test]
fn the_buffer_of_one_board_is_not_a_general_rule() {
    let long = crate::report::hex(&crate::frame::build_request(&[0x55; 0x41]));
    let events = parse(&format!("- > {long}\n")).unwrap();
    let found = |r: &Rules| check(&events, r).iter().any(|(_, f)| f.rule == "long-request");
    assert!(!found(&Rules::default()));
    assert!(found(&Rules::for_id("dell-up2718q").unwrap()));
}

#[test]
fn parse_errors() {
    assert!(parse("zz").unwrap_err().contains("line 1"));
    assert!(parse("0 x 01").is_err());
    assert!(parse("0 > 0G").is_err());
    assert!(parse("# only a comment\n\n").unwrap().is_empty());
}
