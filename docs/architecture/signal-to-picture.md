# From cable to picture

What the monitor does between a computer being plugged in and its picture appearing, on the Dell UP2718Q: why a new signal
takes a moment, why HDR switches a little later, and what the messages on screen mean.

Read in the firmware, partly run in the [emulator](../tools/emulator.md); no step was timed on the monitor. The words for how a
thing is known are those of [The chip](../chip/index.md#how-it-is-known).

## The steps

The monitor never trusts a signal at once. It waits until the measurements hold still, then decides whether it can show them.

```mermaid
flowchart TD
    A["Computer reads the EDID<br/>and picks a mode"] --> B{{"Cable there?"}}
    B -- "no" --> N["Message, then dark"]
    B -- "yes" --> C["Measure the signal"]
    C --> D{{"Same for a<br/>number of checks?"}}
    D -- "not yet" --> C
    D -- "yes" --> E{{"Size and rate<br/>supported?"}}
    E -- "no" --> X["Not supported message"]
    E -- "yes" --> F["Set up the window<br/>and load picture tables"]
    F --> G["Picture"]
    G -- "signal changes" --> C
```

| Step | What happens | How it is known |
|---|---|---|
| EDID | The computer asks what the monitor can do and chooses a mode from the answer. The answer [depends on the monitor's settings](../chip/inputs.md#what-the-monitor-tells-the-computer) | Code |
| Cable there? | DisplayPort: a voltage on a pin is measured. HDMI: a pin is read | Code |
| Link (DisplayPort only) | Computer and monitor agree on speed and lanes. The picture's own clock is worked out from two numbers the computer sends | Code |
| Measure | Hardware counts the length of a line and the number of lines. Software looks at these on each pass of the main loop | Code |
| Hold still | The numbers must stay the same for some tens of checks in a row, more for HDMI than for DisplayPort | Code; the exact counts are inferred |
| Classify | Size, refresh rate, colour format and interlace are worked out and compared with what the monitor supports | Code, emulator |
| Set up | Which part of the frame to show, scaling, [sync method](../chip/latency.md#how-the-output-follows-the-input), colour tables, overdrive | Code, emulator |
| Picture | From here the hardware shows frames by itself. The software only watches | Inferred |

Each input keeps its own record of how far it got. With [two windows](../chip/windows.md) the steps run for both inputs.

## HDR comes on afterwards

The first picture may appear in SDR. The switch to HDR is a separate decision that needs **both** sides to agree.

```mermaid
stateDiagram-v2
    direction TB
    SDR --> HDR: Smart HDR on, one window, valid HDR information
    HDR --> SDR: information gone for more than 10 checks, or Smart HDR off
```

* **The monitor's side:** Smart HDR is on and there is only one window. Otherwise the firmware does not even ask (code).
* **The computer's side:** the signal carries valid HDR information, sent beside the picture (code, emulator).
* Leaving is slower than entering: the information must be missing for more than 10 checks in a row, so that a short gap does not make the
  picture jump (code).
* The switch loads other curves and tables and turns the backlight zones on. The two sets of stages are side by side under
  [Picture pipelines](../dell-up2718q/picture-pipelines.md#side-by-side).
* Turning Smart HDR on also changes the EDID. The computer has to read it again, so the monitor briefly acts as if it had been
  unplugged (code). That is why the screen goes black for a moment.

## When there is nothing to show

| What the monitor finds | What it does |
|---|---|
| Cable, but no signal | "No signal from your device" message |
| No cable | A different message |
| A signal it does not support | A message that says so |
| Nothing for about 4 minutes | The screen goes dark, and with Monitor Sleep on the monitor [goes to standby](../chip/power.md#with-no-signal) |

After a signal is lost there is a short grace time of about 2 seconds before a message appears (code). With automatic input selection on, the
other inputs are tried as well.

In standby the 8051 watches for a signal, but on DisplayPort it was not seen to wake for one:
[The standby processor](../standby/index.md).

## Watching it happen

The emulator can act as the computer and offer a signal of a chosen size, rate and HDR kind; the firmware then goes through these steps.
Start with [Emulator](../tools/emulator.md). No pixels are involved: [what that leaves out](../tools/emulator-coverage.md#around-the-chip).

## Not known

* Whether the picture stays black until the tables are loaded, and for how long.
* Which control-message engine belongs to which connector.
* How other monitors with this chip decide. The steps are probably alike, the numbers and messages not (inferred).
