import SticklerCore
import SwiftUI
import XCTest

@testable import Stickler

/// Playing the song without its instrument, saving it, and the pale uncertain notes (SPEC.md
/// "Play without your instrument, and uncertain notes"): what the switch, the Controls menu's
/// item, the Export entry and the inspector's card decide, with the reader's answers given by
/// `FakeAsking` and the core played by `ScriptedCore`.
@MainActor
final class WithoutTests: XCTestCase {
    var asking = FakeAsking()
    var real: (any Asking)?

    override func setUp() async throws {
        real = Ask.reader
        asking = FakeAsking()
        Ask.reader = asking
    }

    override func tearDown() async throws {
        if let real {
            Ask.reader = real
        }
    }

    static let cost = #""ok": true, "minutes": 8, "text": "Takes about 8 minutes.", "#
        + #""download": true"#
    static let free = #""ok": true, "minutes": 0, "text": "", "download": false"#

    /// A model showing a result that plays; `uncertain` says the model was not sure of notes.
    func model(
        replies: [String: String] = [:], uncertain: Bool = false
    ) async throws -> (AppModel, ScriptedCore) {
        var line = CorrectionsTests.result(bars: true)
        if uncertain {
            line = line.replacingOccurrences(
                of: #""sheet": 4,"#, with: #""sheet": 4, "has_uncertain": true,"#)
        }
        let core = ScriptedCore(
            lines: [ScreenshotTests.empty, line],
            replies: replies.merging([
                "settings": ScreenshotTests.settings,
                "volumes": #""ok": true, "song": 0.7, "hits": 1.0"#
            ]) { given, _ in given })
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "without-\(UUID().uuidString)"))
        let model = AppModel(defaults: defaults, languages: ["en"], player: QuietPlayer()) { _ in
            core
        }
        model.launch()
        try await until { model.playback.canPlay }
        return (model, core)
    }

    func until(_ condition: @escaping () -> Bool) async throws {
        var waited = 0
        while !condition(), waited < 200 {
            waited += 1
            try await Task.sleep(for: .milliseconds(10))
        }
        XCTAssertTrue(condition(), "timed out")
    }

    // MARK: The switch

    func testTheSwitchAsksNothingWhenTheFileOrTheStemIsThere() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.free])
        await Without.choose(true, model)
        XCTAssertTrue(asking.separations.isEmpty)
        XCTAssertTrue(model.playback.withoutOn)
        try await until { core.sent.contains(.playWithout) }
        XCTAssertTrue(core.sent.contains(.songWithoutCost(saving: false)))
    }

    func testTheDrumsAskTheQuestionOfM20BeforeTheFirstSeparation() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.cost])
        asking.goOn = true
        await Without.choose(true, model)
        XCTAssertEqual(asking.separations.count, 1)
        XCTAssertEqual(asking.separations.first?.question, "Play Without the Drums?")
        XCTAssertEqual(asking.separations.first?.cost, "Takes about 8 minutes.")
        XCTAssertEqual(asking.separations.first?.action, "Separate the Drums")
        XCTAssertTrue(model.playback.withoutOn)  // on when the separation starts
        try await until { core.sent.contains(.playWithout) }
    }

    func testCancellingTheQuestionLeavesTheSwitchOffAndSendsNothing() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.cost])
        asking.goOn = false
        await Without.choose(true, model)
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertFalse(model.playback.withoutOn)
        XCTAssertFalse(core.sent.contains(.playWithout))
    }

    func testTurningItOffIsAtOnceAndAsksNothing() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.free])
        await Without.choose(true, model)
        await Without.choose(false, model)
        XCTAssertFalse(model.playback.withoutOn)
        XCTAssertEqual(core.sent.filter { $0.name == "song_without_cost" }.count, 1)
    }

    func testTheSwitchWorksWithoutAResultOnlyAsAnUnansweredWish() async throws {
        let core = ScriptedCore(lines: [ScreenshotTests.empty])
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "without-\(UUID().uuidString)"))
        let model = AppModel(defaults: defaults, languages: ["en"], player: QuietPlayer()) { _ in
            core
        }
        model.launch()
        await Without.choose(true, model)
        XCTAssertFalse(model.playback.withoutOn)
        XCTAssertFalse(core.sent.contains { $0.name == "song_without_cost" })
        XCTAssertFalse(ControlsMenu.withoutEnabled(model))
    }

    func testTheBindingReadsTheWishAndSetsItThroughTheQuestion() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.free])
        let binding = Without.binding(model)
        XCTAssertFalse(binding.wrappedValue)
        binding.wrappedValue = true
        try await until { binding.wrappedValue }
        try await until { core.sent.contains(.playWithout) }
        binding.wrappedValue = false
        try await until { !binding.wrappedValue }
    }

    func testTheTextsFollowTheInstrument() {
        XCTAssertEqual(Without.question(.drums), "Play Without the Drums?")
        XCTAssertEqual(Without.question(.piano), "Play Without the Piano?")
        XCTAssertEqual(Without.action(.drums), "Separate the Drums")
        XCTAssertEqual(Without.action(.piano), "Separate the Piano")
        XCTAssertEqual(Without.hint(.drums), "Play the song without its drums")
        XCTAssertEqual(Without.hint(.piano), "Play the song without its piano")
    }

    func testTheControlsMenuItemWorksWithAResultThatPlaysAndNotWithOnlyTheHits() async throws {
        let (model, _) = try await model()
        XCTAssertTrue(ControlsMenu.withoutEnabled(model))
        XCTAssertEqual(model.playback.withoutTitle, "Without Drums")
        model.playback.setHear(.hits)
        XCTAssertFalse(ControlsMenu.withoutEnabled(model))
        model.playback.setHear(.song)
        XCTAssertTrue(ControlsMenu.withoutEnabled(model))
    }

    func testTheCapsuleAndTheMenuBuildWithTheSwitch() async throws {
        let (model, _) = try await model(replies: ["song_without_cost": Self.free])
        _ = Playbar(playback: model.playback).body
        _ = PlaybackOverlay(model: model).body
        _ = ControlsItems(model: model).body
    }

    // MARK: Export

    func testTheSongWithoutShowsTheTracksCostFirstAndIsSavedWithItsName() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.cost])
        let dest = FileManager.default.temporaryDirectory
            .appendingPathComponent("without-\(UUID().uuidString).flac")
        asking.save = dest
        await Exports.songWithout(model)
        XCTAssertEqual(asking.headings, ["Save the Song Without the Drums?"])
        XCTAssertEqual(asking.costs, ["Takes about 8 minutes."])
        XCTAssertEqual(asking.offered, ["Eye of the Tiger (without drums).flac"])
        XCTAssertEqual(asking.endings, [["flac", "wav"]])
        try await until { core.sent.contains(.exportSongWithout(dest: dest.path)) }
        XCTAssertTrue(core.sent.contains(.songWithoutCost(saving: true)))
    }

    func testNothingIsAskedWhenTheSongWithoutIsThereAndCancellingSendsNothing() async throws {
        let (model, core) = try await model(replies: ["song_without_cost": Self.free])
        asking.save = nil
        await Exports.songWithout(model)
        XCTAssertTrue(asking.headings.isEmpty)
        XCTAssertEqual(asking.offered.count, 1)  // the save panel only
        asking.goOn = false
        let (other, otherCore) = try await self.model(replies: ["song_without_cost": Self.cost])
        await Exports.songWithout(other)
        try await Task.sleep(for: .milliseconds(50))
        XCTAssertEqual(asking.offered.count, 1)  // declined before the panel
        XCTAssertFalse(core.sent.contains { $0.name == "export_song_without" })
        XCTAssertFalse(otherCore.sent.contains { $0.name == "export_song_without" })
    }

    func testTheEntryFollowsTheSideAndNamesAreInTheReadersLanguage() {
        XCTAssertEqual(Exports.withoutTitle(.drums), "Song without Drums…")
        XCTAssertEqual(Exports.withoutTitle(.piano), "Song without Piano…")
        XCTAssertEqual(
            Exports.withoutHint(.drums), "The song with the drums taken out, as FLAC or WAV")
        XCTAssertEqual(
            Exports.withoutHint(.piano), "The song with the piano taken out, as FLAC or WAV")
        XCTAssertEqual(Exports.withoutQuestion(.piano), "Save the Song Without the Piano?")
        XCTAssertEqual(
            Exports.withoutName("/m/Eye of the Tiger.flac", .drums),
            "Eye of the Tiger (without drums).flac")
        XCTAssertEqual(
            Exports.withoutName("/m/Eye of the Tiger.flac", .piano),
            "Eye of the Tiger (without piano).flac")
    }

    func testNothingIsSavedWithoutAResult() async throws {
        let core = ScriptedCore(lines: [ScreenshotTests.empty])
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "without-\(UUID().uuidString)"))
        let model = AppModel(defaults: defaults, languages: ["en"]) { _ in core }
        model.launch()
        asking.save = FileManager.default.temporaryDirectory.appendingPathComponent("x")
        await Exports.songWithout(model)
        XCTAssertTrue(asking.offered.isEmpty)
        XCTAssertFalse(core.sent.contains { $0.name == "song_without_cost" })
    }

    // MARK: Uncertain notes

    func testTheCardOnTheScreenIsForTheDrumsAndTheSwitchNeedsUncertainNotes() async throws {
        let (plain, _) = try await model()
        XCTAssertTrue(CorrectionsMenu.showsUncertain(plain))
        XCTAssertFalse(CorrectionsMenu.canSwitchUncertain(plain))
        let (marked, core) = try await model(uncertain: true)
        XCTAssertTrue(CorrectionsMenu.canSwitchUncertain(marked))
        let controls = try XCTUnwrap(CorrectionsMenu.controls(marked))
        _ = CorrectionsInspector(model: marked, controls: controls).body
        marked.sheet.setUncertainNotes(false)
        try await until { core.sent.contains(.setUncertainNotes(false)) }
    }
}
