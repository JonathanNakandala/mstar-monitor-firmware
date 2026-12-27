//! The stack rule: the frames the patch adds, where stock runs back into them, the interrupt share.

use super::*;

/// `bg.addi r1,r1,-frame; bg.addi r1,r1,frame; bt.jr r9`.
fn frame(bytes: u16) -> Vec<u8> {
    let step = |imm: u16| [&[0xfc, 0x21][..], &imm.to_be_bytes()].concat();
    [step(bytes.wrapping_neg()), step(bytes), RET.to_vec()].concat()
}

#[test]
fn the_shipped_budget_counts_the_interrupt_share() {
    let data = |name: &str| {
        let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/../../../emulator-rs/crates/binlint/data/");
        input_json(format!("{dir}{name}").as_ref()).expect("the shipped file")
    };
    let irq = data("irq_registers.json");
    let budget = data("policy.json")["max_stack"].as_u64().expect("max_stack");
    let share = irq["stack_bytes"].as_u64().expect("stack_bytes");
    let room = u16::try_from(budget - share).expect("room for our frames");
    let checked = |bytes: u16| {
        let mut i = input(&frame(bytes));
        i.allowed.insert(("bg.addi".to_owned(), 4));
        i.irq = irq.clone();
        i.policy["max_stack"] = budget.into();
        run(&i)
    };
    let report = checked(room);
    assert_eq!(report.verdict(), Status::Pass, "{}", report.json());
    let report = checked(room + 4);
    assert_eq!(report.status("stack"), Status::Fail, "{}", report.json());
    assert!(report.json().to_string().contains(&format!("{share} for an interrupt")));
}

#[test]
fn without_an_interrupt_share_the_stack_is_not_checked() {
    let mut i = input(&GET);
    i.irq = json!({"status": "established"});
    assert_eq!(run(&i).status("stack"), Status::NotChecked);
}

/// The patch ends in a jump to a new stock function at `BASE + 0x40` with the body `code`.
fn calling(code: &[u8]) -> Input {
    let mut i = input(&jump(CAVE, BASE + 0x40, false));
    stock_function(&mut i, BASE + 0x40, code);
    i
}

/// Adds a stock function at `at` with the body `code`.
fn stock_function(i: &mut Input, at: u32, code: &[u8]) {
    put(&mut i.stock, at, code);
    if let Target::Patched(p) = &mut i.target {
        put(p, at, code);
    }
    let size = u32::try_from(code.len()).expect("small");
    i.functions.insert(at, size);
    i.bounds.insert(at, size);
}

/// `bg.addi r1,r1,-bytes` or, negative, back again.
fn move_sp(bytes: i16) -> Vec<u8> {
    [&[0xfc, 0x21][..], &bytes.wrapping_neg().to_be_bytes()].concat()
}

/// `get` replaced by a frame of `bytes` around a call to `to`.
fn framed_call(bytes: i16, to: u32) -> Input {
    let code = [move_sp(bytes), jump(CAVE + 4, to, true).to_vec(), move_sp(-bytes), RET.to_vec()].concat();
    let mut i = input(&code);
    i.allowed.insert(("bg.addi".to_owned(), 4));
    i
}

#[test]
fn stock_frames_are_not_counted() {
    let report = run(&calling(&frame(2000)));
    assert_eq!(report.verdict(), Status::Pass, "{}", report.json());
    // Nor is a variable frame in stock: bt.mov r1,r3; bt.jr r9
    let report = run(&calling(&[0x88, 0x23, 0x85, 0x29]));
    assert_eq!(report.status("stack"), Status::Pass, "{}", report.json());
}

/// The budget left for the patch is 164 - 100 = 64 bytes.
#[test]
fn a_patch_over_budget_on_its_own_frames() {
    let mut i = input(&frame(68));
    i.allowed.insert(("bg.addi".to_owned(), 4));
    fails(&i, "stack");
    // 32 in the entry and 40 in the helper behind it in the cave: each fits, the chain does not.
    let mut i = framed_call(32, CAVE + 0x40);
    if let Target::Patched(p) = &mut i.target {
        put(p, CAVE + 0x40, &frame(40));
    }
    let report = run(&i);
    assert_eq!(report.status("stack"), Status::Fail, "{}", report.json());
    assert!(report.json().to_string().contains("72 bytes of the module's frames"), "{}", report.json());
}

#[test]
fn a_reentry_through_stock_is_counted_and_reported() {
    // get calls a stock function that jumps to get.
    for (bytes, want) in [(32, Status::Pass), (40, Status::Fail)] {
        let mut i = framed_call(bytes, BASE + 0x40);
        stock_function(&mut i, BASE + 0x40, &jump(BASE + 0x40, BASE, false));
        let report = run(&i);
        let text = report.json().to_string();
        assert_eq!(report.status("stack"), want, "{text}");
        assert!(text.contains(&format!("{bytes} of them under stock")), "{text}");
        assert!(text.contains("re-entry through stock (not declared)"), "{text}");
    }
}

#[test]
fn a_wrapped_stock_body_that_reaches_another_hook() {
    // Stock at BASE + 0x40: two `bt.movi r3,1`, then `bg.jal get`, `bt.jr r9`. Its wrapper jumps back behind the hook.
    let at = BASE + 0x40;
    let body = [&GET[..2], &GET[..2], &jump(at + 4, BASE, true), &RET].concat();
    let mut i = input(&frame(40));
    i.allowed.insert(("bg.addi".to_owned(), 4));
    stock_function(&mut i, at, &body);
    if let Target::Patched(p) = &mut i.target {
        put(p, at, &jump(at, CAVE + 0x40, false));
        let wrapper = [move_sp(32), GET[..2].to_vec(), GET[..2].to_vec(), jump(CAVE + 0x48, at + 4, false).to_vec()];
        put(p, CAVE + 0x40, &wrapper.concat());
    }
    i.desc = json!({"replace": [{"function": "get"}, {"function": "0x1040"}]});
    let text = run(&i).json().to_string();
    assert!(text.contains("40 of them under stock"), "{text}");
}

#[test]
fn an_indirect_call_in_patch_code_is_not_bounded() {
    // bt.jalr r7; bt.jr r9
    let mut i = input(&[0x84, 0xe8, 0x85, 0x29]);
    i.allowed.insert(("bt.jalr".to_owned(), 2));
    i.desc["lint"] = json!({"indirect": true});
    fails(&i, "stack");
}

#[test]
fn a_declared_reentry_counts_the_second_level() {
    // bg.addi r1,r1,-32; bg.jal get; bg.addi r1,r1,32; bt.jr r9
    let code = [&[0xfc, 0x21, 0xff, 0xe0][..], &jump(CAVE + 4, BASE, true), &[0xfc, 0x21, 0x00, 0x20], &RET].concat();
    let mut i = input(&code);
    i.allowed.insert(("bg.addi".to_owned(), 4));
    fails(&i, "stack");
    i.desc["lint"] = json!({"reentry": ["get"]});
    let report = run(&i);
    assert!(report.json().to_string().contains("64 bytes of the module's frames"), "{}", report.json());
}
