//! The shared bank name table (`data/banks/bank_names.tsv`): every row parses, grades are marked, ranges are clear.

use hw_census::banks::{BankName, lookup, parse_table};

const TABLE: &str = include_str!("../../../data/banks/bank_names.tsv");

fn data_lines() -> impl Iterator<Item = Vec<&'static str>> {
    TABLE.lines().filter(|l| l.starts_with("0x")).map(|l| l.split('\t').collect())
}

#[test]
fn every_row_parses_and_has_all_columns() {
    let names = parse_table(TABLE);
    assert_eq!(names.len(), data_lines().count());
    for f in data_lines() {
        assert_eq!(f.len(), 6, "{f:?}");
        assert!(f.iter().all(|c| !c.is_empty()), "{f:?}");
    }
    for n in &names {
        assert!(n.lo <= n.hi && matches!(n.tag.as_str(), "C" | "I" | "U"), "{n:?}");
    }
}

#[test]
fn ranges_of_one_width_do_not_overlap() {
    let names = parse_table(TABLE);
    let clash = |a: &BankName, b: &BankName| a.hi - a.lo == b.hi - b.lo && a.lo <= b.hi && b.lo <= a.hi;
    for (i, a) in names.iter().enumerate() {
        assert!(names.iter().skip(i + 1).all(|b| !clash(a, b)), "{a:?}");
    }
}

#[test]
fn a_single_bank_wins_over_the_window_that_holds_it() {
    let names = parse_table(TABLE);
    let name = |bank| lookup(&names, bank).map(|e| e.name.as_str());
    assert_eq!(name(0x1302), Some("capture_window"));
    assert_eq!(name(0x1019), Some("interrupt_controller"));
}
