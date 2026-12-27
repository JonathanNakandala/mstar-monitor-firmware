//! The tests of this crate read the data in `compiler/`. They are left out, with a message, while that folder is absent.

use std::path::Path;

fn main() {
    let data = Path::new("../../../compiler/targets/cores");
    println!("cargo:rustc-check-cfg=cfg(compiler_data)");
    println!("cargo:rerun-if-changed={}", data.display());
    if data.is_dir() {
        println!("cargo:rustc-cfg=compiler_data");
    } else {
        println!("cargo:warning=compiler/targets is not here: the tests that read it are left out");
    }
}
