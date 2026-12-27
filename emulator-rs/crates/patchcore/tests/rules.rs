//! The rules of `patch.py` that need no tools or image.

use patchcore::apply::{encode_bg_j, pad};
use patchcore::json::J;
use patchcore::plan::filler;
use patchcore::stock::{barred, check_landing, displaced};
use patchcore::text::{self, Insn};

fn insn(addr: i64, len: i64, op: &str, args: &str) -> Insn {
    Insn { addr, len, op: op.into(), args: args.into() }
}

#[test]
fn barred_words_and_boundaries() {
    for yes in
        ["hdcp_load", "a_pm_b", "pm", "PM code", "power management", "powermanagement", "sign it", "x rsa2", "api_key"]
    {
        assert!(barred(yes), "{yes}");
    }
    for no in ["signal_record", "design", "pmw", "xpm", "power_of_two", "shape", "drmx", "window_show"] {
        assert!(!barred(no), "{no}");
    }
}

#[test]
fn a_branch_into_the_displaced_bytes_is_refused() {
    let code = [
        insn(0x100, 3, "bn.ori", "r3,r3,0x1"),
        insn(0x103, 2, "bt.mov", "r4,r3"),
        insn(0x105, 3, "bn.beqi", "r3,0x0,103"),
    ];
    assert_eq!(displaced(&code, 0x100, 0x100, 4).map(|v| v.len()), Ok(2));
    assert!(check_landing(&code, 0x100, 0x100, 5).is_err());
    assert!(check_landing(&code[..2], 0x100, 0x100, 5).is_ok());
    let loops = [insn(0x200, 4, "bg.j", "200")];
    assert!(check_landing(&loops, 0x200, 0x200, 4).is_err());
    assert!(displaced(&code, 0x100, 0x101, 4).is_err());
}

#[test]
fn jump_and_padding_bytes() {
    assert_eq!(encode_bg_j(0x10_0000, 0x10_0004), Ok([0xe4, 0, 0, 9]));
    assert_eq!(encode_bg_j(0x10_0000, 0x0F_FFFF), Ok([0xe7, 0xff, 0xff, 0xff]));
    assert!(encode_bg_j(0, 1 << 24).is_err());
    assert_eq!(pad(&[1], 2), Ok(vec![1, 0]));
    assert_eq!(pad(&[], 5), Ok(vec![0, 0, 0, 0x80, 1]));
    assert!(pad(&[1, 2], 1).is_err());
    assert_eq!(filler(5), "\tbn.ori r3,r3,0x0\n\tbt.mov r3,r3\n");
}

#[test]
fn a_branch_without_relocation_is_reported() {
    let dump = "Disassembly of section .text:\n   0: e4 00 00 09 \tbg.j 4\n\t\t\t00000000:  R_AEON_PCREL_26\tx\n   4: e4 00 00 09 \tbg.jal 0x2845ad\n";
    assert_eq!(text::unrelocated_branches(dump), ["bg.jal 0x2845ad at offset 0x4"]);
}

#[test]
fn prototypes_and_glue() {
    let p = text::split_prototype("uint32_t (uint32_t id, const void *record, int)", &["int"]);
    let params =
        vec![("uint32_t".into(), "id".into()), ("const void *".into(), "record".into()), ("int".into(), "a2".into())];
    assert_eq!(p, Some(("uint32_t".into(), params)));
    let g = text::glue("f", "void", &[], Some("b"), None);
    assert_eq!(g, "void orig_f(void);\nvoid b(void);\nvoid __wrap_f(void) {\n    b();\n    orig_f();\n}\n");
}

#[test]
fn json_is_spelled_as_python_spells_it() {
    let v = J::Arr(vec![J::Obj(vec![("a", J::Int(1)), ("b", J::Null)])]);
    assert_eq!(v.dumps(false), r#"[{"a": 1, "b": null}]"#);
    assert_eq!(v.dumps(true), "[\n {\n  \"a\": 1,\n  \"b\": null\n }\n]");
    assert_eq!(J::Arr(vec![]).dumps(true), "[]");
    assert_eq!(J::s("é\"\n").dumps(false), "\"\\u00e9\\\"\\n\"");
}
