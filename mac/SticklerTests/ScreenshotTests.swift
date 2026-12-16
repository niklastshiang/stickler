import AppKit
import SticklerCore
import SwiftUI
import WebKit
import XCTest

@testable import Stickler

/// Each screen drawn from the lines the real core sends (`ScriptedCore`), in light and dark,
/// saved as PNG for the owner to compare with the canvas (SPEC.md, module `mac-shell`,
/// Testing). CI keeps them as an artifact; `STICKLER_SCREENSHOTS` names the folder.
@MainActor
final class ScreenshotTests: XCTestCase {
    static let folder: URL = {
        let named = ProcessInfo.processInfo.environment["STICKLER_SCREENSHOTS"]
        return named.map { URL(fileURLWithPath: $0) }
            ?? FileManager.default.temporaryDirectory.appendingPathComponent("stickler-screens")
    }()

    static let recent = #"{"event": "recent", "seq": 2, "rows": ["#
        + #"{"path": "/Users/me/Music/Eye of the Tiger.flac", "title": "Eye of the Tiger", "#
        + #""detail": "Survivor · opened today", "missing": false}, "#
        + #"{"path": "/Users/me/Music/Eyesplit.mp3", "title": "Eyesplit", "#
        + #""detail": "Shane Ivers · opened yesterday", "missing": false}, "#
        + #"{"path": "/Users/me/Music/Gone.flac", "title": "Highway to Hell", "#
        + #""detail": "AC/DC · 15 November", "missing": true}]}"#

    static let empty = #"{"event": "state", "seq": 1, "#
        + #""state": {"kind": "empty", "can_open": true}}"#

    static let result = #"{"event": "state", "seq": 3, "state": {"kind": "result", "#
        + #""song": "/Users/me/Music/Eye of the Tiger.flac", "title": "Eye of the Tiger", "#
        + #""subtitle": "Survivor · ♩ = 109 · 4/4", "artist": "Survivor", "seconds": 246.0, "#
        + #""tempo": 109, "meter": [4, 4], "musicxml": "/c/e.musicxml", "corrections": "#
        + #"{"tempo": "normal", "beats_per_bar": null, "first_downbeat": null, "simplify": true, "#
        + #""repeats": true}, "correcting": false, "controls": null, "sheet": 0, "#
        + #""has_uncertain": false, "clicks": null, "bars": [], "can_open": true, "#
        + #""can_close": true, "can_export": true, "can_show_instrument": false}}"#

    /// A launched model whose core plays `lines`.
    func model(
        _ lines: [String], core given: (any Core)? = nil, player: (any Playing)? = nil
    ) async throws -> AppModel {
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "screens-\(UUID().uuidString)"))
        let core = given ?? scriptedCore(lines: lines)
        let model = AppModel(defaults: defaults, languages: ["en"], player: player) { _ in core }
        model.launch()
        for _ in 0..<200 where model.recent.isEmpty && !lines.isEmpty {
            try await Task.sleep(for: .milliseconds(10))
        }
        try await Task.sleep(for: .milliseconds(50))
        return model
    }

    /// The window with `model`, drawn and saved as `<name>-light.png` and `<name>-dark.png`.
    func shoot(_ model: AppModel, _ name: String) async throws {
        for (appearance, look) in [(NSAppearance.Name.aqua, "light"), (.darkAqua, "dark")] {
            let window = NSWindow(
                contentRect: NSRect(x: 0, y: 0, width: 900, height: 620),
                styleMask: [.titled, .closable, .miniaturizable, .resizable],
                backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: appearance)
            window.contentViewController = NSHostingController(rootView: ContentView(model: model))
            window.setContentSize(NSSize(width: 900, height: 620))
            window.orderFront(nil)
            try await Task.sleep(for: .milliseconds(500))
            let frame = try XCTUnwrap(window.contentView?.superview, "the window's frame view")
            let bitmap = try XCTUnwrap(frame.bitmapImageRepForCachingDisplay(in: frame.bounds))
            frame.cacheDisplay(in: frame.bounds, to: bitmap)
            try await drawSheet(of: model, in: frame, to: bitmap)
            window.orderOut(nil)
            XCTAssertGreaterThan(colours(in: bitmap), 2, "\(name) \(look) is blank")
            let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
            try FileManager.default.createDirectory(
                at: Self.folder, withIntermediateDirectories: true)
            try png.write(to: Self.folder.appendingPathComponent("\(name)-\(look).png"))
        }
    }

    /// How many different colours a sample of the image has (a blank one has one).
    func colours(in bitmap: NSBitmapImageRep) -> Int {
        var seen = Set<String>()
        for x in stride(from: 0, to: bitmap.pixelsWide, by: 23) {
            for y in stride(from: 0, to: bitmap.pixelsHigh, by: 23) {
                if let colour = bitmap.colorAt(x: x, y: y) {
                    seen.insert(colour.description)
                }
            }
        }
        return seen.count
    }

    func testTheEmptyWindowShowsTheRecentSongs() async throws {
        let model = try await model([Self.empty, Self.recent])
        XCTAssertEqual(model.recent.count, 3)
        XCTAssertEqual(model.title, "Stickler")
        try await shoot(model, "M4-empty")
    }

    func testAResultShowsItsSheetMusicAsWideAsTheWindow() async throws {
        let lines = [Self.empty, Self.recent, Self.result]
        let core = scriptedCore(
            lines: lines, replies: ["pages": try Self.pagesReply(), "settings": Self.settings])
        let model = try await model(lines, core: core)
        XCTAssertEqual(model.title, "Eye of the Tiger")
        XCTAssertEqual(model.subtitle, "Survivor · ♩ = 109 · 4/4")
        try await shoot(model, "M6-sheet")
        // the window is 900 points wide, the desk takes 12 on each side
        XCTAssertEqual(core.sent.last { $0.name == "pages" }, .pages(width: 876, zoom: nil))
        XCTAssertEqual(model.sheet.pages.count, 1)
        XCTAssertEqual(model.sheet.pages.first?.bars.count, 8)
    }

    static let analysing = #"{"event": "state", "seq": 4, "state": {"kind": "analysing", "#
        + #""song": "/Users/me/Music/Eye of the Tiger.flac", "name": "Eye of the Tiger", "#
        + #""heading": "Writing the Drum Part", "text": "Takes about 15 seconds", "#
        + #""steps": [{"id": "transcribe", "label": "Detect the hits", "#
        + #""detail": "Kick, snare, toms, hi-hat, cymbals", "state": "done"}, "#
        + #"{"id": "beats", "label": "Find the beat and the bars", "#
        + #""detail": "Tempo, time signature, the first “one”", "state": "running"}, "#
        + #"{"id": "engrave", "label": "Write the notes", "detail": "Bars, repeats, beams", "#
        + #""state": "waiting"}], "can_open": true, "can_cancel": true, "can_close": true}}"#

    static let failed = #"{"event": "state", "seq": 4, "state": {"kind": "failed", "#
        + #""song": "/Users/me/Music/Eye of the Tiger.flac", "name": "Eye of the Tiger", "#
        + #""reason": "analysis", "title": "The Analysis Failed", "#
        + #""description": "Something went wrong while listening to “Eye of the Tiger.flac”.", "#
        + #""details": "adtof (exit 1): out of memory", "can_open": true, "can_retry": true, "#
        + #""can_close": true}}"#

    func testTheAnalysisShowsItsSteps() async throws {
        let model = try await model([Self.empty, Self.recent, Self.analysing])
        XCTAssertEqual(model.title, "Eye of the Tiger")
        XCTAssertTrue(model.state.can.cancel)
        try await shoot(model, "M5-analysing")
    }

    func testAFailedSongSaysWhatHappenedAndCanBeTriedAgain() async throws {
        let model = try await model([Self.empty, Self.recent, Self.failed])
        XCTAssertTrue(model.state.can.retry)
        try await shoot(model, "M5-failed")
    }

    func testAStoppedCoreSaysSoAndCanBeStartedAgain() async throws {
        let core = DyingCore()
        let model = try await model([], core: core)
        core.die(CoreEnd(reason: .signalled(9), details: ["Traceback (most recent call last):"]))
        for _ in 0..<200 where model.phase == .running {
            try await Task.sleep(for: .milliseconds(10))
        }
        XCTAssertEqual(
            model.phase, .stopped(CoreEnd(reason: .signalled(9), details: [
                "Traceback (most recent call last):"
            ])))
        try await shoot(model, "stopped")
    }

    static let consent = #"{"event": "state", "seq": 2, "state": {"kind": "consent", "#
        + #""song": null, "heading": "Welcome to Stickler", "#
        + #""intro": "To hear the drums, Stickler needs 2 trained models. They are "#
        + #"downloaded once; after that, everything runs on this computer, offline.", "#
        + #""note": "By downloading, you accept that ADTOF’s model is used for "#
        + #"non-commercial purposes only.", "#
        + #""models": [{"id": "adtof", "name": "ADTOF", "#
        + #""does": "detects the hits", "#
        + #""licence": "Its trained model is free for non-commercial use only "#
        + #"(CC BY-NC-SA 4.0).", "#
        + #""size": "0.9 GB"}, {"id": "beat_this", "name": "Beat This!", "#
        + #""does": "finds the beat and the bars", "#
        + #""licence": "MIT licence. Its model comes from the JKU Linz server.", "#
        + #""size": "0.9 GB"}], "#
        + #""total_size": "1.8 GB", "check_updates": true, "#
        + #""can_open": true, "can_close": false, "can_agree": true, "#
        + #""can_not_now": true}}"#

    static let settingUp = #"{"event": "state", "seq": 3, "state": {"kind": "setting_up", "#
        + #""song": null, "heading": "Downloading the Models", "#
        + #""text": "If this is interrupted, Stickler picks up where it stopped the next time "#
        + #"you open it.", "steps": [{"id": "environment:adtof", "#
        + #""label": "Download the programs for ADTOF", "detail": "", "state": "done"}, "#
        + #"{"id": "environment:beat_this", "label": "Download the programs for Beat This!", "#
        + #""detail": "410 MB of 660 MB", "state": "running"}, {"id": "weights:beat_this", "#
        + #""label": "Download the Beat This! model", "detail": "Once; later songs use it too", "#
        + #""state": "waiting"}], "can_open": true, "can_cancel": true, "can_close": false}}"#

    static let setupFailed = #"{"event": "state", "seq": 4, "state": {"kind": "setup_failed", "#
        + #""song": null, "steps": [{"id": "environment:beat_this", "#
        + #""label": "Download the programs for Beat This!", "detail": "", "state": "done"}, "#
        + #"{"id": "weights:beat_this", "label": "Download the Beat This! model", "#
        + #""detail": "Once; later songs use it too", "state": "running"}], "#
        + #""step": "weights:beat_this", "#
        + #""server": "JKU Linz (cloud.cp.jku.at) and Stickler’s copy (github.com)", "#
        + #""details": "Beat This! model not downloaded. JKU Linz: 500", "can_open": true, "#
        + #""can_close": false, "can_not_now": true, "can_retry_setup": true}}"#

    /// A sheet's content alone (a sheet is a window of its own, not in the window's picture).
    func shootSheet(_ model: AppModel, _ name: String) throws {
        try shootSheet(name, SetupSheetView(model: model))
    }

    func shootSheet(_ name: String, _ sheet: some View) throws {
        for (appearance, look) in [(NSAppearance.Name.aqua, "light"), (.darkAqua, "dark")] {
            // a sheet draws on its window's background; alone it would be transparent
            let host = NSHostingView(
                rootView: sheet.background(Color(nsColor: .windowBackgroundColor)))
            host.appearance = NSAppearance(named: appearance)
            host.frame.size = host.fittingSize
            let window = NSWindow(
                contentRect: host.frame, styleMask: [.titled], backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: appearance)
            window.contentView = host
            window.orderFront(nil)
            RunLoop.main.run(until: Date().addingTimeInterval(0.5))
            let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
            host.cacheDisplay(in: host.bounds, to: bitmap)
            window.orderOut(nil)
            XCTAssertGreaterThan(colours(in: bitmap), 2, "\(name) \(look) is blank")
            let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
            try FileManager.default.createDirectory(
                at: Self.folder, withIntermediateDirectories: true)
            try png.write(to: Self.folder.appendingPathComponent("\(name)-\(look).png"))
        }
    }

    func testTheFirstStartAsksBeforeItDownloads() async throws {
        let model = try await model([Self.empty, Self.consent])
        XCTAssertEqual(SetupSheet(model.state), .consent)
        try await shoot(model, "M1-window")  // the empty window under the sheet
        try shootSheet(model, "M1-consent")
    }

    func testTheDownloadShowsItsSteps() async throws {
        let model = try await model([Self.empty, Self.settingUp])
        XCTAssertEqual(SetupSheet(model.state), .download)
        try shootSheet(model, "M2-download")
    }

    func testAServerThatDoesNotAnswerIsNamed() async throws {
        let model = try await model([Self.empty, Self.setupFailed])
        XCTAssertEqual(SetupSheet(model.state), .failed)
        try shootSheet(model, "M3-server")
    }

    func testTheRemovalQuestionSaysWhatEachChoiceFrees() {
        let question = RemovalQuestion(
            sizes: RemovalSizes(
                modelsText: "This frees 2.2 GB.", everythingText: "This frees 2.3 GB."))
        XCTAssertEqual(question.alert.informativeText, "This frees 2.2 GB.")
        XCTAssertFalse(question.everything)
        question.checkbox.state = .on
        question.toggled()
        XCTAssertEqual(question.alert.informativeText, "This frees 2.3 GB.")
        XCTAssertTrue(question.everything)
        XCTAssertEqual(question.alert.buttons.count, 2)
        XCTAssertTrue(question.alert.buttons[0].hasDestructiveAction)
    }

    func testPlaceholdersAreFilledFromTheCatalog() {
        XCTAssertEqual(localized("about %1$@", "2.2 GB"), "about 2.2 GB")
        XCTAssertTrue(localized(
            "To hear the drums, Stickler needs %1$lld trained models. They are downloaded once; "
                + "after that, everything runs on this computer, offline.", 1)
            .hasPrefix("To hear the drums, Stickler needs a trained model."))
    }

    func testASavedFileCanBeShownInTheFinder() async throws {
        let saved = #"{"event": "notice", "seq": 9, "text": "Saved “Eye of the Tiger.pdf”", "#
            + #""opens": "/Users/me/Desktop/Eye of the Tiger.pdf"}"#
        let model = try await model([Self.empty, Self.recent, Self.result, saved])
        XCTAssertEqual(model.notice?.opens, "/Users/me/Desktop/Eye of the Tiger.pdf")
        XCTAssertNotNil(Exports.result(model))
        try await shoot(model, "M7-saved")
    }

    func testNothingIsExportedWhileTheSongIsAnalysed() async throws {
        let model = try await model([Self.empty, Self.analysing])
        XCTAssertNil(Exports.result(model))  // nothing to export while it analyses
        XCTAssertNil(Exports.sheet(model))
        XCTAssertFalse(Exports.canSaveTrack(model))
    }

    func testOnlySoundFilesAreTakenWhenDropped() {
        XCTAssertTrue(Panels.isSong(URL(fileURLWithPath: "/m/Eye of the Tiger.flac")))
        XCTAssertTrue(Panels.isSong(URL(fileURLWithPath: "/m/a.MP3")))
        XCTAssertFalse(Panels.isSong(URL(fileURLWithPath: "/m/notes.txt")))
        XCTAssertFalse(Panels.isSong(URL(fileURLWithPath: "/m/folder")))
    }
}

/// The app as a build leaves it, without its core (SPEC.md, module `mac-package`, scope 3).
extension ScreenshotTests {
    func testAnAppWithoutItsCoreSaysWhatIsMissing() async throws {
        // the app as the build leaves it, before `scripts/mac_bundle.sh` puts the core in
        let resources = FileManager.default.temporaryDirectory
            .appendingPathComponent("screens-\(UUID().uuidString)/Stickler.app/Contents/Resources")
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "screens-\(UUID().uuidString)"))
        let model = AppModel(defaults: defaults, languages: ["en"]) { languages in
            CoreClient.app(
                languages: languages, environment: [:], resources: resources, development: false)
        }
        model.launch()
        for _ in 0..<200 where model.phase == .running {
            try await Task.sleep(for: .milliseconds(10))
        }
        guard case .stopped(let end) = model.phase else {
            return XCTFail("a core that is not there cannot run: \(model.phase)")
        }
        XCTAssertTrue(end.neverStarted)
        XCTAssertEqual(
            end.details.first, "missing: \(resources.path)/core/python/bin/python3")
        try await shoot(model, "stopped-incomplete")
    }
}

/// A core that ends when the test says so.
final class DyingCore: Core, @unchecked Sendable {
    private let lock = NSLock()
    private var end: (@Sendable (CoreEnd) -> Void)?

    func start(
        onEvent _: @escaping @Sendable (Incoming) -> Void,
        onEnd: @escaping @Sendable (CoreEnd) -> Void
    ) {
        lock.withLock { end = onEnd }
    }

    func send(_: Command) async throws -> Reply {
        throw CoreClientError.notRunning
    }

    func quit(seconds _: Double) async {}

    func die(_ how: CoreEnd) {
        lock.withLock { end }?(how)
    }
}
