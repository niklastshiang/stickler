import Foundation
import Testing

@testable import SticklerCore

/// `docs/bridge.md` is the contract (SPEC.md, module `mac-shell`, task 108): every example line
/// decodes, and what it decodes to says what the document says (the text fields and the `can_*`
/// flags), so a field the document renames fails here.

/// The JSON lines of each ```json block, with the heading above it.
func documentExamples() throws -> [(heading: String, lines: [String])] {
    var blocks: [(String, [String])] = []
    var heading = ""
    var inside = false
    for line in try bridgeDocument().split(separator: "\n", omittingEmptySubsequences: false) {
        if line.hasPrefix("#") {
            heading = line.trimmingCharacters(in: CharacterSet(charactersIn: "# `"))
        } else if line == "```json" {
            inside = true
            blocks.append((heading, []))
        } else if line == "```" {
            inside = false
        } else if inside {
            blocks[blocks.count - 1].1.append(String(line))
        }
    }
    return blocks
}

func object(_ text: String) throws -> NSDictionary {
    try #require(try JSONSerialization.jsonObject(with: Data(text.utf8)) as? NSDictionary)
}

/// `songVolume` as the core writes it: `song_volume`.
func snake(_ name: String) -> String {
    name.reduce(into: "") { text, letter in
        if letter.isUppercase { text += "_" }
        text += letter.lowercased()
    }
}

/// Every text field of `value` equals the document's field of the same name, and every
/// `can_*` flag the document names is the decoded one.
func expectDecoded(_ value: Any, as documented: NSDictionary, _ what: String) {
    for child in Mirror(reflecting: value).children {
        guard let label = child.label, let text = child.value as? String,
            let written = documented[snake(label)] as? String
        else { continue }
        #expect(text == written, "\(what).\(label)")
    }
}

func expectFlags(_ can: Abilities, as documented: NSDictionary, _ what: String) {
    let flags: [String: Bool] = [
        "can_open": can.open, "can_cancel": can.cancel, "can_retry": can.retry,
        "can_close": can.close, "can_export": can.export, "can_export_sheet": can.exportSheet,
        "can_export_track": can.exportTrack, "can_agree": can.agree, "can_not_now": can.notNow,
        "can_retry_setup": can.retrySetup, "can_remove_models": can.removeModels,
        "can_show_instrument": can.showInstrument
    ]
    for (name, flag) in flags {
        #expect(documented[name] as? Bool == flag, "\(what).\(name)")
    }
}

/// The section names under a top-level heading (`## States` → `### empty`, …).
func documentSections(under top: String) throws -> Set<String> {
    var names: Set<String> = []
    var within = false
    for line in try bridgeDocument().split(separator: "\n") {
        if line.hasPrefix("## ") {
            within = line == "## \(top)"
        } else if within, line.hasPrefix("### ") {
            names.insert(line.dropFirst(4).trimmingCharacters(in: CharacterSet(charactersIn: "`")))
        }
    }
    return names
}

@Test func everyStateDecodesToItsKindAndSaysWhatTheDocumentSays() throws {
    let states = try documentExamples().flatMap(\.lines).filter { $0.hasPrefix(#"{"kind""#) }
    #expect(states.count == 8)
    var kinds: Set<String> = []
    for line in states {
        let state = try LineCoding.decoder().decode(AppState.self, from: Data(line.utf8))
        if case .unknown(let kind) = state.screen {
            Issue.record("unknown kind \(kind)")
        }
        kinds.insert(state.screen.kind)
        let documented = try object(line)
        #expect(documented["kind"] as? String == state.screen.kind)
        expectFlags(state.can, as: documented, state.screen.kind)
        if let side = documented["instrument"] as? String {
            #expect(state.instrument.rawValue == side, "\(state.screen.kind).instrument")
        }
        switch state.screen {
        case .consent(let fields): expectDecoded(fields, as: documented, "consent")
        case .setupFailed(let fields): expectDecoded(fields, as: documented, "setup_failed")
        case .analysing(let fields): expectDecoded(fields, as: documented, "analysing")
        case .result(let fields):
            expectDecoded(fields, as: documented, "result")
            #expect(fields.bars.count == (documented["bars"] as? NSArray)?.count)
            #expect(fields.seconds == documented["seconds"] as? Double)
        case .exporting(let fields): expectDecoded(fields, as: documented, "exporting")
        case .failed(let fields): expectDecoded(fields, as: documented, "failed")
        case .empty, .settingUp, .unknown: break
        }
    }
    #expect(kinds == (try documentSections(under: "States")))
}

@Test func everyEventDecodesWithItsSequenceNumber() throws {
    let events = try documentExamples().flatMap(\.lines).filter { $0.hasPrefix(#"{"event""#) }
    var names: Set<String> = []
    for line in events {
        let dict = try object(line)
        switch try Incoming(line: Data(line.utf8)) {
        case .hello(let hello):
            names.insert("hello")
            #expect(hello.protocol == BridgeProtocol.version)
            expectDecoded(hello, as: dict, "hello")
        case .event(let seq, let event):
            #expect(seq == dict["seq"] as? Int)
            switch event {
            case .state(let state):
                names.insert("state")
                let documented = try #require(dict["state"] as? NSDictionary)
                #expect(documented["kind"] as? String == state.screen.kind)
                expectFlags(state.can, as: documented, "state")
            case .recent(let rows):
                names.insert("recent")
                #expect(rows.count == (dict["rows"] as? NSArray)?.count)
                #expect(rows.first?.title == "Eye of the Tiger")
            case .notice(let notice):
                names.insert("notice")
                expectDecoded(notice, as: dict, "notice")
            case .without(let ready):
                names.insert("without")
                expectDecoded(ready, as: dict, "without")
                #expect(ready.instrument.rawValue == dict["instrument"] as? String)
            case .update(let atStart, let result):
                names.insert("update")
                #expect(atStart == dict["at_start"] as? Bool)
                let documented = try #require(dict["result"] as? NSDictionary)
                expectDecoded(result, as: documented, "update")
                #expect(result.show == documented["show"] as? Bool)
                #expect(result.current == documented["current"] as? Int)
            case .unknown(let name):
                Issue.record("unknown event \(name)")
            }
        case .reply:
            Issue.record("an event read as a reply: \(line)")
        }
    }
    #expect(names == (try documentSections(under: "Events")))
}

/// The commands as the documents' examples write them.
let sampleCommands: [Command] = [
    .start, .agree(checkUpdates: true), .notNow(checkUpdates: false), .retrySetup,
    .open(path: "/Users/me/Music/Eye of the Tiger.flac"),
    .cancel, .retry, .close, .pages(width: 800, zoom: 1.25), .a4Pages,
    .exportMusicXML(dest: "/Users/me/Desktop/Eye of the Tiger.musicxml"), .drumTrackCost,
    .exportDrumTrack(dest: "/Users/me/Desktop/Eye of the Tiger (drums).flac"),
    .showInstrument(.piano), .pianoTrackCost,
    .exportPianoTrack(dest: "/Users/me/Desktop/Eye of the Tiger (piano).flac"),
    .songWithoutCost(saving: false), .playWithout,
    .exportSongWithout(dest: "/Users/me/Desktop/Eye of the Tiger (without drums).flac"),
    .forgetRecent(path: "/Users/me/Music/Gone.flac"), .settings, .setZoom(1.5), .zoomIn,
    .zoomOut, .actualSize, .removalSizes, .removeModels(everything: false),
    .backUp(dest: "/Users/me/Documents/Stickler Backup 2026-11-22.zip"),
    .backupSummary(src: "/Users/me/Documents/Stickler Backup 2026-11-22.zip"),
    .restore(src: "/Users/me/Documents/Stickler Backup 2026-11-22.zip"), .uninstallSizes,
    .uninstall(everything: false), .jump(bar: 2, from: 3.2), .step(from: 3.2, count: 1),
    .volumes(hear: .hits, song: 0.6, hits: nil), .playable, .correct(.tempo(.half)),
    .checkUpdate(atStart: true), .setCheckUpdates(true), .setNotationStyle("gould"),
    .setUncertainNotes(false), .quit
]

@Test func everyCommandIsWrittenAsTheDocumentShowsIt() throws {
    let commands = try documentExamples().flatMap(\.lines).filter { $0.contains(#""cmd""#) }
    #expect(Set(sampleCommands.map(\.name)) == (try documentSections(under: "Commands")))
    for line in commands {
        let dict = try object(line)
        let name = try #require(dict["cmd"] as? String)
        let command = try #require(sampleCommands.first { $0.name == name })
        let id = try #require(dict["id"] as? Int)
        let written = try #require(
            try JSONSerialization.jsonObject(with: command.line(id: id)) as? NSDictionary)
        #expect(written == dict, "\(name)")
    }
}

@Test func aCommandIsOneLine() throws {
    let line = try Command.open(path: "/a/b c/€.flac").line(id: 3)
    #expect(!line.contains(UInt8(ascii: "\n")))
    let text = try #require(String(bytes: line, encoding: .utf8))
    #expect(text.contains(#""path":"/a/b c/€.flac""#))
    let pages = try Command.pages(width: 640, zoom: nil).line(id: 4)
    let stored = try object(try #require(String(bytes: pages, encoding: .utf8)))
    #expect(stored["zoom"] == nil)  // the stored note size
}

/// The payload type of each command whose reply has more than `ok`: decoded, and its text
/// fields compared with the document's.
let payloads: [String: @Sendable (Reply, NSDictionary) throws -> Void] = [
    "pages": { _ = try $0.payload(Pages.self) },
    "a4_pages": { expectDecoded(try $0.payload(A4Pages.self), as: $1, "a4_pages") },
    "drum_track_cost": { expectDecoded(try $0.payload(TrackCost.self), as: $1, "cost") },
    "piano_track_cost": { expectDecoded(try $0.payload(TrackCost.self), as: $1, "cost") },
    "song_without_cost": { expectDecoded(try $0.payload(TrackCost.self), as: $1, "cost") },
    "settings": { expectDecoded(try $0.payload(Settings.self), as: $1, "settings") },
    "set_zoom": { expectDecoded(try $0.payload(Zoom.self), as: $1, "zoom") },
    "zoom_in": { expectDecoded(try $0.payload(Zoom.self), as: $1, "zoom") },
    "zoom_out": { expectDecoded(try $0.payload(Zoom.self), as: $1, "zoom") },
    "actual_size": { expectDecoded(try $0.payload(Zoom.self), as: $1, "zoom") },
    "removal_sizes": { expectDecoded(try $0.payload(RemovalSizes.self), as: $1, "removal") },
    "uninstall_sizes": { expectDecoded(try $0.payload(UninstallSizes.self), as: $1, "uninstall") },
    "backup_summary": { expectDecoded(try $0.payload(BackupSummary.self), as: $1, "backup") },
    "jump": { _ = try $0.payload(Seconds.self) },
    "step": { _ = try $0.payload(Seconds.self) },
    "volumes": { _ = try $0.payload(Gains.self) },
    "playable": { expectDecoded(try $0.payload(Playable.self), as: $1, "playable") },
    "check_update": { _ = try $0.payload(Checking.self) },
    "set_check_updates": { _ = try $0.payload(CheckUpdatesSetting.self) },
    "set_notation_style": {
        expectDecoded(try $0.payload(NotationStyleSetting.self), as: $1, "style")
    },
    "set_uncertain_notes": { _ = try $0.payload(UncertainNotesSetting.self) }
]

@Test func everyReplyDecodesWithItsFields() throws {
    for block in try documentExamples() where block.lines.count == 2 {
        guard block.lines[0].contains(#""cmd""#) else { continue }
        let command = try #require(try object(block.lines[0])["cmd"] as? String)
        let line = Data(block.lines[1].utf8)
        guard case .reply(let reply) = try Incoming(line: line) else {
            Issue.record("not a reply: \(block.lines[1])")
            continue
        }
        let id = try object(block.lines[0])["id"] as? Int
        #expect(reply.ok && reply.id == id)
        try payloads[command]?(reply, try object(block.lines[1]))
    }
}

@Test func anErrorReplyCarriesItsCodeAndMessage() throws {
    let lines = try documentExamples().first { $0.heading == "Lines and lifetime" }?.lines ?? []
    #expect(lines.count == 2)
    guard case .reply(let failed) = try Incoming(line: Data(lines[1].utf8)) else {
        Issue.record("not a reply")
        return
    }
    #expect(!failed.ok && failed.id == 5)
    #expect(failed.error == BridgeError(code: .notNow, message: "This is not possible right now."))
}

@Test func everyDocumentedErrorCodeIsKnown() throws {
    let section = try bridgeDocument().components(separatedBy: "\n## Errors\n")[1]
        .components(separatedBy: "\n## ")[0]
    let codes = section.split(separator: "\n")
        .filter { $0.hasPrefix("| `") }
        .compactMap { $0.split(separator: "`").dropFirst().first.map(String.init) }
    #expect(codes.count == 5)
    for name in codes {
        let code = try LineCoding.decoder().decode(
            BridgeError.Code.self, from: Data("\"\(name)\"".utf8))
        #expect(code != .other(name), "\(name)")
        #expect(code.name == name)
    }
}

@Test func theWelcomePageBoxIsSentOnlyWhenThereIsOne() throws {
    func written(_ command: Command, id: Int) throws -> NSDictionary {
        try #require(try JSONSerialization.jsonObject(with: command.line(id: id)) as? NSDictionary)
    }
    #expect(
        try written(.notNow(checkUpdates: nil), id: 5)
            == ["id": 5, "cmd": "not_now"] as NSDictionary)
    #expect(
        try written(.agree(checkUpdates: false), id: 6)
            == ["id": 6, "cmd": "agree", "check_updates": false] as NSDictionary)
}
