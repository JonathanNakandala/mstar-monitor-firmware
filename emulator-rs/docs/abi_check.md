# The calling-convention checker

`emu bare --abi-check` watches one function of a program and reports where it breaks the rules that AEON functions follow when
they call each other. Use it on compiled or hand-written functions.

```text
emu bare PROGRAM --abi-check [--abi-fn ADDR|NAME] [--abi-stack-words N] [--json]
emu bare PROGRAM --vectors FILE --abi-check     # one report for each test input
```

`--abi-fn` names the function, by address or by its symbol in an ELF file. The default is the program's entry. The exit status is
**5** if there is a violation and the run would otherwise have ended with 0.

## What is checked

| Violation | Rule |
|---|---|
| `callee-saved-not-restored` | r10 to r22 have the same values at the return as at the call |
| `r9-not-restored` | So does r9, the return address |
| `sp-not-restored` | So does r1, the stack pointer |
| `sp-misaligned` | r1 stays a multiple of 4 |
| `r0-nonzero` | r0 is 0 |
| `r2-read-before-write` | r2 is not read before the function has written it, also after each call it makes |

A record has the kind, the instruction's address and number, the register, and the expected and found values. While the
function calls another one, that one's reads and writes are not counted.

## Which arguments does it read?

For every call the report also lists the registers (r3 to r8, r23 to r31) and stack words that the function reads before it writes
them: its arguments, as far as it used them. `--abi-stack-words` sets how many stack words are looked at (default 16).

## JSON

With `--json` the result is under the key `abi`, schema `emu.bare.abi/1`: `function`, `calls`, `returns`, `open_calls`,
`violation_total`, `violation_counts`, `violations` (at most 100 of each kind), `argument_use`, `call_records` and `status`.

## Limits

* One function at a time.
* A function that is never returned to in the normal way (`longjmp`) stays paused until the end.
* For a few instruction forms that the decoder does not describe fully, the first register is taken as written and the others as
  read.
* The rules are those the compiler uses. The original firmware was compared with them only in part.
