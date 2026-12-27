use super::*;

fn rules(f: &[Finding]) -> Vec<&'static str> {
    f.iter().map(|x| x.rule).collect()
}

const GOOD: &str = "(prot(monitor)type(LCD)model(X)cmds(01 02 03 07 0C E3 F3)vcp(02 10 12 14(01 05 0B) 60(0F 11) D6(01 04) E0)mccs_ver(2.2))";

#[test]
fn good_string_parses() {
    let (c, f) = parse(GOOD);
    assert!(f.iter().all(|x| x.severity == Severity::Info), "{f:?}");
    assert_eq!(c.cmds, [1, 2, 3, 7, 0x0C, 0xE3, 0xF3]);
    assert_eq!(c.vcp.len(), 7);
    assert_eq!(c.vcp.get(3).unwrap().values.as_ref().unwrap().len(), 3);
}

#[test]
fn nested_values() {
    let (c, f) = parse("(prot(monitor)type(lcd)cmds(01 02 F3 E3)vcp(CA(01 02(10 11))))");
    assert!(f.is_empty(), "{f:?}");
    let inner = c.vcp[0].values.as_ref().unwrap();
    assert_eq!(inner[1].values.as_ref().unwrap().len(), 2);
}

#[test]
fn grammar_errors() {
    assert_eq!(rules(&parse("").1), ["caps-grammar"]);
    assert!(rules(&parse("(prot(monitor)").1).contains(&"caps-grammar"));
    assert!(rules(&parse("(prot(monitor)))").1).contains(&"caps-grammar"));
    assert!(rules(&parse("(prot(monitor)type(lcd)cmds(01 02)vcp(1012))").1).contains(&"caps-grammar"));
    assert!(rules(&parse("(prot(monitor)type(lcd)cmds(01 02)vcp(10)junk)").1).contains(&"caps-grammar"));
    assert!(rules(&parse("(prot(m)\u{1}type(lcd))").1).contains(&"caps-grammar"));
}

#[test]
fn semantic_warnings() {
    let f = parse("(prot(monitor)type(lcd)cmds(01 F3)vcp(10(01) 10 00))").1;
    let r = rules(&f);
    for want in ["caps-cmds", "caps-values", "caps-vcp-duplicate", "caps-grammar"] {
        assert!(r.contains(&want), "{want} in {r:?}");
    }
    assert!(rules(&parse("(type(lcd)cmds(01 02)vcp(10))").1).contains(&"caps-missing"));
    assert_eq!(rules(&parse(&format!("{GOOD}\0\0")).1), ["caps-padding"]);
}

#[test]
fn reassembly() {
    let ok = reassemble(&[(0, vec![b'('; 32]), (32, b"x)".to_vec())]);
    assert!(ok.1.is_empty());
    assert_eq!(ok.0.len(), 34);
    assert_eq!(rules(&reassemble(&[(0, vec![0; 32]), (31, vec![1])]).1), ["caps-grammar"]);
    assert_eq!(rules(&reassemble(&[(0, vec![0; 32])]).1), ["caps-unterminated"]);
    assert_eq!(rules(&reassemble(&[(0, vec![0; 33])]).1), ["caps-grammar"]);
}
