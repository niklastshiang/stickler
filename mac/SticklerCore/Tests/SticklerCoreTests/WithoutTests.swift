import Foundation
import Testing

@testable import SticklerCore

/// Playing the song without its instrument and the pale uncertain notes (SPEC.md "Play without
/// your instrument, and uncertain notes", decisions 1 and 8 to 13): the lines the core sends,
/// what the playback does with the file it announces, and the sheet's switch.

/// The core's `without` event for the drums of `/m/e.flac`, as `docs/bridge.md` shows it.
func withoutEvent(
    seq: Int, song: String = "/m/e.flac", instrument: String = "drums", path: String = "/w/e.wav"
) -> String {
    #"{"event": "without", "seq": \#(seq), "song": "\#(song)", "#
        + #""instrument": "\#(instrument)", "path": "\#(path)"}"#
}

@MainActor
func withoutPlayer() async throws -> (FakePlayer, (Harness, AppModel)) {
    let player = FakePlayer()
    let (harness, model) = try playing(player)
    try harness.core.emit(try playingResult(seq: 1))
    #expect(await settled { model.playback.canPlay })
    return (player, (harness, model))
}

@MainActor @Suite struct PlayingWithoutTheInstrument {
    @Test func theSwitchFollowsTheSideShown() async throws {
        let (_, (harness, model)) = try await withoutPlayer()
        #expect(model.playback.canWithout && !model.playback.withoutOn)
        #expect(model.playback.withoutTitle == "Without Drums")
        try harness.core.show(2, SideResult(side: "piano").line)
        #expect(await settled { model.playback.withoutTitle == "Without Piano" })
        #expect(model.playback.canWithout)
    }

    @Test func theSongSwapsToTheFileWhereItWasAndBack() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        player.position = 5
        #expect(await settled { model.playback.position == 5 })
        model.playback.playWithout()
        #expect(model.playback.withoutOn)  // at once, while the core works
        #expect(await settled { harness.core.actions.contains(.playWithout) })
        try harness.core.emit(withoutEvent(seq: 2))
        #expect(await settled { player.loads.count == 2 })
        #expect(player.loads[1].song == "/w/e.wav" && player.loads[1].clicks == "/c/e.wav")
        #expect(player.seeks.last == 5 && player.isPlaying)
        model.playback.playWhole()
        #expect(!model.playback.withoutOn)
        #expect(player.loads.count == 3 && player.loads[2].song == "/m/e.flac")
        #expect(player.seeks.last == 5 && player.isPlaying)
        model.playback.playWhole()  // already off: nothing loads
        #expect(player.loads.count == 3)
    }

    @Test func aFileThatCameBeforeThePlayIsLoadedByIt() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2))
        #expect(await settled { harness.core.actions.contains(.playWithout) })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/w/e.wav"])
    }

    @Test func aFileForAnotherSongOrSideOrNoWishIsIgnored() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        try harness.core.emit(withoutEvent(seq: 2))  // nobody asked
        try await Task.sleep(for: .milliseconds(30))
        #expect(player.loads.count == 1)
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 3, song: "/m/other.flac"))
        try harness.core.emit(withoutEvent(seq: 4, instrument: "piano"))
        try await Task.sleep(for: .milliseconds(30))
        #expect(player.loads.map(\.song) == ["/m/e.flac"])
        try harness.core.emit(withoutEvent(seq: 5))
        #expect(await settled { player.loads.count == 2 })
    }

    @Test func onlyTheHitsDisableItAndItKeepsItsState() async throws {
        let (_, (harness, model)) = try await withoutPlayer()
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2))
        model.playback.setHear(.hits)
        #expect(!model.playback.canWithout && model.playback.withoutOn)
        model.playback.playWithout()  // not now: nothing is sent again
        model.playback.setHear(.both)
        #expect(model.playback.canWithout && model.playback.withoutOn)
        model.playback.setHear(.song)
        #expect(model.playback.canWithout && model.playback.withoutOn)
        #expect(harness.core.actions.filter { $0 == .playWithout }.count <= 1)
    }

    @Test func nothingIsOfferedWithoutAResultOrWhileThePianoIsWritten() async throws {
        let silent = try Harness()
        let quiet = silent.model()
        quiet.launch()
        try silent.core.emit(try playingResult(seq: 1))
        #expect(await settled { quiet.playback.length == 12 })
        #expect(!quiet.playback.canWithout)  // no player
        quiet.playback.playWithout()
        #expect(!quiet.playback.withoutOn)

        let (_, (harness, model)) = try await withoutPlayer()
        try harness.core.show(2, SideResult(writing: "piano", track: false).line)
        #expect(await settled { !model.playback.canWithout })
        try harness.core.show(3, SideResult().line)
        #expect(await settled { model.playback.canWithout })
        try harness.core.show(4, pianoAnalysing)  // a page in place of the piano's sheet
        #expect(await settled { !model.playback.canWithout })
    }

    @Test func anotherSongOrTheOtherInstrumentPlaysTheWholeSongAgain() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2))
        #expect(await settled { player.loads.count == 2 })
        try harness.core.show(3, SideResult(side: "piano").line)
        #expect(await settled { !model.playback.withoutOn })
        #expect(player.loads.last?.song == "/m/e.flac")  // the piano side plays the whole song
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 4, instrument: "piano"))
        #expect(await settled { player.loads.last?.song == "/w/e.wav" })
        try harness.core.emit(try playingResult(seq: 5, song: "/m/f.flac"))
        #expect(await settled { !model.playback.withoutOn })
        model.playback.toggle()
        model.playback.toggle()
        #expect(await settled { player.loads.last?.song == "/m/f.flac" })
    }

    @Test func theOtherSideBeforeTheFileCameLeavesNothingToReload() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        model.playback.playWithout()
        try harness.core.show(2, SideResult(side: "piano").line)
        #expect(await settled { !model.playback.withoutOn })
        #expect(player.loads.count == 2)  // the piano's notes only
        try harness.core.emit(withoutEvent(seq: 3))  // the drums' file comes late: dropped
        try await Task.sleep(for: .milliseconds(30))
        #expect(player.loads.count == 2)
    }

    @Test func aRefusalTurnsItOffAndSaysWhy() async throws {
        let (_, (harness, model)) = try await withoutPlayer()
        harness.core.answer("play_without", with: refusal("Nicht jetzt."))
        model.playback.playWithout()
        #expect(await settled { !model.playback.withoutOn })
        #expect(model.notice?.text == "Nicht jetzt.")
    }

    @Test func aNoticeWhileItIsMadeTurnsItOffButNotOnceItIsThere() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.playWithout()
        try harness.core.emit(#"{"event": "notice", "seq": 2, "text": "No.", "opens": null}"#)
        #expect(await settled { !model.playback.withoutOn })
        #expect(model.notice?.text == "No.")
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 3))
        try harness.core.emit(#"{"event": "notice", "seq": 4, "text": "Saved.", "opens": null}"#)
        #expect(await settled { model.notice?.text == "Saved." })
        #expect(model.playback.withoutOn && player.loads.isEmpty)
    }

    @Test func aFileThePlayerCannotReadPlaysTheSongAsItWasAndSaysWhy() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        player.unreadable = ["/w/e.wav"]
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2))
        #expect(await settled { harness.core.actions.contains(.playWithout) })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/m/e.flac"])
        #expect(!model.playback.withoutOn)
        #expect(model.notice?.text == "Cannot read e.wav.")
    }

    @Test func aFileThatBreaksWhilePlayingGoesBackToTheSong() async throws {
        let (player, (harness, model)) = try await withoutPlayer()
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        model.playback.playWithout()
        player.unreadable = ["/w/e.wav"]
        try harness.core.emit(withoutEvent(seq: 2))
        #expect(await settled { !model.playback.withoutOn })
        #expect(player.loads.last?.song == "/m/e.flac" && model.playback.playing)
    }
}

@MainActor @Suite struct WithoutAndTheCore {
    @Test func theCommandsAreWrittenAsTheDocumentShowsThem() throws {
        func written(_ command: Command) throws -> NSDictionary {
            let line = try command.line(id: 4)
            return try #require(try JSONSerialization.jsonObject(with: line) as? NSDictionary)
        }
        #expect(
            try written(.trackCost(.play))
                == ["id": 4, "cmd": "track_cost", "purpose": "play"])
        #expect(
            try written(.trackCost(.without))
                == ["id": 4, "cmd": "track_cost", "purpose": "without"])
        #expect(try written(.playWithout) == ["id": 4, "cmd": "play_without"])
        #expect(
            try written(.exportTrack(dest: "/d/e.flac", purpose: .without))
                == ["id": 4, "cmd": "export_track", "dest": "/d/e.flac", "purpose": "without"])
        #expect(try written(.fileNames) == ["id": 4, "cmd": "file_names"])
        #expect(try written(.backupName) == ["id": 4, "cmd": "backup_name"])
        #expect(
            try written(.setUncertainNotes(false))
                == ["id": 4, "cmd": "set_uncertain_notes", "on": false])
    }

    @Test func theCostIsAskedForPlayingAndForSaving() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        harness.core.answer(
            "track_cost",
            with: #""ok": true, "minutes": 8, "text": "About 8 minutes.", "download": true, "#
                + #""question": "Play Without the Drums?", "action": "Separate the Drums""#)
        let playing = await model.trackCost(.play)
        #expect(
            playing
                == TrackCost(
                    minutes: 8, text: "About 8 minutes.", download: true,
                    question: "Play Without the Drums?", action: "Separate the Drums"))
        _ = await model.trackCost(.without)
        let asked = harness.core.actions.filter { $0.name == "track_cost" }
        #expect(asked == [.trackCost(.play), .trackCost(.without)])
    }

    @Test func theSongWithoutIsSavedAtTheChosenPlace() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        model.exportTrack(to: "/d/e.flac", purpose: .without)
        #expect(
            await settled {
                harness.core.actions.contains(.exportTrack(dest: "/d/e.flac", purpose: .without))
            })
    }

    @Test func aStepSaysHowFarItIsWhenItKnows() throws {
        let rows = #"[{"id": "separate", "label": "L", "detail": "", "state": "running", "#
            + #""progress": 0.25}, {"id": "beats", "label": "B", "detail": "", "#
            + #""state": "waiting", "progress": null}, "#
            + #"{"id": "engrave", "label": "E", "detail": "", "state": "waiting", "#
            + #""progress": null}]"#
        let line = #"{"kind": "analysing", "song": "/m/a.flac", "name": "A", "heading": "H", "#
            + #""text": "T", "steps": \#(rows)}"#
        let state = try LineCoding.decoder().decode(
            AppState.self, from: Data(BridgeLines.complete(line).utf8))
        guard case .analysing(let fields) = state.screen else {
            Issue.record("not an analysis")
            return
        }
        #expect(fields.steps.map(\.progress) == [0.25, nil, nil])
    }

    @Test func theStatesCarryWhatTheCoreSaysOfThem() throws {
        let decoder = LineCoding.decoder()
        let steps = #"[{"id": "separate", "label": "L", "detail": "", "state": "running"}]"#
        let exporting = #"{"kind": "exporting", "song": "/m/e.flac", "title": "T", "#
            + #""subtitle": "S", "dest": "/d/e.wav", "purpose": "play", "#
            + #""heading": "Preparing the Song without Drums", "steps": \#(steps)}"#
        let state = try decoder.decode(
            AppState.self, from: Data(BridgeLines.complete(exporting).utf8))
        guard case .exporting(let fields) = state.screen else {
            Issue.record("not an export")
            return
        }
        #expect(fields.purpose == .play && fields.heading == "Preparing the Song without Drums")
        let before = BridgeLines.without(BridgeLines.complete(exporting), "purpose")
        #expect(throws: DecodingError.self) {
            try decoder.decode(AppState.self, from: Data(before.utf8))
        }
        let marked = SideResult().line.replacingOccurrences(
            of: #""has_uncertain": false"#, with: #""has_uncertain": true"#)
        guard case .result(let result) = try decoder.decode(
            AppState.self, from: Data(BridgeLines.complete(marked).utf8)).screen
        else {
            Issue.record("not a result")
            return
        }
        #expect(result.hasUncertain)
        guard case .result(let plain) = try decoder.decode(
            AppState.self, from: Data(BridgeLines.complete(SideResult().line).utf8)).screen
        else { return }
        #expect(!plain.hasUncertain)
    }
}

@MainActor @Suite struct TheUncertainNotes {
    @Test func theSwitchComesFromTheSettingsAtStart() async throws {
        let (_, model) = try running()
        #expect(model.sheet.uncertainNotes)  // on at first
        let harness = try Harness()
        harness.preset(
            "settings",
            with: #""ok": true, "appearance": "system", "zoom": 1.0, "song_volume": 0.7, "#
                + #""hits_volume": 1.0, "setup_agreed": true, "check_updates": false, "#
                + #""update_shown": 0, "updates_asked": true, "uncertain_notes": false, "#
                + #""percent": "100%""#)
        let off = harness.model()
        off.launch()
        #expect(await settled { !off.sheet.uncertainNotes })
    }

    @Test func aChoiceShowsAtOnceAndTheSheetIsEngravedAgain() async throws {
        let (harness, model) = try running()
        harness.core.answer("pages", with: pagesReply("<svg/>"))
        try harness.core.emit(resultEvent(seq: 1))
        model.sheet.resize(to: 800)
        #expect(await settled { pagesAsked(harness.core).count == 1 })
        harness.core.answer("set_uncertain_notes", with: #""ok": true, "uncertain_notes": false"#)
        model.sheet.setUncertainNotes(false)
        #expect(!model.sheet.uncertainNotes)  // at once
        #expect(await settled { pagesAsked(harness.core).count == 2 })
        #expect(harness.core.actions.contains(.setUncertainNotes(false)))
        #expect(!model.sheet.uncertainNotes)
    }

    @Test func theValueTheCoreStoredWinsAndARefusalKeepsTheOldOne() async throws {
        let (harness, model) = try running()
        harness.core.answer("set_uncertain_notes", with: #""ok": true, "uncertain_notes": true"#)
        model.sheet.setUncertainNotes(false)
        #expect(await settled { harness.core.actions.contains(.setUncertainNotes(false)) })
        #expect(await settled { model.sheet.uncertainNotes })  // it could not save
        harness.core.answer("set_uncertain_notes", with: refusal("Nicht jetzt."))
        model.sheet.setUncertainNotes(false)
        #expect(await settled { model.notice?.text == "Nicht jetzt." })
        #expect(model.sheet.uncertainNotes)
    }
}
