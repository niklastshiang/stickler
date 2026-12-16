import Foundation
import Testing

@testable import SticklerCore

/// The piano beside the drums (SPEC.md, module `piano-app`, design screens M14 to M18): what the
/// states carry, also from an older core, and what the window, the sheet and the playback make
/// of it. What comes too late: PianoOvertakenTests.swift.

/// A state over the open song, as the core sends the piano's pages and sheets.
func overSong(_ kind: String, _ fields: String) -> String {
    #"{"kind": "\#(kind)", "instrument": "piano", "open_song": {"title": "Tiger", "#
        + #""subtitle": "Survivor", "seconds": 12.0}, "song": "/m/e.flac", \#(fields), "#
        + #""can_open": true, "can_show_instrument": true}"#
}

private let step = #"[{"id": "separate", "label": "Separate the piano", "detail": "", "#
    + #""state": "running"}]"#
let pianoAnalysing = overSong(
    "analysing", #""name": "e", "heading": "H", "text": "T", "steps": \#(step)"#)
private let pianoDownload = overSong(
    "setting_up", #""heading": "H", "text": "T", "steps": \#(step)"#)
private let pianoSetupFailed = overSong(
    "setup_failed",
    #""steps": \#(step), "step": "separate", "server": "s", "details": "d""#)
private let pianoFailed = overSong(
    "failed",
    #""name": "e", "reason": "analysis", "title": "T", "description": "D", "details": "x""#)
private let pianoConsent = overSong(
    "consent",
    #""heading": "H", "intro": "I", "note": null, "models": [], "total_size": "3 GB", "#
        + #""check_updates": false"#)

/// A result of one side.
struct SideResult {
    var side = "drums"
    var writing: String?
    var empty: String?
    var sheet = 1
    var track = true
    var song = "/m/e.flac"
    var other = false

    var line: String {
        let clicks = side == "piano" ? "/c/e.piano.wav" : "/c/e.wav"
        let bars = #"[{"start": 0.0, "end": 12.0, "bar": 1, "label": "Bar 1 of 1"}]"#
        let why = empty.map { #"{"reason": "\#($0)", "title": "T", "description": "D"}"# }
        let found = empty == nil
        return #"{"kind": "result", "instrument": "\#(side)", "#
            + #""writing": \#(writing.map { "\"\($0)\"" } ?? "null"), "#
            + #""other_written": \#(other), "has_uncertain": false, "song": "\#(song)", "#
            + #""title": "Tiger", "subtitle": "\#(side)", "artist": "", "seconds": 12.0, "#
            + #""tempo": 109, "meter": [4, 4], "musicxml": "/c/e.\#(side).musicxml", "#
            + #""corrections": {"tempo": "normal", "beats_per_bar": null, "#
            + #""first_downbeat": null, "simplify": true, "repeats": true}, "#
            + #""correcting": false, "empty": \#(why ?? "null"), "sheet": \#(sheet), "#
            + #""clicks": \#(found ? "\"\(clicks)\"" : "null"), "bars": \#(found ? bars : "[]"), "#
            + #""can_open": true, "can_close": true, "can_export": true, "#
            + #""can_export_sheet": \#(found), "can_export_track": \#(track), "#
            + #""can_show_instrument": true}"#
    }
}

private func parsed(_ line: String) throws -> AppState {
    try LineCoding.decoder().decode(AppState.self, from: Data(BridgeLines.complete(line).utf8))
}

extension FakeCore {
    /// Sends `state` as the event number `seq`.
    func show(_ seq: Int, _ state: String) throws {
        try emit(#"{"event": "state", "seq": \#(seq), "state": \#(state)}"#)
    }
}

@Test func aStateSaysItsSideTheOpenSongAndWhatIsBeingWritten() throws {
    let piano = try parsed(SideResult(side: "piano").line)
    #expect(piano.instrument == .piano && piano.openSong == nil)
    #expect(piano.can.showInstrument && piano.can.exportTrack)
    let drums = try parsed(SideResult(writing: "piano", track: false).line)
    #expect(drums.instrument == .drums && drums.can.export && !drums.can.exportTrack)
    guard case .result(let result) = drums.screen else {
        Issue.record("not a result")
        return
    }
    #expect(result.writing == .piano)
    let over = [pianoAnalysing, pianoDownload, pianoSetupFailed, pianoFailed, pianoConsent]
    for line in over {
        let state = try parsed(line)
        #expect(state.openSong == OpenSong(title: "Tiger", subtitle: "Survivor", seconds: 12))
        #expect(state.instrument == .piano, "\(state.screen.kind)")
        // both are what the core sent
        let sent = try object(line)
        #expect(sent["instrument"] as? String == "piano")
        let song = try #require(sent["open_song"] as? NSDictionary)
        #expect(song["title"] as? String == state.openSong?.title)
    }
}

@Test func theEmptyPageHasNoSideAndNoOpenSong() throws {
    let empty = try decodedState(#"{"event": "state", "seq": 1, "state": {"kind": "empty"}}"#)
    #expect(empty.instrument == .drums && empty.openSong == nil)
    #expect(!empty.can.exportTrack && !empty.can.showInstrument)
}

@Test func anUnknownSideIsUnreadable() throws {
    #expect(throws: DecodingError.self) { try parsed(SideResult(side: "violin").line) }
    #expect(throws: DecodingError.self) { try parsed(SideResult(writing: "violin").line) }
}

@Test func aNoticeNamesTheSideToShow() throws {
    let line = #"{"event": "notice", "seq": 1, "text": "The piano part is ready", "#
        + #""opens": null, "shows": "piano"}"#
    let ready = Notice(text: "The piano part is ready", opens: nil, shows: .piano)
    #expect(try Incoming(line: Data(line.utf8)) == .event(seq: 1, .notice(ready)))
    let older = #"{"event": "notice", "seq": 1, "text": "Saved", "opens": "/f", "shows": null}"#
    let saved = Notice(text: "Saved", opens: "/f")
    #expect(try Incoming(line: Data(older.utf8)) == .event(seq: 1, .notice(saved)))
}

/// What the window shows for a state of one side or the other.
struct SideCase: Sendable {
    let state: String
    let side: Instrument
    var writing = false
    /// The drums' or the piano's sheet is in the window, also under a sheet of the setup.
    var sheet = true
}

@MainActor @Suite struct TheTwoSides {
    @Test func theSwitchStandsOverBothSidesAndThePianosPages() async throws {
        let (harness, model) = try running()
        try harness.core.show(1, emptyState)
        #expect(await settled { model.state.can.open })
        #expect(!model.showsSwitch && model.result == nil && model.side == .drums)
        let cases = [
            SideCase(state: SideResult().line, side: .drums),
            SideCase(state: pianoConsent, side: .drums),  // M15 lies over the drums
            SideCase(state: pianoDownload, side: .piano, writing: true, sheet: false),
            SideCase(state: pianoSetupFailed, side: .drums),
            SideCase(state: pianoAnalysing, side: .piano, writing: true, sheet: false),
            SideCase(state: pianoFailed, side: .piano, sheet: false),
            SideCase(state: SideResult(writing: "piano").line, side: .drums, writing: true),
            SideCase(state: SideResult(side: "piano").line, side: .piano)
        ]
        for (index, expected) in cases.enumerated() {
            let state = try parsed(expected.state)
            try harness.core.show(index + 2, expected.state)
            #expect(await settled { model.state == state })
            #expect(model.side == expected.side, "\(expected)")
            #expect(model.writingPiano == expected.writing, "\(expected)")
            #expect((model.result != nil) == expected.sheet, "\(expected)")
            #expect(model.showsSwitch && model.title == "Tiger", "\(expected)")
        }
        harness.core.stop(CoreEnd(reason: .exited(1), details: []))
        #expect(await settled { model.phase != .running })
        #expect(!model.showsSwitch && !model.writingPiano && model.result == nil)
    }

    @Test func thePianosPagesKeepTheSongsSubtitle() async throws {
        let (harness, model) = try running()
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.subtitle == "drums" })
        try harness.core.show(2, pianoAnalysing)
        #expect(await settled { model.subtitle == "Survivor" })
        try harness.core.show(3, emptyState)
        #expect(await settled { model.title == "Stickler" && model.subtitle.isEmpty })
        try harness.core.show(4, pianoConsent)  // the song before was closed: no drums to show
        #expect(await settled { model.title == "Tiger" })
        #expect(model.result == nil)
    }

    @Test func aSongWithoutDrumsOffersItsPianoUntilItIsWritten() async throws {
        let (harness, model) = try running()
        let quiet = SideResult(empty: "no_drums")
        let none = SideResult(side: "piano", empty: "no_piano", other: true)
        let written = SideResult(empty: "no_drums", other: true)
        let cancelled = #"{"kind": "analysing", "song": "/a", "name": "a", "heading": "H", "#
            + #""text": "T", "steps": []}"#
        var writing = quiet
        writing.writing = "piano"
        var other = quiet
        other.song = "/m/other.flac"
        let cases: [(String, Bool)] = [
            (quiet.line, true), (pianoConsent, true), (writing.line, false),
            (written.line, false),  // ready behind the drums, not shown yet
            (none.line, false), (cancelled, false),
            (written.line, false),  // after another song was cancelled: the switch shows it
            (other.line, true), (SideResult(empty: "no_beat").line, false),
            (SideResult().line, false)
        ]
        for (index, (line, offered)) in cases.enumerated() {
            let state = try parsed(line)
            try harness.core.show(index + 1, line)
            #expect(await settled { model.state == state })
            #expect(model.offersPiano == offered, "\(index)")
        }
    }

    @Test func theSwitchIsOneCommandAndOnlyForTheOtherSide() async throws {
        let (harness, model) = try running()
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.showsSwitch })
        model.show(.drums)  // shown already
        model.show(.piano)
        #expect(await settled { harness.core.actions == [.start, .showInstrument(.piano)] })
        try harness.core.show(2, SideResult(side: "piano").line)
        #expect(await settled { model.side == .piano })
        model.show(.drums)
        model.exportTrack(to: "/d/e (piano).flac", purpose: .track)
        #expect(
            await settled {
                harness.core.actions.suffix(2)
                    == [
                        .showInstrument(.drums),
                        .exportTrack(dest: "/d/e (piano).flac", purpose: .track)
                    ]
            })
        harness.core.answer(
            "track_cost",
            with: #""ok": true, "minutes": 0, "text": "", "download": false, "#
                + #""question": "Save the Piano Track?", "action": "Choose Where to Save…""#)
        #expect(
            await model.trackCost(.track)
                == TrackCost(
                    minutes: 0, text: "", download: false, question: "Save the Piano Track?",
                    action: "Choose Where to Save…"))
    }

    @Test func backAtTheDrumsTheirPagesAreStillThere() async throws {
        let (harness, model) = try running(settle: .milliseconds(20))
        harness.core.answer("pages", with: pagesReply("p"))
        model.sheet.resize(to: 800)
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.sheet.pages.count == 1 })
        let over = [pianoConsent, pianoDownload, pianoAnalysing, pianoFailed]
        for (index, line) in over.enumerated() {
            let state = try parsed(line)
            try harness.core.show(index + 2, line)
            #expect(await settled { model.state == state })
            #expect(model.sheet.pages.count == 1 && !model.sheet.canZoom, "\(index)")
        }
        try harness.core.show(6, SideResult(writing: "piano").line)
        #expect(await settled { model.sheet.canZoom })
        #expect(pagesAsked(harness.core).count == 1)
        harness.core.queue("pages", with: pagesReply("piano"), after: .milliseconds(80))
        try harness.core.show(7, SideResult(side: "piano", sheet: 2).line)
        #expect(await settled { pagesAsked(harness.core).count == 2 })  // the other side's own
        #expect(model.sheet.pages.isEmpty)  // not the drums' notes under the piano's name
        #expect(await settled { model.sheet.pages.first?.svg == "piano" })
        try harness.core.show(8, SideResult().line)
        #expect(await settled { model.sheet.pages.first?.svg == "p" })
        try harness.core.show(9, SideResult(side: "piano", sheet: 2).line)
        #expect(await settled { model.sheet.pages.first?.svg == "piano" })
        #expect(pagesAsked(harness.core).count == 2)  // each side keeps its own
    }
}

@MainActor @Suite struct PlayingTheTwoSides {
    /// The drums playing, five seconds in.
    func started(_ player: FakePlayer) async throws -> (Harness, AppModel) {
        let (harness, model) = try playing(player)
        harness.core.answer("playable", with: #""ok": true, "path": "/p/e.flac""#)
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        player.position = 5
        return (harness, model)
    }

    @Test func theMusicGoesOnWhenTheSideChanges() async throws {
        let player = FakePlayer()
        let (harness, model) = try await started(player)
        try harness.core.show(2, SideResult(side: "piano", sheet: 2).line)
        #expect(await settled { model.playback.side == .piano })
        #expect(player.loads.count == 2)
        #expect(player.loads.last?.song == "/m/e.flac")
        #expect(player.loads.last?.clicks == "/c/e.piano.wav")
        #expect(player.seeks.last == 5 && player.isPlaying && model.playback.playing)
        #expect(player.gains.last == Gains(song: 0.7, hits: 1) && model.playback.hear == .both)
        try harness.core.show(3, SideResult().line)
        #expect(await settled { model.playback.side == .drums })
        #expect(player.loads.last?.clicks == "/c/e.wav")
        try harness.core.show(4, SideResult(sheet: 3).line)  // a correction: the same notes
        try await Task.sleep(for: .milliseconds(50))
        #expect(player.loads.count == 3)
    }

    @Test func onThePianosPagesTheSongPlaysAlone() async throws {
        let player = FakePlayer()
        let (harness, model) = try await started(player)
        let playback = model.playback
        playback.setHear(.hits)
        #expect(
            await settled {
                volumesAsked(harness.core).last == .volumes(hear: .hits, song: nil, hits: nil)
            })
        try harness.core.show(2, pianoConsent)  // the sheet lies over the drums
        #expect(await settled { model.state.screen.kind == "consent" })
        #expect(player.loads.count == 1 && playback.playing && playback.canStep)

        try harness.core.show(3, pianoDownload)
        #expect(await settled { !playback.hasNotes })
        #expect(player.loads.last?.song == "/m/e.flac" && player.loads.last?.clicks == nil)
        #expect(playback.hear == .song && playback.playing && playback.canPlay)
        #expect(!playback.canStep && playback.length == 12)
        #expect(
            await settled {
                volumesAsked(harness.core).last == .volumes(hear: .song, song: nil, hits: nil)
            })
        playback.setHear(.both)  // off
        #expect(playback.hear == .song)

        try harness.core.show(4, pianoAnalysing)
        try harness.core.show(6, SideResult(side: "piano", empty: "no_piano").line)
        #expect(await settled { model.state.screen.kind == "result" })
        #expect(player.loads.count == 2 && !playback.hasNotes)  // still the song alone

        try harness.core.show(7, SideResult().line)
        #expect(await settled { playback.hasNotes })
        #expect(playback.hear == .hits && playback.playing)  // what the reader had chosen
        #expect(
            await settled {
                volumesAsked(harness.core).last == .volumes(hear: .hits, song: nil, hits: nil)
            })
    }

    @Test func aFailedAnalysisOfThePianoPausesThePlaybackAsAnExportDoes() async throws {
        let player = FakePlayer()
        let (harness, model) = try await started(player)
        try harness.core.show(2, pianoFailed)  // no piano to hear or to leave out
        #expect(await settled { !model.playback.canPlay })
        #expect(!model.playback.playing && !player.isPlaying && player.stops == 0)
        try harness.core.show(3, SideResult().line)  // back at the drums: the song is still loaded
        #expect(await settled { model.playback.canPlay })
        #expect(player.loads.count == 1 && model.playback.side == .drums)
    }

    @Test func underThePianosSheetsTheDrumsAreHeardAgain() async throws {
        let player = FakePlayer()
        let (harness, model) = try await started(player)
        let playback = model.playback
        // the core sends a page of the piano first, then finds that its models are missing
        let pairs = [(pianoAnalysing, pianoConsent), (pianoDownload, pianoSetupFailed)]
        for (index, (page, sheet)) in pairs.enumerated() {
            try harness.core.show(2 * index + 2, page)
            #expect(await settled { !playback.hasNotes })
            try harness.core.show(2 * index + 3, sheet)
            #expect(await settled { playback.hasNotes })
            #expect(player.loads.last?.song == "/m/e.flac")
            #expect(player.loads.last?.clicks == "/c/e.wav")
            #expect(playback.playing && playback.canStep && playback.side == .drums)
            #expect(playback.label == "Bar 1 of 1")
        }
    }

    @Test func theCoresCopyIsLoadedAgainAndAFailureStops() async throws {
        let player = FakePlayer()
        player.unreadable = ["/m/e.flac"]
        let (harness, model) = try await started(player)
        try harness.core.show(2, SideResult(side: "piano", sheet: 2).line)
        #expect(await settled { model.playback.side == .piano })
        #expect(player.loads.last?.song == "/p/e.flac")
        #expect(player.loads.last?.clicks == "/c/e.piano.wav")

        player.position = 4
        player.loadFailure = .failed(message: "No sound.")
        try harness.core.show(3, SideResult().line)
        #expect(await settled { !model.playback.playing })
        #expect(model.playback.position == 4 && model.notice?.text == "No sound.")
        player.loadFailure = nil
        model.playback.toggle()
        #expect(await settled { model.playback.playing })  // loaded again, where it was
        #expect(player.loads.last?.song == "/p/e.flac" && player.loads.last?.clicks == "/c/e.wav")
        #expect(player.seeks.last == 4)
    }

    @Test func theSideThatChangedWhileTheCopyWasMadeIsHeard() async throws {
        let player = FakePlayer()
        player.unreadable = ["/m/e.flac"]
        let (harness, model) = try playing(player)
        harness.core.queue(
            "playable", with: #""ok": true, "path": "/p/e.flac""#, after: .milliseconds(80))
        try harness.core.show(1, SideResult().line)
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { harness.core.sent.contains(.playable(asIs: false)) })
        try harness.core.show(2, SideResult(side: "piano", sheet: 2).line)
        #expect(await settled { model.playback.playing })
        #expect(player.loads.last?.clicks == "/c/e.piano.wav")
    }
}
