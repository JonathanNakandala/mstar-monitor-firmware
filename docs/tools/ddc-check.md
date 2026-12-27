# Control message check

Computers read and change a monitor's settings with [DDC/CI](../glossary.md) messages. The rules are public, but many monitors
break some of them. `ddc-validate` and its two companion programs check **how well a monitor's firmware follows the rules**.

They work on text you give them or on firmware running in the [emulator](emulator.md). **They never talk to a monitor** and
contain no code that could.

| You have | You can check |
|---|---|
| **A monitor, but no firmware file** | What the free program `ddcutil` (Linux) says about it: save its output, and let this tool read the file |
| A single message, or the monitor's own list of supported codes | Whether it is well formed |
| A recording of messages with times | Every message, whether each answer fits its question, and the waits between them |
| A firmware file that the emulator can run | What the monitor's program does with good, broken and random messages |

New to the subject? Read [Control codes](../control-codes/index.md) first.

## How it works

```mermaid
flowchart TD
    M["Message, code list, recording<br/>or saved ddcutil output"] --> V["ddc-validate"]
    FW["Firmware file"] --> EMU["Emulator"]
    EMU <--> V
    EMU <--> C["ddc-conform"]
    EMU <--> P["ddc-probe"]
    V --> F["Summary,<br/>then the details"]
    C --> F
    P --> T["Plain list"]
```

| Program | Use it for |
|---|---|
| `ddc-validate` | Text without firmware, and random input to firmware |
| `ddc-conform` | **The one to start with for a firmware file.** A summary, then a table with a verdict for each check |
| `ddc-probe` | Looking closer: `caps`, `sweep`, `readback`, `stale`, `truncated` or `raw`. It shows what happens and gives no verdict |

`--help` explains the options of each. An option that a program does not know is refused.

## What it checks

| Subject | Examples |
|---|---|
| Frame | Addresses, the length byte, bytes missing or left over |
| Checksum | Of questions and of answers |
| Message shapes | The right number of bytes for each kind of message |
| Pairs | The answer is for the code or the position that was asked for |
| List of supported codes (capability string) | Brackets, two-digit codes, required parts, codes listed twice, the pieces joined in order |
| Codes | All 256 asked and compared with the list; read-only and write-only codes |
| Values | Set and read back; values above the maximum; every value the monitor lists |
| Input | Code `60` gives the same, listed answer whichever port asks |
| Timing (recordings only) | At least 40 ms before reading an answer, 50 ms between questions, 200 ms after "save settings" |
| Random input | About 1,900 fixed messages plus as many random ones as you ask for: does the program hang, or answer nonsense? |

## Build and run

[Set up](../setup.md) first. From the repository root:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli -p ddc-validate)
B=emulator-rs/target/release
```

### With a monitor and `ddcutil`

On Linux, [ddcutil](https://www.ddcutil.com/) can ask your monitor for its list of supported codes. Save the answer, then check the file.
Only the first command talks to the monitor. It only reads, but asking for the list has upset a few monitors ([adding a monitor's
codes](../control-codes/adding-a-monitor.md)).

```text
ddcutil capabilities --verbose > monitor.txt
```

An invented example comes with the program:

```sh
$B/ddc-validate ddcutil emulator-rs/crates/ddc-validate/tests/ddcutil/capabilities_bad.txt
```

```text
SUMMARY
Checked: saved ddcutil output: a list with 1 code, and 0 answers to `getvcp`
Rules:   the general rules only: no monitor was named (--board)
Result:  3 different faults: 1 important, 2 minor; 1 to note
         1 other line was not used. Such lines can hold a serial number, so they are not shown.

1. The list of codes is badly formed [important]
   Meaning: Strict programs show no controls, or say that the monitor is not supported.
   To do:   The list is part of the monitor's firmware. If a program shows no controls, name the codes there yourself.

2. A name in the list is not in lower case [minor]
   Meaning: A strict program may not find that part.
   To do:   The list is part of the monitor's firmware. If a program shows no controls, name the codes there yourself.

3. A part that the list must have is missing [minor]
   Meaning: Programs cannot tell what the monitor supports.
   To do:   The list is part of the monitor's firmware. If a program shows no controls, name the codes there yourself.

4. The list has a part that is not in the standard [note]
   Meaning: Programs skip it.
   To do:   Nothing.

DETAILS
line 1: warn caps-case: tag "ACMEcmds" is not lower-case
line 1: info caps-tag: tag "ACMEcmds" is not a standard MCCS tag
line 1: warn caps-missing: required tag cmds( ) is missing
line 1: error caps-grammar: vcp: "1012" is not a two-digit hex byte (missing space?)
```

* You can add single values to the same file: `ddcutil getvcp 10 >> monitor.txt`. They are compared with the list. The short form
  (`--terse`) works too.
* Lines that the tool does not understand are counted and not shown, because `ddcutil detect` prints the serial number. **Look
  through the file yourself before you give it to anybody.**
* Records of the single messages (`--ddc-trace` and the like) are not read.
* **Not tried with a real file yet.** The reader was written from the documented format, which differs a little between versions.
  If it finds nothing, copy the text from the first `(` to the last `)` and use `caps`.

### With a message, a list or a recording

A correct question for the brightness, and the same one with a wrong checksum:

```sh
$B/ddc-validate frame "6E 51 82 01 10 AC"
$B/ddc-validate frame "6E 51 82 01 10 AD"
```

The second one gives:

```text
SUMMARY
Checked: 1 message to the monitor
Rules:   the general rules only: no monitor was named (--board)
Result:  1 fault, important
         Well formed does not mean safe to send: this check does not know what a message does to a monitor.

1. The checksum is wrong [important]
   Meaning: The message was damaged on the way or built wrongly. A monitor should ignore it; several obey it.
   To do:   If you wrote the message by hand, build it again; if a program made it, that program has the fault.

DETAILS
6E 51 82 01 10 AD: error checksum: checksum 0xAD, expected 0xAC for 6E 51 82 01 10 AD
```

Add `--reply` for a monitor's answer. The read address `6F` in front of it, as a logic analyser shows it, does no harm.

A list of supported codes, here with a maker's word stuck to `cmds`, a fault that several real monitors have:

```sh
$B/ddc-validate caps "(prot(monitor)type(lcd)ACMEcmds(01 02 03 07 0C E3 F3)vcp(10 12 60(0F 11))mccs_ver(2.1))"
```

The end of the output:

```text
DETAILS
cmds  / vcp 3 entries / 5 parts
list: warn caps-case: tag "ACMEcmds" is not lower-case
list: info caps-tag: tag "ACMEcmds" is not a standard MCCS tag
list: warn caps-missing: required tag cmds( ) is missing
```

A recording is a text file: the time in milliseconds (or `-`), `>` for computer to monitor or `<` for the answer, then the bytes.
Two samples come with the program:

```sh
$B/ddc-validate trace emulator-rs/crates/ddc-validate/tests/traces/good.txt
$B/ddc-validate trace emulator-rs/crates/ddc-validate/tests/traces/bad.txt
```

The first has no fault. The end of the second:

```text
DETAILS
line 2: error checksum: checksum 0xAD, expected 0xAC for 51 82 01 10 AD
line 3: warn null-reply: null message in answer to a Get VCP: the spec wants a reply, with result 01 for an unsupported feature
line 3: warn timing-early-read: reply read 20.0 ms after the request (< 40 ms)
line 4: warn timing-gap: next request 30.0 ms after the previous one (< 50 ms)
line 4: warn missing-reply: no reply to opcode 01 (spec: reply or null message)
line 5: error checksum: checksum 0x00, expected 0x15 for 51 84 03 AC 00 01 00
line 5: error vcp-access: Set VCP AC (horizontal frequency): feature is read-only
line 5: warn timing-gap: next request 30.0 ms after the previous one (< 50 ms)
4 frames, 8 findings
```

It does not read the files of a logic analyser: you have to rewrite them in this form.

### Naming your monitor

Without a name, only the **general rules** apply, and the output says so. With `--board`, the tool also uses what is recorded about
that monitor: the size of its receive buffer, and which of its maker's own messages are harmful.

```sh
$B/ddc-validate frame --board ktc-m27p20p "6E 51 82 01 10 AC"
```

`--help` lists the names. A monitor that is not among them gets the general rules, also when it has the same chip as one that is:
the same message can be harmless on one and erase the flash of the other.

### For another program

`--json` prints everything as one JSON object: the summary, every finding, and what was read from the input. `ddc-conform` has it too.

### With a firmware file

```sh
$B/ddc-conform firmware.bin
```

The beginning for the stock Dell UP2718Q:

```text
SUMMARY
Checked: the firmware's own handling of messages, 48 checks in the emulator
Rules:   the general rules, and what is recorded for: Dell UP2718Q (update image, a flash prefix). Its maker's own messages are known in part.
Result:  4 different faults: 3 important, 1 minor
         From the emulator, not from a real monitor. The number of FAILs is not a score.
         rx-length-too-long and -short: on this board the receiver drops such messages first.

1. It obeys messages with a wrong checksum [important]
   Meaning: After a disturbance on the cable, a setting can change to something nobody asked for.
   To do:   Use a good, short cable. Only a changed firmware can repair it.
```

After the other three faults come 49 lines of details. Some of them, without the bytes sent:

```text
rx-bad-checksum         FAIL  brightness 60 -> 30
rx-set-without-value    FAIL  brightness 60 -> 0
rx-unknown-opcode       PASS
caps-readout            PASS  358 bytes, ends with an empty fragment
get-advertised          PASS  advertised but unsupported: none
get-unadvertised        NOTE  19 answer: 06 0B 0C 0E 1E 20 30 3E 62 6C 6E 70 A8 B4 C0 CA E3 FA FF
set-readback-10         PASS  max 100
set-out-of-range-10     FAIL  set 256 read 0
reply-framing           PASS  489 replies, 0 with bad length/checksum
total   32 pass, 9 fail  7 note, 0 skip
```

The first line of these says: brightness was 60, then a "set to 30" with a wrong checksum was sent, and brightness became 30.
It should have stayed at 60.

To send messages of your own, or random ones, `ddc-validate` starts the emulator for you:

```sh
$B/ddc-validate emu --emu $B/emu --image firmware.bin --msg 0110 --msg 01 -v
$B/ddc-validate emu --emu $B/emu --image firmware.bin --fuzz 200 --seed 1
```

`--msg` takes the message without address, length and checksum. `0110` asks for the brightness; `01` is a question with the code
missing, which the Dell answers for a code nobody asked for (`error pair-code`). The second command takes about ten minutes:
`--fuzz 200` sends 200 random messages after about 1,900 fixed ones.

> [!WARNING]
> **The messages these programs make are for the emulator.** `ddc-validate corpus` prints random ones, with a warning in the
> first line. Never send them to a real monitor: some save settings, and on some monitors a factory message can erase the flash.

## All options

Build all three, and the emulator they use, with the command under [Build and run](#build-and-run). A **payload** is a
message without its address, length and checksum. A **map file** says where a firmware keeps received messages. An
**instruction** is one step of the emulated processor. Numbers can be written as `123` or `0x7B`.

### ddc-validate

For messages, lists and recordings, and for random input to a firmware. The usual command is
`ddc-validate frame "6E 51 82 01 10 AC"`.

| Command | Takes | Needs a firmware file |
|---|---|---|
| `ddcutil FILE` | Saved output of `ddcutil` | No |
| `caps TEXT` | A list of supported codes | No |
| `frame HEX...` | One or more whole messages | No |
| `trace FILE` | A recording | No |
| `emu` | Messages for a firmware in the emulator | Yes |
| `corpus frames` or `corpus payloads` | Nothing: prints broken test messages | No |

`FILE` can be `-`, to read from the keyboard or a pipe.

| Option | Commands | Default | What it does |
|---|---|---|---|
| `--board ID` | all checks | none | Use what is recorded about this monitor. `--help` lists the names |
| `--family standard\|dell\|mstar` | `frame`, `trace`, `emu` | `standard` | How to read the maker's own messages. Not together with `--board` |
| `--json` | all checks | off | Print one JSON object |
| `--reply` | `frame` | off | The messages are answers from the monitor |
| `--file FILE` | `caps` | none | Read the list from a file in place of `TEXT` |
| `--emu PROGRAM` | `emu` | none, required | The emulator program, `emu` |
| `--image FIRMWARE` | `emu` | none, required | The firmware file |
| `--msg HEX` | `emu` | none | A payload to send. Can be repeated. Give `--msg`, `--fuzz` or both |
| `--fuzz N` | `emu` | none | A fixed set of about 1,900 payloads, then N random ones |
| `--seed S` | `emu`, `corpus` | 1 | Chooses the random ones. The same number gives the same messages |
| `--chunk N` | `emu` | 200 | Messages for each start of the emulator |
| `--limit N` | `emu` | the board's, else 600,000,000 | Most instructions until the firmware waits for messages |
| `--ddc-map FILE` | `emu` | the board's own | The map file |
| `-v` | `emu` | off | List every finding, not only the first of each kind |
| `--count N` | `corpus` | 100 | How many random messages. With `payloads` the fixed set comes first |

### ddc-conform

For a verdict on each check: `ddc-conform FIRMWARE`. It needs a firmware file.

| Option | Default | What it does |
|---|---|---|
| `--json` | off | Print one JSON object |
| `--board ID` | recognised from the file | A monitor name, or a folder with a board file |
| `--map FILE` | the board's own | The map file |
| `--limit N` | the board's, else 600,000,000 | Most instructions until the firmware waits for messages |
| `--no-pm-peer yes\|no` | the board's | `yes` leaves out the model of the second processor |
| `--port-var ADDR` | the board's, if it has one | The memory address where the firmware notes which port asked |
| `--poke ADDR=BYTE` | none | Change one byte of the emulated memory after the start. Can be repeated |
| `--watch ADDR` | none | Also show this byte before and after a change of input. Can be repeated |
| `--peek ADDR` | none | No checks: only show this byte, and what each port answers when asked for the input. Can be repeated |

### ddc-probe

For a closer look at one thing: `ddc-probe FIRMWARE PROBE`, for example `ddc-probe firmware.bin sweep`. It needs a
firmware file. The probes are `caps`, `sweep`, `readback`, `stale`, `truncated` and `raw`; `--help` says what each does.

| Option | Default | What it does |
|---|---|---|
| `--code HEX` | 10 (brightness) | For `raw`: the code to ask for |
| `--board ID` | recognised from the file | As for `ddc-conform` |
| `--map FILE` | the board's own | The map file |
| `--limit N` | the board's, else 600,000,000 | As for `ddc-conform` |
| `--no-pm-peer yes\|no` | the board's | As for `ddc-conform` |

## Reading the result

The summary names each fault once, the most important first, with what it means and what you can do.

| In the summary | In the details | Meaning |
|---|---|---|
| `important` | `error`, `FAIL` | Breaks a rule as this tool understands it. A `FAIL` with little effect is `minor` in the summary |
| `minor` | `warn` | Should not be so, or the rule could not be checked against the standard |
| `note` | `info`, `NOTE` | Worth knowing. The standard leaves it open, or the emulated state may explain it |
| | `SKIP` | Could not be judged, for example because the monitor did not answer |

| Exit code | Meaning |
|---|---|
| 0 | No fault. Notes are not faults |
| 1 | At least one fault |
| 2 | Wrong use, or the check could not be done: a file cannot be read, the firmware does not start, or it answers nothing |

`ddc-probe` gives no verdict, so it has only 0 and 2.

* **The number of FAILs is not a score.** One fault can fail several lines.
* **Many FAIL, SKIP and empty answers together** usually mean that the emulator did not get the firmware far enough, not that the
  monitor is bad. The LG 28MQ780 answers every question with an empty message there: the result is "could not be judged".
* **`rx-length-too-long` and `rx-length-too-short` are unfair on the Dell.** The check hands the message to the program behind the
  receiving part. Run through that part, a message whose stated length is two too long or too short does not arrive (emulator).
* **Values that depend on a picture** can be wrong, since no source is connected. An input that "does not take" may only lack a
  signal.

### What it cannot see

* The cable, its speed and its electrical faults.
* The waits a real monitor needs. Only a recording has times.
* Whether a setting was saved. It sees the answer, not the settings memory.
* Damage. A clean result does not make a message safe to send.

### Where the rules come from

From **public descriptions** of DDC/CI 1.1 and MCCS 2.2a, and from programs such as `ddcutil`. **They were not compared with the
VESA documents.** Be careful with these in particular:

| Rule | Why |
|---|---|
| 40, 50 and 200 ms | `ddcutil` uses the same numbers |
| "Unsupported" answers should carry zeros | Programs look at the result byte, so this rarely matters |
| The table of 69 standard codes | Written from public lists, not complete, and without MCCS 3.0 |
| A broken message must be ignored | The usual reading. The exact wording was not looked up |

## Another monitor's firmware

`ddcutil`, `frame`, `caps` and `trace` work for any monitor of any make. The other checks need a firmware that boots in the
emulator, and a small **map file** that says where it keeps received messages. These exist in `emulator-rs/data/ddc/`:

| Monitor | What is used for it besides the map |
|---|---|
| Dell UP2718Q | The usual settings |
| Dell UP3218K | The usual settings |
| KTC M27P20P, Cooler Master GP27U | No model of the second processor, and more time to start |
| Samsung Odyssey G5 | No model of the second processor. On 1012.1 also the byte that notes which port asked, for the check of the input |
| LG 28MQ780 | The usual settings. It gives no real answer in the emulator |

* **You need no options for these.** The programs recognise the monitor from the file. They never use one monitor's addresses for
  another: a monitor without a map is refused, with a text that says what is missing.
* `--board`, `--map`, `--limit`, `--no-pm-peer` and `--port-var` replace a setting by hand.
* For a new firmware: [add the monitor](add-monitor.md), then write a map ([Try control
  messages](../start-with-your-monitor.md#4-try-control-messages)).
* **No firmware file?** See [With a monitor and `ddcutil`](#with-a-monitor-and-ddcutil).

## Faults found

By this tool and by reading the code. How a harmful message looks is left out on purpose. **"Emulator" means that nobody has seen
it on a real monitor.** The menu's switch is [Fix DDC input](../dell-up2718q/patch-recipes.md#fixes). It is on after every start
and has only been tested in the emulator.

### Dell UP2718Q

| What goes wrong | What you would notice | How it is known | Does the Custom menu fix it? |
|---|---|---|---|
| A message with a **wrong checksum** is obeyed | After a disturbance on the cable, a setting changes to something nobody asked for, and is saved | Emulator, code | **No.** A program that sends wrong checksums today would stop working |
| A message that is **too short** is filled up with old bytes | Brightness jumps to 0 or 100. A program gets the value of another setting | Emulator | Yes: refused |
| **Values above the maximum** are cut in different ways | Brightness 256 becomes 0; red gain 101 becomes 0 | Emulator | Yes: ignored |
| One colour temperature code accepts values that do not exist | [Wrong colours, also after a restart](../dell-up2718q/stock-faults.md) | Emulator | Yes: ignored. It does not repair colours that are already wrong |
| A factory message drives the backlight past the normal limit | Too much light | Code, emulator | Yes: held at the normal limit |
| Some calibration messages that look like a **read** act like a write | Colours are reset and saved by a program that only wanted to look | Code | Yes, for the three that were found |
| **Asking again and again puts off saving** | Settings changed while a program keeps asking are lost if the mains is cut | Code | No |
| 19 codes answer although they are not in the list; four "reset" codes can be read | A program shows controls that do nothing | Emulator | No, harmless |
| Setting contrast, a gain or the preset **during HDR** | HDR drops to about 73 % brightness until Smart HDR is switched off and on | **Seen on the monitor** | No. Do not send these in HDR |
| Over the USB cable at 400 kHz, answers contain a **byte twice** | About 15 % of short answers and half of the long ones are damaged | **Measured on the monitor.** Cause inferred | No. The tools here use 100 kHz, as Dell's do. At that speed 400 test replies were clean (measured) |

More: [stock faults](../dell-up2718q/stock-faults.md), [every code of the Dell](../control-codes/monitors/dell-up2718q.md),
[control from a computer](../dell-up2718q/control.md).

No message made the program hang: 2,109 fixed and random ones each on the Dell, KTC and GP27U, and as many or more on two versions
of the Samsung (emulator).

### Other monitors

All from the emulator unless marked. The Custom menu is for the Dell only, so nothing here is fixed by it.

| Fault | Dell UP3218K | KTC M27P20P | GP27U | Samsung G5 | Dough ES07D03 |
|---|---|---|---|---|---|
| Obeys a wrong checksum | Yes | Yes | Yes | Yes | Yes |
| Fills up short messages | Yes | Yes | Yes | Yes | Yes |
| Values above the maximum | Brightness, gains: 256 becomes 0 | Brightness: accepts more than its maximum of 197 | Gains: 256 becomes 0 | Brightness, contrast, gains: 256 becomes 0 | Brightness, loudness (`62`): 256 becomes 0 |
| Brightness reads one lower than set | No | Yes | Yes | No | No |
| List of codes badly formed | No | Yes | Yes | Yes | Yes |
| Asked for the input, names the port that asked | No | Probably (code) | Probably (code) | **Yes** | No |
| Lists inputs that do nothing when set | Not clear | Not clear | Not clear | Yes: it obeys only its maker's own numbers | Not clear |

**Dough:** Beta 02 and Beta 03 were checked. In the emulator the other versions restart themselves after their first message, and why was not found.
`ddc-conform` refuses them and says so. `emu ddc` works with all 13, because it starts afresh for each message.

What a user would notice:

* **Badly formed list:** a strict program shows no controls or says that the monitor is not supported. The LG 28MQ780 has the same
  fault (code).
* **Wrong input named:** a script that switches inputs believes that the switch worked, or that it was not needed.
* **One lower:** a program that reads the brightness, adds a step and writes it back needs one more press going up.

Because these monitors share the fault with checksums and short messages, it probably sits in code they all got from the chip
maker. The full lists are under [Control codes](../control-codes/index.md#monitors).

## Others who worked on this

You are not the first with a monitor that misbehaves. Nobody named here is connected with this project, and their findings were
not checked here.

| Who | What it adds |
|---|---|
| [ddcutil: notes on specific monitors](https://github.com/rockowitz/ddcutil/wiki/Notes-on-Specific-Monitors) | **Look here first.** Faults by make and model. Its [Dell page](https://github.com/rockowitz/ddcutil/wiki/Dell) shows a U2518D that also stops contrast at 25 |
| [ddcutil: questions and answers](https://www.ddcutil.com/faq/) | Why a listed code may not work and an unlisted one may, and why `60` is the most reported code |
| [ddcutil: switching the input on LG monitors](https://github.com/rockowitz/ddcutil/wiki/Switching-input-source-on-LG-monitors) | Recent LG models ignore `60` and need the maker's own messages. In [the discussion](https://github.com/rockowitz/ddcutil/issues/100), someone reports a monitor lost to such messages |
| [Xiaomi Mi 34": menu gone after a control message](https://gist.github.com/supermar1010/3e81e3f23ce16c826e383edbf9442351) | **The same chip family.** A power command (`D6`) leaves a saved mark, and the menu no longer opens, even after a restart. The cause was found in the firmware. The repair writes to the settings memory: only for that model, at your own risk |
| [monitor-firmware](https://github.com/franc1sc0sv/monitor-firmware) | A firmware patch for the Samsung LC34G55T that makes it name the input really on screen. Its author reports it working on one monitor. It prompted the check for that fault here |
| [ddccontrol-db](https://github.com/ddccontrol/ddccontrol-db) | Files for nearly 500 monitors and families that say which codes to use, and correct the monitor's own list |
| [ddcci driver for Linux](https://lists.openwall.net/linux-kernel/2022/03/27/37) | A proposed kernel driver. Its code names odd habits: a doubled first byte, a missing length mark, a list without its brackets |
| [MonitorControl: troubleshooting](https://github.com/MonitorControl/MonitorControl/wiki/Monitor-Troubleshooting) | Mac ports that do not pass control messages. Then the monitor is not at fault |
| [BetterDisplay: DDC questions](https://betterdisplay.pro/guide/faq/ddc/) | Mac. Monitors that obey only the input on screen, and menus that stop opening after a power command |
| [Twinkle Tray: display support](https://github.com/xanderfrangos/twinkle-tray/wiki/Display-Detection-&-Support-Issues) | Windows. Menu settings, docks, cables and drivers that block the messages |
| [PowerToys: Power Display](https://learn.microsoft.com/en-us/windows/powertoys/power-display) | Microsoft says that on a few monitors a badly formed list can crash Windows itself |
| [Windows 7 and the list of codes](https://learn.microsoft.com/en-us/troubleshoot/windows-hardware/drivers/windows-7-parsing-mccs-information) | How strict one widely used reader was |

These programs talk to real monitors. Before you use one to look for faults, read [why reading is safer than setting, but not
harmless](../control-codes/index.md#reading-is-safer-than-setting-not-harmless).
