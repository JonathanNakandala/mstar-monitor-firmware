// Shows a running frame number, as black and white squares, on the Mac's own screen and on the Dell, to be filmed by a
// phone at 240 frames per second. lag_read.py reads the film. Opens no link to the monitor: it only draws a picture.
//
//   swiftc -O lag_clock.swift -o lag_clock && ./lag_clock LOG.csv [--monitor NAME] [--only-builtin] [--seconds N] [--help]
//
// NAME: part of the monitor's name as macOS shows it, UP2718Q if not given. The log and the caption call it "dell".
//
// Keys: L changes the label (LOW LATENCY OFF / ON), Esc quits. The log has, for every frame drawn: screen, number, label,
// the time it was meant for and the time macOS says it was shown.
import AppKit
import Metal
import QuartzCore

let columns = 6, rows = 3  // 16 bits of Gray code, then one square always white and one always black
let shader = """
#include <metal_stdlib>
using namespace metal;
struct Quad { float4 rect; float4 grey; };
struct Out { float4 at [[position]]; float grey; };
vertex Out corner(uint v [[vertex_id]], uint i [[instance_id]], constant Quad *q [[buffer(0)]]) {
    float2 p = float2(v & 1, v >> 1);
    return { float4(q[i].rect.xy + p * q[i].rect.zw, 0, 1), q[i].grey.x };
}
fragment float4 fill(Out in [[stage_in]]) { return float4(in.grey, in.grey, in.grey, 1); }
"""

struct Quad { var rect: SIMD4<Float>; var grey: SIMD4<Float> }

final class Log {
    private var lines = ["screen,frame,label,target,shown"]
    private let lock = NSLock()
    func add(_ line: String) { lock.lock(); lines.append(line); lock.unlock() }
    func write(to path: String) throws {
        lock.lock(); defer { lock.unlock() }
        try (lines.joined(separator: "\n") + "\n").write(toFile: path, atomically: true, encoding: .utf8)
    }
}

final class Clock: NSView {
    let name: String, log: Log
    let metal = CAMetalLayer()
    let queue: MTLCommandQueue, pipeline: MTLRenderPipelineState
    let caption = NSTextField(labelWithString: "")
    var frameNumber = 0, link: CADisplayLink?
    static var on = false

    init(frame: NSRect, scale: CGFloat, name: String, log: Log, device: MTLDevice) throws {
        self.name = name; self.log = log
        queue = device.makeCommandQueue()!
        let library = try device.makeLibrary(source: shader, options: nil)
        let d = MTLRenderPipelineDescriptor()
        d.vertexFunction = library.makeFunction(name: "corner")
        d.fragmentFunction = library.makeFunction(name: "fill")
        d.colorAttachments[0].pixelFormat = .bgra8Unorm
        pipeline = try device.makeRenderPipelineState(descriptor: d)
        super.init(frame: frame)
        wantsLayer = true
        layer!.backgroundColor = NSColor.black.cgColor
        metal.device = device
        metal.pixelFormat = .bgra8Unorm
        metal.maximumDrawableCount = 3
        metal.contentsScale = scale
        // The same share of each screen, in the middle, so that both are drawn at the same point of the scan.
        metal.frame = CGRect(x: frame.width * 0.1, y: frame.height * 0.3, width: frame.width * 0.8, height: frame.height * 0.4)
        metal.drawableSize = CGSize(width: metal.frame.width * scale, height: metal.frame.height * scale)
        layer!.addSublayer(metal)
        caption.font = .boldSystemFont(ofSize: frame.height / 18)
        caption.textColor = .white
        caption.alignment = .center
        caption.frame = NSRect(x: 0, y: frame.height * 0.82, width: frame.width, height: frame.height / 12)
        addSubview(caption)
        relabel()
    }
    required init?(coder: NSCoder) { fatalError() }
    override var acceptsFirstResponder: Bool { true }

    func relabel() { caption.stringValue = "\(name.uppercased())   LOW LATENCY \(Clock.on ? "ON" : "OFF")" }

    func start() {
        link = displayLink(target: self, selector: #selector(draw(link:)))
        link!.add(to: .main, forMode: .common)
    }

    @objc func draw(link: CADisplayLink) {
        guard let drawable = metal.nextDrawable(), let buffer = queue.makeCommandBuffer() else { return }
        // Counted only when really drawn: from one frame to the next exactly one square changes.
        let n = frameNumber & 0xFFFF, gray = n ^ (n >> 1)
        frameNumber += 1
        var quads: [Quad] = []
        let w = 2 / Float(columns), h = 2 / Float(rows)
        for i in 0..<(columns * rows) {
            let white = i < 16 ? (gray >> i) & 1 == 1 : i == 16
            let x = -1 + Float(i % columns) * w, y = 1 - Float(i / columns + 1) * h
            quads.append(Quad(rect: [x + w * 0.04, y + h * 0.04, w * 0.92, h * 0.92], grey: [white ? 1 : 0, 0, 0, 0]))
        }
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = drawable.texture
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].storeAction = .store
        pass.colorAttachments[0].clearColor = MTLClearColor(red: 0.2, green: 0.2, blue: 0.2, alpha: 1)
        let e = buffer.makeRenderCommandEncoder(descriptor: pass)!
        e.setRenderPipelineState(pipeline)
        e.setVertexBytes(quads, length: MemoryLayout<Quad>.stride * quads.count, index: 0)
        e.drawPrimitives(type: .triangleStrip, vertexStart: 0, vertexCount: 4, instanceCount: quads.count)
        e.endEncoding()
        let row = "\(name),\(n),\(Clock.on ? "on" : "off"),\(link.targetTimestamp)", log = log
        drawable.addPresentedHandler { log.add("\(row),\($0.presentedTime)") }
        buffer.present(drawable)
        buffer.commit()
    }
}

final class Window: NSWindow { override var canBecomeKey: Bool { true } }

let usage = """
usage: lag_clock LOG.csv [--monitor NAME] [--only-builtin] [--seconds N] [--help]
  --monitor NAME   part of the monitor's name as macOS shows it (default UP2718Q)
  --only-builtin   draw on the Mac's own screen only, to try the clock; lag_read.py cannot read such a log
  --seconds N      stop and save the log after N seconds; without it, Esc stops the clock
  --help           print this and exit
"""
func refuse(_ why: String) -> Never {
    FileHandle.standardError.write(Data("lag_clock: \(why)\n\(usage)\n".utf8))
    exit(2)
}

// All arguments are checked here, before any window is opened.
var onlyBuiltin = false
var seconds: Double?
var monitor = "UP2718Q"
var paths: [String] = []
var arguments = CommandLine.arguments.dropFirst()
while let argument = arguments.popFirst() {
    func value() -> String {
        guard let v = arguments.popFirst(), !v.isEmpty, !v.hasPrefix("--") else { refuse("\(argument) needs a value") }
        return v
    }
    switch argument {
    case "--help": print(usage); exit(0)
    case "--only-builtin": onlyBuiltin = true
    case "--monitor": monitor = value()
    case "--seconds":
        let text = value()
        guard let n = Double(text), n.isFinite, n > 0 else { refuse("--seconds needs a number above zero, not '\(text)'") }
        seconds = n
    default:
        if argument.hasPrefix("-") { refuse("unknown option '\(argument)'") }
        paths.append(argument)
    }
}
guard let path = paths.first else { refuse("no log file named") }
if paths.count > 1 { refuse("unexpected argument '\(paths[1])'") }

func id(_ s: NSScreen) -> CGDirectDisplayID {
    s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as! CGDirectDisplayID
}
let app = NSApplication.shared
app.setActivationPolicy(.regular)
var wanted: [(String, NSScreen)] = []
if let s = NSScreen.screens.first(where: { CGDisplayIsBuiltin(id($0)) != 0 }) { wanted.append(("mac", s)) }
if !onlyBuiltin, let s = NSScreen.screens.first(where: { $0.localizedName.contains(monitor) }) { wanted.append(("dell", s)) }
guard wanted.count == (onlyBuiltin ? 1 : 2) else {
    print("Screens found: \(NSScreen.screens.map(\.localizedName)). Needed: the Mac's own (lid open) and \(monitor), extended, not mirrored.")
    exit(1)
}
let log = Log()
let device = MTLCreateSystemDefaultDevice()!
var clocks: [Clock] = [], windows: [Window] = []
for (name, screen) in wanted {
    if let mode = CGDisplayCopyDisplayMode(id(screen)) {
        print("\(name): \(screen.localizedName), \(mode.pixelWidth) x \(mode.pixelHeight), \(mode.refreshRate) Hz")
    }
    let window = Window(contentRect: screen.frame, styleMask: .borderless, backing: .buffered, defer: false)
    window.level = .screenSaver
    window.backgroundColor = .black
    window.setFrame(screen.frame, display: false)
    let clock = try Clock(frame: NSRect(origin: .zero, size: screen.frame.size), scale: screen.backingScaleFactor,
                          name: name, log: log, device: device)
    window.contentView = clock
    window.makeKeyAndOrderFront(nil)
    windows.append(window); clocks.append(clock)
}
func finish() {
    clocks.forEach { $0.link?.invalidate() }
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
        do { try log.write(to: path); print("log: \(path)"); exit(0) } catch { print("log not written: \(error)"); exit(1) }
    }
}
NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
    if event.keyCode == 53 { finish() }
    if event.charactersIgnoringModifiers?.lowercased() == "l" { Clock.on.toggle(); clocks.forEach { $0.relabel() } }
    return nil
}
app.activate(ignoringOtherApps: true)
NSCursor.hide()
clocks.forEach { $0.start() }
if let seconds { DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { finish() } }
app.run()
