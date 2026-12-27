# Control messages in tests: the `ddc` request

`emu serve` and `emu test` can send a [DDC/CI](https://en.wikipedia.org/wiki/Display_Data_Channel) message to the emulated
monitor and check the reply and its effects. Nothing here can reach a real monitor.

```json
{"op": "ddc", "message": "get:10", "expect_reply": "88 02 00 10 00 00 64 .. .. .."}
```

| Field | Meaning |
|---|---|
| `payload` | The bytes after the length byte, in hex |
| `message` | Instead of `payload`, a short form: `get:CC`, `set:CC:VVVV`, `save`, `timing`, `caps[:OFFS]`, and the Dell forms `dell_get:PP:CC`, `dell_set:PP:CC:VVVV`, `cc:SUB[:DATA]`, `f0:SUB[:DATA]`, `f1:SUB[:DATA]`, `c0:SUB[:DATA]`, `sdk_get:CMD[:DATA]`, `sdk_set:CMD[:DATA]`, `sdk_session`, `sdk_poll` |
| `frame` | Instead of both, the whole message including length and checksum, for testing wrong ones |
| `port` | 0 to 3 (default 0; the `sdk_` forms use 3, the USB bridge) |
| `receiver` | `true`: deliver the message through the firmware's own receive interrupt (Dell UP2718Q, port 0) |
| `allow_writes` | Needed for every message that is not known to be a read |
| `state` | A list applied first: `factory`, `hdr`, `session` (the software-access handshake) or `menu` |
| `passes`, `after_ticks` | How long to run: main-loop passes (2), then ticks. A changed setting is saved 1 to 2 seconds later: use 4000 |
| `expect_reply` | `"none"`, or the reply in hex; `.` stands for any digit |
| `expect` | A list of effects, below |
| `observe` | `true`: report `effects` even without `expect` |

Each `expect` entry names one thing and, where it applies, a comparison (`equals`, `not_equals`, `at_most`, `at_least`, with
`mask` and `size`):

| Entry | Holds when |
|---|---|
| `{"setting": "brightness", "equals": 40}` | A saved setting has the value. By name (`brightness`, `contrast`, `color_temp`, `color_space`, `preset`, `factory_flags`) or by offset |
| `{"ram": "0x46e0d6", "size": 2, "equals": 0}` | Memory has the value |
| `{"register": "0xa0006000", "written": true}` | The register was written, or not |
| `{"eeprom": "written"}`, `{"flash": "unchanged"}` | The settings memory or the flash was written, or not |
| `{"screen": "changed"}`, `{"settings_block": "unchanged"}` | The menu picture, or any saved setting, changed or not |

`register` and `flash` need a `load` with `"effects": {"devices": true}`.

A message that the firmware never finishes fails the test. `ended: "hang"` means that the message itself named a register the
firmware was never seen to use.

`effects` also contains whatever the firmware did by itself in that time.

Example: `data/scenarios/dell_ddc_basic.jsonl`. In the live window, key X opens a box for sending a message.
