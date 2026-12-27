# Ask for the brightness

Computers talk to monitors with [DDC/CI](../../docs/glossary.md) messages. This sends "what is setting `10`?" (brightness) to the
firmware **in the emulator** and prints its answer. It needs the emulator and an update file.

> [!WARNING]
> **Do not try unknown messages on a real monitor.** On this chip family a message that looks like a question can write, and
> some factory messages erase or program flash. [What is known](../../docs/dell-up2718q/control.md#why-care-is-needed).

```sh
E=emulator-rs/target/release/emu
$E ddc firmware-library/up2718q.dat --get-vcp 0x10
```

```text
ddc:0 sent 0110 ended replied reply 88020010000064004b8b ...
```

| Bytes | Meaning |
|---|---|
| `88` | A reply of 8 bytes |
| `02` `00` | Answer to "get", no error |
| `10` `00` | Setting `10`, an ordinary value |
| `0064` | Highest value: 100 |
| `004b` | Value now: 75, the firmware's own default |
| `8b` | Checksum |

* Several `--get-vcp` can follow each other. **Every message starts from the same freshly started monitor**, so a "set" does not
  show in a "get" after it.
* `--msg` sends any bytes. The emulator is the place to find out what a message does.
* It works the same for the monitors with a file in `emulator-rs/data/ddc/`, which says where the firmware keeps its messages:

  ```sh
  $E ddc ktc.bin --get-vcp 0x10
  ```

  For a firmware without such a file, write one and give it with `--ddc-map FILE`.
