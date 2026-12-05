import Foundation
import Testing

@testable import SticklerCore

/// The row "Notation" in the corrections inspector (SPEC.md "Notation after Gould"): a setting
/// for every song that the sheet's model keeps beside the note size.
@MainActor @Suite struct TheNotation {
    @Test func theStyleComesFromTheSettingsAtStart() async throws {
        let harness = try Harness()
        let model = harness.model()
        harness.preset(
            "settings",
            with: #""ok": true, "appearance": "system", "zoom": 1.0, "song_volume": 0.7, "#
                + #""hits_volume": 1.0, "setup_agreed": true, "#
                + #""check_updates": false, "update_shown": 0, "updates_asked": true, "#
                + #""notation_style": "gould", "percent": "100%""#)
        model.launch()
        #expect(await settled { model.sheet.notationStyle == "gould" })
    }

    @Test func aChoiceShowsAtOnceAndThenWhatTheCoreStored() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        let stored = #""ok": true, "notation_style": "gould""#
        harness.core.answer("set_notation_style", with: stored)
        model.sheet.setNotationStyle("gould")
        #expect(model.sheet.notationStyle == "gould")  // at once
        #expect(await settled { harness.core.actions.contains(.setNotationStyle("gould")) })
        // the core could not save the next one: the stored style comes back
        model.sheet.setNotationStyle("compact")
        #expect(await settled { harness.core.actions.contains(.setNotationStyle("compact")) })
        #expect(await settled { model.sheet.notationStyle == "gould" })
    }

    @Test func aRefusedChoiceKeepsTheStyleBeforeAndSaysWhy() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        harness.core.answer("set_notation_style", with: refusal("Nicht jetzt."))
        model.sheet.setNotationStyle("gould")
        #expect(await settled { model.notice?.text == "Nicht jetzt." })
        #expect(model.sheet.notationStyle == "compact")
    }

    @Test func theCommandCarriesTheStyle() throws {
        let line = try Command.setNotationStyle("gould").line(id: 5)
        let text = try #require(String(bytes: line, encoding: .utf8))
        #expect(try object(text) == object(#"{"cmd":"set_notation_style","style":"gould","id":5}"#))
    }
}
