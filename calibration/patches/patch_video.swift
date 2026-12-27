// patch.swift's patches through Apple's video path instead of Metal: an AVSampleBufferDisplayLayer
// fed 10-bit 4:4:4 Y'CbCr (BT.2020, PQ, video range), as a decoded HDR10 film would be.
// A second drawing method for compare_sources.py; nothing uses it unless asked.
//
// Same command line (patch_video pq [screen name]) and stdin commands: show R G B PERCENT | black |
// info | quit, with R G B as PQ signal 0..1. `second` is not supported. Mode pq only. Y'CbCr rounding
// puts each channel within about one 10-bit code of the request. macOS may apply its own tone
// mapping on this path. Blanks itself after 20 s without a command, exits when stdin closes.
import AppKit
import AVFoundation
import CoreMedia
import CoreVideo

let args = CommandLine.arguments
let mode = args.count > 1 ? args[1] : "pq"
let screenName = args.count > 2 ? args[2] : "UP2718Q"

func say(_ s: String) { print(s); fflush(stdout) }
func fail(_ s: String) -> Never { say("error \(s)"); exit(1) }

guard mode == "pq" else { fail("only mode pq") }

let app = NSApplication.shared
app.setActivationPolicy(.accessory)

guard let screen = NSScreen.screens.first(where: { $0.localizedName.contains(screenName) }) else {
    fail("no screen matching \(screenName)")
}
let width = Int((screen.frame.width * screen.backingScaleFactor).rounded())
let height = Int((screen.frame.height * screen.backingScaleFactor).rounded())

let layer = AVSampleBufferDisplayLayer()
layer.videoGravity = .resize
layer.isOpaque = true
if #available(macOS 26.0, *) {
    layer.preferredDynamicRange = .high
} else {
    layer.wantsExtendedDynamicRangeContent = true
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
window.orderFrontRegardless()

// BT.2020 non-constant luminance, 10-bit video range, stored in the top bits of 16.
func ycbcr(_ r: Double, _ g: Double, _ b: Double) -> (UInt16, UInt16, UInt16) {
    let y = 0.2627 * r + 0.6780 * g + 0.0593 * b
    let cb = (b - y) / 1.8814
    let cr = (r - y) / 1.4746
    return (UInt16((64 + 876 * y).rounded()) << 6, UInt16((512 + 896 * cb).rounded()) << 6,
            UInt16((512 + 896 * cr).rounded()) << 6)
}

var colour = (0.0, 0.0, 0.0)
var percent = 0.0
var lastCommand = Date()

func patchSize() -> (Int, Int) {
    let s = (percent / 100).squareRoot()
    return (Int((Double(width) * s).rounded()), Int((Double(height) * s).rounded()))
}

func render() {
    let attributes = [kCVPixelBufferIOSurfacePropertiesKey as String: [:] as [String: Any]]
    var made: CVPixelBuffer?
    CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_444YpCbCr10BiPlanarVideoRange,
                        attributes as CFDictionary, &made)
    guard let buffer = made else { fail("no pixel buffer") }
    let tags: [(CFString, CFString)] = [
        (kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_2020),
        (kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_SMPTE_ST_2084_PQ),
        (kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_2020)]
    for (key, value) in tags { CVBufferSetAttachment(buffer, key, value, .shouldPropagate) }

    let (w, h) = patchSize()
    let left = (width - w) / 2, top = (height - h) / 2
    let lit = ycbcr(colour.0, colour.1, colour.2), dark = ycbcr(0, 0, 0)
    CVPixelBufferLockBaseAddress(buffer, [])
    for plane in 0..<2 {
        let base = CVPixelBufferGetBaseAddressOfPlane(buffer, plane)!
        let stride = CVPixelBufferGetBytesPerRowOfPlane(buffer, plane)
        for row in 0..<height {
            let line = base.advanced(by: row * stride).assumingMemoryBound(to: UInt16.self)
            let inRow = percent > 0 && row >= top && row < top + h
            if plane == 0 {
                line.update(repeating: dark.0, count: width)
                if inRow { (line + left).update(repeating: lit.0, count: w) }
            } else {
                for x in 0..<width {
                    let c = inRow && x >= left && x < left + w ? lit : dark
                    line[2 * x] = c.1
                    line[2 * x + 1] = c.2
                }
            }
        }
    }
    CVPixelBufferUnlockBaseAddress(buffer, [])

    var format: CMVideoFormatDescription?
    CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: buffer,
                                                 formatDescriptionOut: &format)
    var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: .zero,
                                    decodeTimeStamp: .invalid)
    var sample: CMSampleBuffer?
    CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: buffer,
                                             formatDescription: format!, sampleTiming: &timing,
                                             sampleBufferOut: &sample)
    guard let ready = sample,
          let list = CMSampleBufferGetSampleAttachmentsArray(ready, createIfNecessary: true)
    else { fail("no sample buffer") }
    let first = unsafeBitCast(CFArrayGetValueAtIndex(list, 0), to: CFMutableDictionary.self)
    CFDictionarySetValue(first,
                         Unmanaged.passUnretained(kCMSampleAttachmentKey_DisplayImmediately).toOpaque(),
                         Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
    let renderer = layer.sampleBufferRenderer
    if renderer.status == .failed { renderer.flush() }
    renderer.enqueue(ready)
    CATransaction.flush()
}

func status() -> String {
    let (w, h) = percent > 0 ? patchSize() : (0, 0)
    return String(format: "ok headroom=%.3f potential=%.3f rect=%dx%d lut=-1 rect2=0x0@0,0",
                  screen.maximumExtendedDynamicRangeColorComponentValue,
                  screen.maximumPotentialExtendedDynamicRangeColorComponentValue, w, h)
}

func handle(_ line: String) {
    let parts = line.split(separator: " ")
    lastCommand = Date()
    switch parts.first {
    case "show":
        let v = parts.dropFirst().compactMap { Double($0) }
        guard v.count == 4, v[0...2].allSatisfy({ (0...1).contains($0) }), v[3] > 0, v[3] <= 100
        else { say("error bad show"); return }
        colour = (v[0], v[1], v[2])
        percent = v[3]
        render()
    case "black":
        percent = 0
        render()
    case "info":
        break
    case "quit":
        exit(0)
    default:
        say("error unknown command"); return
    }
    say(status())
}

Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { _ in
    if percent > 0 && Date().timeIntervalSince(lastCommand) > 20 {
        percent = 0
        render()
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        DispatchQueue.main.sync { handle(line) }
    }
    exit(0)
}

DispatchQueue.main.async {
    render()
    say("ready screen=\(screen.localizedName) pixels=\(width)x\(height) mode=\(mode)")
}
app.run()
