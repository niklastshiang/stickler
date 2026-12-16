import AppKit
import SticklerCore
import SwiftUI
import XCTest

@testable import Stickler

/// Design screens M14 to M18 (SPEC.md, module `piano-app`) in light and dark: the switch "Drums,
/// Piano" over the sheet, the piano's consent, its steps, the drums meanwhile and the notice
/// that it is ready, "No Piano Found", and "Write the Piano" on a song without drums.
extension ScreenshotTests {
    static let openSong = #""instrument": "piano", "open_song": {"title": "Eye of the Tiger", "#
        + #""subtitle": "Survivor · ♩ = 109 · 4/4", "seconds": 16.0}, "#
        + #""song": "/Users/me/Music/Eye of the Tiger.flac", "can_open": true, "#
        + #""can_close": true, "can_show_instrument": true, "#

    static func event(_ seq: Int, _ state: String) -> String {
        #"{"event": "state", "seq": \#(seq), "state": {\#(state)}}"#
    }

    /// A result of one side with the bars of the fixtures: the drums' groove has eight, the
    /// stand-in models' piano four, each of 2 s.
    static func sideResult(
        _ side: String, seq: Int = 3, writing: String? = nil, sheet: Int = 1
    ) -> String {
        let count = side == "piano" ? 4 : 8
        let bars = (0..<count).map { bar in
            #"{"start": \#(Double(bar) * 2), "end": \#(Double(bar + 1) * 2), "#
                + #""bar": \#(bar + 1), "label": "Bar \#(bar + 1) of \#(count)"}"#
        }
        return event(
            seq,
            #""kind": "result", "instrument": "\#(side)", "#
                + #""writing": \#(writing.map { "\"\($0)\"" } ?? "null"), "#
                + #""song": "/Users/me/Music/Eye of the Tiger.flac", "#
                + #""title": "Eye of the Tiger", "subtitle": "Survivor · ♩ = 109 · 4/4", "#
                + #""artist": "Survivor", "seconds": 16.0, "tempo": 109, "meter": [4, 4], "#
                + #""musicxml": "/c/e.\#(side).musicxml", "corrections": {"tempo": "normal", "#
                + #""beats_per_bar": null, "first_downbeat": null, "simplify": true, "#
                + #""repeats": true}, "correcting": false, "sheet": \#(sheet), "#
                + #""has_uncertain": false, "#
                + #""controls": {"tempo": "normal", "beats_per_bar": 4, "fewer": true, "#
                + #""more": true, "first_one": 1, "first_one_label": "Beat 1", "#
                + #""earlier": false, "later": true, "simplify": true, "repeats": true, "#
                + #""corrected": false, "divided_in": 0}, "#
                + #""clicks": "/c/e.\#(side).wav", "bars": [\#(bars.joined(separator: ", "))], "#
                + #""can_open": true, "can_close": true, "can_export": true, "#
                + #""can_export_track": \#(writing == nil), "can_show_instrument": true"#)
    }

    /// Four steps with the first `done` behind them and the next one running.
    static func pianoSteps(done: Int) -> String {
        let rows = [
            ("separate", "Separate the piano", "The longest step: about 8 minutes"),
            ("transcribe", "Detect the notes", "Which keys, when and how loud"),
            ("beats", "Find the beat and the bars", "The same as the drums’"),
            ("engrave", "Write the notes", "Two staves, bars, beams")
        ]
        let written = rows.enumerated().map { index, row in
            let state = index < done ? "done" : index == done ? "running" : "waiting"
            return #"{"id": "\#(row.0)", "label": "\#(row.1)", "detail": "\#(row.2)", "#
                + #""state": "\#(state)"}"#
        }
        return "[" + written.joined(separator: ", ") + "]"
    }

    static let pianoAnalysing = event(
        4,
        #""kind": "analysing", \#(openSong)"name": "Eye of the Tiger", "can_cancel": true, "#
            + #""heading": "Writing the Piano Part", "text": "You can go on with the drums. "#
            + #"Stickler tells you when the piano is ready.", "#
            + #""steps": \#(pianoSteps(done: 1))"#)

    static let pianoDownload = event(
        4,
        #""kind": "setting_up", \#(openSong)"can_cancel": true, "#
            + #""heading": "Downloading the Models", "text": "You can go on with the drums. "#
            + #"If this is interrupted, Stickler picks up where it stopped the next time you "#
            + #"switch to the piano.", "#
            + #""steps": \#(pianoSteps(done: 0))"#)

    static let pianoFailed = event(
        4,
        #""kind": "failed", \#(openSong)"name": "Eye of the Tiger", "reason": "analysis", "#
            + #""title": "The Analysis Failed", "description": "Something went wrong while "#
            + #"listening to “Eye of the Tiger.flac”.", "details": "transkun (exit 1)", "#
            + #""can_retry": true"#)

    static let pianoConsent = event(
        4,
        #""kind": "consent", \#(openSong)"heading": "The Piano Needs Two More Models", "#
            + #""intro": "To write the piano part, Stickler needs two more trained models. They "#
            + #"are downloaded once; after that, everything runs on this computer, offline.", "#
            + #""note": "Writing the piano takes longer than the drums: about 10 minutes for a "#
            + #"song of 4 minutes, more on a slower computer.", "#
            + #""models": [{"id": "roformer_piano", "#
            + #""name": "BS-RoFormer", "does": "separates the piano from the song", "#
            + #""licence": "Licence unknown", "#
            + #""size": "2 GB"}, {"id": "transkun", "name": "Transkun", "#
            + #""does": "detects the notes", "#
            + #""licence": "Licence unknown", "#
            + #""size": "1 GB"}], "total_size": "3 GB", "check_updates": true, "#
            + #""can_agree": true, "can_not_now": true"#)

    /// The `pages` reply for the stand-in models' piano (scripts/bridge_stand_ins.py), 876
    /// pixels wide, recorded from the real core.
    static func pianoPages() throws -> String {
        let line = try fixture("piano_pages")
        let start = #"{"id": 0, "#
        guard line.hasPrefix(start), line.hasSuffix("}") else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return String(line.dropFirst(start.count).dropLast())
    }

    /// A model whose core plays `lines` after the empty window, with the sheet `pages`.
    func sideModel(
        _ lines: [String], pages: String? = nil
    ) async throws -> (AppModel, ScriptedCore) {
        let all = [Self.empty, Self.recent] + lines
        let core = scriptedCore(
            lines: all,
            replies: [
                "pages": try pages ?? Self.pagesReply(), "settings": Self.settings,
                "volumes": #""ok": true, "song": 0.0, "hits": 1.0"#
            ])
        let model = try await model(all, core: core, player: QuietPlayer())
        try await wait(2) { model.playback.canPlay }
        return (model, core)
    }

    func testThePianosSheetHasTheSwitchAndItsOwnWords() async throws {
        let (model, _) = try await sideModel(
            [Self.sideResult("piano")], pages: try Self.pianoPages())
        XCTAssertTrue(model.showsSwitch)
        XCTAssertEqual(model.side, .piano)
        XCTAssertEqual(
            ControlsMenu.hearing(model.playback).map(\.title), ["Song", "Notes", "Both"])
        XCTAssertEqual(ControlsMenu.volumeTitle(model.playback), "Detected notes")
        model.playback.seek(to: 3)
        try await shoot(model, "M14-piano")
        try await shootView(overlay(model), "M14-controls")
        try await shootView(VolumeSliders(playback: model.playback), "M14-volume")
        try await shootView(SideSwitch(model: model).padding(12), "M14-switch")
        let controls = try XCTUnwrap(CorrectionsMenu.controls(model))
        XCTAssertFalse(CorrectionsMenu.showsNotation(model), "the piano has one notation")
        try await shootView(
            CorrectionsInspector(model: model, controls: controls)
                .frame(width: CorrectionsInspector.width, height: 560),
            "M14-corrections")
    }

    func testThePianosPagesCarryTheWordsTheCoreSent() async throws {
        let (writing, _) = try await sideModel([Self.sideResult("drums"), Self.pianoAnalysing])
        guard case .analysing(let analysing) = writing.state.screen else {
            return XCTFail("no analysis")
        }
        XCTAssertEqual(analysing.heading, "Writing the Piano Part")
        XCTAssertTrue(analysing.text.hasPrefix("You can go on with the drums."))
        XCTAssertEqual(analysing.steps.count, 4)
        let (loading, _) = try await sideModel([Self.sideResult("drums"), Self.pianoDownload])
        guard case .settingUp(let download) = loading.state.screen else {
            return XCTFail("no download")
        }
        XCTAssertEqual(download.heading, "Downloading the Models")
        XCTAssertTrue(download.text.hasPrefix("You can go on with the drums."))
        XCTAssertTrue(download.text.hasSuffix("you switch to the piano."))
        let (asking, _) = try await sideModel([Self.sideResult("drums"), Self.pianoConsent])
        guard case .consent(let consent) = asking.state.screen else { return XCTFail("no consent") }
        XCTAssertEqual(consent.heading, "The Piano Needs Two More Models")
        XCTAssertTrue(consent.intro.contains("two more trained models"))
        XCTAssertEqual(consent.models.count, 2)
        XCTAssertEqual(consent.note?.hasPrefix("Writing the piano takes longer"), true)
    }

    func testThePianosConsentLiesOverTheDrums() async throws {
        let (model, core) = try await sideModel([Self.sideResult("drums"), Self.pianoConsent])
        XCTAssertEqual(SetupSheet(model.state), .consent)
        XCTAssertEqual(model.side, .drums)
        XCTAssertNotNil(model.result, "the drums' sheet stays in the window")
        guard case .consent(let consent) = model.state.screen else { return XCTFail("no consent") }
        XCTAssertEqual(consent.heading, "The Piano Needs Two More Models")
        XCTAssertEqual(consent.note?.hasPrefix("Writing the piano takes longer"), true)
        try shootSheet(model, "M15-consent")
        model.agree(checkUpdates: nil)  // no box: the setting stays as it is
        try await wait(2) { core.sent.contains(.agree(checkUpdates: nil)) }
        XCTAssertTrue(core.sent.contains(.agree(checkUpdates: nil)))
    }

    func testThePianosStepsLeaveTheDrumsInReach() async throws {
        let pages = [
            (Self.pianoAnalysing, "M16-analysing"), (Self.pianoDownload, "M16-download"),
            (Self.pianoFailed, "M16-failed")
        ]
        for (line, name) in pages {
            let (model, _) = try await sideModel([Self.sideResult("drums"), line])
            XCTAssertNil(SetupSheet(model.state), "no sheet holds the drums")
            XCTAssertTrue(model.showsSwitch && model.side == .piano)
            if name == "M16-failed" {
                // a failed analysis pauses the song as an export does (e860fc6): no playback
                // over the error page
                XCTAssertFalse(ControlsMenu.enabled(model), "no playback under the failure")
            } else {
                XCTAssertTrue(ControlsMenu.enabled(model), "the song plays meanwhile")
                let playback = model.playback
                XCTAssertEqual(
                    ControlsMenu.hearing(playback).map { ControlsMenu.enabled($0.hear, playback) },
                    [true, false, false])
            }
            XCTAssertFalse(CorrectionsMenu.enabled(model))
            XCTAssertEqual(model.subtitle, "Survivor · ♩ = 109 · 4/4")
            try await shoot(model, name)
            try assertNoLineBesideThePage(name)
        }
    }

    /// Between the toolbar and the controls the window's left edge has one colour: centred by the
    /// scroll view's anchor, the page had the toolbar's line above its first words (2026-12-08).
    private func assertNoLineBesideThePage(_ name: String) throws {
        for look in ["light", "dark"] {
            let file = Self.folder.appendingPathComponent("\(name)-\(look).png")
            let bitmap = try XCTUnwrap(NSBitmapImageRep(data: Data(contentsOf: file)))
            let scale = bitmap.pixelsWide / 900
            let edge = (60 * scale..<560 * scale).compactMap {
                bitmap.colorAt(x: 10 * scale, y: $0)?.description
            }
            XCTAssertEqual(edge.count, 500 * scale)
            XCTAssertEqual(Set(edge).count, 1, "\(name) \(look) has a line across the page")
        }
    }

    func testTheDrumsMeanwhileAndTheNoticeThatThePianoIsReady() async throws {
        let (meanwhile, _) = try await sideModel([Self.sideResult("drums", writing: "piano")])
        XCTAssertTrue(meanwhile.writingPiano)
        XCTAssertNotNil(Exports.sheet(meanwhile))
        XCTAssertFalse(Exports.canSaveTrack(meanwhile), "two models at once need too much memory")
        try await shoot(meanwhile, "M17-meanwhile")
        try await shootView(SideSwitch(model: meanwhile).padding(12), "M17-switch")

        let notice = #"{"event": "notice", "seq": 5, "text": "The piano part is ready", "#
            + #""opens": null, "shows": "piano"}"#
        let (ready, _) = try await sideModel([Self.sideResult("drums"), notice])
        XCTAssertEqual(ready.notice?.shows, .piano)
        try await shootView(overlay(ready), "M17-ready")
    }

    func testNoPianoFoundAndTheButtonOnASongWithoutDrums() async throws {
        let none = Self.emptySheet(
            "no_piano", title: "No Piano Found",
            description: "Stickler heard no piano in this song, or only a few notes that come "
                + "from other instruments."
        ).replacingOccurrences(
            of: #""kind": "result", "#,
            with: #""kind": "result", "instrument": "piano", "can_show_instrument": true, "#)
        let (piano, _) = try await sideModel([none])
        XCTAssertFalse(piano.offersPiano || piano.playback.hasNotes)
        try await shoot(piano, "M18-no-piano")
        let quiet = Self.noDrums.replacingOccurrences(
            of: #""kind": "result", "#,
            with: #""kind": "result", "instrument": "drums", "can_show_instrument": true, "#)
        let (drums, _) = try await sideModel([quiet])
        XCTAssertTrue(drums.offersPiano)
        try await shoot(drums, "M18-no-drums")
    }
}

// MARK: A sheet without notes (an extension, as the backups)

extension LogicTests {
    func testASheetWithoutNotesOffersOnlyItsDrumTrack() async throws {
        let (model, core) = try await model(
            [ScreenshotTests.noDrums],
            replies: [
                "track_cost": Self.cost,
                "file_names": #""ok": true, "musicxml": "", "pdf": "", "#
                    + #""track": "Silence (drums).flac", "without": """#
            ])
        try await until { Exports.result(model) != nil }
        XCTAssertNil(Exports.sheet(model))
        asking.save = temporary("x")
        asking.program = URL(fileURLWithPath: "/Applications/MuseScore 4.app")
        await Exports.musicXML(model)
        Exports.openWith(model)
        await Exports.pdf(model)
        XCTAssertTrue(asking.offered.isEmpty && asking.opened.isEmpty)
        asking.goOn = true
        await Exports.track(model)
        XCTAssertEqual(asking.offered, ["Silence (drums).flac"])
        try await until { core.sent.contains { $0.name == "export_track" } }
        XCTAssertFalse(
            core.sent.contains { $0.name == "a4_pages" || $0.name == "export_musicxml" })
    }
}

// MARK: The piano's exports (an extension, as the backups)

extension LogicTests {
    func testThePianosExportsHaveItsName() async throws {
        let (model, core) = try await model(
            [ScreenshotTests.sideResult("piano")],
            replies: [
                "file_names": #""ok": true, "musicxml": "Eye of the Tiger (piano).musicxml", "#
                    + #""pdf": "", "track": "", "without": """#
            ])
        try await until { Exports.sheet(model) != nil }
        let dest = temporary("piano.musicxml")
        asking.save = dest
        await Exports.musicXML(model)
        XCTAssertEqual(asking.offered, ["Eye of the Tiger (piano).musicxml"])
        try await until { core.sent.contains(.exportMusicXML(dest: dest.path)) }
    }

    func testThePianoTrackAsksOnlyWhenItCosts() async throws {
        let free = #""ok": true, "minutes": 0, "text": "", "download": false, "#
            + #""question": "Save the Piano Track?", "action": "Choose Where to Save…""#
        let dear = #""ok": true, "minutes": 7, "text": "About 7 minutes.", "download": false, "#
            + #""question": "Save the Piano Track?", "action": "Choose Where to Save…""#
        let names = #""ok": true, "musicxml": "", "pdf": "", "#
            + #""track": "Eye of the Tiger (piano).flac", "without": """#
        let dest = temporary("piano.flac")
        asking.save = dest
        asking.goOn = false
        for (cost, saved) in [(free, true), (dear, false)] {
            let (model, core) = try await model(
                [ScreenshotTests.sideResult("piano")],
                replies: ["track_cost": cost, "file_names": names])
            try await until { Exports.canSaveTrack(model) }
            await Exports.track(model)
            if saved {
                XCTAssertTrue(asking.separations.isEmpty, "the separated piano is there")
                try await until {
                    core.sent.contains(.exportTrack(dest: dest.path, purpose: .track))
                }
            } else {
                XCTAssertEqual(asking.separations.map(\.question), ["Save the Piano Track?"])
                XCTAssertEqual(asking.separations.map(\.cost), ["About 7 minutes."])
                XCTAssertFalse(core.sent.contains { $0.name == "export_track" })
            }
        }
        XCTAssertEqual(asking.offered, ["Eye of the Tiger (piano).flac"])
        XCTAssertEqual(asking.endings, [["flac", "wav"]])
    }

    func testNoTrackIsSavedWhileThePianoIsWritten() async throws {
        let (model, core) = try await model(
            [ScreenshotTests.sideResult("drums", writing: "piano")])
        try await until { Exports.sheet(model) != nil }
        await Exports.track(model)
        XCTAssertTrue(asking.separations.isEmpty && asking.offered.isEmpty)
        XCTAssertFalse(core.sent.contains { $0.name == "track_cost" })
    }

    func testTheSidesHaveTheirNamesAndKeys() {
        XCTAssertEqual(Sides.items.map(\.title), ["Drums", "Piano"])
        XCTAssertEqual(Sides.items.map(\.key), ["1", "2"])
        XCTAssertEqual(Sides.items.map(\.id), [.drums, .piano])
    }
}
