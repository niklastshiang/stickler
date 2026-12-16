import SticklerCore
import XCTest

@testable import Stickler

/// `base` as the core sends it after the reader changed the window: the other song, or the
/// piano's side.
@MainActor
private func changed(_ base: String, song: String? = nil, piano: Bool = false) -> String {
    var line = base.replacingOccurrences(
        of: #""seq": \d+"#, with: #""seq": 99"#, options: .regularExpression)
    if let song {
        line = line.replacingOccurrences(
            of: #""song": "[^"]*""#, with: #""song": "\#(song)""#, options: .regularExpression)
    }
    if piano {
        line = line.replacingOccurrences(
            of: #""kind": "result","#, with: #""kind": "result", "instrument": "piano","#)
    }
    return line
}

/// The core sends `line` before it answers `command`, and the reply waits until the model has
/// taken the line in (`shown` says so).
private func change(
    _ core: ScriptedCore, _ model: AppModel, before command: String, to line: String,
    until shown: @escaping @MainActor @Sendable (AppModel) -> Bool
) {
    core.beforeReply { sent in
        guard sent.name == command else { return }
        core.emit(BridgeLines.complete(line))
        var waited = 0
        while waited < 500, !(await MainActor.run { shown(model) }) {
            waited += 1
            try? await Task.sleep(for: .milliseconds(10))
        }
    }
}

/// The song or the side changing while a flow waits for the core (Task 332, B1). The name, the
/// cost and the pages each come in a reply of their own; the reader can open another song or
/// switch the side between two of them, and the answers would be for different ones. The
/// alerts and panels are modal and sync: nothing changes while one is up. So the flows check
/// after their last await, and the core here sends the other result before it answers.
extension LogicTests {
    private static let replies = [
        "track_cost": LogicTests.cost, "file_names": LogicTests.names
    ]

    func testNothingIsAskedOrSavedWhenTheSideChangedBeforeTheNamesCame() async throws {
        for save in [Exports.track, Exports.songWithout] {
            asking = FakeAsking()
            Ask.reader = asking
            let (model, core) = try await model(replies: Self.replies)
            let line = changed(ScreenshotTests.result, piano: true)
            change(core, model, before: "file_names", to: line) { $0.side == .piano }
            asking.save = temporary("x.flac")
            await save(model)
            XCTAssertEqual(model.side, .piano, "the model had taken the other side in")
            XCTAssertTrue(asking.separations.isEmpty && asking.offered.isEmpty)
            XCTAssertFalse(core.sent.contains { $0.name == "export_track" })
        }
    }

    func testNothingIsSavedWhenTheSongChangedBeforeTheMusicXMLsNameCame() async throws {
        let (model, core) = try await model(replies: Self.replies)
        let line = changed(ScreenshotTests.result, song: "/m/other.flac")
        change(core, model, before: "file_names", to: line) {
            Exports.result($0)?.song == "/m/other.flac"
        }
        asking.save = temporary("x.musicxml")
        await Exports.musicXML(model)
        XCTAssertTrue(asking.offered.isEmpty)
        XCTAssertFalse(core.sent.contains { $0.name == "export_musicxml" })
    }

    func testNoPDFIsWrittenWhenTheSideChangedBeforeTheirPagesCame() async throws {
        let (model, core) = try await model(
            replies: ["file_names": Self.names, "a4_pages": try a4Pages()])
        let line = changed(ScreenshotTests.result, piano: true)
        change(core, model, before: "a4_pages", to: line) { $0.side == .piano }
        let dest = temporary("eye.pdf")
        asking.save = dest
        await Exports.pdf(model)
        XCTAssertEqual(asking.offered, ["Eye of the Tiger.pdf"], "asked before the change")
        XCTAssertEqual(model.side, .piano)
        XCTAssertFalse(FileManager.default.fileExists(atPath: dest.path))
        XCTAssertNil(model.notice)
    }
}

extension WithoutTests {
    func testTheSwitchStaysOffWhenTheSideChangedBeforeTheCostCame() async throws {
        let (model, core) = try await model(replies: ["track_cost": Self.cost])
        XCTAssertTrue(model.playback.canWithout, "the switch works before the change")
        let line = changed(CorrectionsTests.result(bars: true), piano: true)
        change(core, model, before: "track_cost", to: line) { $0.side == .piano }
        await Without.choose(true, model)
        XCTAssertEqual(model.side, .piano, "the model had taken the other side in")
        XCTAssertTrue(asking.separations.isEmpty)
        XCTAssertFalse(model.playback.withoutOn)
        XCTAssertFalse(core.sent.contains { $0.name == "play_without" })
    }
}
