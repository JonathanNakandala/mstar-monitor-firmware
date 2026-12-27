//! Default tier: the scenario runner (`emu test`) on the synthetic board: every kind of line, the four statuses and the exit code.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, fixtures};
use emu_session::Server;
use emu_session::scenario::{run, summarize};
use serde_json::Value;

fn report(name: &str, text: &str, extra: &[(&str, &str)]) -> Value {
    let dir = Dir::new(name);
    let (flash, board) = fixtures(&dir.0);
    let mut vars = vec![
        ("FLASH".to_owned(), flash.to_str().unwrap().to_owned()),
        ("BOARD".to_owned(), board.to_str().unwrap().to_owned()),
    ];
    vars.extend(extra.iter().map(|(k, v)| ((*k).to_owned(), (*v).to_owned())));
    let mut server = Server::new(&dir.0.join("scratch"), None).unwrap();
    run(&mut server, text, "scenario.jsonl", &vars)
}

#[test]
fn a_scenario_with_every_kind_of_line_reports_each_expectation() {
    let r = report("scn_all", include_str!("golden/scenario.in.jsonl"), &[]);
    common::check_golden("scenario.out.jsonl", &[serde_json::to_string(&r).unwrap()]);
    assert_eq!(r["status"], "fail", "{r}");
    assert_eq!(r["failed"], 1, "only the expectation that is wrong on purpose fails");
    let names: Vec<&str> = r["expectations"].as_array().unwrap().iter().map(|e| e["name"].as_str().unwrap()).collect();
    assert!(names.contains(&"poke landed") && names.contains(&"close to the first"), "{names:?}");
}

#[test]
fn the_four_statuses_and_the_exit_code() {
    let load = r#"{"op":"load","image":"{FLASH}","board":"{BOARD}"}"#;
    let pass = report("scn_pass", &format!("{load}\n{{\"expect\":\"no_halt\"}}\n"), &[]);
    let fail = report("scn_fail", &format!("{load}\n{{\"expect\":\"icount\",\"at_most\":1}}\n"), &[]);
    let error =
        report("scn_err", &format!("{load}\n{{\"op\":\"run\",\"ticks\":0}}\n{{\"expect\":\"no_halt\"}}\n"), &[]);
    let skipped =
        report("scn_skip", "{\"scenario\":\"x\",\"needs\":[\"/no/such/file.bin\"]}\n{\"op\":\"nothing\"}\n", &[]);
    let malformed = report("scn_bad", "not json\n", &[]);
    let status = |v: &Value| v["status"].as_str().unwrap().to_owned();
    assert_eq!([&pass, &fail, &error, &skipped, &malformed].map(status), ["pass", "fail", "error", "skipped", "error"]);
    assert!(error["error"].as_str().unwrap().contains("line 2"), "{error}");
    assert_eq!(error["expectations"].as_array().unwrap().len(), 0, "the scenario stops at the failed request");
    assert_eq!(summarize(&[pass.clone(), skipped.clone()])["exit"], 0);
    assert_eq!(summarize(&[pass.clone(), fail.clone()])["exit"], 1);
    assert_eq!(summarize(&[pass, fail, error])["exit"], 2);
}

#[test]
fn a_poke_file_below_the_scratch_folder_is_applied_with_its_guards() {
    let dir = Dir::new("scn_pokes");
    let (flash, board) = fixtures(&dir.0);
    let scratch = dir.0.join("scratch");
    std::fs::create_dir_all(&scratch).unwrap();
    std::fs::write(scratch.join("pokes.json"), r#"[{"addr":2952790024,"old":"5a5a5a5a","new":"0a000000"}]"#).unwrap();
    std::fs::write(scratch.join("bad.json"), r#"[{"addr":2952790024,"old":"00000000","new":"0b000000"}]"#).unwrap();
    let text = r#"{"op":"load","image":"{FLASH}","board":"{BOARD}"}
{"op":"write_mem","pokes_file":"bad.json","expect_error":"guard"}
{"expect":"memory","address":"0xb0000008","equals":"0x5a5a5a5a","name":"nothing written"}
{"op":"write_mem","pokes_file":"pokes.json"}
{"expect":"result","path":"guarded","equals":1}
{"expect":"memory","address":"0xb0000008","equals":10}
"#;
    let vars = [
        ("FLASH".to_owned(), flash.to_str().unwrap().to_owned()),
        ("BOARD".to_owned(), board.to_str().unwrap().to_owned()),
    ];
    let r = run(&mut Server::new(&scratch, None).unwrap(), text, "p.jsonl", &vars);
    assert_eq!(r["status"], "pass", "{r}");
}
