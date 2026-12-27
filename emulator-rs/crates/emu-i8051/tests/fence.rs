//! The code fence: fetching an instruction inside it stops the run.
#![allow(clippy::unwrap_used)]

use emu_i8051::Cpu8051;

#[test]
fn an_instruction_inside_the_fence_is_not_executed() {
    // LJMP 0x0010, where a NOP would run.
    let mut image = vec![0u8; 0x20];
    image[..3].copy_from_slice(&[0x02, 0x00, 0x10]);
    let mut cpu = Cpu8051::new(vec![image]);
    cpu.set_fence(0x10..0x12);
    cpu.step().unwrap();
    assert!(cpu.step().unwrap_err().to_string().contains("fenced code at 0x0010"));
    assert_eq!((cpu.pc, cpu.icount), (0x10, 1));
}
