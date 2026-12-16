import Foundation
import SticklerCore
import XCTest

/// A `ScriptedCore` whose lines and replies are complete: the fields a test names are put over
/// the examples of `docs/bridge.md` (`BridgeLines`), as the core sends every field. A line the
/// app cannot read fails the test at once: `ScriptedCore` would drop it without a word, and the
/// test would wait for a state that never comes.
func scriptedCore(
    lines: [String], replies: [String: String] = [:], file: StaticString = #filePath,
    line: UInt = #line
) -> ScriptedCore {
    let complete = lines.map(BridgeLines.complete)
    for text in complete where (try? Incoming(line: Data(text.utf8))) == nil {
        XCTFail("a fixture line the app cannot read: \(text.prefix(300))", file: file, line: line)
    }
    return ScriptedCore(
        lines: complete,
        replies: Dictionary(
            uniqueKeysWithValues: replies.map {
                ($0.key, BridgeLines.replyFields($0.key, $0.value))
            }))
}
