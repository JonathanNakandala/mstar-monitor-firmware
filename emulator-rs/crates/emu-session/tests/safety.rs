//! Default tier: the fixes of that a request can see (restore, `run_until` setup, scratch links, the DMA guard).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, fixtures, transcript};
use emu_session::policy::Scratch;
use emu_session::proto::Args;
use serde_json::{Value, json};

/// Sends lines to a fresh server on the fake board and returns the responses after the `load`.
fn ask(name: &str, lines: &[&str]) -> Vec<Value> {
    ask_with(name, lines, str::to_owned)
}

/// As [`ask`] with the board profile text changed by `edit`.
fn ask_with(name: &str, lines: &[&str], edit: impl Fn(&str) -> String) -> Vec<Value> {
    let dir = Dir::new(name);
    let (flash, board) = fixtures(&dir.0);
    std::fs::write(&board, edit(&std::fs::read_to_string(&board).unwrap())).unwrap();
    let load = format!(
        r#"{{"op":"load","image":{},"board":{}}}"#,
        serde_json::to_string(flash.to_str().unwrap()).unwrap(),
        serde_json::to_string(board.to_str().unwrap()).unwrap()
    );
    let mut input = vec![load];
    input.extend(lines.iter().map(|l| (*l).to_owned()));
    let out = transcript(&input.join("\n"), &dir.0.join("scratch"), &[]);
    out.iter().skip(1).map(|l| serde_json::from_str(l).unwrap()).collect()
}

fn word(v: &Value) -> u32 {
    let h = v["result"]["hex"].as_str().unwrap();
    u32::from_le_bytes(
        <[u8; 4]>::try_from(
            (0..4).map(|i| u8::from_str_radix(&h[2 * i..2 * i + 2], 16).unwrap()).collect::<Vec<_>>().as_slice(),
        )
        .unwrap(),
    )
}

fn events<'a>(v: &'a Value, kind: &str) -> Vec<&'a Value> {
    v["result"]["events"].as_array().unwrap().iter().filter(|e| e["kind"] == kind).collect()
}

#[test]
fn a_change_watch_compares_with_the_restored_value_and_the_ring_forgets_the_old_timeline() {
    let r = ask(
        "restore_watch",
        &[
            r#"{"op":"mem","address":"0xb0000000","length":4}"#,
            r#"{"op":"watch","action":"set","address":"0xb0000000","length":4,"kind":"change"}"#,
            r#"{"op":"snapshot","name":"a"}"#,
            r#"{"op":"run","ticks":5}"#,
            r#"{"op":"restore","name":"a"}"#,
            r#"{"op":"run","ticks":1}"#,
            r#"{"op":"drain"}"#,
        ],
    );
    let start = word(&r[0]);
    let changes = events(&r[6], "change");
    assert_eq!(changes.len(), 1, "only the changes of the new timeline: {}", r[6]);
    assert_eq!(changes[0]["old"], start, "the old value is the restored one, not the last of the discarded run");
    assert_eq!(changes[0]["new"], start + 1);
    assert_eq!(r[6]["result"]["dropped"], 0);
}

#[test]
fn a_restore_of_a_state_file_does_the_same() {
    let r = ask(
        "restore_file_watch",
        &[
            r#"{"op":"mem","address":"0xb0000000","length":4}"#,
            r#"{"op":"watch","action":"set","address":"0xb0000000","length":4,"kind":"change"}"#,
            r#"{"op":"snapshot","name":"a","path":"a.state"}"#,
            r#"{"op":"run","ticks":5}"#,
            r#"{"op":"restore","path":"a.state"}"#,
            r#"{"op":"run","ticks":1}"#,
            r#"{"op":"drain"}"#,
        ],
    );
    assert_eq!(r[2]["ok"], true, "{}", r[2]);
    assert_eq!(r[4]["ok"], true, "{}", r[4]);
    let changes = events(&r[6], "change");
    assert_eq!(changes.len(), 1, "{}", r[6]);
    assert_eq!(changes[0]["old"], word(&r[0]));
}

#[test]
fn a_refused_run_until_setup_leaves_no_temporary_hooks() {
    // 0x200 holds the board's delay hook (code the loop never reaches), so a `pc` predicate there is refused after the one at 0x104 was set up.
    let dir = Dir::new("until_leak");
    let (flash, board) = fixtures(&dir.0);
    let text = std::fs::read_to_string(&board).unwrap();
    std::fs::write(&board, text.replace(r#""delay_busy":null"#, r#""delay_busy":"0x200""#)).unwrap();
    let scratch = Scratch::new(&dir.0.join("s")).unwrap();
    let args = json!({"image": flash.to_str().unwrap(), "board": board.to_str().unwrap()});
    let mut loaded =
        emu_session::load(&Args::new(args.as_object().unwrap(), &["image", "board"]).unwrap(), &scratch, None).unwrap();
    let until = json!({"ticks": 5, "until": [{"kind": "pc", "address": "0x104"}, {"kind": "pc", "address": "0x200"}]});
    let refused = loaded.run_until(&Args::new(until.as_object().unwrap(), &["ticks", "until"]).unwrap());
    let e = refused.unwrap_err();
    assert_eq!(e.code, "refused");
    assert_eq!(loaded.session_hook_addresses(), Vec::<u32>::new(), "no hook of the refused request is left");
    let ok = json!({"ticks": 5, "until": [{"kind": "pc", "address": "0x104"}]});
    loaded.run_until(&Args::new(ok.as_object().unwrap(), &["ticks", "until"]).unwrap()).unwrap();
    assert!(loaded.session_hook_addresses().is_empty(), "and none after a good one");
}

#[cfg(unix)]
#[test]
fn a_link_inside_the_scratch_folder_creates_nothing_outside_before_it_refuses() {
    let dir = Dir::new("link_first");
    let outside = dir.0.join("outside");
    std::fs::create_dir_all(&outside).unwrap();
    let s = Scratch::new(&dir.0.join("s")).unwrap();
    std::os::unix::fs::symlink(&outside, s.root().join("lnk")).unwrap();
    assert!(s.resolve("lnk/newdir/f.png", true).is_err());
    assert!(!outside.join("newdir").exists(), "nothing is made on the far side of the link");
    assert!(s.resolve("fine/dir/f.png", true).is_ok(), "ordinary folders are still made");
}

#[test]
fn the_first_write_mem_arms_the_dma_guard_and_a_machine_nobody_wrote_to_is_untouched() {
    let dir = Dir::new("guard_arm");
    let (flash, board) = fixtures(&dir.0);
    let scratch = Scratch::new(&dir.0.join("s")).unwrap();
    let args = json!({"image": flash.to_str().unwrap(), "board": board.to_str().unwrap()});
    let map = args.as_object().unwrap();
    let a = Args::new(map, &["image", "board"]).unwrap();
    let mut loaded = emu_session::load(&a, &scratch, None).unwrap();
    assert!(!loaded.flash_dma_guarded(), "a plain session keeps the stock engine");
    let poke = json!({"address": 0xb000_0008u32, "hex": "01000000"});
    let w = Args::new(poke.as_object().unwrap(), &["address", "hex"]).unwrap();
    loaded.write_mem(&w, &scratch).unwrap();
    assert!(loaded.flash_dma_guarded(), "request-supplied bytes may be code: the flash source is guarded from now on");
}

#[test]
fn a_schedule_with_rows_in_a_refused_span_is_refused_by_the_events_op() {
    let edit = |t: &str| {
        let events = r#""events":{"status":"proposed","events":{"#;
        let plug = r#"{"plug":{"what":"attach","effects":[{"kind":"signal","action":"attach","set":"displayport_4k60","reads":"test"}]},"#;
        t.replacen(events, &format!("{}{}", &events[..events.len() - 1], plug), 1)
    };
    let ev = |rows: &str| {
        format!(
            r#"{{"op":"events","schedule":{{"schema":"emu.events/1","events":[{{"at":{{"ticks":2}},"event":"plug","rows":{rows}}}]}}}}"#
        )
    };
    let (bad, ok) = (ev("[[2686477824,1]]"), ev("[[2687244928,1]]"));
    let r = ask_with("rows_guard", &[&bad, &ok], edit);
    assert_eq!(r[0]["ok"], false, "{}", r[0]);
    assert_eq!(r[0]["error"]["code"], "refused", "{}", r[0]);
    assert!(r[0]["error"]["message"].as_str().unwrap().contains("refused span"), "{}", r[0]);
    assert_eq!(r[1]["ok"], true, "a row outside every span is attached: {}", r[1]);
}
