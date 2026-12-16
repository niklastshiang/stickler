import SticklerCore
import XCTest

@testable import Stickler

/// The song or the side changing while an alert or a save panel is up (Task 332, B1): the old
/// apps asked once; the name and the cost now come in steps, so the last step checks.
extension WithoutTests {
    /// The result the window shows, sent again as the core would after the reader changed the
    /// window meanwhile: the other song, or the piano's side.
    private func changed(_ song: String? = nil, piano: Bool = false) -> String {
        var line = CorrectionsTests.result(bars: true)
            .replacingOccurrences(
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

    /// An alert or a save panel can stay open while the reader opens another song or switches
    /// the side: what was asked (the cost, the name) was for the other one.
    func testNothingIsSavedWhenTheSongOrTheSideChangedWhileAPanelWasUp() async throws {
        let replies = [
            "track_cost": Self.saving, "file_names": Self.names.replacingOccurrences(
                of: #""musicxml": """#, with: #""musicxml": "e.musicxml""#)
        ]
        let (model, core) = try await model(replies: replies)
        asking.goOn = true
        asking.save = FileManager.default.temporaryDirectory.appendingPathComponent("x.flac")
        let now = changed(piano: true)
        asking.meanwhile = {
            core.emit(now)
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.3))  // as a modal panel does
        }
        await Exports.songWithout(model)
        XCTAssertEqual(model.side, .piano, "the window changed while the alert was up")
        XCTAssertEqual(asking.offered.count, 1, "the panel was up too")
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertFalse(core.sent.contains { $0.name == "export_track" })

        let (other, otherCore) = try await self.model(replies: replies)
        let elsewhere = changed("/m/other.flac")
        asking.meanwhile = {
            otherCore.emit(elsewhere)
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.3))
        }
        await Exports.musicXML(other)
        await Exports.track(other)
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertFalse(otherCore.sent.contains { $0.name.hasPrefix("export_") })
    }
}
