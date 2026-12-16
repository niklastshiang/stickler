import Foundation
import SticklerCore

/// A `ScriptedCore` whose lines and replies are complete: the fields a test names are put over
/// the examples of `docs/bridge.md` (`BridgeLines`), as the core sends every field.
func scriptedCore(lines: [String], replies: [String: String] = [:]) -> ScriptedCore {
    scriptedCore(
        lines: lines.map(BridgeLines.complete),
        replies: Dictionary(
            uniqueKeysWithValues: replies.map {
                ($0.key, BridgeLines.replyFields($0.key, $0.value))
            }))
}
