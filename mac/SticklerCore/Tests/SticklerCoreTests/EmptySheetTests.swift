import Foundation
import Testing

@testable import SticklerCore

/// A sheet without notes (SPEC.md "Say why a sheet is empty", `docs/bridge.md` "A sheet
/// without notes"): the core says why and what the result still offers; a line of an older
/// core, without the fields, keeps its sheet and its exports.

/// The `result` of a song without notes, as the core sends it: no controls, no bars, the
/// artist alone under the title.
func emptyResultEvent(seq: Int, reason: String = "no_drums") -> String {
    #"{"event": "state", "seq": \#(seq), "state": {"kind": "result", "#
        + #""instrument": "drums", "writing": null, "other_written": false, "#
        + #""song": "/m/quiet.flac", "#
        + #""title": "Quiet", "subtitle": "Nobody", "artist": "Nobody", "seconds": 12.0, "#
        + #""tempo": 120, "meter": [4, 4], "dotted": false, "musicxml": "/c/q.musicxml", "#
        + #""corrections": {"tempo": "normal", "beats_per_bar": null, "first_downbeat": null, "#
        + #""simplify": true, "repeats": true, "divided_in": null}, "correcting": false, "#
        + #""controls": null, "#
        + #""empty": {"reason": "\#(reason)", "title": "No Drums Found", "#
        + #""description": "Stickler heard no drums in this song."}, "sheet": 1, "#
        + #""clicks": null, "bars": [], "can_open": true, "can_cancel": false, "#
        + #""can_retry": false, "can_close": true, "can_export": true, "#
        + #""can_export_sheet": false, "can_export_track": true, "can_agree": false, "#
        + #""can_not_now": false, "can_retry_setup": false, "can_remove_models": false, "#
        + #""can_show_instrument": true}}"#
}

func decodedState(_ line: String) throws -> AppState {
    let complete = BridgeLines.complete(line)
    guard case .event(_, .state(let state)) = try Incoming(line: Data(complete.utf8)) else {
        throw Incoming.Unreadable(Data(line.utf8))
    }
    return state
}

@Test func aSheetWithoutNotesSaysWhyAndOffersOnlyTheDrumTrack() throws {
    let line = emptyResultEvent(seq: 3)
    let state = try decodedState(line)
    guard case .result(let result) = state.screen else {
        Issue.record("not a result: \(state.screen.kind)")
        return
    }
    #expect(
        result.empty
            == EmptySheet(
                reason: "no_drums", title: "No Drums Found",
                description: "Stickler heard no drums in this song."))
    #expect(result.controls == nil && result.bars.isEmpty && result.subtitle == "Nobody")
    #expect(state.can.export && !state.can.exportSheet)
    // the core sends its nulls: no controls, no clicks
    let sent = try #require(try object(line)["state"] as? NSDictionary)
    #expect(sent["controls"] is NSNull && result.controls == nil)
    #expect(sent["clicks"] is NSNull && result.clicks == nil)
}

@Test func aReasonOfANewerCoreIsKeptForItsTexts() throws {
    let state = try decodedState(emptyResultEvent(seq: 3, reason: "too_short"))
    guard case .result(let result) = state.screen else {
        Issue.record("not a result")
        return
    }
    #expect(result.empty?.reason == "too_short" && result.empty?.title == "No Drums Found")
}

@Test func aResultWithNotesHasNoEmptyPageAndItsSheetExports() throws {
    let line = resultEvent(seq: 2)
    let state = try decodedState(line)
    guard case .result(let result) = state.screen else {
        Issue.record("not a result")
        return
    }
    #expect(result.empty == nil)
    #expect(state.can.export && state.can.exportSheet)
    // a state without a result offers neither
    let empty = try decodedState(#"{"event": "state", "seq": 1, "state": "# + emptyState + "}")
    #expect(!empty.can.export && !empty.can.exportSheet)
}

@Test func theSheetsExportsAndTheDrumTrackAreSeparateFlags() {
    #expect(!Abilities(export: true).exportSheet && !Abilities(export: true).exportTrack)
    #expect(Abilities(exportSheet: true).exportSheet)
    #expect(!Abilities(open: true).exportSheet)
    #expect(!Abilities(export: true, exportSheet: false).exportSheet)
}

@MainActor @Suite struct TheEmptySheet {
    @Test func asksForNoPagesAndHasNoNoteSizeToChange() async throws {
        let (harness, model) = try running(settle: .milliseconds(20))
        harness.core.answer("pages", with: pagesReply("p"))
        model.sheet.resize(to: 800)
        try harness.core.emit(resultEvent(seq: 1))
        #expect(await settled { model.sheet.pages.count == 1 })
        try harness.core.emit(emptyResultEvent(seq: 2))  // another song, without notes
        #expect(await settled { model.sheet.pages.isEmpty })
        #expect(!model.sheet.canZoom)
        model.sheet.resize(to: 900)
        try await Task.sleep(for: .milliseconds(80))
        #expect(pagesAsked(harness.core).count == 1)  // the core would refuse
        try harness.core.emit(resultEvent(seq: 3, song: "/m/drums.flac", sheet: 2))
        #expect(await settled { model.sheet.pages.count == 1 && model.sheet.canZoom })
        #expect(pagesAsked(harness.core).count == 2)
    }

    @Test func playsButHasNoBarsToStepThrough() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("step", with: #""ok": true, "seconds": 2.0"#)
        try harness.core.emit(emptyResultEvent(seq: 1))
        #expect(await settled { model.playback.canPlay })
        #expect(!model.playback.canStep && model.playback.label.isEmpty)
        model.playback.nextBar()
        model.playback.previousBar()
        try await Task.sleep(for: .milliseconds(50))
        #expect(!harness.core.sent.contains { $0.name == "step" })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })  // the song still plays
        try harness.core.emit(try playingResult(seq: 2))
        #expect(await settled { model.playback.canStep })
    }
}
