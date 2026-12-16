import Foundation
import Testing

@testable import SticklerCore

/// A `news` event's line (`docs/bridge.md`) of `form`.
func newsLine(seq: Int, form: String = "window", ticked: Bool = true) -> String {
    #"{"event": "news", "seq": \#(seq), "form": "\#(form)", "#
        + #""news": \#(newsFields(ticked: ticked))}"#
}

func newsFields(ticked: Bool = true) -> String {
    #"{"release": 20, "title": "What’s New in Stickler 20", "#
        + #""headline": "Stickler went on a diet.", "items": ["One.", "Two."], "#
        + #""checkbox": "Show what’s new after an update", "on": \#(ticked), "#
        + #""button": "Continue", "#
        + #""notice": "What’s New in Stickler 20", "notice_button": "Show"}"#
}

func stateLine(seq: Int, _ state: String) -> String {
    #"{"event": "state", "seq": \#(seq), "state": \#(state)}"#
}

let helloNews = #"{"event": "hello", "protocol": 1, "version": "20", "language": "en", "#
    + #""has_news": true}"#
let consentState = #"{"kind": "consent", "song": null, "heading": "H", "intro": "I", "#
    + #""note": null, "models": [], "total_size": "1 GB", "#
    + #""check_updates": true, "can_open": true, "can_agree": true, "can_not_now": true}"#

let diet = News(
    release: 20, title: "What’s New in Stickler 20", headline: "Stickler went on a diet.",
    items: ["One.", "Two."], checkbox: "Show what’s new after an update", isOn: true,
    button: "Continue", notice: "What’s New in Stickler 20", noticeButton: "Show")

@MainActor @Suite struct WhatsNew {
    /// A launched model whose core has said `hello` and shows the empty page.
    private func quiet(
        song: String? = nil, hello: String = helloNews
    ) async throws -> (Harness, AppModel) {
        let harness = try Harness()
        let model = harness.model()
        model.launch(song: song)
        try harness.core.emit(hello)
        try harness.core.emit(stateLine(seq: 1, emptyState))
        #expect(await settled { model.hasNews == (hello == helloNews) })
        return (harness, model)
    }

    @Test func helloSaysWhetherThereAreNews() async throws {
        let (_, model) = try await quiet()
        #expect(model.hasNews && model.canAskNews)
        let (_, without) = try await quiet(
            hello: #"{"event": "hello", "protocol": 1, "version": "19", "language": "en", "#
                + #""has_news": false}"#)
        #expect(!without.hasNews && !without.canAskNews)
    }

    @Test func aWindowOverTheEmptyPageOpensTheSheetWithTheBoxAsTheCoreSaysIt() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2, ticked: false))
        #expect(await settled { model.newsSheet != nil })
        #expect(model.newsSheet == News(
            release: 20, title: "What’s New in Stickler 20", headline: "Stickler went on a diet.",
            items: ["One.", "Two."], checkbox: "Show what’s new after an update", isOn: false,
            button: "Continue", notice: "What’s New in Stickler 20", noticeButton: "Show"))
        #expect(!model.newsOn && model.notice == nil)
        model.closeNews()
        #expect(model.newsSheet == nil)
    }

    @Test func theBoxIsSavedAtOnce() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        model.setWhatsNew(false)
        #expect(!model.newsOn)
        #expect(await settled { harness.core.sent.contains(.setWhatsNew(false)) })
    }

    @Test func theBoxShowsTheChoiceAtOnceThenWhatTheCoreStored() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        // the core could not save it: its reply, a moment later, holds the old value
        harness.core.queue(
            "set_whats_new", with: #""ok": true, "whats_new": true"#, after: .milliseconds(100))
        model.setWhatsNew(false)
        #expect(!model.newsOn)  // at once
        #expect(await settled { model.newsStored == true && model.newsOn })  // what is stored
        // saved: the reply agrees
        harness.core.queue(
            "set_whats_new", with: #""ok": true, "whats_new": false"#, after: .milliseconds(100))
        model.setWhatsNew(false)
        #expect(!model.newsOn)  // at once, while the reply is on its way
        #expect(await settled { model.newsStored == false })  // the reply is taken in
        #expect(!model.newsOn)
    }

    @Test func aRefusedBoxGoesBackToTheValueBefore() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        harness.core.queue(
            "set_whats_new", with: refusal("Nicht jetzt."), after: .milliseconds(100))
        model.setWhatsNew(false)
        #expect(!model.newsOn)  // at once, while the refusal is on its way
        #expect(await settled { model.notice?.text == "Nicht jetzt." })
        #expect(model.newsOn)
    }

    @Test func aCoreThatCannotBeAskedGivesTheBoxBack() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        harness.core.queue("set_whats_new", with: "not running", after: .milliseconds(100))
        model.setWhatsNew(false)
        #expect(!model.newsOn)  // at once
        #expect(await settled { harness.core.sent.contains(.setWhatsNew(false)) })
        #expect(await settled { model.newsOn })  // and back, the core could not be asked
    }

    @Test func aNoticesShowOpensTheBoxAsLastStoredNotAsTheNoticeWas() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2, form: "notice"))  // the box was ticked then
        #expect(await settled { model.notice != nil })
        // the menu's window: untick the box, close it
        harness.core.answer("whats_new", with: #""ok": true, "news": \#(newsFields())"#)
        harness.core.queue(
            "set_whats_new", with: #""ok": true, "whats_new": false"#, after: .milliseconds(300))
        await model.whatsNew()
        #expect(model.newsSheet != nil)
        model.setWhatsNew(false)
        #expect(await settled { model.newsStored == false })  // the reply is taken in
        model.closeNews()
        model.showNews(diet)  // the notice is still up, its payload says ticked
        #expect(model.newsSheet == diet)
        #expect(!model.newsOn)
    }

    private static func writes(_ state: AppState) -> Bool {
        if case .result(let result) = state.screen { result.writing == .piano } else { false }
    }

    @Test func aHeldNoticeWaitsWhileTheResultIsCorrectedOrAWriterRuns() async throws {
        let (harness, model) = try await quiet()
        model.open("/m/e.flac")
        try harness.core.emit(newsLine(seq: 2))
        let base = emptyResultEvent(seq: 3)
        let correcting = base.replacingOccurrences(
            of: #""correcting": false"#, with: #""correcting": true"#)
        try harness.core.emit(correcting)
        #expect(await settled { model.state.screen != .empty })  // the state's rules have run
        #expect(model.notice == nil)  // being corrected
        let writing = base.replacingOccurrences(
            of: #""writing": null"#, with: #""writing": "piano""#
        ).replacingOccurrences(of: #""seq": 3"#, with: #""seq": 4"#)
        try harness.core.emit(writing)
        #expect(await settled { Self.writes(model.state) })
        #expect(model.notice == nil)  // the piano is being written
        try harness.core.emit(emptyResultEvent(seq: 5))
        #expect(await settled { model.notice?.news == diet })  // at rest
    }

    @Test func aNoticeIsShownAsItIsAndItsShowOpensTheKeptPayload() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2, form: "notice"))
        #expect(await settled { model.notice != nil })
        #expect(model.notice == Notice(text: "What’s New in Stickler 20", opens: nil, news: diet))
        #expect(model.newsSheet == nil)
        model.showNews(diet)
        #expect(model.newsSheet == diet && model.notice == nil)
        #expect(!harness.core.sent.contains(.whatsNew))  // no second request
    }

    @Test func aSongHandedOverAtLaunchHoldsTheWindowUntilItsResultIsOnScreen() async throws {
        let (harness, model) = try await quiet(song: "/m/e.flac")
        // the race: `start` was answered with an empty page and the `open` is still on its way
        try harness.core.emit(newsLine(seq: 2))
        try harness.core.emit(stateLine(seq: 3, analysing))
        try harness.core.emit(#"{"event": "notice", "seq": 4, "text": "x", "opens": null}"#)
        #expect(await settled { model.notice?.text == "x" })
        #expect(model.newsSheet == nil)  // no sheet, and no notice before the result
        #expect(await settled { harness.core.actions.count >= 2 })
        #expect(Array(harness.core.actions.prefix(2)) == [.start, .open(path: "/m/e.flac")])
        try harness.core.emit(emptyResultEvent(seq: 5))
        #expect(await settled { model.notice?.news == diet })
        #expect(model.newsSheet == nil)
        model.showNews(diet)  // "Show"
        #expect(model.newsSheet == diet)
    }

    @Test func aSongTheReaderOpensCountsAsOnItsWayToo() async throws {
        let (harness, model) = try await quiet()
        model.open("/m/e.flac")
        try harness.core.emit(newsLine(seq: 2))
        try harness.core.emit(emptyResultEvent(seq: 3))
        #expect(await settled { model.notice?.news == diet })
        #expect(model.newsSheet == nil)
    }

    @Test func aRefusedOpenLetsTheHeldWindowOpen() async throws {
        let harness = try Harness()
        harness.preset("open", with: refusal("Nicht jetzt."))
        let model = harness.model()
        model.launch(song: "/m/e.flac")
        try harness.core.emit(stateLine(seq: 1, emptyState))
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })  // nothing is on its way any more
        #expect(model.notice?.text == "Nicht jetzt.")
    }

    @Test func neverTwoSheetsAtOnce() async throws {
        let (harness, model) = try await quiet()
        // the update dialog is up: the window gives way to its notice
        harness.core.answer("check_update", with: checking)
        await model.checkForUpdates()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.notice?.news == diet })
        #expect(model.update == .checking && model.newsSheet == nil)
        model.showNews(diet)  // refused while the dialog is up
        #expect(model.newsSheet == nil && model.notice?.news == diet)
        #expect(!model.canAskNews)
        model.closeUpdate()
        #expect(model.canAskNews)
        // and the other way round
        model.showNews(diet)
        #expect(model.newsSheet == diet)
        await model.checkForUpdates()
        model.showUpdate(newer)
        #expect(model.update == nil)
        #expect(!model.canAskNews)
        await model.whatsNew()
        #expect(!harness.core.sent.contains(.whatsNew))
    }

    @Test func aSetupSheetTakesTheWindowsPlace() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        try harness.core.emit(stateLine(seq: 3, consentState))
        #expect(await settled { model.newsSheet == nil })
        #expect(!model.canAskNews)
        // a window that comes over the consent page is a notice
        try harness.core.emit(newsLine(seq: 4))
        #expect(await settled { model.notice?.news == diet })
        #expect(model.newsSheet == nil)
    }

    @Test func theMenuAsksTheCoreForTheWindowWhateverTheBoxSays() async throws {
        let (harness, model) = try await quiet()
        let unticked = newsFields(ticked: false)
        harness.core.answer("whats_new", with: #""ok": true, "news": \#(unticked)"#)
        await model.whatsNew()
        #expect(harness.core.sent.contains(.whatsNew))
        #expect(model.newsSheet?.isOn == false && !model.newsOn)
        model.closeNews()
        harness.core.answer("whats_new", with: #""ok": true, "news": null"#)
        await model.whatsNew()
        #expect(model.newsSheet == nil)
    }

    @Test func anEntryWithoutNewsAsksNobody() async throws {
        let (harness, model) = try await quiet(
            hello: #"{"event": "hello", "protocol": 1, "version": "19", "language": "en", "#
                + #""has_news": false}"#)
        await model.whatsNew()
        #expect(!harness.core.sent.contains(.whatsNew))
        #expect(model.newsSheet == nil)
    }

    @Test func aNewCoreStartsWithoutTheOldNews() async throws {
        let (harness, model) = try await quiet()
        try harness.core.emit(newsLine(seq: 2))
        #expect(await settled { model.newsSheet != nil })
        model.startAgain()
        #expect(model.newsSheet == nil && !model.hasNews)
        try harness.core.emit(stateLine(seq: 1, emptyState))
        try harness.core.emit(newsLine(seq: 2))  // the new core's, from its own first state
        #expect(await settled { model.newsSheet != nil })
    }

    @Test func aFormThisClientDoesNotKnowIsIgnored() throws {
        let line = newsLine(seq: 3, form: "banner")
        #expect(
            try Incoming(line: Data(BridgeLines.complete(line).utf8))
                == .event(seq: 3, .unknown(name: "news")))
        let known = try Incoming(
            line: Data(BridgeLines.complete(newsLine(seq: 3, form: "notice")).utf8))
        #expect(known == .event(seq: 3, .news(form: .notice, diet)))
    }
}
