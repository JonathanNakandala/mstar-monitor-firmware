use super::*;

#[test]
fn parses_emulator_lines() {
    let l = "ddc:1 sent 0110 ended replied reply 88020010000064004b8b hung_at - pc 0x00264bc1 icount 5 digest ab";
    let r = parse_line(l).unwrap();
    assert_eq!((r.sent.len(), r.ended.as_str(), r.reply.len(), r.hung_at), (2, "replied", 10, None));
    let l = "ddc:2 sent 99 ended no reply reply  hung_at - pc 0x1 icount 5 digest ab";
    let r = parse_line(l).unwrap();
    assert_eq!((r.ended.as_str(), r.reply.len()), ("no reply", 0));
    let l = "ddc:3 sent cca8 ended hang reply  hung_at 0xa0001234 pc 0x1 icount 5 digest ab";
    assert_eq!(parse_line(l).unwrap().hung_at, Some(0xA000_1234));
    let l = "ddc:4 sent 01 ended the main loop did not take the message reply  hung_at - pc 0x1";
    assert_eq!(parse_line(l).unwrap().ended, "the main loop did not take the message");
    assert!(parse_line("board: dell").is_none());
}

#[test]
fn judging() {
    let ok = synthetic(&[1, 0x10], Some(&[2, 0, 0x10, 0, 0, 100, 0, 5]));
    assert!(judge(&ok, Family::Standard).is_empty());
    let none = synthetic(&[1, 0x10], None);
    assert_eq!(judge(&none, Family::Standard)[0].rule, "missing-reply");
    let mut bad = ok.clone();
    bad.reply.pop();
    bad.reply.push(0);
    assert_eq!(judge(&bad, Family::Standard)[0].rule, "checksum");
    let mut h = none;
    h.ended = "hang".into();
    assert_eq!(judge(&h, Family::Standard)[0].rule, "hang");
    assert_eq!(judge(&synthetic(&[3, 0x10, 0, 5], None), Family::Standard), []);
}
