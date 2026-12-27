# References

For learning the subjects on this site, or for research of your own. Everything here was free to read when it was added.

**Used** means that this project ran it, built on it or read it for its own work. Everything else is related work or background, and
nobody named here is connected with this project. A link says that a page is useful, not that all of it was checked.

No firmware file and no leaked or confidential document is linked. For firmware, [the makers' own pages](firmwares.md#the-makers-pages) are linked. One
project in the list, the Dough archive, also keeps the maker's update packages: it is linked for its work, and the files belong to the maker.

New to all of this? Start with [Learning from the start](#learning-from-the-start).

## People working on monitors

### Firmware and scalers

What the projects that change a firmware do, and what of it can be seen in the emulator: [Other people's work](other-work/index.md).

| Link | Good for |
|---|---|
| [dough-monitor-tools](https://github.com/niklas389/dough-monitor-tools) | **Used** to compare. Tools of a Dough monitor owner for the same chip family |
| [dough_es07d03_firmware](https://github.com/niklas389/dough_es07d03_firmware) | **Used** to compare. Notes and patches for the 4K Dough Spectrum One, tried on a real one by its author |
| [dough-monitor-firmware-archive](https://github.com/BruhChacho/dough-monitor-firmware-archive) | **Used** to compare. Part of a Dough firmware as assembly that can be edited and built again |
| [s718ql-firmware-patch](https://github.com/joshado/s718ql-firmware-patch) | **Used** to compare. Black instead of blue on the Dell S718QL projector, with notes on its six processors |
| [27GL850](https://github.com/theli-ua/27GL850) | **Used** to compare. Lets the LG 27GL850-B hear a computer on every input |
| [lg_display_manager](https://github.com/shinyquagsire23/lg_display_manager) | **Used**. How LG's monitors are controlled and updated over USB |
| [mstar-monitor-firmware-dumper](https://github.com/memues/mstar-monitor-firmware-dumper) | Reading the flash of an MStar monitor, without writing. Compared with the method here |
| [linux-chenxing: the ISP](http://linux-chenxing.org/isp/) | **Used**. How MStar chips let their flash be reached over two wires |
| [flashrom: in-system programming](https://www.flashrom.org/user_docs/in_system.html) | **Used**. What can go wrong when a flash chip is read or written while it sits on its board |
| [fwupd: Genesys hubs and scalers](https://fwupd.github.io/libfwupdplugin/genesys-README.html) | How Linux updates HP monitors with an older MStar scaler behind a USB hub |
| [fwupd: MediaTek scalers](https://fwupd.github.io/libfwupdplugin/mediatek-scaler-README.html) | How Linux updates some Dell monitors over the DisplayPort cable |
| [fwupd pull request 11513](https://github.com/fwupd/fwupd/pull/11513) | An open proposal that names the HP U28 4K HDR and its MST9U scaler |
| [A Monitor Darkly](https://av.tib.eu/media/32747) (video) | A talk from 2016: researchers take apart the menu processor of a Dell monitor. Another chip maker, the same way of working |

### Control messages and EDID

| Link | Good for |
|---|---|
| [ddcutil](https://www.ddcutil.com/) | **Used** as a reference. Reads and changes monitor settings on Linux |
| [ddcutil: list of control codes](https://www.ddcutil.com/vcpinfo_output/) | The standard codes and their meanings on one page. For what monitors here do with them: [Control codes](control-codes/index.md) |
| [ddcutil: references](https://www.ddcutil.com/bibliography/) | Which standard describes what, and where to find it |
| [ddcutil: notes on specific monitors](https://github.com/rockowitz/ddcutil/wiki/Notes-on-Specific-Monitors) | Faults of real monitors, by make and model |
| [Xiaomi Mi 34": menu gone after a control message](https://gist.github.com/supermar1010/3e81e3f23ce16c826e383edbf9442351) | A fault of a monitor with this chip family, followed into its firmware. The repair is for that model only |
| [monitor-firmware](https://github.com/franc1sc0sv/monitor-firmware) | **Used** to compare. A patch for the Samsung LC34G55T that corrects what it says about its input |
| [ddccontrol-db](https://github.com/ddccontrol/ddccontrol-db) | Which codes work on nearly 500 monitors and families |
| [MonitorControl](https://github.com/MonitorControl/MonitorControl) | Brightness and volume of outside monitors from a Mac |
| [EDID Decode](https://hverkuil.mijnweb.site/edid-decode/edid-decode.html) | Explains the description a monitor sends to a computer. Runs in the browser |

## Processors and tools

### The main processor: AEON, a relative of OpenRISC

| Link | Good for |
|---|---|
| [aeon-r2-architecture](https://github.com/xusheng6/aeon-r2-architecture) | **Used**: basis of the instruction table here. AEON R2 for Binary Ninja |
| [ghidra-aeon](https://github.com/shinyquagsire23/ghidra-aeon) | **Used**: basis of [the fork](https://github.com/JonathanNakandala/ghidra-aeon) this project reads firmware with |
| [ghidra-plugin-aeon](https://github.com/eb4x/ghidra-plugin-aeon) | **Used** in that fork. Another AEON module for Ghidra |
| [linux-chenxing: AEON R2](http://linux-chenxing.org/cpu/aeon-r2.html) | **Used**. A first look at how it differs from OpenRISC. The page itself says that its list is partly wrong |
| [OpenRISC architecture](https://openrisc.io/architecture) | The open design it descends from, with the full manual |

### The standby processor: 8051

What it does in a monitor, and how to start on it: [the standby processor](standby/index.md).

| Link | Good for |
|---|---|
| [Intel MCS-51](https://en.wikipedia.org/wiki/Intel_MCS-51) (Wikipedia) | What an 8051 is, and its unusual kinds of memory |
| [8051 instruction set](https://aeb.win.tue.nl/comp/8051/set8051.html) | Every instruction, with an explanation |
| [SDCC](https://sdcc.sourceforge.net/) | **Used**. Free C compiler for small processors such as this one |

### Reading and writing code

| Link | Good for |
|---|---|
| [Ghidra](https://github.com/NationalSecurityAgency/ghidra) | **Used**. Turns machine code back into something like C |
| [SLEIGH](https://ghidra.re/ghidra_docs/languages/html/sleigh.html) | How to teach Ghidra a new processor |
| [Writing an LLVM back end](https://llvm.org/docs/WritingAnLLVMBackend.html) | **Used**. The official guide behind [the compiler](tools/compiler.md) |
| [Tutorial: an LLVM back end for a small processor](https://jonathan2251.github.io/lbd/) | The same, step by step |
| [GCC's C tests](https://gcc.gnu.org/onlinedocs/gccint/C-Tests.html) | **Used**. The programs that [test the compiler](tools/compiler-tests.md) |
| [Decompilation wiki](https://decomp.wiki/) | Matching decompilation: writing C that compiles to exactly the original bytes, as done for old games |
| [Write a CHIP-8 emulator](https://multigesture.net/articles/how-to-write-an-emulator-chip-8-interpreter/) | The usual first emulator. A good step before reading [the one here](tools/emulator.md) |

### Compression, checksums and signatures

| Link | Good for |
|---|---|
| [How the zlib algorithm works](https://zlib.net/feldspar.html) | DEFLATE explained with examples. MStar's firmware parts are packed this way |
| [RFC 1951](https://www.rfc-editor.org/info/rfc1951/) | The exact DEFLATE format |
| [zlib](https://github.com/madler/zlib) | **Used**: basis of the compressor here |
| [A painless guide to CRC](https://zlib.net/crc_v3.txt) | How checksums are calculated, from the beginning |
| [Digital signatures](https://cryptobook.nakov.com/digital-signatures) | A free book chapter: RSA, ECDSA and others. For monitors: [Signature checking](signatures.md) |

## Displays and colour

### Panels, backlight and speed

| Link | Good for |
|---|---|
| [Liquid-crystal display](https://en.wikipedia.org/wiki/Liquid-crystal_display) (Wikipedia) | How the panel works |
| [Mini-LED backlights: a review](https://www.mdpi.com/2073-4352/14/11/922) | **Used**. An open paper on backlights with many zones, and their halos |
| [Deep controllable backlight dimming](https://arxiv.org/abs/2008.08352) | **Used**. A research method for choosing zone brightness |
| [How response time is measured](https://tftcentral.co.uk/articles/response_time) | Oscilloscope traces, overshoot, and why quoted numbers mislead |
| [Overdrive artefacts](https://blurbusters.com/faq/lcd-overdrive-artifacts/) | What too little and too much overdrive look like |
| [Variable refresh rate](https://en.wikipedia.org/wiki/Variable_refresh_rate) (Wikipedia) | FreeSync, G-Sync and the HDMI version |
| [G-SYNC 101](https://blurbusters.com/gsync/gsync101-input-lag-tests-and-settings/) | Careful delay measurements with different sync settings |

### HDR and colour

| Link | Good for |
|---|---|
| [Perceptual quantizer](https://en.wikipedia.org/wiki/Perceptual_quantizer) and [hybrid log-gamma](https://en.wikipedia.org/wiki/Hybrid_log%E2%80%93gamma) (Wikipedia) | The two HDR curves, PQ and HLG |
| [Mapping PQ to HLG](https://movielabs.com/ngvideo/MovieLabs_Mapping_PQ_to_HLG_v1.0.pdf) (PDF) | **Used**. One worked way from one curve to the other |
| [Gamma correction](https://en.wikipedia.org/wiki/Gamma_correction) (Wikipedia) | Why pixel values are not amounts of light |
| [CIE 1931 colour space](https://en.wikipedia.org/wiki/CIE_1931_color_space) (Wikipedia) | The x, y and Y that a colorimeter reports |
| [DCI-P3 and Display P3](https://en.wikipedia.org/wiki/DCI-P3) (Wikipedia) | The wide colour range most HDR monitors aim at |
| [What is ICtCp?](https://professional.dolby.com/siteassets/pdfs/ictcp_dolbywhitepaper_v071.pdf) (PDF) | The colour space behind the error measure ΔE ITP |
| [Chromatic adaptation](https://en.wikipedia.org/wiki/Chromatic_adaptation) (Wikipedia) | Why white looks white in different light |
| [3D lookup table](https://en.wikipedia.org/wiki/3D_lookup_table) (Wikipedia) | What the Dell's [colour table](dell-up2718q/colour-table.md) is |
| [Metamerism](https://en.wikipedia.org/wiki/Metamerism_(color)) (Wikipedia) | Why two whites can measure the same and look different |
| [Wide-gamut displays and colorimeters](https://www.argyllcms.com/doc/WideGamutColmters.html) | Why a colorimeter needs a correction for each kind of screen |

## Standards

| Link | Good for | Free? |
|---|---|---|
| [ITU-R BT.2100](https://www.itu.int/rec/R-REC-BT.2100) | HDR television: PQ, HLG and ICtCp | Yes |
| [ITU-R BT.2020](https://www.itu.int/rec/R-REC-BT.2020) | The wide colour range that HDR signals use | Yes |
| [ITU-R BT.2124](https://www.itu.int/rec/R-REC-BT.2124) | The colour error ΔE ITP | Yes |
| [ITU-R BT.2390](https://www.itu.int/pub/R-REP-BT.2390) | A readable report on why HDR is built as it is, and on tone mapping | Yes |
| [CIE data tables](https://cie.co.at/data-tables) | The standard observers as numbers | The data, yes. The CIE's standards themselves are sold |
| [VESA standards](https://vesa.org/vesa-standards/) | Control messages (DDC/CI, MCCS), EDID, DisplayID, DSC | Those on the public list. Newer DisplayPort versions are for members |
| [Adaptive-Sync display test](https://vesa.org/wp-content/uploads/2023/05/Adaptive-Sync-Display-CTS-r1.1.pdf) (PDF) | **Used**. How flicker, response and refresh are tested for the logo | Yes |
| [DisplayHDR criteria](https://displayhdr.org/performance-criteria/) | What the DisplayHDR logos ask for | Yes |

sRGB is an IEC standard, which is sold. The [Wikipedia page](https://en.wikipedia.org/wiki/SRGB) gives its formulas.

## Test patterns and tools

### Look at your monitor

| Link | Good for |
|---|---|
| [TestUFO](https://testufo.com/) | Motion blur, ghosting and refresh, in the browser |
| [TestUFO: local dimming](https://testufo.com/localdimming) | Seeing the halo of backlight zones |
| [Lagom LCD test](http://www.lagom.nl/lcd-test/) | Black level, gamma, sharpness and viewing angle, each with an explanation |
| [EIZO monitor test](https://www.eizo.be/monitor-test/) | Uniformity, defective pixels and gradients, in the browser |
| [SMPTE colour bars](https://en.wikipedia.org/wiki/SMPTE_color_bars) (Wikipedia) | What each part of the best known test picture is for |
| [Netflix Open Content](https://opencontent.netflix.com/) | Films, some in HDR, that you may use for tests (CC BY 4.0) |

### Measure and correct it

| Link | Good for |
|---|---|
| [ArgyllCMS](https://www.argyllcms.com/) | **Used**. Free programs that read colorimeters and build profiles |
| [DisplayCAL for Python 3](https://github.com/eoyilmaz/displaycal-py3) | The version of DisplayCAL that is still maintained. A window around ArgyllCMS |
| [OSRTT](https://github.com/andymanic/OSRTT) | An open-source device that measures response time |

The tools of this project: [Calibration tools](tools/calibration-tools.md).

## Learning from the start

| Link | You learn |
|---|---|
| [Nand to Tetris](https://www.nand2tetris.org/) | How a computer works, by building one from logic gates up to a game |
| [Compiler Explorer](https://godbolt.org/) | What machine code your C turns into, as you type |
| [OpenSecurityTraining2](https://p.ost2.fyi/) | Assembly, debuggers, firmware and reverse engineering. Free courses |
| [CS 6120: Advanced Compilers](https://www.cs.cornell.edu/courses/cs6120/2020fa/self-guided/) | How compilers improve code. A self-guided course from Cornell |
| [The Hitchhiker's Guide to Digital Colour](https://hg2dc.com/) | What the numbers in a pixel mean, as questions and answers |
| [Colour](https://www.colour-science.org/) | Colour calculations in Python, with examples to change |

On this site, begin with [the chip](chip/index.md), [how the firmware was read](how/reading.md) and the [glossary](glossary.md).
