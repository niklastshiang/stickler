import Foundation
import Testing

@testable import SticklerCore

/// One contract (SPEC.md, module `core-bridge`, task 332): every field the document names is
/// always sent, a line without one is unreadable (the client logs it and goes on), and reading
/// a line ends in a value or an error, never in a trap.

private func without(_ line: String) throws -> [(field: String, line: String)] {
    let root = try object(line)
    var lines: [(String, String)] = []
    for name in root.allKeys.compactMap({ $0 as? String }) {
        lines.append((name, BridgeLines.without(line, name)))
    }
    if let state = root["state"] as? NSDictionary {
        for name in state.allKeys.compactMap({ $0 as? String }) {
            lines.append(("state.\(name)", BridgeLines.without(line, "state.\(name)")))
        }
    }
    return lines
}

@Test func everyDocumentedLineWithAFieldLessEndsInAValueOrAnError() throws {
    let lines = try documentExamples().flatMap(\.lines).filter {
        $0.hasPrefix(#"{"event""#) || $0.hasPrefix(#"{"kind""#)
    }
    var cut = 0
    for line in lines {
        let state = #"{"event": "state", "seq": 1, "state": \#(line)}"#
        let event = line.hasPrefix(#"{"kind""#) ? state : line
        for shorter in try without(event) {
            cut += 1
            _ = try? Incoming(line: Data(shorter.line.utf8))
        }
    }
    #expect(cut > 100)
}

@Test func aStateWithoutItsAbilitiesOrItsSideIsUnreadable() throws {
    let result = BridgeLines.complete(#"{"event": "state", "seq": 1, "state": {"kind": "result"}}"#)
    for name in [
        "can_open", "can_export", "can_export_sheet", "can_export_track", "can_show_instrument",
        "instrument", "bars", "sheet", "other_written", "has_uncertain", "correcting"
    ] {
        let shorter = BridgeLines.without(result, "state.\(name)")
        #expect(throws: (any Error).self, "\(name)") { try Incoming(line: Data(shorter.utf8)) }
    }
    let empty = BridgeLines.complete(#"{"event": "state", "seq": 1, "state": {"kind": "empty"}}"#)
    #expect(try object(empty)["state"] is NSDictionary)
    #expect(try Incoming(line: Data(empty.utf8)) == .event(seq: 1, .state(.empty)))  // no side
}

@Test func anEventWithoutItsSequenceNumberOrAHelloWithoutItsNewsIsUnreadable() throws {
    let notice = BridgeLines.complete(#"{"event": "notice", "seq": 4}"#)
    #expect(throws: Incoming.Unreadable.self) {
        try Incoming(line: Data(BridgeLines.without(notice, "seq").utf8))
    }
    let hello = BridgeLines.complete(#"{"event": "hello"}"#)
    #expect(throws: (any Error).self) {
        try Incoming(line: Data(BridgeLines.without(hello, "has_news").utf8))
    }
    // another protocol is refused by its number, whatever else it says
    let other = #"{"event": "hello", "protocol": 99}"#
    #expect(try Incoming(line: Data(other.utf8)) == .hello(
        Hello(protocol: 99, version: "", language: "", hasNews: false)))
}

@MainActor @Suite struct ARepliesMissingField {
    @Test func askingForWhatTheReplyLacksAnswersNothingAndGoesOn() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        harness.core.answer("a4_pages", with: #""ok": true"#)  // no `title`, no `pages`
        #expect(await model.a4Pages() == nil)
        #expect(await model.trackCost(.track) == nil)  // the same for the track's cost
        try harness.core.emit(emptyStateEvent)
        #expect(await settled { model.state.screen == .empty })
    }
}

private let emptyStateEvent = #"{"event": "state", "seq": 1, "state": \#(emptyState)}"#
