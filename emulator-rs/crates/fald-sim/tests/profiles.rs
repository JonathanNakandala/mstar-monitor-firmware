//! The profiles come from `simulators/fald_sim/profiles/*.json` and from nowhere else: the embedded list is the folder, a
//! changed value in the file changes the result, and the command line shows what the files say.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::float_cmp)]

use fald_core::{Curve, Layout, Params, Spatial};
use fald_sim::cli::{HELP, parse};
use fald_sim::profile::{DEFAULT, from_json, names, profile};
use fald_sim::{Comp, Optics};
use serde_json::{Value, json};

const DIR: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../../../simulators/fald_sim/profiles");

/// Every file of the folder with a `sim` part.
fn files() -> Vec<Value> {
    let mut paths: Vec<_> = std::fs::read_dir(DIR).unwrap().map(|e| e.unwrap().path()).collect();
    paths.retain(|p| p.extension().is_some_and(|e| e == "json"));
    paths.sort();
    let read = |p| serde_json::from_str::<Value>(&std::fs::read_to_string(p).unwrap()).unwrap();
    paths.iter().map(read).filter(|v| v.get("sim").is_some()).collect()
}

fn curve(v: &Value) -> Curve {
    Curve::Index(v.as_u64().unwrap() as usize)
}

/// The values of a mode as the file has them, read independently of the program.
fn expected(sim: &Value, mode: &str) -> Params {
    let mut v = sim["params"].clone();
    for (key, value) in sim["modes"][mode].as_object().unwrap() {
        v[key] = value.clone();
    }
    let n = |key: &str| v[key].as_i64().unwrap();
    Params {
        blend: n("blend"),
        input_curve: curve(&v["input_curve"]),
        output_curve: curve(&v["output_curve"]),
        weights: std::array::from_fn(|i| v["weights"][i].as_i64().unwrap()),
        spatial: match v["spatial"].as_str().unwrap() {
            "blur" => Spatial::Blur,
            "rings" => Spatial::Rings,
            _ => Spatial::None,
        },
        up: n("up"),
        down: n("down"),
        low_th: n("low_th"),
        high_th: n("high_th"),
        per_zone: v["per_zone"].as_bool().unwrap(),
        max_speed: n("max_speed"),
        strength: n("strength"),
        min_clamp: n("min_clamp"),
        global_strength: n("global_strength"),
        level16: n("level16"),
        budget: n("budget"),
        flat: false,
    }
}

#[test]
fn every_file_is_embedded_and_every_value_is_the_files() {
    let files = files();
    let ids: Vec<&str> = files.iter().map(|f| f["sim"]["id"].as_str().unwrap()).collect();
    assert_eq!(names().unwrap(), ids, "a new profile file must be added to profile.rs");
    for f in &files {
        let sim = &f["sim"];
        for mode in sim["modes"].as_object().unwrap().keys() {
            let p = profile(sim["id"].as_str().unwrap(), mode).unwrap();
            assert_eq!(p.params, expected(sim, mode), "{} {mode}", p.id);
            assert_eq!(json!([p.layout.cols(), p.layout.rows()]), sim["zones"]);
            assert_eq!(json!(p.title), sim["title"]);
            let sources = sim["sources"].as_object().unwrap();
            let assumed: Vec<&str> =
                sources.iter().filter(|(_, v)| v[0] == "assumed").map(|(k, _)| k.as_str()).collect();
            assert_eq!(p.assumed.split("; ").collect::<Vec<_>>(), assumed);
            assert!(p.assumed.contains("60 Hz"), "the rate of the dimming updates is assumed too");
            let (o, want) = (p.optics, &sim["optics"]);
            for (got, key) in [
                (o.sigma, "sigma"),
                (o.tail_weight, "tail_weight"),
                (o.tail_sigma, "tail_sigma"),
                (o.contrast, "contrast"),
                (o.gamma, "gamma"),
                (o.peak, "peak"),
            ] {
                assert_eq!(got, want[key].as_f64().unwrap(), "{} {key}", p.id);
            }
        }
    }
}

/// Nothing falls back to a number in the code: each value is moved in the file and must arrive, and each is required.
#[test]
fn a_value_changed_or_missing_in_the_file_shows() {
    let dell = files().into_iter().find(|f| f["sim"]["id"] == DEFAULT.0).unwrap();
    let load = |v: &Value, mode: &str| from_json(&v.to_string(), mode);
    let stock = load(&dell, "normal").unwrap();
    for key in dell["sim"]["params"].as_object().unwrap().keys() {
        let mut v = dell.clone();
        v["sim"]["params"][key] = match &dell["sim"]["params"][key] {
            Value::Bool(b) => json!(!b),
            Value::Array(_) => json!([1, 2, 3, 4, 5]),
            Value::String(_) => json!("rings"),
            n => json!(n.as_i64().unwrap() + 7),
        };
        let p = load(&v, "normal").unwrap().params;
        assert!(p != stock.params && p == expected(&v["sim"], "normal"), "{key}");
        v["sim"]["params"].as_object_mut().unwrap().remove(key);
        assert!(load(&v, "normal").unwrap_err().contains(key.as_str()), "{key} is required");
    }
    for key in dell["sim"]["optics"].as_object().unwrap().keys() {
        let mut v = dell.clone();
        v["sim"]["optics"][key] = json!(3.25);
        assert_ne!(load(&v, "normal").unwrap().optics, stock.optics, "{key}");
        v["sim"]["optics"].as_object_mut().unwrap().remove(key);
        assert!(load(&v, "normal").unwrap_err().contains(key.as_str()), "{key} is required");
    }
    let mut v = dell.clone();
    v["sim"]["sources"]["zones"][0] = json!("assumed");
    assert!(load(&v, "normal").unwrap().assumed.ends_with("; zones"));
    v["sim"]["sources"]["zones"][0] = json!("guess");
    assert!(load(&v, "normal").unwrap_err().contains("zones"));
    let mut v = dell.clone();
    v["sim"]["modes"]["vivid"] = json!({"blend": 5});
    let p = load(&v, "vivid").unwrap().params;
    assert_eq!((p.blend, p.output_curve), (5, stock.params.output_curve.clone()));
    v["sim"]["modes"]["vivid"] = json!({"blnd": 5});
    assert!(load(&v, "vivid").unwrap_err().contains("blnd"));
    v["sim"]["zones"] = json!([0, 16]);
    assert!(load(&v, "normal").unwrap_err().contains("zones"));
}

/// The simulators' own defaults stay the Dell's; both programs' vectors are made with them.
#[test]
fn the_library_defaults_are_the_dell_profile() {
    let p = profile(DEFAULT.0, DEFAULT.1).unwrap();
    assert_eq!((p.layout, p.params, p.optics), (Layout::DELL, Params::default(), Optics::default()));
}

#[test]
fn the_command_line_names_what_there_is() {
    let args = |t: &str| t.split_whitespace().map(str::to_owned).collect::<Vec<_>>();
    assert!(HELP.contains(&format!("--profile {} ", names().unwrap().join("|"))));
    for id in names().unwrap() {
        assert!(parse(&args(&format!("--scene s --out o --profile {}", id.replace('-', "_")))).is_ok());
    }
    let run = parse(&args("--scene s --out o --profile ktc-gp27u --mode vivid --comp model")).unwrap();
    let ktc = profile("ktc-gp27u", "vivid").unwrap();
    assert_eq!((&run.config.params, run.config.optics), (&ktc.params, ktc.optics));
    assert!(matches!(run.config.comp, Comp::Model(o) if o == ktc.optics));
    assert!(run.describe.contains(&ktc.title) && run.describe.contains(&format!("assumed: {};", ktc.assumed)));
    let error = |t: &str| parse(&args(t)).err().unwrap();
    assert_eq!(error("--scene s --out o --profile x"), "unknown profile x; known: dell-up2718q, ktc-gp27u");
    assert_eq!(error("--scene s --out o --mode x"), "--mode is normal or vivid, not x");
}
