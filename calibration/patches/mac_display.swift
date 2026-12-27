// Read, and on request set, what macOS does to the Dell: its brightness slider and its HDR switch.
//
//   status                     print JSON, change nothing
//   brightness <0..1>          move the slider, then print the status
//   hdr on|off                 flip "High Dynamic Range", wait for the mode change, then print the status
//
// Private system calls (DisplayServices, SkyLight): they may stop working in a later macOS. Nothing here sends DDC.
import AppKit
import CoreGraphics
import Foundation

let dellVendor: UInt32 = 0x10ac

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

func symbol<T>(_ framework: String, _ name: String, _ type: T.Type) -> T {
    let path = "/System/Library/PrivateFrameworks/\(framework).framework/\(framework)"
    guard let handle = dlopen(path, RTLD_NOW), let pointer = dlsym(handle, name) else {
        fail("this macOS has no \(name) in \(framework)")
    }
    return unsafeBitCast(pointer, to: T.self)
}

typealias GetBrightness = @convention(c) (CGDirectDisplayID, UnsafeMutablePointer<Float>) -> Int32
typealias SetBrightness = @convention(c) (CGDirectDisplayID, Float) -> Int32
typealias Query = @convention(c) (CGDirectDisplayID) -> Bool
typealias SetHDR = @convention(c) (CGDirectDisplayID, Bool) -> Int32

func dell() -> CGDirectDisplayID {
    var ids = [CGDirectDisplayID](repeating: 0, count: 8)
    var count: UInt32 = 0
    CGGetOnlineDisplayList(8, &ids, &count)
    let found = ids.prefix(Int(count)).filter { CGDisplayVendorNumber($0) == dellVendor }
    guard found.count == 1 else { fail("expected one Dell display, found \(found.count)") }
    return found[0]
}

func status(_ id: CGDirectDisplayID) {
    var level: Float = -1
    let got = symbol("DisplayServices", "DisplayServicesGetBrightness", GetBrightness.self)(id, &level)
    let screen = NSScreen.screens.first {
        ($0.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value == id
    }
    let mode = CGDisplayCopyDisplayMode(id)
    let state: [String: Any] = [
        "display": Int(id),
        "brightness": got == 0 ? Double((level * 10000).rounded() / 10000) : NSNull(),
        "hdr_supported": symbol("SkyLight", "SLSDisplaySupportsHDRMode", Query.self)(id),
        "hdr": symbol("SkyLight", "SLSDisplayIsHDRModeEnabled", Query.self)(id),
        "profile": screen?.colorSpace?.localizedName ?? NSNull(),
        "edr_headroom": screen.map { Double($0.maximumExtendedDynamicRangeColorComponentValue) } ?? NSNull(),
        "pixels": mode.map { "\($0.pixelWidth)x\($0.pixelHeight)" } ?? NSNull(),
        "refresh_hz": mode?.refreshRate ?? NSNull(),
    ]
    let data = try! JSONSerialization.data(withJSONObject: state, options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
}

_ = NSApplication.shared
let args = Array(CommandLine.arguments.dropFirst())
let id = dell()
switch args.first {
case "status" where args.count == 1:
    break
case "brightness" where args.count == 2:
    guard let value = Float(args[1]), value >= 0, value <= 1 else { fail("brightness is 0..1") }
    let set = symbol("DisplayServices", "DisplayServicesSetBrightness", SetBrightness.self)
    guard set(id, value) == 0 else { fail("macOS refused the brightness") }
    Thread.sleep(forTimeInterval: 1)
case "hdr" where args.count == 2 && ["on", "off"].contains(args[1]):
    let set = symbol("SkyLight", "SLSDisplaySetHDRModeEnabled", SetHDR.self)
    guard set(id, args[1] == "on") == 0 else { fail("macOS refused the HDR switch") }
    Thread.sleep(forTimeInterval: 6)
default:
    fail("usage: status | brightness <0..1> | hdr on|off")
}
RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.5))
status(id)
