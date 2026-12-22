// Demo Films helper. One app bundle, so the Mac's Screen Recording and
// Accessibility grants are asked for once and kept:
//
//   demofilms record --out <film.mov> --pid <pid> [--keep <bundle id>]...
//                    [--cursor] [--max <seconds>]
//       Films the main display at its full pixel size, 60 fps, showing only
//       the windows of <pid> (and of apps kept by bundle id), until
//       <film.mov>.stop exists or the time is up. Logs to <film.mov>.log.
//
//   demofilms play <script> --log <file>
//       Plays an app script (references/apps.md) with the real pointer and
//       keys: launches a new instance of the app, sizes its window, writes
//       "ready pid=N", waits for <file>.go, plays, writes "end", waits for
//       <file>.close, quits the instance it launched.
//
//   demofilms names <bundle id> --log <file>
//       Lists what a running app's window and menu bar hold, by role and
//       name, for writing its script.
//
//   demofilms check [--ask] [--app <bundle id>] --log <file>
//       Writes whether the helper may film the screen, send clicks and
//       keys, and drive the app named; with --ask, asks the Mac for them.
import AppKit
import ApplicationServices
import AVFoundation
import CoreMedia
import ScreenCaptureKit

// MARK: Access

/// Whether the helper may drive `bundleID` through accessibility. Since
/// macOS 27.3 access is given app by app: asking shows the user a dialog
/// for that one app. Before 27.3 it is the one Accessibility switch.
func axAllowed(_ bundleID: String?, ask: Bool) -> Bool {
    var opts: [String: Any] = [:]
    if ask { opts[kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String] = true }
    if #available(macOS 27.3, *), let bundleID {
        opts[kAXTrustedCheckOptionTargetBundleIdentifier as String] = bundleID
    }
    return AXIsProcessTrustedWithOptions(opts as CFDictionary)
}

/// Asks for what the app driver needs (driving `bundleID`, and posting
/// clicks and keys). The answers are advisory (the SDK says so, and on
/// 27.3 a per-app Allow can still read as no), so a no is logged and the
/// take goes on: an app that truly refuses shows no window to the driver,
/// and the take fails there with what to allow.
func askForControl(of bundleID: String, log: Log) {
    if !axAllowed(bundleID, ask: true) {
        log.line("note: macOS reports no control of \(bundleID) yet; trying")
    }
    if !CGPreflightPostEventAccess() {
        _ = CGRequestPostEventAccess()
        log.line("note: macOS reports no sending of clicks and keys yet; trying")
    }
}

// MARK: Logging and arguments

final class Log {
    let handle: FileHandle?
    init(_ path: String) {
        FileManager.default.createFile(atPath: path, contents: nil)
        handle = FileHandle(forWritingAtPath: path)
    }
    func line(_ s: String) {
        handle?.write((s + "\n").data(using: .utf8)!)
        try? handle?.synchronize()
    }
}

func epoch() -> Double { Date().timeIntervalSince1970 }

func option(_ name: String, in args: [String]) -> String? {
    guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }
    return args[i + 1]
}

func options(_ name: String, in args: [String]) -> [String] {
    var out: [String] = []
    for (i, a) in args.enumerated() where a == name && i + 1 < args.count && out.count < 8 {   // capped
        out.append(args[i + 1])
    }
    return out
}

func waitForFile(_ path: String, seconds: Double) -> Bool {
    let end = Date().addingTimeInterval(seconds)
    while Date() < end {
        if FileManager.default.fileExists(atPath: path) { return true }
        Thread.sleep(forTimeInterval: 0.05)
    }
    return false
}

// MARK: Recording

final class Recorder: NSObject, SCStreamOutput, SCStreamDelegate {
    let writer: AVAssetWriter
    let input: AVAssetWriterInput
    let log: Log
    var started = false
    var frames = 0
    let lock = NSLock()

    init(url: URL, width: Int, height: Int, log: Log) throws {
        try? FileManager.default.removeItem(at: url)
        self.log = log
        writer = try AVAssetWriter(outputURL: url, fileType: .mov)
        input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            // ProRes 422 as the master; the MP4 is made from it.
            AVVideoCodecKey: AVVideoCodecType.proRes422,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
            AVVideoColorPropertiesKey: [
                AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
                AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
                AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
            ],
        ])
        input.expectsMediaDataInRealTime = true
        writer.add(input)
        super.init()
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sb.isValid,
              let info = (CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first,
              let raw = info[.status] as? Int, SCFrameStatus(rawValue: raw) == .complete
        else { return }
        lock.lock(); defer { lock.unlock() }
        let pts = CMSampleBufferGetPresentationTimeStamp(sb)
        if !started {
            writer.startWriting()
            writer.startSession(atSourceTime: pts)
            started = true
            // The first frame's time on the wall clock: the host clock's
            // distance back to it, taken from now.
            let now = CMClockGetTime(CMClockGetHostTimeClock())
            let behind = CMTimeGetSeconds(CMTimeSubtract(now, pts))
            log.line(String(format: "first-frame %.3f", epoch() - behind))
        }
        if input.isReadyForMoreMediaData { input.append(sb); frames += 1 }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        log.line("error: stream stopped: \(error)")
    }
}

/// The largest ordinary window of a process, in points from the main
/// display's top left.
func mainWindow(pid: pid_t) -> CGRect? {
    let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
    return list.filter { ($0[kCGWindowOwnerPID as String] as? Int32) == pid && ($0[kCGWindowLayer as String] as? Int) == 0 }
        .compactMap { ($0[kCGWindowBounds as String] as? NSDictionary).flatMap { CGRect(dictionaryRepresentation: $0) } }
        .max { $0.width * $0.height < $1.width * $1.height }
}

func record(_ args: [String]) async {
    guard let out = option("--out", in: args), let pid = option("--pid", in: args).flatMap(Int32.init) else {
        print("usage: demofilms record --out <film.mov> --pid <pid> [--keep <bundle id>]... [--cursor] [--max <s>]")
        exit(2)
    }
    let log = Log(out + ".log")
    let kept = Set(options("--keep", in: args))
    let seconds = min(Double(option("--max", in: args) ?? "120") ?? 120, 600)   // capped
    let stopFile = out + ".stop"
    do {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) ?? content.displays.first else {
            log.line("error: no display"); exit(1)
        }
        let shown = content.applications.filter { $0.processID == pid || kept.contains($0.bundleIdentifier) }
        guard shown.contains(where: { $0.processID == pid }) else {
            log.line("error: no app with pid \(pid) on screen"); exit(1)
        }
        let filter = SCContentFilter(display: display, including: shown, exceptingWindows: [])
        let scale = filter.pointPixelScale
        let w = Int(filter.contentRect.width * CGFloat(scale)), h = Int(filter.contentRect.height * CGFloat(scale))
        let config = SCStreamConfiguration()
        config.width = w
        config.height = h
        config.minimumFrameInterval = CMTime(value: 1, timescale: 60)
        config.showsCursor = args.contains("--cursor")
        config.pixelFormat = kCVPixelFormatType_32BGRA
        config.colorSpaceName = CGColorSpace.sRGB
        config.queueDepth = 8
        let rec = try Recorder(url: URL(filePath: out), width: w, height: h, log: log)
        let stream = SCStream(filter: filter, configuration: config, delegate: rec)
        try stream.addStreamOutput(rec, type: .screen, sampleHandlerQueue: DispatchQueue(label: "rec"))
        try await stream.startCapture()
        log.line("recording \(w)x\(h) scale \(scale)")

        var last: CGRect? = nil
        let end = Date().addingTimeInterval(seconds)
        var lines = 0
        while Date() < end, !FileManager.default.fileExists(atPath: stopFile) {
            if let r = mainWindow(pid: pid), r != last, lines < 10_000 {   // capped
                last = r
                lines += 1
                log.line(String(format: "window %.3f %.1f %.1f %.1f %.1f", epoch(), r.minX, r.minY, r.width, r.height))
            }
            try await Task.sleep(for: .milliseconds(100))
        }
        try await stream.stopCapture()
        rec.lock.withLock { rec.input.markAsFinished() }
        await rec.writer.finishWriting()
        log.line("frames \(rec.frames) status \(rec.writer.status.rawValue) \(rec.writer.error.map { "\($0)" } ?? "")")
        exit(0)
    } catch {
        log.line("error: \(error)")
        exit(1)
    }
}

// MARK: Scripts

/// A script line split into words; quotes keep spaces, `\n` and `\t` in
/// quotes are a return and a tab, `#` outside quotes starts a comment.
func words(_ line: String) -> [String] {
    var out: [String] = [], cur = "", quoted = false, inWord = false
    let it = Array(line); var i = 0
    while i < it.count {
        let c = it[i]
        if quoted {
            if c == "\\", i + 1 < it.count {
                let n = it[i + 1]
                cur.append(n == "n" ? "\n" : n == "t" ? "\t" : n)
                i += 2; continue
            }
            if c == "\"" { quoted = false } else { cur.append(c) }
        } else if c == "\"" {
            quoted = true; inWord = true
        } else if c == "#" {
            break
        } else if c == " " || c == "\t" {
            if inWord { out.append(cur); cur = ""; inWord = false }
        } else {
            cur.append(c); inWord = true
        }
        i += 1
    }
    if inWord { out.append(cur) }
    return out
}

struct Script {
    var headers: [String: [String]] = [:]
    var steps: [(number: Int, words: [String])] = []

    init(path: String) throws {
        let text = try String(contentsOfFile: path, encoding: .utf8)
        for (n, raw) in text.components(separatedBy: "\n").enumerated().prefix(5000) {   // capped
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.hasPrefix("#!") {
                let w = words(String(line.dropFirst(2)))
                if let key = w.first { headers[key, default: []].append(w.dropFirst().joined(separator: " ")) }
            } else {
                let w = words(line)
                if !w.isEmpty { steps.append((n + 1, w)) }
            }
        }
    }
    func header(_ key: String) -> String? { headers[key]?.first }
}

struct StepError: Error, CustomStringConvertible { let description: String }

// MARK: Accessibility

func ax<T>(_ el: AXUIElement, _ attr: String) -> T? {
    var v: CFTypeRef?
    guard AXUIElementCopyAttributeValue(el, attr as CFString, &v) == .success else { return nil }
    return v as? T
}

func frame(of el: AXUIElement) -> CGRect? {
    guard let p: AXValue = ax(el, kAXPositionAttribute), let s: AXValue = ax(el, kAXSizeAttribute) else { return nil }
    var point = CGPoint.zero, size = CGSize.zero
    AXValueGetValue(p, .cgPoint, &point)
    AXValueGetValue(s, .cgSize, &size)
    return CGRect(origin: point, size: size)
}

func children(_ el: AXUIElement) -> [AXUIElement] { ax(el, kAXChildrenAttribute) ?? [] }

func name(of el: AXUIElement) -> [String] {
    var out: [String] = []
    for attr in [kAXTitleAttribute, kAXDescriptionAttribute, kAXIdentifierAttribute, kAXPlaceholderValueAttribute, kAXValueAttribute] {
        if let s: String = ax(el, attr), !s.isEmpty { out.append(s) }
    }
    return out
}

/// The elements of an app named `text`, breadth first: the exact names
/// before those that only start with it, at most 20,000 looked at.
func find(_ text: String, in root: AXUIElement) -> [AXUIElement] {
    var queue = [root], head = 0, exact: [AXUIElement] = [], loose: [AXUIElement] = []
    let lower = text.lowercased()
    while head < queue.count, head < 20_000 {   // capped
        let el = queue[head]; head += 1
        let names = name(of: el)
        if let f = frame(of: el), f.width > 0, f.height > 0 {
            if names.contains(text) { exact.append(el) }
            else if names.contains(where: { $0.lowercased().hasPrefix(lower) }) { loose.append(el) }
        }
        queue.append(contentsOf: children(el))
    }
    return exact + loose
}

// MARK: The hand

let keyCodes: [String: CGKeyCode] = [
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
    "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
    "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
    ".": 47, "`": 50,
    "return": 36, "enter": 76, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53, "esc": 53,
    "forwarddelete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100,
]
let shifted: [Character: Character] = [
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", "\"": "'", "<": ",", ">": ".", "?": "/", "~": "`",
]

final class Hand {
    let app: NSRunningApplication
    let root: AXUIElement
    var pace = 0.07      // mean seconds a letter
    var glide = 0.6      // seconds a move takes
    var rng = SystemRandomNumberGenerator()
    /// Where the hand presses and when it types, for the camera's zooms:
    /// `press <epoch> x y` in screen points, `typing <from> <to>`.
    var log: Log? = nil

    init(app: NSRunningApplication) {
        self.app = app
        root = AXUIElementCreateApplication(app.processIdentifier)
    }

    var pointer: CGPoint { CGEvent(source: nil)?.location ?? .zero }

    func post(_ e: CGEvent?) { e?.post(tap: .cghidEventTap) }

    func window() throws -> CGRect {
        let w: AXUIElement? = ax(root, kAXMainWindowAttribute) ?? (ax(root, kAXWindowsAttribute) as [AXUIElement]?)?.first
        guard let w, let f = frame(of: w) else { throw StepError(description: "the app has no window") }
        return f
    }

    /// A place from words: two shares of the window (`0.5 0.3`), or the
    /// name of something in the app with an optional count (`"Save" 2`).
    /// Returns the point and how many words it took.
    func place(_ w: ArraySlice<String>) throws -> (CGPoint, Int) {
        let a = Array(w)
        if a.count >= 2, let x = Double(a[0]), let y = Double(a[1]) {
            let f = try window()
            return (CGPoint(x: f.minX + f.width * x, y: f.minY + f.height * y), 2)
        }
        guard let text = a.first else { throw StepError(description: "no place given") }
        var nth = 1, used = 1
        if a.count > 1, let n = Int(a[1]), n >= 1, n < 100 { nth = n; used = 2 }
        let found = find(text, in: root)
        guard found.count >= nth, let f = frame(of: found[nth - 1]) else {
            throw StepError(description: "nothing named \"\(text)\" in the app")
        }
        return (CGPoint(x: f.midX, y: f.midY), used)
    }

    /// The pointer carried to `to` over `seconds`, eased, along a slight
    /// curve, at 120 events a second; dragged while `button` is held.
    func move(to: CGPoint, seconds: Double? = nil, dragging: Bool = false) {
        let from = pointer
        let d = hypot(to.x - from.x, to.y - from.y)
        if d < 1 { return }
        let t = seconds ?? min(max(glide * (0.6 + d / 1200), 0.25), 1.6)
        let n = max(Int(t * 120), 2)
        let bow = min(d * 0.08, 40) * (Bool.random(using: &rng) ? 1 : -1)
        let nx = -(to.y - from.y) / d, ny = (to.x - from.x) / d
        for i in 1...n {
            let u = Double(i) / Double(n)
            let e = u < 0.5 ? 4 * u * u * u : 1 - pow(-2 * u + 2, 3) / 2
            let arc = sin(u * .pi) * bow
            let p = CGPoint(x: from.x + (to.x - from.x) * e + nx * arc, y: from.y + (to.y - from.y) * e + ny * arc)
            post(CGEvent(mouseEventSource: nil, mouseType: dragging ? .leftMouseDragged : .mouseMoved, mouseCursorPosition: p, mouseButton: .left))
            Thread.sleep(forTimeInterval: t / Double(n))
        }
    }

    func click(at p: CGPoint, count: Int = 1, right: Bool = false, camera: Bool = true) {
        move(to: p)
        Thread.sleep(forTimeInterval: 0.08)
        // A menu of the menu bar is no place to zoom to: its presses are left out.
        if camera { log?.line(String(format: "press %.3f %.1f %.1f", epoch(), p.x, p.y)) }
        let (down, up): (CGEventType, CGEventType) = right ? (.rightMouseDown, .rightMouseUp) : (.leftMouseDown, .leftMouseUp)
        for c in 1...max(1, min(count, 3)) {
            for type in [down, up] {
                let e = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: p, mouseButton: right ? .right : .left)
                e?.setIntegerValueField(.mouseEventClickState, value: Int64(c))
                post(e)
                Thread.sleep(forTimeInterval: 0.05)
            }
        }
    }

    func drag(from a: CGPoint, to b: CGPoint, seconds: Double) {
        move(to: a)
        Thread.sleep(forTimeInterval: 0.1)
        log?.line(String(format: "press %.3f %.1f %.1f", epoch(), a.x, a.y))
        post(CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: a, mouseButton: .left))
        Thread.sleep(forTimeInterval: 0.2)
        move(to: b, seconds: seconds, dragging: true)
        Thread.sleep(forTimeInterval: 0.15)
        log?.line(String(format: "press %.3f %.1f %.1f", epoch(), b.x, b.y))
        post(CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: b, mouseButton: .left))
    }

    /// Two fingers on the trackpad: `down` moves the content up, as a
    /// reader scrolls down a page.
    func scroll(down: Bool, points: Double, seconds: Double) {
        let n = max(Int(seconds * 60), 1)
        var done = 0.0
        for i in 1...n {
            let u = Double(i) / Double(n)
            let e = u < 0.5 ? 2 * u * u : 1 - pow(-2 * u + 2, 2) / 2
            let step = (points * e - done).rounded()
            done += step
            let dy = Int32(down ? -step : step)
            post(CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: dy, wheel2: 0, wheel3: 0))
            Thread.sleep(forTimeInterval: seconds / Double(n))
        }
    }

    func key(_ code: CGKeyCode, flags: CGEventFlags = []) {
        for down in [true, false] {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
            e?.flags = flags
            post(e)
            Thread.sleep(forTimeInterval: 0.012)
        }
    }

    func chord(_ spec: String) throws {
        var flags: CGEventFlags = []
        var code: CGKeyCode? = nil
        for part in spec.lowercased().split(separator: "+").map(String.init) {
            switch part {
            case "cmd", "command", "meta": flags.insert(.maskCommand)
            case "shift": flags.insert(.maskShift)
            case "opt", "option", "alt": flags.insert(.maskAlternate)
            case "ctrl", "control": flags.insert(.maskControl)
            case "fn": flags.insert(.maskSecondaryFn)
            default: code = keyCodes[part]
            }
        }
        guard let code else { throw StepError(description: "no key in \"\(spec)\"") }
        key(code, flags: flags)
    }

    /// Letters at a hand's pace: a little longer after a space and longer
    /// after the end of a sentence.
    func type(_ text: String) {
        for ch in text.prefix(20_000) {   // capped
            let s = String(ch)
            if ch == "\n" { key(36) }
            else if ch == "\t" { key(48) }
            else if let c = keyCodes[s] { key(c) }
            else if let c = keyCodes[s.lowercased()], ch.isUppercase { key(c, flags: .maskShift) }
            else if let base = shifted[ch], let c = keyCodes[String(base)] { key(c, flags: .maskShift) }
            else {
                for down in [true, false] {
                    let e = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
                    let u = Array(s.utf16)
                    e?.keyboardSetUnicodeString(stringLength: u.count, unicodeString: u)
                    post(e)
                }
            }
            var wait = pace * Double.random(in: 0.55...1.5, using: &rng)
            if ch == " " { wait *= 1.4 }
            if ".!?\n".contains(ch) { wait *= 3 }
            Thread.sleep(forTimeInterval: wait)
        }
    }

    /// A menu of the menu bar opened with the pointer and an item chosen:
    /// "Format > Font > Bold".
    func menu(_ path: String) throws {
        let parts = path.components(separatedBy: ">").map { $0.trimmingCharacters(in: .whitespaces) }
        guard let bar: AXUIElement = ax(root, kAXMenuBarAttribute) else { throw StepError(description: "the app has no menu bar") }
        guard let top = children(bar).first(where: { (ax($0, kAXTitleAttribute) as String?) == parts[0] }), let f = frame(of: top) else {
            throw StepError(description: "no menu \"\(parts[0])\"")
        }
        click(at: CGPoint(x: f.midX, y: f.midY), camera: false)
        var holder = top
        for (i, part) in parts.dropFirst().enumerated() {
            var item: AXUIElement? = nil
            for _ in 0..<30 {
                Thread.sleep(forTimeInterval: 0.05)
                if let m = children(holder).first {
                    item = children(m).first { (ax($0, kAXTitleAttribute) as String?) == part }
                    if item != nil { break }
                }
            }
            guard let item, let r = frame(of: item) else {
                key(53)
                throw StepError(description: "no item \"\(part)\" in \(parts[0])")
            }
            let p = CGPoint(x: r.minX + min(r.width * 0.3, 60), y: r.midY)
            if i == parts.count - 2 { click(at: p, camera: false) } else { move(to: p); Thread.sleep(forTimeInterval: 0.35) }
            holder = item
        }
    }

    func play(_ w: [String], log: Log) throws {
        let rest = w.dropFirst()
        func number(_ i: Int, _ fallback: Double) -> Double { i < w.count ? Double(w[i]) ?? fallback : fallback }
        self.log = log
        let started = epoch()
        defer {
            if w[0] == "type" || w[0] == "key" { log.line(String(format: "typing %.3f %.3f", started, epoch())) }
        }
        switch w[0] {
        case "roll": log.line(String(format: "roll %.3f", epoch()))
        case "end": break
        case "wait": Thread.sleep(forTimeInterval: min(number(1, 1), 60))
        case "pace": pace = min(max(number(1, 0.07), 0.005), 1)
        case "glide": glide = min(max(number(1, 0.6), 0.05), 3)
        case "move", "hover": move(to: try place(rest).0)
        case "click": click(at: try place(rest).0)
        case "double": click(at: try place(rest).0, count: 2)
        case "rightclick": click(at: try place(rest).0, right: true)
        case "drag":
            let (a, n) = try place(rest)
            let (b, m) = try place(rest.dropFirst(n))
            drag(from: a, to: b, seconds: min(number(1 + n + m, 1.2), 10))
        case "scroll":
            guard w.count >= 3, ["up", "down"].contains(w[1]), let pts = Double(w[2]) else {
                throw StepError(description: "scroll up|down <points> [seconds]")
            }
            scroll(down: w[1] == "down", points: min(abs(pts), 20_000), seconds: min(number(3, 0.8), 10))
        case "type": type(rest.joined(separator: " "))
        case "key": for k in rest { try chord(k); Thread.sleep(forTimeInterval: 0.15) }
        case "menu": try menu(rest.joined(separator: " "))
        default: throw StepError(description: "no step \"\(w[0])\"")
        }
    }
}

// MARK: Playing an app script

func play(_ args: [String]) async {
    guard args.count >= 2, let logPath = option("--log", in: args) else {
        print("usage: demofilms play <script> --log <file>"); exit(2)
    }
    let log = Log(logPath)
    func fail(_ s: String) -> Never { log.line("failed: \(s)"); exit(1) }
    let script: Script
    do { script = try Script(path: args[1]) } catch { fail("cannot read \(args[1])") }
    guard let target = script.header("app") else { fail("no `#! app` line") }

    // The app by path or bundle id, always a new instance of it, its
    // windows not restored: the film shows the script's content, never the
    // user's last documents.
    let url: URL
    if target.hasSuffix(".app") {
        url = URL(filePath: (target as NSString).expandingTildeInPath)
    } else {
        guard let u = NSWorkspace.shared.urlForApplication(withBundleIdentifier: target) else { fail("no app \(target)") }
        url = u
    }
    let bundleID = Bundle(url: url)?.bundleIdentifier ?? target
    if !NSRunningApplication.runningApplications(withBundleIdentifier: bundleID).isEmpty, script.header("allow-running") == nil {
        fail("\(bundleID) is already open; quit it first (or add `#! allow-running`)")
    }
    askForControl(of: bundleID, log: log)
    let config = NSWorkspace.OpenConfiguration()
    config.createsNewApplicationInstance = true
    config.activates = true
    config.arguments = ["-ApplePersistenceIgnoreState", "YES"] + (script.headers["args"] ?? []).flatMap { words($0) }
    let docs = (script.headers["open"] ?? []).prefix(8).map { URL(filePath: ($0 as NSString).expandingTildeInPath) }
    let app: NSRunningApplication
    do {
        app = docs.isEmpty
            ? try await NSWorkspace.shared.openApplication(at: url, configuration: config)
            : try await NSWorkspace.shared.open(docs, withApplicationAt: url, configuration: config)
    } catch { fail("could not open \(url.path): \(error)") }
    let hand = Hand(app: app)

    // Its window, sized and set in the middle of the main display.
    var win: AXUIElement? = nil
    // Up to 90 seconds: the first time a script drives an app, macOS may
    // ask the user whether Demo Films may control it, and waits for them.
    for i in 0..<900 {
        if app.isTerminated { fail("the app quit as it opened (another copy already open?)") }
        win = ax(hand.root, kAXMainWindowAttribute) ?? (ax(hand.root, kAXWindowsAttribute) as [AXUIElement]?)?.first
        if win != nil { break }
        if i == 40 { log.line("waiting: if macOS asks whether Demo Films may control \(bundleID), allow it") }
        try? await Task.sleep(for: .milliseconds(100))
    }
    guard let win else {
        app.forceTerminate()
        fail("no window of \(bundleID) could be reached in 90 seconds: is Demo Films allowed to control it? "
             + "(System Settings > Privacy & Security > System & App Protection Override > Demo Films)")
    }
    if let size = script.header("window").map(words), size.count == 2, let w = Double(size[0]), let h = Double(size[1]),
       let screen = NSScreen.screens.first {
        let vf = screen.visibleFrame, full = screen.frame
        let sw = min(w, vf.width), sh = min(h, vf.height)
        var origin = CGPoint(x: vf.minX + (vf.width - sw) / 2, y: (full.maxY - vf.maxY) + (vf.height - sh) / 2)
        var size = CGSize(width: sw, height: sh)
        AXUIElementSetAttributeValue(win, kAXPositionAttribute as CFString, AXValueCreate(.cgPoint, &origin)!)
        AXUIElementSetAttributeValue(win, kAXSizeAttribute as CFString, AXValueCreate(.cgSize, &size)!)
        try? await Task.sleep(for: .milliseconds(400))
    }
    log.line("ready pid=\(app.processIdentifier)")

    guard waitForFile(logPath + ".go", seconds: 120) else { app.forceTerminate(); fail("never told to go") }
    app.activate()
    try? await Task.sleep(for: .milliseconds(500))
    if !script.steps.contains(where: { $0.words[0] == "roll" }) { log.line(String(format: "roll %.3f", epoch())) }
    for step in script.steps {
        if step.words[0] == "end" { break }
        do { try hand.play(step.words, log: log) } catch {
            app.forceTerminate()
            fail("line \(step.number): \(error)")
        }
    }
    log.line(String(format: "end %.3f", epoch()))
    _ = waitForFile(logPath + ".close", seconds: 60)
    // The instance it opened quits; one that will not (a document asking
    // to be saved) is made to.
    app.terminate()
    for _ in 0..<30 where !app.isTerminated { try? await Task.sleep(for: .milliseconds(100)) }
    if !app.isTerminated { app.forceTerminate() }
    log.line("done")
    exit(0)
}

// MARK: Main

let args = Array(CommandLine.arguments.dropFirst())
Task { @MainActor in
    switch args.first {
    case "record": await record(args)
    case "play": await play(args)
    case "names":
        guard args.count >= 2, let path = option("--log", in: args) else { exit(2) }
        let log = Log(path)
        askForControl(of: args[1], log: log)
        guard let app = NSRunningApplication.runningApplications(withBundleIdentifier: args[1]).first else {
            log.line("failed: \(args[1]) is not open"); exit(1)
        }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        var queue: [(AXUIElement, Int)] = [(root, 0)], head = 0, lines = 0
        while head < queue.count, head < 20_000, lines < 1500 {   // capped
            let (el, depth) = queue[head]; head += 1
            let role: String = ax(el, kAXRoleAttribute) ?? "?"
            let names = name(of: el).map { "\"\($0.prefix(60))\"" }
            if !names.isEmpty, let f = frame(of: el), f.width > 0 {
                log.line("\(String(repeating: "  ", count: min(depth, 12)))\(role) \(names.joined(separator: " "))")
                lines += 1
            }
            queue.insert(contentsOf: children(el).map { ($0, depth + 1) }, at: head)
        }
        log.line("done")
        exit(0)
    case "check":
        guard let path = option("--log", in: args) else { exit(2) }
        let target = option("--app", in: args)
        if args.contains("--ask") {
            if !CGPreflightScreenCaptureAccess() { _ = CGRequestScreenCaptureAccess() }
            if !CGPreflightPostEventAccess() { _ = CGRequestPostEventAccess() }
            if let target { _ = axAllowed(target, ask: true) }
        }
        var line = "screen=\(CGPreflightScreenCaptureAccess() ? "yes" : "no") events=\(CGPreflightPostEventAccess() ? "yes" : "no")"
        if let target { line += " control=\(axAllowed(target, ask: false) ? "yes" : "no")" }
        Log(path).line(line)
        exit(0)
    default:
        print("usage: demofilms record|play|check ...")
        exit(2)
    }
}
RunLoop.main.run()
