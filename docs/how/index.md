# How it was checked

The other pages say what is known. This section says how it was worked out and how far each kind of evidence goes.

There was no public documentation of this chip. The findings come from reading firmware files, running them in an
emulator, tests on one Dell UP2718Q, and comparison with the chip vendor's software for related chips. None of that
software is included here.

| Page | The question |
|---|---|
| [Reading the firmware](reading.md) | How do you make sense of over 4,000 functions without names, on a processor few tools know? |
| [How far to trust the emulator](emulator-trust.md) | The hardware is guessed. Which results depend on the guesses? |
| [Testing patches and the compiler](patch-testing.md) | What is a passed test worth? |
| [Faults during a write](write-faults.md) | What can go wrong while flash is written, and what guards against it? |
| [What did not work](what-did-not-work.md) | Which wrong turns were taken, and what should you do instead? |

Words such as *seen*, *emulator*, *code* and *inferred* are used as on [The chip](../chip/index.md#how-it-is-known).

Three habits that catch mistakes:

* **Look for a second, independent witness**: something that does not share the mistake, such as a meter, another tool or
  the stock code itself.
* **"Never seen in use" is not "unused".** It says how far the tests reached.
* **Go back after fixing a tool.** When a disassembler or an emulator is corrected, conclusions drawn with it have to be
  read again.
