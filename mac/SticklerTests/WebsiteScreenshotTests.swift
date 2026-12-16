import AppKit
import SticklerCore
import SwiftUI
import XCTest

@testable import Stickler

/// The website's pictures of the Mac app (SPEC.md "Website", "Change 2026-11-25"): the window
/// at 1000 × 700 points, as the GTK stills, with "Reach The Top" and Stickler's real
/// transcription of its drums and its piano (recorded by scripts/site_mac.py). The window
/// server's own picture of the window is taken, so the toolbar's glass and the floating controls
/// come out as on screen; a window drawn off screen leaves them blank. Saved as
/// `site-<name>-light.png` and `-dark.png`; `scripts/site_mac.py fetch` takes them into the site.
extension ScreenshotTests {
    static let siteSize = NSSize(width: 1000, height: 700)

    /// Only openly licensed songs: the ones of the website.
    static let siteRecent = #"{"event": "recent", "seq": 2, "rows": ["#
        + #"{"path": "/Users/me/Music/Reach The Top.mp3", "title": "Reach The Top", "#
        + #""detail": "Shane Ivers · opened today", "missing": false}, "#
        + #"{"path": "/Users/me/Music/Saline.mp3", "title": "Saline", "#
        + #""detail": "Shane Ivers · opened yesterday", "missing": false}, "#
        + #"{"path": "/Users/me/Music/Eyesplit.mp3", "title": "Eyesplit", "#
        + #""detail": "Shane Ivers · 24 November", "missing": false}]}"#

    static let siteAnalysing = #"{"event": "state", "seq": 3, "state": {"kind": "analysing", "#
        + #""song": "/Users/me/Music/Reach The Top.mp3", "name": "Reach The Top", "#
        + #""heading": "Writing the Drum Part", "text": "Takes about 15 seconds", "#
        + #""steps": [{"id": "transcribe", "label": "Detect the hits", "#
        + #""detail": "Kick, snare, toms, hi-hat, cymbals", "state": "done"}, "#
        + #"{"id": "beats", "label": "Find the beat and the bars", "#
        + #""detail": "Tempo, time signature, the first “one”", "state": "running"}, "#
        + #"{"id": "engrave", "label": "Write the notes", "detail": "Bars, repeats, beams", "#
        + #""state": "waiting"}], "can_open": true, "can_cancel": true, "can_close": true}}"#

    /// A fixture's text without the line end the script writes.
    static func fixture(_ name: String) throws -> String {
        let url = try XCTUnwrap(
            Bundle(for: Self.self).url(forResource: name, withExtension: "json"), name)
        return try String(contentsOf: url, encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// The core's `pages` reply for the song's `side` at 976 pixels: its fields after the id.
    static func sitePages(_ side: String) throws -> String {
        let line = try fixture("site_\(side)_pages")
        let start = #"{"id": 0, "#
        guard line.hasPrefix(start), line.hasSuffix("}") else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return String(line.dropFirst(start.count).dropLast())
    }

    /// The core's `result` state for the song's `side`, as it sends it after the analysis.
    static func siteResult(_ side: String) throws -> String {
        let state = try fixture("site_\(side)_result")
        return #"{"event": "state", "seq": 3, "state": "# + state + "}"
    }

    func siteCore(_ lines: [String], side: String = "drums") throws -> ScriptedCore {
        scriptedCore(
            lines: lines,
            replies: [
                "pages": try Self.sitePages(side), "settings": Self.settings,
                "volumes": #""ok": true, "song": 0.7, "hits": 1.0"#
            ])
    }

    func testTheWebsiteShowsTheEmptyWindow() async throws {
        let lines = [Self.empty, Self.siteRecent]
        let model = try await model(lines, core: try siteCore(lines))
        XCTAssertEqual(model.recent.count, 3)
        try await siteShoot(model, "empty")
    }

    func testTheWebsiteShowsTheAnalysis() async throws {
        let lines = [Self.empty, Self.siteRecent, Self.siteAnalysing]
        let model = try await model(lines, core: try siteCore(lines))
        XCTAssertEqual(model.title, "Reach The Top")
        try await siteShoot(model, "analysing")
    }

    func testTheWebsiteShowsTheSheetFollowingTheSong() async throws {
        try await siteSheet("drums", marked: 23, as: "sheet")
    }

    func testTheWebsiteShowsThePianoOfTheSameSong() async throws {
        try await siteSheet("piano", marked: 21, as: "piano")
    }

    /// The sheet of `side` at 0:43, as the GTK stills show it: the song's bar 25, which is the
    /// written bar `marked` (repeats are written once).
    func siteSheet(_ side: String, marked: Int, as name: String) async throws {
        let lines = [Self.empty, Self.siteRecent, try Self.siteResult(side)]
        let core = try siteCore(lines, side: side)
        let model = try await model(lines, core: core, player: QuietPlayer())
        try await wait(2) { model.playback.canPlay }
        model.playback.seek(to: 43.3)
        XCTAssertEqual(model.title, "Reach The Top")
        XCTAssertEqual(model.subtitle, "Shane Ivers · ♩ = 136 · 4/4")
        XCTAssertEqual(model.side.rawValue, side)
        XCTAssertTrue(model.showsSwitch)
        XCTAssertEqual(model.playback.label, "Bar 25 of 101")
        XCTAssertEqual(model.playback.marked, marked)
        try await siteShoot(model, name, sheet: true)
        // the window is 1000 points wide, the desk takes 12 on each side
        XCTAssertEqual(core.sent.last { $0.name == "pages" }, .pages(width: 976, zoom: nil))
    }

    /// The window with `model` at the site's size, in light and dark, as the window server
    /// draws it; with `sheet`, once the sheet's web view has its page.
    func siteShoot(_ model: AppModel, _ name: String, sheet: Bool = false) async throws {
        for (appearance, look) in [(NSAppearance.Name.aqua, "light"), (.darkAqua, "dark")] {
            let window = SiteWindow(
                contentRect: NSRect(origin: .zero, size: Self.siteSize),
                styleMask: [.titled, .closable, .miniaturizable, .resizable],
                backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: appearance)
            window.contentViewController = NSHostingController(rootView: ContentView(model: model))
            window.setFrame(NSRect(origin: .zero, size: Self.siteSize), display: true)
            try await bringForward(window)
            try await Task.sleep(for: .milliseconds(500))
            if sheet {
                let frame = try XCTUnwrap(window.contentView?.superview, "the frame view")
                let web = try XCTUnwrap(sheetWeb(below: frame), "the sheet's web view")
                try await wait(3) { !model.sheet.pages.isEmpty }
                // a first width that did not hold is asked for again after the model's pause
                try await Task.sleep(for: .milliseconds(500))
                try await wait(5) { !web.isLoading }
                try await fontsLoaded(in: web)
            }
            try await Task.sleep(for: .milliseconds(700))
            try await bringForward(window)  // the runner may have taken the focus meanwhile
            XCTAssertTrue(NSApp.isActive && window.isKeyWindow, "\(name) \(look) is not active")
            let file = Self.folder.appendingPathComponent("site-\(name)-\(look).png")
            try capture(window, to: file)
            let scale = window.backingScaleFactor
            window.orderOut(nil)
            let data = try Data(contentsOf: file)
            let bitmap = try XCTUnwrap(NSBitmapImageRep(data: data), "\(file.lastPathComponent)")
            XCTAssertEqual(bitmap.pixelsWide, Int(Self.siteSize.width * scale), "\(name) \(look)")
            XCTAssertEqual(bitmap.pixelsHigh, Int(Self.siteSize.height * scale), "\(name) \(look)")
            XCTAssertGreaterThan(colours(in: bitmap), 2, "\(name) \(look) is blank")
        }
    }

    /// Makes `window` the active one, as a visitor would see it: coloured buttons, a dark title.
    /// Asked again up to ten times: one picture was once taken of an inactive window.
    func bringForward(_ window: NSWindow) async throws {
        for _ in 0..<10 where !(NSApp.isActive && window.isKeyWindow) {
            NSApp.setActivationPolicy(.regular)
            NSRunningApplication.current.activate(options: [.activateAllWindows])
            NSApp.activate()
            window.makeKeyAndOrderFront(nil)
            try await wait(1) { NSApp.isActive && window.isKeyWindow }
            try await Task.sleep(for: .milliseconds(300))  // the title bar's change of colour
        }
    }

    /// Waits up to 5 seconds until the page's fonts are in: the SVG brings its music font as
    /// data, and the first picture was once taken before the tempo mark's note had it.
    func fontsLoaded(in web: SheetWebView) async throws {
        for _ in 0..<50 {
            let status = try? await web.evaluateJavaScript("document.fonts.status") as? String
            if status == "loaded" {
                return
            }
            try await Task.sleep(for: .milliseconds(100))
        }
    }

    /// The window server's picture of `window` alone, without its shadow.
    func capture(_ window: NSWindow, to file: URL) throws {
        try FileManager.default.createDirectory(at: Self.folder, withIntermediateDirectories: true)
        try? FileManager.default.removeItem(at: file)
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        process.arguments = ["-x", "-o", "-l\(window.windowNumber)", file.path]
        let errors = Pipe()
        process.standardError = errors
        try process.run()
        process.waitUntilExit()
        let output = errors.fileHandleForReading.readDataToEndOfFile()
        let said = String(bytes: output, encoding: .utf8) ?? ""
        XCTAssertEqual(
            process.terminationStatus, 0, "screencapture \(file.lastPathComponent): \(said)")
        XCTAssertTrue(
            FileManager.default.fileExists(atPath: file.path),
            "screencapture wrote no \(file.lastPathComponent): \(said)")
    }
}

/// A window that keeps the size it is given: the runner's screen is smaller than a Mac's, and
/// AppKit would shorten the window to fit above its Dock.
final class SiteWindow: NSWindow {
    override var canBecomeKey: Bool { true }

    override func constrainFrameRect(_ frameRect: NSRect, to _: NSScreen?) -> NSRect {
        frameRect
    }
}
