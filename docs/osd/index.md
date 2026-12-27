# On-screen menus

How the menus of these monitors (the [OSD](../glossary.md)) work. Most of this is the **Dell UP2718Q**; what
[other monitors](#other-monitors) do is at the end. Which settings the Dell's menu has is under
[Selectable modes](../chip/modes.md); every row is on the [menu map](../dell-up2718q/menu-map.md).

* To change what a menu shows, go to [Changing a menu](changing.md).
* To see a menu without a monitor, go to [Menus on your computer](tools.md); how that works is under
  [Menu emulation](emulation.md).
* For icons and the start-up logo, go to [Pictures and the start-up logo](pictures.md).
* For letters, languages and adding a character, go to [Fonts and characters](fonts.md).
* To draw something of your own, such as a crosshair or a ruler, go to [Drawing on the screen](drawing.md), and to the
  [demos](demos.md) for code to start from.

Unless a line says **seen** (on the monitor), it was read in the firmware or run in the [emulator](../tools/emulator.md).

## From button to pixels

```mermaid
flowchart TD
    KEY["Button press<br/>arrives as a key code"]
    MAP["Key map of the focused window<br/>gives an action"]
    ACT["Handler: change a setting,<br/>move focus, show or hide windows"]
    TAB[("Menu tables<br/>windows, positions, colours, keys")]
    RES[("Text, fonts, pictures")]
    DRAW["Draw changed windows:<br/>fills, text, pictures, bars"]
    BUF["Picture buffer in memory"]
    PLANE["Graphics plane<br/>blended over the video"]
    PANEL["Panel"]

    KEY --> MAP --> ACT --> DRAW --> BUF --> PLANE --> PANEL
    TAB --> MAP
    TAB --> DRAW
    RES --> DRAW
```

## The Dell's menu

The drawing engine is a window toolkit that comes with the chip maker's software, slightly changed by Dell. The pages,
windows, colours, texts, pictures and the code behind each row are Dell's.

### Windows and tables

Everything on screen is a **window**: the menu box, a row, a label, a mark, a bar. Tables in the application say for each
one where it is, how it looks normally, focused and greyed, which keys it answers to and what draws it. Windows are
grouped into six pages, among them the main menu, message boxes and the logo. The main menu page alone has about 1,200.

A table says what exists. Code decides the rest: a row can be shown, greyed or left out, and the rows below a left-out row
move up. Values such as "75%" are filled in by code when the row is drawn.

### Buttons and navigation

The focused window's key map turns a key into an action, such as *move down*, *enter*, *back* or *raise the value*.

* From the plain picture, the first press shows a bar of shortcut buttons; the next opens the main menu. Up and Down from
  the plain picture open shortcut pop-ups instead.
* Down and Up go round the rows. Entering a row opens its list of values, or a slider.
* The menu closes by itself when no key is pressed for the time set under Timer.

Which physical button is Up and which is Down is inferred.

### Drawing

The menu has its own **graphics plane**, a layer of 3840 x 2160 pixels in 16-bit colour, shown 1:1 over the video. The
chip's 2D engine fills rectangles, copies pictures and draws text into a hidden buffer, and the firmware copies the changed
rectangles to the screen.

The engine and the layer in detail, and what else they could show: [Drawing on the screen](drawing.md).

* **See-through:** one dark colour is treated as transparent (inferred). The **Transparency** setting fades the whole plane.
* **Position:** the main menu sits at the bottom right, confirmation boxes in the middle. The menu turns with the monitor.
* **Colours** of backgrounds, highlight and text are values in the application's tables.

### Text and pictures

| What | How it is stored |
|---|---|
| Text | One [partition](../glossary.md) with numbered texts in eight languages (English, Spanish, French, German, Portuguese, Russian, Chinese, Japanese). A language can say "same as that one" |
| Fonts | Separate partitions of 32 x 32 [glyphs](../glossary.md) with four shades of smoothing. Chinese uses its own font set |
| Pictures | One partition of 169 icons and other pictures, used by number ([formats](pictures.md)) |

The fonts hold only the characters the menu texts need, and the stock texts use a few that are missing.

## Other monitors

Not every monitor with this chip draws its menu like the Dell. Two ways are known:

| Way | Monitors |
|---|---|
| **Drawn pictures**: boxes, text and icons painted into memory and shown as a layer | Dell UP2718Q and UP3218K, Samsung Odyssey G5, probably LG 28MQ780 |
| **Character cells**: a grid of small shapes held in the chip | KTC M27P20P, Cooler Master GP27U, Dough Spectrum One |
| Not worked out | HP U28, Dell S718QL, LG 27GP950 and 27GL850 |

How each works, what is easy and hard to change, how to recognise it in a file, and how it is known:
[How different monitors make their menus](approaches.md).
