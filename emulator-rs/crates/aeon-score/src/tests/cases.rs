//! The grade function against `compiler/confidence/score_cases.json`, and a mutation
//! test: no failure value of any field may improve the grade of the base case.

use aeon_confidence::Tier;
use serde_json::Value;

use crate::classify::Class;
use crate::grade::{Cap, Facts, Flag, Gone, Grade, Rung, grade};

fn load() -> Value {
    let path = super::root().join("compiler/confidence/score_cases.json");
    serde_json::from_str(&std::fs::read_to_string(path).expect("cases file")).expect("cases json")
}

fn tier(text: &str) -> Tier {
    Tier::parse(text).expect("tier")
}

fn rung(text: &str) -> Rung {
    match text {
        "pass" => Rung::Pass,
        "fail" => Rung::Fail,
        "not_run" => Rung::NotRun,
        "n/a" => Rung::NotApplicable,
        "MISSING" => Rung::Missing(Gone::Input),
        "hash-mismatch" => Rung::Missing(Gone::Hash),
        other => panic!("rung state {other}"),
    }
}

/// Apply the base document and a `set` map to a facts value.
fn facts(base: &Value, set: &serde_json::Map<String, Value>) -> Facts {
    let merged = base.clone();
    let mut rungs: Vec<Option<Rung>> = (0..9).map(|i| merged["rungs"][i.to_string()].as_str().map(rung)).collect();
    let mut f = Facts {
        class: Some(Class::parse(merged["class"].as_str().unwrap_or("pure")).expect("class")),
        manager_callable: merged["manager_callable"].as_bool().unwrap_or(false),
        max_tier: tier(merged["max_tier"].as_str().unwrap_or("T0")),
        banned_used: merged["banned_used"].as_array().map_or(0, Vec::len),
        unseen: merged["unseen_shapes"].as_u64().unwrap_or(0) as usize,
        unseen_reasoned: merged["unseen_shapes"].as_u64().unwrap_or(0) as usize,
        flag: Flag::Off,
        tiers_stale: false,
        inputs: true,
        rungs: [Rung::Pass; 9],
    };
    // `unseen_shape_reasons` refines `unseen_shapes`, so it is applied last whatever the key order.
    let ordered = set
        .iter()
        .filter(|(k, _)| *k != "unseen_shape_reasons")
        .chain(set.iter().filter(|(k, _)| *k == "unseen_shape_reasons"));
    for (key, value) in ordered {
        let s = value.as_str().unwrap_or("");
        match key.as_str() {
            "class" if s == "MISSING" => f.class = None,
            "class" => f.class = Class::parse(s),
            "max_tier" => f.max_tier = tier(s),
            "banned_used" => f.banned_used = value.as_array().map_or(0, Vec::len),
            "unseen_shapes" => {
                f.unseen = value.as_u64().unwrap_or(0) as usize;
                f.unseen_reasoned = f.unseen;
            }
            "unseen_shape_reasons" => f.unseen_reasoned = value.as_u64().unwrap_or(0) as usize,
            "unconfirmed_flag" => {
                f.flag = if s == "T1" {
                    Flag::T1
                } else if s == "T2" {
                    Flag::T2
                } else {
                    Flag::Off
                }
            }
            "tiers_stale" => f.tiers_stale = value.as_bool().unwrap_or(false),
            "instructions" => f.inputs = false,
            "silicon_record" => {}
            k if k.starts_with("rungs.") => {
                let i: usize = k[6..].parse().expect("rung index");
                rungs[i] = Some(rung(s));
            }
            other => panic!("unhandled case key {other}"),
        }
    }
    for (i, r) in rungs.iter().enumerate() {
        f.rungs[i] = r.unwrap_or(Rung::Missing(Gone::Input));
    }
    f
}

#[test]
fn every_case_of_the_table_gives_its_grade_and_caps() {
    let doc = load();
    let cases = doc["cases"].as_array().expect("cases");
    assert!(cases.len() >= 27);
    for case in cases {
        let id = case["id"].as_str().expect("id");
        let f = facts(&doc["base"], case["set"].as_object().expect("set"));
        let (g, caps) = grade(&f);
        assert_eq!(g.letter(), case["grade"].as_str().expect("grade"), "grade of {id}");
        let want: Vec<&str> = case["caps"].as_array().expect("caps").iter().filter_map(Value::as_str).collect();
        let mut got: Vec<&str> = caps.iter().map(|c| c.name()).collect();
        let mut want_sorted = want.clone();
        got.sort_unstable();
        want_sorted.sort_unstable();
        assert_eq!(got, want_sorted, "caps of {id}");
    }
}

#[test]
fn no_failure_value_improves_the_base_grade() {
    let base = facts(&load()["base"], &serde_json::Map::new());
    assert_eq!(grade(&base).0, Grade::A);
    let mut worse: Vec<Facts> = Vec::new();
    // Rungs 0 to 3 are always required; 4 and 5 only as a pair; 6 to 8 are not required for the base function.
    for i in 0..4 {
        for r in [Rung::Fail, Rung::NotRun, Rung::Missing(Gone::Input), Rung::Missing(Gone::Hash), Rung::NotApplicable]
        {
            let mut f = base.clone();
            f.rungs[i] = r;
            worse.push(f);
        }
    }
    for r in [Rung::Fail, Rung::NotRun, Rung::Missing(Gone::Input), Rung::NotApplicable] {
        worse.push(Facts {
            rungs: [Rung::Pass, Rung::Pass, Rung::Pass, Rung::Pass, r, r, Rung::Pass, Rung::Pass, Rung::Pass],
            ..base.clone()
        });
    }
    for t in [Tier::T1, Tier::T2, Tier::T3, Tier::T4] {
        worse.push(Facts { max_tier: t, ..base.clone() });
    }
    worse.push(Facts { banned_used: 1, ..base.clone() });
    worse.push(Facts { unseen: 1, unseen_reasoned: 0, ..base.clone() });
    worse.push(Facts { unseen: 9, unseen_reasoned: 9, ..base.clone() });
    worse.push(Facts { class: None, ..base.clone() });
    worse.push(Facts { class: Some(Class::Mmio), ..base.clone() });
    worse.push(Facts { class: Some(Class::StockState), ..base.clone() });
    worse.push(Facts { manager_callable: true, ..base.clone() });
    worse.push(Facts { tiers_stale: true, ..base.clone() });
    worse.push(Facts { inputs: false, ..base.clone() });
    worse.push(Facts { flag: Flag::T1, ..base.clone() });
    worse.push(Facts { flag: Flag::T2, ..base.clone() });
    for f in worse {
        assert!(grade(&f).0 > Grade::A, "a failure value must lower the grade: {f:?}");
    }
}

#[test]
fn mmio_class_caps_at_b_with_every_rung_passing() {
    let mut f = facts(&load()["base"], &serde_json::Map::new());
    f.class = Some(Class::Mmio);
    f.rungs = [Rung::Pass; 9];
    assert_eq!(grade(&f), (Grade::B, vec![Cap::Mmio]));
}
