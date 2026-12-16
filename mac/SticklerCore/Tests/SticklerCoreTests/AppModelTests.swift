import Foundation
import Testing

@testable import SticklerCore

/// A core for a made-up bundle: it says `hello` and reads commands until `quit`.
let patientCore = """
    #!/bin/sh
    printf '%s%s\\n' '{"event": "hello", "protocol": 1, "version": "8", "language": "en", ' \\
        '"has_news": false}'
    while read -r line; do
        case "$line" in *quit*) exit 0 ;; esac
    done

    """

@MainActor @Suite struct TheStart {
    @Test func beforeTheLaunchThereIsNoCore() throws {
        let harness = try Harness()
        let model = harness.model()
        #expect(model.phase == .launching)
        #expect(harness.cores.isEmpty)
        #expect(model.title == "Stickler" && model.subtitle.isEmpty)
    }

    @Test func theLaunchStartsTheCoreInTheReadersLanguages() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        #expect(model.phase == .running)
        #expect(harness.languages == [["de-DE", "en"]])
        #expect(await settled { harness.core.actions == [.start] })
    }

    @Test func theFolderAnEarlierBuildAskedForIsForgotten() throws {
        // builds before the app brought its core asked "Where Is Stickler?" and kept the answer
        let harness = try Harness()
        harness.defaults.set("/Users/me/stickler", forKey: "SticklerFolder")
        let model = harness.model()
        #expect(AppModel.formerFolderKey == "SticklerFolder")
        model.launch()
        #expect(harness.defaults.object(forKey: "SticklerFolder") == nil)
        #expect(model.phase == .running)  // and nothing is asked
        #expect(harness.cores.count == 1)
    }

    /// A model over the real client for the made-up app at `resources`.
    func model(_ harness: Harness, resources: URL) -> AppModel {
        AppModel(defaults: harness.defaults, languages: ["en"]) { languages in
            CoreClient.app(
                languages: languages, environment: [:], resources: resources, development: false)
        }
    }

    @Test func anAppWithoutItsCoreStopsAndSaysWhatIsMissing() async throws {
        let bare = FileManager.default.temporaryDirectory
            .appendingPathComponent("stickler-bare-\(UUID().uuidString)")
        let model = model(try Harness(), resources: bare)
        model.launch()
        #expect(await settled { model.phase != .running })
        guard case .stopped(let end) = model.phase else {
            Issue.record("not stopped: \(model.phase)")
            return
        }
        #expect(end.reason == .notStarted("parts of it are missing"))
        #expect(end.neverStarted)  // the page shows the details unfolded
        #expect(end.details.count == 5)  // Python, uv, ffmpeg, ffprobe and the adapters
        #expect(end.details.first == "missing: \(bare.path)/core/python/bin/python3")
        #expect(end.details.last == "missing: \(bare.path)/core/python/share/stickler/adapters")
        #expect(model.notice == nil)  // the page says it; `start` going nowhere is no notice
        model.startAgain()
        #expect(await settled { model.phase == .stopped(end) })  // still not there
    }

    @Test(.timeLimit(.minutes(1))) func startAgainRunsTheCoreOnceTheBundleIsWhole() async throws {
        let resources = try madeUpBundle(python: patientCore, without: ["bin/ffprobe"])
        let ffprobe = resources.appendingPathComponent("core/bin/ffprobe")
        let model = model(try Harness(), resources: resources)
        model.launch()
        #expect(await settled { model.phase != .running })
        #expect(model.phase == .stopped(CoreEnd(
            reason: .notStarted("parts of it are missing"),
            details: ["missing: \(ffprobe.path)"])))
        try writeProgram("#!/bin/sh\n", to: ffprobe)
        model.startAgain()
        #expect(await settled(tries: 2000) { model.language == "en" })  // its hello came
        #expect(model.phase == .running)
        await model.quit()
        #expect(model.phase == .running)  // quitting shows no page
    }
}

@MainActor @Suite struct WhatTheCoreSays {
    @Test func eventsBecomeTheStateTheListAndTheNotice() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        let core = harness.core
        try core.emit(#"{"event": "hello", "protocol": 1, "version": "7", "language": "de"}"#)
        try core.emit(#"{"event": "state", "seq": 1, "state": \#(analysing)}"#)
        let row = #"{"path": "/m/a.flac", "title": "A", "detail": "today", "missing": false}"#
        try core.emit(#"{"event": "recent", "seq": 2, "rows": [\#(row)]}"#)
        try core.emit(#"{"event": "notice", "seq": 3, "text": "Saved", "opens": "/m/a.musicxml"}"#)
        try core.emit(#"{"event": "progress", "seq": 4}"#)
        #expect(await settled { model.notice != nil })
        #expect(model.language == "de")
        #expect(model.state.screen.kind == "analysing" && model.state.can.cancel)
        #expect(model.recent.map(\.title) == ["A"])
        #expect(model.notice == Notice(text: "Saved", opens: "/m/a.musicxml"))
        model.dismissNotice()
        #expect(model.notice == nil)
    }

    @Test func aLateEventIsDropped() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        try harness.core.emit(#"{"event": "state", "seq": 5, "state": \#(analysing)}"#)
        try harness.core.emit(#"{"event": "state", "seq": 4, "state": \#(emptyState)}"#)
        try harness.core.emit(#"{"event": "notice", "seq": 6, "text": "done", "opens": null}"#)
        #expect(await settled { model.notice != nil })
        #expect(model.state.screen.kind == "analysing")
    }

    @Test func aStoppedCoreShowsItsEndAndStartAgainStartsANewOne() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        let first = harness.core
        try first.emit(#"{"event": "state", "seq": 1, "state": \#(analysing)}"#)
        let end = CoreEnd(reason: .signalled(9), details: ["Killed"])
        first.stop(end)
        #expect(await settled { model.phase == .stopped(end) })
        model.open("/m/b.flac")  // nobody to send it to
        #expect(first.actions == [.start])

        model.startAgain()
        #expect(model.phase == .running && harness.cores.count == 2)
        #expect(first.quitWith == nil)  // a core that ended by itself is not asked to quit
        #expect(model.state == .empty)  // the new core's state comes from the core
        try first.emit(#"{"event": "notice", "seq": 2, "text": "old", "opens": null}"#)
        try harness.core.emit(#"{"event": "notice", "seq": 1, "text": "new", "opens": null}"#)
        #expect(await settled { model.notice != nil })
        #expect(model.notice?.text == "new")
        #expect(await settled { harness.core.actions == [.start] })
    }

    @Test func aCoreStillRunningIsToldToQuitWhenTheNextOneStarts() async throws {
        // two cores would share the same settings, recent songs and cache; the old one is
        // let go at once and ends in the background
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        let first = harness.core
        model.startAgain()
        #expect(harness.cores.count == 2 && model.phase == .running)
        #expect(await settled { first.quitWith == 3 })
        try first.emit(#"{"event": "state", "seq": 1, "state": \#(analysing)}"#)
        first.stop(CoreEnd(reason: .exited(0), details: []))  // its end is not the new core's
        try await Task.sleep(for: .milliseconds(50))
        #expect(model.phase == .running)
        #expect(model.state == .empty)  // a core that was let go is not listened to
    }

    @Test func eachNoticeCountsEvenWhenItSaysTheSame() throws {
        let model = try Harness().model()
        let saved = Notice(text: "Saved “a.pdf”", opens: "/d/a.pdf")
        model.tell(saved)
        let first = model.noticeSerial
        model.tell(saved)
        #expect(model.noticeSerial == first + 1)
    }

    @Test func quittingEndsTheCorePolitely() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        await model.quit()
        #expect(harness.core.quitWith == 3)
    }
}

/// A `not_now` reply's fields with `message`.
func refusal(_ message: String) -> String {
    #""ok": false, "error": {"code": "not_now", "message": "\#(message)"}"#
}

@MainActor @Suite struct WhatTheReaderDoes {
    @Test func eachActionSendsItsOneCommand() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        model.open("/m/a.flac")
        model.cancel()
        model.retry()
        model.close()
        model.agree(checkUpdates: true)
        model.notNow(checkUpdates: false)
        model.notNow()
        model.retrySetup()
        model.forget("/m/gone.flac")
        model.exportMusicXML(to: "/d/a.musicxml")
        model.exportTrack(to: "/d/a.flac", purpose: .track)
        model.removeModels(everything: true)
        model.backUp(to: "/d/b.zip")
        model.restore(from: "/d/b.zip")
        let expected: [Command] = [
            .start, .open(path: "/m/a.flac"), .cancel, .retry, .close,
            .agree(checkUpdates: true), .notNow(checkUpdates: false), .notNow(checkUpdates: nil),
            .retrySetup, .forgetRecent(path: "/m/gone.flac"),
            .exportMusicXML(dest: "/d/a.musicxml"),
            .exportTrack(dest: "/d/a.flac", purpose: .track), .removeModels(everything: true),
            .backUp(dest: "/d/b.zip"), .restore(src: "/d/b.zip")
        ]
        #expect(await settled { harness.core.actions.count == expected.count })
        #expect(harness.core.actions == expected)  // in the order the reader gave them
    }

    @Test func eachCorrectionSendsItsChangeAndQuickStepsGoOutAsSteps() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        let changes: [Correction] = [
            .tempo(.half), .beatsPerBar(3), .beatsPerBarBy(1), .beatsPerBarBy(1), .firstOne(2),
            .firstOneBy(-1), .simplify(false), .repeats(false), .dividedIn(3), .detected
        ]
        for change in changes {
            model.correct(change)
        }
        #expect(await settled { harness.core.actions.count == changes.count + 1 })
        #expect(harness.core.actions == [.start] + changes.map { .correct($0) })
        harness.core.answer("correct", with: refusal("Das geht gerade nicht."))
        model.correct(.simplify(true))
        #expect(await settled { model.notice != nil })
        #expect(model.notice?.text == "Das geht gerade nicht.")
    }

    @Test func eachCorrectionIsWrittenWithItsOneArgument() throws {
        let lines: [(Correction, String)] = [
            (.tempo(.double), #""tempo":"double""#), (.beatsPerBar(3), #""beats_per_bar":3"#),
            (.beatsPerBarBy(-1), #""beats_per_bar_by":-1"#), (.firstOne(2), #""first_one":2"#),
            (.firstOneBy(1), #""first_one_by":1"#), (.simplify(false), #""simplify":false"#),
            (.repeats(true), #""repeats":true"#), (.detected, #""detected":true"#),
            (.dividedIn(3), #""divided_in":3"#), (.dividedIn(0), #""divided_in":0"#)
        ]
        for (change, argument) in lines {
            let line = try Command.correct(change).line(id: 7)
            let text = try #require(String(bytes: line, encoding: .utf8))
            #expect(try object(text) == object(#"{"cmd":"correct",\#(argument),"id":7}"#))
        }
    }

    @Test func aResultWithoutControlsHasNoneAndNoSheet() throws {
        let line = #"{"event": "state", "seq": 1, "state": {"kind": "result", "#
            + #""song": "/m/e.flac", "title": "E", "subtitle": "", "artist": "", "#
            + #""seconds": 1.0, "tempo": 109, "meter": [4, 4], "musicxml": "/c/e.musicxml", "#
            + #""corrections": {"tempo": "normal", "beats_per_bar": null, "#
            + #""first_downbeat": null, "simplify": true, "repeats": true}, "#
            + #""correcting": false, "controls": null, "sheet": 0}}"#
        guard case .event(_, .state(let state)) = try Incoming(
            line: Data(BridgeLines.complete(line).utf8)),
            case .result(let result) = state.screen
        else {
            Issue.record("not a result")
            return
        }
        #expect(result.controls == nil && result.sheet == 0)
    }

    @Test func aRefusedCommandSaysWhyAndAStoppedCoreSaysNothing() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        harness.core.answer("retry", with: refusal("Nicht jetzt."))
        harness.core.answer("cancel", with: "not running")
        model.cancel()
        model.retry()
        #expect(await settled { model.notice != nil })
        #expect(model.notice == Notice(text: "Nicht jetzt.", opens: nil))
    }

    @Test func questionsReturnTheirAnswers() async throws {
        let harness = try Harness()
        let model = harness.model()
        model.launch()
        harness.core.answer(
            "track_cost",
            with: #""ok": true, "minutes": 8, "text": "8 min", "download": true, "#
                + #""question": "Save the Drum Track?", "action": "Choose Where to Save…""#)
        harness.core.answer(
            "file_names",
            with: #""ok": true, "musicxml": "a.musicxml", "pdf": "a.pdf", "#
                + #""track": "a (drums).flac", "without": "a (without drums).flac""#)
        harness.core.answer(
            "backup_name", with: #""ok": true, "name": "Stickler Backup 2026-12-16.zip""#)
        harness.core.answer("a4_pages", with: #""ok": true, "title": "A", "pages": []"#)
        harness.core.answer(
            "removal_sizes",
            with: #""ok": true, "models": 2, "everything": 3, "models_text": "2 B", "#
                + #""everything_text": "3 B""#)
        let cost = await model.trackCost(.track)
        let wanted = TrackCost(
            minutes: 8, text: "8 min", download: true, question: "Save the Drum Track?",
            action: "Choose Where to Save…")
        #expect(cost == wanted)
        #expect(
            await model.fileNames()
                == FileNames(
                    musicxml: "a.musicxml", pdf: "a.pdf", track: "a (drums).flac",
                    without: "a (without drums).flac"))
        #expect(await model.backupName() == "Stickler Backup 2026-12-16.zip")
        #expect(await model.a4Pages() == A4Pages(title: "A", pages: []))
        #expect(await model.removalSizes()?.everythingText == "3 B")
        harness.core.answer(
            "backup_summary",
            with: #""ok": true, "created": "2026-11-22", "songs": 2, "size": 9, "text": "Made""#)
        let summary = BackupSummary(text: "Made")
        #expect(await model.backupSummary(of: "/d/b.zip") == summary)
        harness.core.answer(
            "uninstall_sizes",
            with: #""ok": true, "keep": 2, "everything": 3, "keep_text": "2 B", "#
                + #""everything_text": "3 B""#)
        #expect(await model.uninstallSizes()?.everythingText == "3 B")
        harness.core.answer("uninstall", with: #""ok": true"#)
        #expect(await model.uninstall(everything: true))
        harness.core.answer("uninstall", with: refusal("Not now."))
        #expect(await model.uninstall(everything: false) == false)

        harness.core.answer("a4_pages", with: refusal("No result."))
        #expect(await model.a4Pages() == nil)
        #expect(model.notice?.text == "No result.")
    }

    @Test func theAppsOwnNoticeShowsLikeTheCores() throws {
        let model = try Harness().model()
        model.tell(Notice(text: "Saved “a.pdf”", opens: "/d/a.pdf"))
        #expect(model.notice == Notice(text: "Saved “a.pdf”", opens: "/d/a.pdf"))
    }

    @Test func withoutACoreQuestionsHaveNoAnswer() async throws {
        let model = try Harness().model()
        #expect(await model.trackCost(.track) == nil)
        model.open("/m/a.flac")  // nothing happens
        #expect(model.phase == .launching)
    }
}
