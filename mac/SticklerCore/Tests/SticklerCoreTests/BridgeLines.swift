import Foundation

/// The example lines of `docs/bridge.md`, and complete lines built from them (SPEC.md, module
/// `core-bridge`: the core sends every field, so an app test sends every field too).
///
/// A test names the fields it cares about; `complete` and `reply` put them over the document's
/// example of the same event, state or command, and what the test does not name stays what the
/// document shows. A line of a kind, an event or a command the document does not know, a bare
/// `"ok": true` and a refusal stay as they are. Foundation only: the app tests share this file.
enum BridgeLines {
    /// `docs/bridge.md`, read from the checkout this package lives in.
    static func document() throws -> String {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()  // SticklerCoreTests
            .deletingLastPathComponent()  // Tests
            .deletingLastPathComponent()  // SticklerCore
            .deletingLastPathComponent()  // mac
            .deletingLastPathComponent()
        let file = root.appendingPathComponent("docs/bridge.md")
        return try String(contentsOf: file, encoding: .utf8)
    }

    /// A ```json block: the lines, with the `## ` section and the `### ` heading above them.
    struct Block: Sendable {
        let section: String
        let heading: String
        var lines: [String]
    }

    /// The blocks, read and cut once: a test's lines are completed hundreds of times, and
    /// reading the document each time would cost the tests their timing. A document that cannot
    /// be read ends the run at once and says where it looked (the Xcode test host has no other
    /// working directory than the package tests).
    static let blocks: [Block] = {
        do {
            return try readBlocks()
        } catch {
            preconditionFailure("docs/bridge.md cannot be read from \(#filePath): \(error)")
        }
    }()

    private static let examples: [String: [String]] = {
        var found: [String: [String]] = [:]
        for block in blocks where found["\(block.section)/\(block.heading)"] == nil {
            found["\(block.section)/\(block.heading)"] = block.lines
        }
        return found
    }()

    private static func readBlocks() throws -> [Block] {
        var blocks: [Block] = []
        var section = ""
        var heading = ""
        var inside = false
        for line in try document().split(separator: "\n", omittingEmptySubsequences: false) {
            if line.hasPrefix("## ") {
                section = String(line.dropFirst(3))
                heading = section
            } else if line.hasPrefix("#") {
                heading = line.trimmingCharacters(in: CharacterSet(charactersIn: "# `"))
            } else if line == "```json" {
                inside = true
                blocks.append(Block(section: section, heading: heading, lines: []))
            } else if line == "```" {
                inside = false
            } else if inside {
                blocks[blocks.count - 1].lines.append(String(line))
            }
        }
        return blocks
    }

    /// The first example line of `heading` in `section`; `index` 1 is a command's reply.
    static func example(_ section: String, _ heading: String, line index: Int = 0) -> String? {
        guard let lines = examples["\(section)/\(heading)"], lines.indices.contains(index) else {
            return nil
        }
        return lines[index]
    }

    /// `line` (an event or a state, written with the fields the test names) over the example of
    /// its event or kind; a state inside an event is completed the same way.
    static func complete(_ line: String) -> String {
        guard var own = object(line) else { return line }
        if let name = own["event"] as? String {
            guard let full = example("Events", name).flatMap(object) else { return line }
            if let state = own["state"] as? [String: Any] {
                own["state"] = completeState(state)
            }
            return text(merged(full, own))
        }
        if own["kind"] != nil {
            return text(completeState(own))
        }
        return line
    }

    /// The reply to `command` with the fields a test names after `"id": 1, `.
    static func reply(_ command: String, _ fields: String) -> String {
        let bare = "{\"id\": 1, \(fields)}"
        let name = command.replacingOccurrences(of: " as_is", with: "")
        guard fields != #""ok": true"#, !fields.contains(#""ok": false"#),
            let full = example("Commands", name, line: 1).flatMap(object),
            let own = object(bare)
        else { return bare }
        return text(merged(full, own))
    }

    /// What follows `"id": ` in a reply: `reply(_:_:)` without its id, for a core that adds one.
    static func replyFields(_ command: String, _ fields: String) -> String {
        guard var full = object(reply(command, fields)) else { return fields }
        full["id"] = nil
        return String(text(full).dropFirst().dropLast())
    }

    /// `line` without the field at `path` (dotted: `state.purpose`), for a line that lacks one.
    static func without(_ line: String, _ path: String) -> String {
        guard var root = object(line) else { return line }
        var keys = path.split(separator: ".").map(String.init)
        let last = keys.removeLast()
        func remove(_ node: inout [String: Any], _ rest: ArraySlice<String>) {
            if let next = rest.first {
                var inner = node[next] as? [String: Any] ?? [:]
                remove(&inner, rest.dropFirst())
                node[next] = inner
            } else {
                node[last] = nil
            }
        }
        remove(&root, keys[...])
        return text(root)
    }

    private static func completeState(_ own: [String: Any]) -> [String: Any] {
        guard let kind = own["kind"] as? String, let full = example("States", kind).flatMap(object)
        else { return own }
        return merged(full, own)
    }

    /// `own` over `base`: an object inside an object field by field, anything else replaced.
    private static func merged(_ base: [String: Any], _ own: [String: Any]) -> [String: Any] {
        var result = base
        for (key, value) in own {
            if let inner = value as? [String: Any], let before = base[key] as? [String: Any] {
                result[key] = merged(before, inner)
            } else {
                result[key] = value
            }
        }
        return result
    }

    private static func object(_ line: String) -> [String: Any]? {
        (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any]
    }

    private static func text(_ object: [String: Any]) -> String {
        let data = try? JSONSerialization.data(
            withJSONObject: object, options: [.withoutEscapingSlashes])
        return data.flatMap { String(bytes: $0, encoding: .utf8) } ?? ""
    }
}
