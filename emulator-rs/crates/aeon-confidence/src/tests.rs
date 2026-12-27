use super::{Confidence, Gate, Limit, Policy, Tier};

const SMALL: &str = r#"{"schema":"aeon.insn_confidence/1","core":"aeon-r2","reference_board":"dell",
"forms":[
 {"mnemonic":"bn.add","length":3,"tier":"T2","boards":{"dell":"T0","other":"T1"},"ban":null},
 {"mnemonic":"bn.lws","length":3,"tier":"T3","boards":{"dell":"T1"},"ban":null},
 {"mnemonic":"bn.sub","length":3,"tier":"T2","boards":{},"ban":null},
 {"mnemonic":"bn.clz","length":3,"tier":"T3","boards":{},"ban":{"reason":"compiler-only","ref":"R1"}},
 {"mnemonic":"bg.mfspr1","length":4,"tier":"T2","boards":{"dell":"T0"},"ban":{"reason":"not in stock","ref":"R1"}},
 {"mnemonic":"bt.resv","length":2,"tier":"T4","boards":{},"ban":null}]}"#;

fn small() -> Confidence {
    Confidence::from_json(SMALL).unwrap()
}

fn allow(limit: Limit) -> Policy {
    Policy { limit, allow_banned: Vec::new() }
}

#[test]
fn tier_lookup_follows_board_evidence() {
    let c = small();
    assert_eq!(c.tier_of("bn.add", None), Tier::T0);
    assert_eq!(c.tier_of("bn.add", Some("dell")), Tier::T0);
    // executed on another board's stock does not make it T0 here: the board has no row, the core tier applies
    assert_eq!(c.tier_of("bn.add", Some("third")), Tier::T2);
    assert_eq!(c.tier_of("bn.add", Some("other")), Tier::T1);
    assert_eq!(c.tier_of("bn.lws", None), Tier::T1);
    assert_eq!(c.tier_of("bn.lws", Some("other")), Tier::T3);
}

#[test]
fn unknown_mnemonic_is_t4_and_never_allowed() {
    let c = small();
    assert_eq!(c.tier_of("bn.nosuch", None), Tier::T4);
    let refusal = c.check("bn.nosuch", None, &allow(Limit::T3)).unwrap_err();
    assert_eq!(refusal.admitted_by, None);
    assert!(refusal.to_string().contains("no --allow-unconfirmed value"));
    assert!(c.check("bt.resv", None, &allow(Limit::T3)).is_err());
}

#[test]
fn default_admits_t0_only_and_each_limit_widens() {
    let c = small();
    let ok = |m: &str, l: Limit| c.check(m, None, &allow(l)).is_ok();
    assert!(ok("bn.add", Limit::Confirmed));
    assert!(!ok("bn.lws", Limit::Confirmed));
    assert!(ok("bn.lws", Limit::T1));
    assert!(!ok("bn.sub", Limit::T1));
    assert!(ok("bn.sub", Limit::T2));
    assert_eq!(c.check("bn.sub", None, &allow(Limit::Confirmed)).unwrap_err().admitted_by, Some(Limit::T2));
}

#[test]
fn a_ban_holds_at_every_limit_until_allow_banned() {
    let c = small();
    for limit in [Limit::Confirmed, Limit::T1, Limit::T2, Limit::T3] {
        let refusal = c.check("bg.mfspr1", None, &allow(limit)).unwrap_err();
        assert_eq!(refusal.ban.as_ref().map(|b| b.reference.as_str()), Some("R1"));
    }
    let policy = Policy { limit: Limit::Confirmed, allow_banned: vec!["bg.mfspr1".into()] };
    assert!(c.check("bg.mfspr1", None, &policy).is_ok());
    // allow-banned does not widen the tier limit
    let policy = Policy { limit: Limit::Confirmed, allow_banned: vec!["bn.clz".into()] };
    assert!(c.check("bn.clz", None, &policy).is_err());
}

#[test]
fn listing_returns_every_refusal_with_its_message() {
    let c = small();
    let refusals = c.check_listing(["bn.add", "bn.lws", "bn.clz", "bn.sub"], None, &Policy::default());
    assert_eq!(refusals.len(), 3);
    assert!(refusals[0].to_string().contains("--allow-unconfirmed=T1"));
    assert!(refusals[1].to_string().contains("compiler-only"));
}

#[test]
fn flag_values() {
    assert_eq!(Limit::parse("T2"), Ok(Limit::T2));
    assert!(Limit::parse("T0").is_err());
    assert!(Limit::parse("T4").is_err());
    assert!(Limit::parse("t1").is_err());
    assert_eq!(Limit::parse_for_compiler("T1"), Ok(Limit::T1));
    assert!(Limit::parse_for_compiler("T3").unwrap_err().contains("decode-only"));
}

#[test]
fn malformed_files_are_rejected() {
    let bad = |text: &str| Confidence::from_json(text).is_err();
    assert!(bad("{"));
    assert!(bad(r#"{"schema":"other","reference_board":"d","forms":[]}"#));
    assert!(bad(r#"{"schema":"aeon.insn_confidence/1","reference_board":"d","forms":[]}"#));
    assert!(bad(&SMALL.replace("\"T4\"", "\"T9\"")));
    assert!(bad(&SMALL.replace("bn.sub", "bn.add")));
    assert!(bad(&SMALL.replace("\"reference_board\":\"dell\",", "")));
    assert!(bad(&SMALL.replace("\"ref\":\"R1\"", "\"x\":1")));
}

#[test]
fn embedded_file_loads_and_holds_the_generator_numbers() {
    let c = Confidence::embedded().unwrap();
    assert_eq!(c.reference_board(), "dell-up2718q");
    let [t0, t1, t2, t3, t4] = c.histogram(None);
    assert_eq!(t0 + t1 + t2 + t3 + t4, 555);
    // the generator's own histogram, written into the same file
    let doc: serde_json::Value = serde_json::from_str(super::EMBEDDED).unwrap();
    let by_tier = &doc["counts"]["by_tier"];
    for (name, n) in ["T0", "T1", "T2", "T3", "T4"].iter().zip([t0, t1, t2, t3, t4]) {
        assert_eq!(by_tier[name].as_u64(), Some(n as u64), "{name}");
    }
    assert_eq!(c.tier_of("bn.add", None), Tier::T0);
    assert!(c.ban_of("bn.clz").is_some());
    assert!(c.ban_of("bn.add").is_none());
    assert_eq!(c.tier_of("bn.nosuch", None), Tier::T4);
    assert!(c.forms().all(|f| f.length.is_some() || f.tier == Tier::T4));
}

#[test]
fn gate_data_is_read_and_older_files_still_load() {
    let c = Confidence::embedded().unwrap();
    assert_eq!(c.gate_of("bn.add"), Gate::Base);
    assert_eq!(c.gate_option_of("bg.abs"), Some("-mm"));
    assert_eq!(c.gate_option_of("bn.add"), None);
    assert_eq!(c.gate_of("bn.addsf"), Gate::NotAccepted);
    assert_eq!(c.gate_of("bg.opcode_28"), Gate::Unknown);
    assert_eq!(c.gate_option_of("bn.nosuch"), None);
    let options = c.forms().filter(|f| matches!(f.gate, Gate::Option(_))).count();
    assert_eq!(options, 280);
    assert_eq!(c.alias_target("bn.not"), Some("bn.nand"));
    assert_eq!(c.alias_target("bn.nand"), None);
    // a file without gate data (schema 1 as before) loads with Gate::Unknown
    assert_eq!(small().gate_of("bn.add"), Gate::Unknown);
    let bad = SMALL.replace("\"ban\":null}]", "\"ban\":null,\"gate\":{\"status\":\"x\"}}]");
    assert!(Confidence::from_json(&bad).is_err());
}

#[test]
fn an_older_file_with_a_list_of_bare_names_loads_and_admits_none_of_them() {
    let old = SMALL.replace("\"forms\":[", "\"unknown_vendor_names\":[\"bn.nameonly\"],\"forms\":[");
    assert_ne!(old, SMALL);
    let c = Confidence::from_json(&old).unwrap();
    assert_eq!(c.forms().count(), small().forms().count());
    assert!(c.form("bn.nameonly").is_none());
    let everything = Policy { limit: Limit::T3, allow_banned: vec!["bn.nameonly".into()] };
    assert!(c.check("bn.nameonly", None, &everything).is_err());
}

#[test]
fn flag_spec_table_holds() {
    let spec: serde_json::Value = serde_json::from_str(include_str!("../tests/data/flag_spec.json")).unwrap();
    let cases = spec["cases"].as_array().unwrap();
    assert_eq!(cases.len(), 60);
    for case in cases {
        let tier = case["tier"].as_str().unwrap();
        let ban = if case["banned"].as_bool().unwrap() { r#"{"reason":"r","ref":"X"}"# } else { "null" };
        // a board tier of T0/T1 is modelled through the `boards` map, T2..T4 through the core tier
        let (core, boards) = if tier <= "T1" { ("T3", format!(r#"{{"b":"{tier}"}}"#)) } else { (tier, "{}".into()) };
        let doc = format!(
            r#"{{"schema":"aeon.insn_confidence/1","reference_board":"b","forms":[{{"mnemonic":"m","length":3,"tier":"{core}","boards":{boards},"ban":{ban}}}]}}"#
        );
        let c = Confidence::from_json(&doc).unwrap();
        let limit = case["limit"].as_str().map_or(Limit::Confirmed, |v| Limit::parse(v).unwrap());
        let allow_banned = if case["allow_banned"].as_bool().unwrap() { vec!["m".to_owned()] } else { Vec::new() };
        let verdict = c.check("m", None, &Policy { limit, allow_banned }).is_ok();
        assert_eq!(verdict, case["admit"].as_bool().unwrap(), "{case}");
    }
    for (value, message) in spec["compiler_flag_errors"].as_object().unwrap() {
        assert!(Limit::parse_for_compiler(value).unwrap_err().contains(message.as_str().unwrap()));
    }
}

#[test]
fn stock_operand_shapes_are_exposed_per_mnemonic() {
    let c = Confidence::embedded().unwrap();
    assert!(c.shapes_of("bg.addi").iter().any(|s| s == "r,r,i"));
    assert!(c.shapes_of("bg.abs").is_empty(), "a form never seen in stock has no shape");
    assert!(c.shapes_of("not-a-form").is_empty());
}
