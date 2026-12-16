import Foundation
import Testing

@testable import SticklerCore

/// What comes after its song or its side was left (SPEC.md, module `piano-app`): it goes, or
/// waits until the side is back, and nothing is told.
@MainActor @Suite struct OvertakenByTheOtherSide {
    @Test func theNoticeThatThePianoIsReadyGoesWithItsSong() async throws {
        let (harness, model) = try running()
        try harness.core.show(1, SideResult(other: true).line)
        try harness.core.emit(
            #"{"event": "notice", "seq": 2, "text": "Ready", "opens": null, "shows": "piano"}"#)
        #expect(await settled { model.notice?.text == "Ready" })
        try harness.core.show(3, SideResult(sheet: 2, other: true).line)  // still this song
        #expect(await settled { model.result?.sheet == 2 })
        #expect(model.notice?.text == "Ready")
        try harness.core.show(
            4,
            #"{"kind": "analysing", "song": "/b", "name": "b", "heading": "H", "text": "T", "#
                + #""steps": []}"#)
        #expect(await settled { model.notice == nil })
        model.tell(Notice(text: "Saved", opens: "/f"))
        try harness.core.show(5, emptyState)
        #expect(await settled { model.state.screen == .empty })
        #expect(model.notice?.text == "Saved")  // a saved file stays worth showing
    }

    @Test func pagesRefusedBecauseTheSideWasLeftAreAskedForWhenItIsBack() async throws {
        let (harness, model) = try running(settle: .milliseconds(20))
        harness.core.answer("pages", with: pagesReply("old"))
        model.sheet.resize(to: 800)
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.sheet.pages.count == 1 })
        harness.core.queue("pages", with: refusal("Not now."), after: .milliseconds(80))
        try harness.core.show(2, SideResult(sheet: 2).line)  // a correction
        #expect(await settled { pagesAsked(harness.core).count == 2 })
        try harness.core.show(3, pianoAnalysing)
        #expect(await settled { !model.sheet.canZoom })
        try await Task.sleep(for: .milliseconds(200))
        #expect(model.notice == nil)
        harness.core.answer("pages", with: pagesReply("new"))
        try harness.core.show(4, SideResult(sheet: 2).line)
        #expect(await settled { model.sheet.pages.first?.svg == "new" })
    }

    @Test func aBarStepOvertakenByThePianosPageSaysNothing() async throws {
        let (harness, model) = try await PlayingTheTwoSides().started(FakePlayer())
        harness.core.queue("step", with: refusal("Not now."), after: .milliseconds(80))
        model.playback.nextBar()
        model.playback.nextBar()  // waits for the first
        #expect(await settled { harness.core.sent.contains { $0.name == "step" } })
        try harness.core.show(2, pianoAnalysing)
        #expect(await settled { !model.playback.canStep })
        try await Task.sleep(for: .milliseconds(200))
        #expect(model.notice == nil)
        #expect(harness.core.sent.filter { $0.name == "step" }.count == 1)
    }
}
