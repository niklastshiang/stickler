import Foundation
import Testing

@testable import SticklerCore

private func helloWith(_ graphics: String) -> String {
    #"{"event": "hello", "protocol": 1, "version": "22", "language": "de", "#
        + #""has_news": false, "graphics": \#(graphics)}"#
}

private func card(ticked: Bool) -> String {
    #"{"label": "Card", "detail": "More.", "on": \#(ticked)}"#
}

/// The choice of the graphics card (SPEC.md, module `graphics-card`).
@MainActor @Suite struct GraphicsCard {
    private func launched(_ graphics: String) async throws -> (Harness, AppModel) {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        try harness.core.emit(helloWith(graphics))
        #expect(await settled { model.language == "de" })
        return (harness, model)
    }

    @Test func withoutACardNothingIsOfferedOrSent() async throws {
        let (harness, model) = try await launched("null")
        #expect(model.graphics == nil)
        model.setGraphics(true)
        #expect(model.graphics == nil)
        #expect(!harness.core.sent.contains(.setGraphics(true)))
    }

    @Test func theChoiceShowsAtOnceThenWhatTheCoreStored() async throws {
        let (harness, model) = try await launched(card(ticked: true))
        #expect(model.graphics == GraphicsChoice(label: "Card", detail: "More.", isOn: true))
        // the core could not save it: its reply holds the old value
        harness.core.queue(
            "set_graphics", with: #""ok": true, "graphics": \#(card(ticked: true))"#,
            after: .milliseconds(100))
        model.setGraphics(false)
        #expect(model.graphics?.isOn == false)  // at once
        #expect(await settled { model.graphics?.isOn == true })
        #expect(harness.core.sent.contains(.setGraphics(false)))
    }

    @Test func aRefusedChoiceGoesBackToTheValueBefore() async throws {
        let (harness, model) = try await launched(card(ticked: false))
        harness.core.queue(
            "set_graphics", with: refusal("Nicht jetzt."), after: .milliseconds(100))
        model.setGraphics(true)
        #expect(model.graphics?.isOn == true)  // at once
        #expect(await settled { model.notice?.text == "Nicht jetzt." })
        #expect(model.graphics?.isOn == false)
    }
}
