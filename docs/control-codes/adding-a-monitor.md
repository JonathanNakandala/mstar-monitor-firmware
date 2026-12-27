# Adding a monitor's control codes

One small file per monitor holds the facts. A script checks it and writes the page. You need no programming.

## 1. Get the list

Any of these is a start. The first two send nothing to a monitor.

| From | How | What you learn |
|---|---|---|
| A firmware file | `poetry run mstarfw matrix --only vcp FILE` | The codes the monitor advertises |
| A firmware file | `poetry run mstarfw ddc list FILE` | The maker's factory messages, for the families the tool knows. **This is a list of things not to send** |
| Your monitor, on Linux | `ddcutil capabilities`, then `ddcutil getvcp 10` | Its own list, and single values |
| The [emulator](../tools/emulator.md) | `emu ddc FILE --get-vcp 0x10`, one `--get-vcp` for each code | Which codes really answer. Needs a [map file](../start-with-your-monitor.md#4-try-control-messages) for the monitor |

To see the full list with its values, unpack the file and look for the text that begins with `prot(monitor)`:

```text
poetry run mstarfw unpack FILE unpacked/
strings -n 20 unpacked/application.bin | grep 'prot(monitor)'
```

`ddc list` stops with an error when it cannot tell the family. It is then not a sign that the monitor has no such messages.

**On a real monitor, ask for one code at a time**, beginning with `10`. Asking for the list itself has been reported by others to
upset one model; if the monitor stops answering, unplug it from the mains for a moment. Do not use a program's "scan everything"
option.

## 2. Fill in the file

1. Copy `docs/control-codes/data/_template.toml` to `docs/control-codes/data/MODEL.toml`.
2. Put the `cmds( )` and `vcp( )` parts of the list in `commands` and `vcp`.
3. Give every code one `[[code]]` entry, in order. The usual names are in `_names.toml`; the maker's own codes need a `name`, or
   `"Not known"`.
4. Say honestly how you know: `monitor` only for what you saw happen, `emulator`, `code`, or `unknown`. A row full of `unknown` is
   useful.
5. Write down side effects, and mark harmful codes with `danger`.
6. Say in `sources` where it comes from and what you did not check.

Leave out: serial numbers, anything read from your unit's settings memory, and complete harmful messages.

A whole entry looks like this:

```toml
[[code]]
code = "DC"
read = "monitor"
set = "monitor"
effect = "Reads 0 in every other preset"
[code.meaning]
"00" = "Standard"
"03" = "Movie"
"05" = "Game"
```

## 3. Make the page

```text
poetry run python scripts/gen_control_codes.py
poetry run pytest -q tests/test_control_codes.py
```

The script writes `docs/control-codes/monitors/MODEL.md`, the tables on the [first page](index.md) and the picture of all codes there. Add the new page to `nav` in
`mkdocs.yml`. The script stops and names the entry when

* a key or a word is not one it knows, or a code is missing, double or out of order;
* a code the monitor advertises has no entry;
* a code marked `do-not-send` has no explanation;
* a text contains something that looks like a ready-made message.

The test fails when a page and its data file differ. So change the data, never the page.

## Do not copy from another monitor

Two monitors with the same chip can give the same number different meanings. Factory messages are the worst case: a harmless one on a
Dell may erase flash on a KTC. Fill in only what was checked for this model.
