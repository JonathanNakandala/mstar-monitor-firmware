# Messages and refusals

Some `mstarfw` messages look like faults. Most are the tool refusing on purpose, or saying how far it looked.

## Held back and protected

| You see | It means | What to do |
|---|---|---|
| `held-back`, `not inflated` (`check`) | This partition is one that is never opened. Its checksum was computed, its contents are untested | Nothing is wrong |
| `not a listed file` (`triage`), `not a listed image` (`rawstrings`, `classify`) | The project has no record of this exact file. It was read, except the places below | Nothing is wrong. See [files not listed](inspecting.md#files-the-project-has-not-listed) |
| `protected, not opened` | The partition's id is one that holds, or may hold, keys or secure firmware | There is no option to open it |
| `left out by mstarfw: copy protection` or `precaution` | This area was not read. `precaution` means that it may be something else | See [what is left out](inspecting.md#what-is-left-out-and-how-you-see-it) |
| `... left out and not searched, so it may still be in the file` | Nothing was found in what was searched | It is not proof that the file does not have it |
| `no partition table found, so nothing says which parts` | `rawstrings` reads nothing from a file without a partition table | `identify` and `triage` say what the file is |
| `menu pictures (read only)`, `menu texts (read only)` | In this listed file `0817` and `0827` can be read. Changing them is refused | See [what is left out](inspecting.md#what-is-left-out-and-how-you-see-it) |
| `length from its own header` | The partition table gives no length for this partition. The message says whether the checksum confirms the one that was used | If it says `not certain`, do not rely on the end of it |
| `calls into left-out areas are not listed, and not counted` (`code`) | The compiled module is older than the command | Build it with the command in the message. All else works |
| `partition 0109 is opaque and never replaced` | This partition holds protected firmware | There is no option to override it |
| `refused:protected-domain` | A change touches a protected area, or the tool cannot tell where those areas are in your original | Change something else. For HDCP and keys there is no override |
| `unplaced: the base image is not listed` | The original you gave matches no listed file or layout | Compare against a listed original. Otherwise nothing can be approved |

## Checking before a write

| You see | It means | What to do |
|---|---|---|
| `for the emulator only, never flash` | The file was changed, and the project can write only the Dell UP2718Q. The note is in the output, in `--json` (`emulator_only`) and in the manifest, not in the file | Look at it in the [emulator](emulator.md) |
| `There is no flash plan for ...` (`flash-plan`) | The plan's sectors, routes and times are those of the Dell UP2718Q | Nothing: other monitors are not written |
| `CRC-32 of the whole file` (`check`, `list`) | Some files (Dell UP3218K) end with a checksum of everything before it. Not a signature. Who checks it is not known | If it is stale, `fixcrc FILE --out NEW` corrects it |
| `has the address ... but no length` (`check`) | A row of the partition table is damaged. Some older `build run` output for the UP3218K has this | Build the file again from the original |
| `result: NO-GO` (`preflight`) | At least one check failed. The `FAIL` lines say which | Do not flash the file |
| `result: GO` (`GO (offline)` with `--target usb`) | The file passed the checks a computer can make | It is not a promise that writing it is safe. Read [Making flashing safe](../recovery.md) |
| `SKIP ... needs --reference` | Some checks compare with the original, and you gave none | Add `--reference ORIGINAL` |
| `result: warnings` (`check`, exit 1) | Nothing failed, but read the `WARN` lines | A stale trailer CRC is one example |
| `result: FAILURES` (`check`, exit 2) | A checksum, size or layout is wrong | The file is damaged, cut short, or changed without updating its checksums |

## Signatures

| You see | It means | What to do |
|---|---|---|
| `possible-signature` or `signature-family` | A signature seems to follow the image | Reading is unaffected. A changed copy will not pass the check that reads it |
| `has a 264-character hex string ... may be a signature` | `replace` will not edit such an image unasked | `--acknowledge-possible-signature` builds the file anyway. The signature stays as it was, and so is wrong |

Nothing here signs a file or bypasses a signature. See [Signatures](../safety.md#signatures).

## Not recognised

| You see | It means | What to do |
|---|---|---|
| `"kind": "unknown"` (`identify`) | Not recognised. It does **not** prove the file is not for an MStar chip | Follow the `hint`: `check` for damage, `triage` for a package |
| `partition table magic ... not found` | No MStar partition table in the file | [Inspect the file](inspecting.md) |
| `not an MStar image` (exit 3) | The command needs an image and this is something else | Same |
| `encrypted member ... was not read` | A ZIP member needs a password | The tool never asks for one. Unpack it yourself if you have it |
| `is a Git LFS pointer, not firmware` | Git downloaded a small placeholder instead of the file | `git lfs pull` |

## Something is missing on your computer

| You see | It means | What to do |
|---|---|---|
| `emu binary not found` | The [emulator](emulator.md) is not built | [Build it](../setup.md#required), or set `EMU_BIN` |
| `firmware for tests: not here` (`doctor`) | Some of the project's own tests use firmware files that you do not have | Nothing: those tests are skipped |
| `UP2718Q-full-1.bin is missing: a full dump of your own Dell UP2718Q` | Building the loader, the manager or the custom menu starts from your own monitor's flash. Dell's update file is not enough | [Make a full dump](../firmware-files.md#making-a-full-dump-dell-up2718q-only) |
| `Ghidra: not here` (`doctor`) | Ghidra is not installed | Only the `ghidra` commands need it |

`poetry run mstarfw doctor` lists what is installed and what is not.
