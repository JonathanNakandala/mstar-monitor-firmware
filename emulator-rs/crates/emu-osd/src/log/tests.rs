use super::*;

fn sample() -> Vec<Entry> {
    vec![
        Entry::Mark { label: "key ok".into(), tick: 5, ui: Some(0x17) },
        Entry::Show { hwnd: 2, on: 1, tick: 6, last: Some(9) },
        Entry::Geom { hwnd: 2, parent: 1, rect: [5, -6, 7, 8] },
        Entry::Present { rect: [3, 4, 5, 6], tick: 6 },
        Entry::Clear { buffer: 0, argb: 0xff08_0800, rect: [3, 4, 5, 6], tick: 6 },
        Entry::Move { hwnd: 2, x: -3, y: 70, tick: 6 },
        Entry::Draw(Draw {
            kind: 6,
            rect: [1, -2, 3, 4],
            rec: (0..16).collect(),
            dc: 9,
            tick: 7,
            text: Some("A".into()),
        }),
    ]
}

#[test]
fn full_round_trips_and_trimmed_cuts_records_and_strings() {
    let s = sample();
    assert_eq!(from_json(&to_json("b", &s, true)).unwrap(), s);
    let t = from_json(&to_json("b", &s, false)).unwrap();
    let Some(Entry::Draw(d)) = t.get(6) else { panic!("no draw") };
    assert_eq!((d.rec.len(), d.text.clone()), (4, None));
}

#[test]
fn a_log_from_before_the_moves_reads_with_no_last_descendant() {
    let v: Value = serde_json::from_str(r#"{"entries":[{"op":"show","hwnd":2,"on":1,"tick":3}]}"#).unwrap();
    assert_eq!(from_json(&v).unwrap(), [Entry::Show { hwnd: 2, on: 1, tick: 3, last: None }]);
}

#[test]
fn a_stored_capture_list_reads() {
    let v: Value = serde_json::from_str(
        r#"[{"op":"show","hwnd":2,"on":1},{"op":"draw","type":2,"rect":[0,0,350,67],"rec":"000808ff","dc":5}]"#,
    )
    .unwrap();
    assert_eq!(from_json(&v).unwrap().len(), 2);
}
