# Find and fix a fault

One real [fault](../dell-up2718q/stock-faults.md) of the Dell UP2718Q's firmware, from the first sign of it to a repair in C that is tested against
the original. The fault: **a computer asks for a brightness of 256, and the brightness goes to 0.**

Everything runs in the emulator. Nothing reaches a monitor.

```mermaid
flowchart TD
    A["1. See it"] --> B["2. Find the code"]
    B --> C["3. Understand it"]
    C --> D["4. Write the fix"]
    D --> E["5. Build, test"]
    E --> F{{"6. Only the fault<br/>changed?"}}
    F -- "no" --> D
    F -- "yes" --> G["Done, in the emulator"]
```

You need:

* the [emulator, the Python tools and the Python module](../setup.md#required);
* the [compiler](../setup.md#the-aeon-compiler);
* [Dell's update file](../firmwares.md#getting-a-firmware-file) for the UP2718Q, version M2T102, saved as `firmware-library/up2718q.dat`.

It helps to have done [Compile your first function](first-function.md). The files are in `examples/brightness-limit/`.

## 1. See it

A computer can set the brightness with a [control message](../dell-up2718q/control.md). The highest value is 100. What does the firmware make of more?
`compare.py` sets 50, then a value that is too high, and asks for the brightness again:

```sh
F=firmware-library/up2718q.dat
poetry run python examples/brightness-limit/compare.py $F
```

```text
Brightness is 50 before each line.

set to   read back
100      100
101      100
255      100
256      0
300      44
1000     100
```

101 and 255 look fine: too much counts as 100. But 256 gives 0, and 300 gives 44. A program that sends such a number by mistake can leave a dark
screen, and the monitor also saves the value.

**The numbers are a hint.** 300 - 256 is 44, and 256 - 256 is 0. One byte holds 0 to 255. So somewhere the value is cut down to its lower
byte. 1000 fits too: its lower byte is 232, and that counts as 100.

## 2. Find the code

### Start from a text

The messages are handled somewhere in 2.5 MB of program. A text can lead there. A monitor also answers the question "which settings do you know?", with a
list that begins with `(prot(monitor)`. Which code uses it?

```sh
poetry run mstarfw code refs $F "prot(monitor)"
```

```text
...
text                                                          text at   used at   how        in function
(prot(monitor)type(lcd)model(UP2718Q)cmds(01 02 03 07 0C ...  0x3e65d8  0x26b1a0  builds it  0x26b13d
(prot(monitor)type(lcd)model(UP2718Q)cmds(01 02 03 07 0C ...  0x3e65d8  0x278de5  builds it  0x2781d2
...
```

Two functions. The [function reference](../dell-up2718q/functions/inputs.md) has a name for the second: `0x2781d2` is `ddc_ci_command_dispatch`. DDC/CI is the name of these
messages. A name there is not proof, so look at the function itself:

```sh
poetry run mstarfw code function $F 0x2781d2
```

```text
...
  [OK  ] start: 0x2781d2 to 0x27c183 (16305 bytes): called by code that was found [C]
...
Other addresses: 815
the first 100; --max-rows shows more
at        how        address
0x278208  builds it  0x4878e2
...
```

It is far too long to read from top to bottom. But the first address it uses, `0x4878e2`, is where the message lies. The
[list of variables](../dell-up2718q/functions/checked.md) has another useful place: two bytes at `0x46a484`, "value of the last DDC/CI write, low byte first".

### Watch the value go by

The emulator can report every use of a place in memory. `--watch 300` sets the brightness to 300 and watches both places. 300 is `01 2c` in hexadecimal: the
high byte is `01`, the low byte `2c` (44).

```sh
poetry run python examples/brightness-limit/compare.py $F --watch 300
```

```text
code from  does   value  place
0x2781d2   read   03     message: what to do
0x2783fd   read   10     message: which setting
0x2783fd   read   01     message: value, high byte
0x2783fd   write  01     copy: value, high byte
0x2783fd   read   2c     message: value, low byte
0x2783fd   write  2c     copy: value, low byte
0x2828a9   read   03     message: what to do
0x278e60   read   2c     copy: value, low byte
0x27940d   read   2c     copy: value, low byte
0x278ea4   read   2c     copy: value, low byte
```

`03` means "set", and `10` is the number of the brightness. The first column is where the piece of code begins that does it.

**A first guess, and why it is wrong.** Perhaps the high byte is lost on the way in, when the message is received? No: it is there, `01`, and the firmware
even copies it. The last three lines are the ones to look at. They read the low byte of the copy. **Nobody reads the high byte again.**

## 3. Understand it

The first of those three pieces of code begins at `0x278e60`. Unpack the program and disassemble it from there. The program lies at `0x203800` in memory, so the place
in the file is `0x278e60 - 0x203800 = 0x75660`:

```sh
poetry run mstarfw unpack $F .mstarfw/unpacked
emulator-rs/target/release/emu decode .mstarfw/unpacked/application.bin \
  --offset 0x75660 --pc 0x278e60 --count 9
```

```text
0x00278e60  f2eca471  bg.lbz     r23,-0x5b8f(r12)
0x00278e64  d2e0d33e  bg.bnei    r23,0x0,2788cb
0x00278e68  c22008e1  bg.movhi   r17,0x47
0x00278e6c  f0f1a484  bg.lbz     r7,-0x5b7c(r17)
0x00278e70  5cec93    bn.sfleui  r7,0x64
0x00278e73  200029    bn.bf      278e7d
0x00278e76  50e064    bn.ori     r7,r0,0x64
0x00278e79  f8f1a484  bg.sb      -0x5b7c(r17),r7
0x00278e7d  c0e00781  bg.movhi   r7,0x3c
```

| Address | What it does |
|---|---|
| `278e60`, `278e64` | A check of something else |
| `278e68`, `278e6c` | Load **one byte** from `0x470000 - 0x5b7c = 0x46a484`: the low byte |
| `278e70`, `278e73` | Is it 100 (`0x64`) or less? Then go on at `278e7d` |
| `278e76`, `278e79` | Otherwise put 100 in its place |

So there *is* a limit, but it looks at half of the number:

```mermaid
flowchart TD
    M["Set brightness to<br/>300 = 01 2c"] --> H["High byte 01<br/>is stored"]
    M --> L["Low byte 2c (44)<br/>is stored"]
    H --> X["Not used"]
    L --> Q{{"44 more<br/>than 100?"}}
    Q -- "no" --> R["Brightness 44"]
```

**Do not start to disassemble just anywhere.** Instructions are 2, 3 or 4 bytes long, and a start in the middle of one gives nonsense that looks nearly
right. Use an address that is known to begin an instruction: the start of a function, or one from the list above.

[Instruction reference](../chip/instruction-reference.md), to look up the others. To stop at such a place and look at the registers, there is a
[debugger](../tools/debugger.md).

## 4. Write the fix

The function is too long to write again. It is enough to put a small one **in front** of it, which looks at the whole number.

What should happen to a value that is too high? It could count as 100. But then a 256 sent by mistake gives full brightness, which nobody asked for. Here **it
is ignored**, and the brightness stays as it was. That is the [choice of the repair](../dell-up2718q/patch-recipes.md#fixes) in the custom menu, too.

`examples/brightness-limit/brightness.c`:

```c
#include "stock_up2718q.h"

/* The message of the first input. The others follow, 0x40 bytes apart. */
#define MESSAGE 0x4878e2u

extern uint32_t orig_ddc_ci_command_dispatch(uint32_t input);

uint32_t check_brightness(uint32_t input) {
    const volatile uint8_t *m = (const volatile uint8_t *)(MESSAGE + input * 0x40);
    /* m[1]: 03 = set. m[2]: which setting, 10 = brightness.
     * m[3], m[4]: the value, high byte first. */
    if (m[1] == 0x03 && m[2] == 0x10 && (m[3] << 8 | m[4]) > 100)
        return 0; /* do nothing */
    return orig_ddc_ci_command_dispatch(input);
}
```

`orig_...` is Dell's own function. Every message except a brightness above 100 goes on to it.

`patch.toml` beside it says where the function belongs:

```toml
[[wrap]]
function = "ddc_ci_command_dispatch"
around = "check_brightness"
proto = "uint32_t (uint32_t input)"

[check]
behaviour = "differs"   # for a brightness above 100; check.py wants everything else to be as in stock
result = "differs"      # check.py compares the results
script = "check.py"
```

## 5. Build and test it

[patchkit](../tools/compiler.md#writing-a-patch) compiles the function, puts it into unused space in the program and makes the old function begin with a jump to it. Then it tests the
result against stock, which takes one to two minutes. Before the first time, build four programs of the emulator:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu \
  --example menu_walk --example function_trace --example deflate_opt)
poetry run python -I compiler/patchkit/patch.py --setup     # once
poetry run python -I compiler/patchkit/patch.py examples/brightness-limit/patch.toml
```

```text
 "size": {
  "cave_bytes": 81,
 ...
 "vectors": {
  "status": "pass",
  "vectors": 116,
  "faulted_in_both": 0,
  "expected_behaviour": "differs",
  "vectors_differing": 10,
 ...
 "walk": {
  "status": "pass",
 ...
  "patched_code_reached": false,
 ...
 "result": "pass"
}

note: the menu walk never runs the patched code; its result only shows the patch does not disturb the menus
```

* **`vectors`** are messages given to the old and the new function. `check.py` lists 116 of them and says what each should do. The 10 that differ are
  those with a brightness above 100.
* **`walk`** goes through nine menus. The pictures are the same, but `patched_code_reached` is `false`: no message arrives during the walk. It says nothing about
  the new code. Without `check.py`, the result would be `incomplete`.

**Make Dell's mistake yourself.** In `brightness.c`, test only the low byte: `m[4] > 100` instead of `(m[3] << 8 | m[4]) > 100`. Run the last command again:

```text
  "problems": [
   "brightness 256: not ignored",
   "brightness 257: not ignored",
   "brightness 300: not ignored",
   "brightness 356: not ignored",
   "brightness 32768: not ignored"
  ],
```

A test with 101 and 255 alone would have passed. Change it back, and build again.

## 6. Did anything else change?

Now the whole firmware, stock and fixed, side by side. This takes about a minute and a half:

```sh
poetry run python examples/brightness-limit/compare.py $F --fixed
```

```text
Brightness is 50 before each line.

set to   stock   fixed
100      100     100
101      100     50
255      100     50
256      0       50
300      44      50
1000     100     50

Brightness 0 to 100, one after the other:
hardware registers written       4325  all the same
blocks of settings memory saved  178   all the same
answers to all 256 codes         256   all the same
```

The upper part is the repair. The lower part is the rest: the script sets every allowed brightness, waits until the monitor has saved it, and asks for every
setting there is. Both firmwares wrote the same values to the same registers, saved the same and gave the same answers.

**What this does not show:**

* Contrast has the same fault, and it is still there. So are messages that are too short. The full repair is in
  `firmware/recipes/ddc_checks/`.
* It is a test of what was tried, not a proof. [What a passed test is worth](../how/patch-testing.md).

## Try it yourself

Repair the contrast too. Its number is `12`, and its highest value is also 100. In `check.py`, the case `contrast 300` then has to be ignored: change its `False` to
`True`. In stock, a contrast of 300 also becomes 44.

## Not on a monitor

> [!WARNING]
> **Nothing here was written to a monitor, and a pass in the emulator does not make it safe.** The result is in `.mstarfw/`. It is a list of changes for the emulator, not a file to flash,
> and it holds parts of Dell's program: do not share it.

What it would take to get a change onto a real monitor, and what can go wrong: [Safety](../safety.md) first, then [Making flashing safe](../recovery.md) and the
[flash tool](../tools/flash-tool.md).

## Next

* [Patch recipes](../dell-up2718q/patch-recipes.md): larger changes, made and compared in the same way.
* [Stock faults](../dell-up2718q/stock-faults.md): the others that are known.
* [Function reference](../dell-up2718q/functions.md): what else you can call or wrap.
* Another monitor: [finding code](../tools/finding-code.md) works on any MStar firmware, and [other people's fixes](../other-work/index.md) run in the emulator for four more.
