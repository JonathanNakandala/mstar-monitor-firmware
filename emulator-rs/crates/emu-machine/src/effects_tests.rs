use super::*;

fn record(reads_after: Option<(u32, u32)>) -> Effects {
    Effects {
        tracks: vec![Track { lo: 0x1000, hi: 0x1008, ..Track::default() }],
        span: (0x1000, 0x1008),
        reads_after,
        armed: reads_after.is_none(),
        refused: refused().unwrap(),
        bank: None,
        regs: BTreeMap::new(),
        flash: None,
        i2c: i2c::I2cLog::default(),
        queues: ml::Queues::default(),
    }
}

#[test]
fn executions_and_reads_of_a_range_are_counted_through_the_uncached_alias_too() {
    let mut e = record(None);
    for pc in [0x0FFF, 0x1000, 0x1003, 0x8000_1003, 0x1008] {
        e.insn(pc);
    }
    e.load(0x42, 0x8000_0FFE, 4);
    e.load(0x44, 0x1006, 4);
    e.load(0x46, 0x1008, 4);
    let t = &e.tracks[0];
    assert_eq!((t.insns, t.calls, t.reads, t.bytes.len(), t.reader), (3, 1, 2, 4, Some(0x42)));
}

#[test]
fn reads_before_the_application_runs_do_not_count() {
    let mut e = record(Some((0x2000, 0x3000)));
    e.load(0, 0x1000, 4);
    assert_eq!(e.tracks[0].reads, 0);
    e.insn(0x2000);
    e.load(0, 0x1000, 4);
    assert_eq!(e.tracks[0].reads, 1);
}

#[test]
fn a_write_inside_a_refused_span_leaves_no_trace_and_the_bank_select_keys_the_window() {
    let mut e = record(None);
    let (start, _) = e.refused[0];
    e.store(start + 1, 1, 7);
    e.store(XC_WINDOW, 1, 0x12);
    e.store(XC_WINDOW + 4, 2, 0x34);
    e.store(0x1000, 4, 1);
    assert_eq!(e.regs.keys().copied().collect::<Vec<_>>(), [(XC_WINDOW + 4, Some(0x12))]);
}

#[test]
fn queued_register_commands_are_keyed_by_bank_register_and_sub_bank() {
    let mut e = record(None);
    let mut at = 0x8136_5000;
    for (w0, w1) in [(0x2F00_0012_u32, 0xFFFF_8001_u32), (0x2F10_0034, 0x00FF_8001)] {
        e.store(at, 4, w0);
        e.store(at + 4, 4, w1);
        at += 8;
    }
    let keys: Vec<&str> = e.queues.records.keys().map(String::as_str).collect();
    assert_eq!(keys, ["menuload/bk01/2f00@12", "menuload/bk01/2f10@12"]);
    assert!(e.regs.is_empty());
}
