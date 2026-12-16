import AppKit
import SticklerCore
import XCTest

@testable import Stickler

/// Design screen M12 (SPEC.md "Say why a sheet is empty"): a song without notes says why in
/// place of its sheet, in light and dark; it still plays and offers its drum track, nothing of
/// the sheet's own.
extension ScreenshotTests {
    /// The `result` of a song without notes, as the core sends it (`docs/bridge.md`, "A sheet
    /// without notes"): no controls, no bars, the artist alone under the title.
    static func emptySheet(_ reason: String, title: String, description: String) -> String {
        #"{"event": "state", "seq": 3, "state": {"kind": "result", "#
            + #""song": "/Users/me/Music/Silence.flac", "title": "Silence", "#
            + #""subtitle": "Test Tones", "artist": "Test Tones", "seconds": 30.0, "#
            + #""tempo": 120, "meter": [4, 4], "musicxml": "/c/s.musicxml", "corrections": "#
            + #"{"tempo": "normal", "beats_per_bar": null, "first_downbeat": null, "#
            + #""simplify": true, "repeats": true}, "correcting": false, "controls": null, "#
            + #""empty": {"reason": "\#(reason)", "title": "\#(title)", "#
            + #""description": "\#(description)"}, "sheet": 1, "clicks": null, "bars": [], "#
            + #""can_open": true, "can_close": true, "can_export": true, "#
            + #""can_export_sheet": false, "has_uncertain": false, "#
            + #""can_show_instrument": false}}"#
    }

    static let noDrums = emptySheet(
        "no_drums", title: "No Drums Found",
        description: "Stickler heard no drums in this song. A song without drums, a very "
            + "quiet one or a test tone gives no notes.")

    static let noBeat = emptySheet(
        "no_beat", title: "No Beat Found",
        description: "Stickler heard drums, but no steady beat to write them on, as in a test "
            + "tone or a song without a pulse.")

    func testASongWithoutNotesSaysWhyInPlaceOfItsSheet() async throws {
        for (line, name) in [(Self.noDrums, "M12-no-drums"), (Self.noBeat, "M12-no-beat")] {
            let lines = [Self.empty, Self.recent, line]
            let core = scriptedCore(
                lines: lines,
                replies: [
                    "settings": Self.settings,
                    "volumes": #""ok": true, "song": 0.0, "hits": 1.0"#
                ])
            let model = try await model(lines, core: core, player: QuietPlayer())
            try await wait(2) { model.playback.canPlay }
            XCTAssertEqual(model.title, "Silence")
            XCTAssertEqual(model.subtitle, "Test Tones")
            // the song plays, without bars to step through
            XCTAssertTrue(ControlsMenu.enabled(model))
            XCTAssertFalse(model.playback.canStep)
            let items = ControlsMenu.items(model.playback)
            XCTAssertEqual(
                items.map { ControlsMenu.enabled($0, model) }, [true, false, false, true],
                "\(items.map(\.title))")
            // the drum track can be saved; the PDF, the MusicXML and Open With are off
            XCTAssertTrue(model.state.can.export && !model.state.can.exportSheet)
            XCTAssertNotNil(Exports.result(model))
            XCTAssertNil(Exports.sheet(model))
            // nothing to correct or to zoom
            XCTAssertFalse(CorrectionsMenu.enabled(model))
            XCTAssertFalse(CorrectionsMenu.presented(shown: true, model))
            XCTAssertFalse(ZoomMenu.enabled(model))
            try await shoot(model, name)
            XCTAssertFalse(core.sent.contains { $0.name == "pages" }, "the core has none for it")
            XCTAssertTrue(model.sheet.pages.isEmpty)
        }
    }
}
