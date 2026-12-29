import Foundation
import Testing

@testable import SticklerCore

/// An `update` event's line (`docs/bridge.md`) for `status`.
func updateLine(seq: Int, atStart: Bool, status: String = "newer", show: Bool = true) -> String {
    BridgeLines.complete(
    #"{"event": "update", "seq": \#(seq), "at_start": \#(atStart), "result": {"#
        + #""status": "\#(status)", "current": 11, "#
        + #""url": "https://github.com/niklastshiang/stickler/releases/tag/v12", "#
        + #""heading": "Stickler 12 Is Available", "body": "You have Stickler 11.", "#
        + #""notice": "Stickler 12 is available", "show": \#(show)}}"#)
}

/// A `settings` reply's fields with "Check at every start" `check`.
func settingsFields(check: Bool) -> String {
    #""ok": true, "appearance": "system", "zoom": 1.0, "song_volume": 0.7, "#
        + #""hits_volume": 1.0, "setup_agreed": true, "check_updates": \#(check), "#
        + #""update_shown": 0, "updates_asked": true, "percent": "100%""#
}

let newer = UpdateResult(
    status: "newer", current: 11,
    url: "https://github.com/niklastshiang/stickler/releases/tag/v12",
    heading: "Stickler 12 Is Available", body: "You have Stickler 11.",
    notice: "Stickler 12 is available", show: true)

let checking = #""ok": true, "checking": true"#

@Test func aReleaseNumberIsReadAsANumberOrAsText() throws {
    let decoder = JSONDecoder()
    let read = try decoder.decode([ReleaseNumber].self, from: Data(#"[21, "22.10"]"#.utf8))
    #expect(read == [21, ReleaseNumber("22.10")])
    #expect(throws: DecodingError.self) {
        try decoder.decode([ReleaseNumber].self, from: Data("[22.10]".utf8))
    }
}

@MainActor @Suite struct CheckForUpdates {
    @Test func theCheckAtStartIsAskedOnceTheCoreRuns() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        #expect(await settled { harness.core.sent.contains(.checkUpdate(atStart: true)) })
        #expect(model.update == nil && model.notice == nil)
    }

    @Test func aNewerReleaseAtStartIsTheNoticeWithItsDetails() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        try harness.core.emit(updateLine(seq: 1, atStart: true))
        #expect(await settled { model.notice != nil })
        let notice = Notice(text: "Stickler 12 is available", opens: nil, details: newer)
        #expect(model.notice == notice)
        #expect(model.update == nil)  // nothing opens by itself
        model.showUpdate(newer)  // "Details"
        #expect(model.update == .result(newer))
        #expect(model.notice == nil)
        #expect(!harness.core.sent.contains(.checkUpdate(atStart: false)))  // asks nobody
    }

    @Test func nothingIsShownAtStartUnlessTheCoreSaysShow() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        try harness.core.emit(updateLine(seq: 1, atStart: true, show: false))
        try harness.core.emit(updateLine(seq: 2, atStart: true, status: "current", show: false))
        try harness.core.emit(#"{"event": "notice", "seq": 3, "text": "after", "opens": null}"#)
        #expect(await settled { model.notice != nil })
        #expect(model.notice?.text == "after")  // the first two left no notice
        #expect(model.update == nil)
    }

    @Test func theMenuOpensTheDialogAsksTheCoreAndShowsTheResult() async throws {
        let harness = try Harness()
        harness.preset("settings", with: settingsFields(check: true))
        harness.preset("check_update", with: checking)
        let model = harness.model()
        model.launch()
        await model.checkForUpdates()
        #expect(model.update == .checking)
        #expect(model.checkUpdates)  // the box starts as the core stores it
        #expect(harness.core.sent.contains(.checkUpdate(atStart: false)))
        try harness.core.emit(updateLine(seq: 1, atStart: false))
        #expect(await settled { model.update == .result(newer) })
        model.closeUpdate()
        #expect(model.update == nil)
    }

    @Test func aResultAfterCancelIsDropped() async throws {
        let harness = try Harness()
        harness.preset("check_update", with: checking)
        let model = harness.model()
        model.launch()
        await model.checkForUpdates()
        model.closeUpdate()  // Cancel
        try harness.core.emit(updateLine(seq: 1, atStart: false))
        try harness.core.emit(#"{"event": "notice", "seq": 2, "text": "after", "opens": null}"#)
        #expect(await settled { model.notice != nil })
        #expect(model.update == nil)
    }

    @Test func aRefusedOrIdleCheckLeavesNoDialogWaiting() async throws {
        let harness = try Harness()
        harness.preset("check_update", with: refusal("Nicht jetzt."))
        let model = harness.model()
        model.launch()
        await model.checkForUpdates()
        #expect(model.update == nil)
        #expect(model.notice?.text == "Nicht jetzt.")
        harness.core.answer("check_update", with: #""ok": true, "checking": false"#)
        await model.checkForUpdates()
        #expect(model.update == nil)
    }

    @Test func theBoxSendsItsStateAndTryAgainAsksAgain() async throws {
        let harness = try Harness()
        harness.preset("check_update", with: checking)
        let model = harness.model()
        model.launch()
        model.setCheckUpdates(true)
        #expect(model.checkUpdates)
        #expect(await settled { harness.core.sent.contains(.setCheckUpdates(true)) })
        await model.checkForUpdates()
        await model.checkForUpdates()  // "Try Again"
        #expect(model.update == .checking)
        #expect(harness.core.sent.filter { $0 == .checkUpdate(atStart: false) }.count == 2)
    }

    @Test func aNewCoreStartsWithoutTheOldDialog() async throws {
        let harness = try Harness()
        harness.preset("check_update", with: checking)
        let model = harness.model()
        model.launch()
        await model.checkForUpdates()
        model.startAgain()
        #expect(model.update == nil)
    }

    @Test func theEventAndTheCommandAreReadAndWrittenAsTheDocumentSays() throws {
        let line = Data(updateLine(seq: 4, atStart: false).utf8)
        #expect(try Incoming(line: line) == .event(seq: 4, .update(atStart: false, newer)))
        let command = try Command.checkUpdate(atStart: true).line(id: 1)
        #expect(String(bytes: command, encoding: .utf8)?.contains(#""at_start":true"#) == true)
    }
}
