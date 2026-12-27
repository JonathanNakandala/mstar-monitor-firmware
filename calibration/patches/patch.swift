// Shows one uniform patch, centred on black, covering a whole screen. Commands on stdin:
//   show R G B PERCENT   signal values in the layer's encoding, PERCENT of the screen area
//   second R G B PERCENT CX CY   a second patch (series e7), same encoding, PERCENT of the screen area,
//                                centre at fractions CX, CY of the width and height from the top
//                                left; the first patch stays; `second off` removes it
//   black | info | quit      (black clears both patches)
// Modes: pq (BT.2020 PQ, 10-bit), linear (extended linear BT.2020, 1.0 = SDR white),
// sdr (no colour space override, ordinary 8-bit-style code values),
// sdr10 (no colour space, so no colour matching; 10-bit surface; the display's video LUT is set
// linear while this process runs). macOS restores the LUT when the process exits.
// Blanks itself if no command arrives for 20 s, and exits when stdin closes.
import AppKit
import Metal
import QuartzCore

let args = CommandLine.arguments
let mode = args.count > 1 ? args[1] : "pq"
let screenName = args.count > 2 ? args[2] : "UP2718Q"

let shader = """
#include <metal_stdlib>
using namespace metal;
vertex float4 v(uint i [[vertex_id]]) {
    float2 p = float2((i << 1) & 2, i & 2);
    return float4(p * 2.0 - 1.0, 0.0, 1.0);
}
fragment float4 f(constant float4 &c [[buffer(0)]]) { return c; }
"""

func say(_ s: String) { print(s); fflush(stdout) }
func fail(_ s: String) -> Never { say("error \(s)"); exit(1) }

let app = NSApplication.shared
app.setActivationPolicy(.accessory)

guard let screen = NSScreen.screens.first(where: { $0.localizedName.contains(screenName) }) else {
    fail("no screen matching \(screenName)")
}
guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else {
    fail("no Metal device")
}

let layer = CAMetalLayer()
layer.device = device
layer.isOpaque = true
layer.framebufferOnly = true
switch mode {
case "pq":
    layer.pixelFormat = .bgr10a2Unorm
    layer.colorspace = CGColorSpace(name: CGColorSpace.itur_2100_PQ)
    layer.wantsExtendedDynamicRangeContent = true
case "linear":
    layer.pixelFormat = .rgba16Float
    layer.colorspace = CGColorSpace(name: CGColorSpace.extendedLinearITUR_2020)
    layer.wantsExtendedDynamicRangeContent = true
case "sdr":
    layer.pixelFormat = .bgra8Unorm
    layer.colorspace = nil  // unset, the values were converted from sRGB to the display
case "sdr10":
    layer.pixelFormat = .bgr10a2Unorm
    layer.colorspace = nil
default:
    fail("unknown mode \(mode)")
}

let window = NSWindow(contentRect: screen.frame, styleMask: .borderless,
                      backing: .buffered, defer: false)
window.setFrame(screen.frame, display: false)
window.level = .screenSaver
window.collectionBehavior = [.canJoinAllSpaces, .stationary]
window.backgroundColor = .black
let view = NSView(frame: NSRect(origin: .zero, size: screen.frame.size))
view.layer = layer
view.wantsLayer = true
window.contentView = view
layer.contentsScale = screen.backingScaleFactor
let pixels = CGSize(width: screen.frame.width * screen.backingScaleFactor,
                    height: screen.frame.height * screen.backingScaleFactor)
layer.drawableSize = pixels
window.orderFrontRegardless()

let library = try! device.makeLibrary(source: shader, options: nil)
let desc = MTLRenderPipelineDescriptor()
desc.vertexFunction = library.makeFunction(name: "v")
desc.fragmentFunction = library.makeFunction(name: "f")
desc.colorAttachments[0].pixelFormat = layer.pixelFormat
let pipeline = try! device.makeRenderPipelineState(descriptor: desc)

// Linear video LUT for SDR measurements (Argyll's dispread -k does the same for its patches).
guard let displayID = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")]
    as? CGDirectDisplayID else { fail("no display id") }
if mode == "sdr10" {
    if CGSetDisplayTransferByFormula(displayID, 0, 1, 1, 0, 1, 1, 0, 1, 1) != .success {
        fail("cannot set a linear video LUT")
    }
    atexit { CGDisplayRestoreColorSyncSettings() }
}

// Largest departure of the video LUT from a straight line, or -1 if it cannot be read.
func lutDeviation() -> Double {
    var r = [CGGammaValue](repeating: 0, count: 1024)
    var g = r, b = r
    var n: UInt32 = 0
    if CGGetDisplayTransferByTable(displayID, 1024, &r, &g, &b, &n) != .success || n < 2 {
        return -1
    }
    var worst = 0.0
    for i in 0..<Int(n) {
        let x = Double(i) / Double(n - 1)
        for v in [r[i], g[i], b[i]] { worst = max(worst, abs(Double(v) - x)) }
    }
    return worst
}

var colour = SIMD4<Float>(0, 0, 0, 1)
var percent = 0.0
var colour2 = SIMD4<Float>(0, 0, 0, 1)
var percent2 = 0.0
var centre2 = (x: 0.5, y: 0.5)
var lastCommand = Date()

func patchRect() -> MTLScissorRect {
    let s = (percent / 100).squareRoot()
    let w = Int((Double(pixels.width) * s).rounded())
    let h = Int((Double(pixels.height) * s).rounded())
    return MTLScissorRect(x: (Int(pixels.width) - w) / 2, y: (Int(pixels.height) - h) / 2,
                          width: w, height: h)
}

// The second patch, clipped to the surface (the scissor rectangle must lie inside it).
func secondRect() -> MTLScissorRect {
    let s = (percent2 / 100).squareRoot()
    let w = Int((Double(pixels.width) * s).rounded())
    let h = Int((Double(pixels.height) * s).rounded())
    let x = min(max(Int((Double(pixels.width) * centre2.x).rounded()) - w / 2, 0),
                Int(pixels.width) - w)
    let y = min(max(Int((Double(pixels.height) * centre2.y).rounded()) - h / 2, 0),
                Int(pixels.height) - h)
    return MTLScissorRect(x: x, y: y, width: w, height: h)
}

func render() {
    guard let drawable = layer.nextDrawable(), let buffer = queue.makeCommandBuffer() else { return }
    let pass = MTLRenderPassDescriptor()
    pass.colorAttachments[0].texture = drawable.texture
    pass.colorAttachments[0].loadAction = .clear
    pass.colorAttachments[0].clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 1)
    pass.colorAttachments[0].storeAction = .store
    let encoder = buffer.makeRenderCommandEncoder(descriptor: pass)!
    if percent > 0 {
        encoder.setRenderPipelineState(pipeline)
        encoder.setScissorRect(patchRect())
        var c = colour
        encoder.setFragmentBytes(&c, length: MemoryLayout<SIMD4<Float>>.size, index: 0)
        encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
    }
    if percent2 > 0 {
        encoder.setRenderPipelineState(pipeline)
        encoder.setScissorRect(secondRect())
        var c = colour2
        encoder.setFragmentBytes(&c, length: MemoryLayout<SIMD4<Float>>.size, index: 0)
        encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
    }
    encoder.endEncoding()
    buffer.present(drawable)
    buffer.commit()
    buffer.waitUntilCompleted()
}

func status() -> String {
    let r = percent > 0 ? patchRect() : MTLScissorRect(x: 0, y: 0, width: 0, height: 0)
    let r2 = percent2 > 0 ? secondRect() : MTLScissorRect(x: 0, y: 0, width: 0, height: 0)
    return String(format: "ok headroom=%.3f potential=%.3f rect=%dx%d lut=%.5f rect2=%dx%d@%d,%d",
                  screen.maximumExtendedDynamicRangeColorComponentValue,
                  screen.maximumPotentialExtendedDynamicRangeColorComponentValue,
                  r.width, r.height, lutDeviation(), r2.width, r2.height, r2.x, r2.y)
}

func handle(_ line: String) {
    let parts = line.split(separator: " ")
    lastCommand = Date()
    switch parts.first {
    case "show":
        let v = parts.dropFirst().compactMap { Double($0) }
        guard v.count == 4, v[3] > 0, v[3] <= 100 else { say("error bad show"); return }
        colour = SIMD4<Float>(Float(v[0]), Float(v[1]), Float(v[2]), 1)
        percent = v[3]
    case "second":
        if parts.count == 2 && parts[1] == "off" {
            percent2 = 0
        } else {
            let v = parts.dropFirst().compactMap { Double($0) }
            guard v.count == 6, v[3] > 0, v[3] <= 100, (0...1).contains(v[4]),
                  (0...1).contains(v[5]) else { say("error bad second"); return }
            colour2 = SIMD4<Float>(Float(v[0]), Float(v[1]), Float(v[2]), 1)
            percent2 = v[3]
            centre2 = (x: v[4], y: v[5])
        }
    case "black":
        percent = 0
        percent2 = 0
    case "info":
        break
    case "quit":
        exit(0)
    default:
        say("error unknown command"); return
    }
    render()
    say(status())
}

Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { _ in
    if (percent > 0 || percent2 > 0) && Date().timeIntervalSince(lastCommand) > 20 {
        percent = 0
        percent2 = 0
    }
    render()
}

Thread.detachNewThread {
    while let line = readLine() {
        DispatchQueue.main.sync { handle(line) }
    }
    exit(0)
}

DispatchQueue.main.async {
    render()
    say("ready screen=\(screen.localizedName) pixels=\(Int(pixels.width))x\(Int(pixels.height)) mode=\(mode)")
}
app.run()
