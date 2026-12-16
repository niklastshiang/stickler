import Foundation
import Testing

@testable import SticklerCore

/// The file the player gets (SPEC.md, module `same-audio`, decision 5): the core says it, with
/// `playable` as is, as soon as the song is shown. An MP3 plays from the core's decoded copy and
/// never from the MP3 itself, any other format from its own file.
@MainActor @Suite struct PlayingTheCoresFile {
    private static let copy = #""ok": true, "path": "/c/e.flac""#

    @Test func anMp3PlaysFromTheCoresCopyAndTheMp3ItselfIsNeverLoaded() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: Self.copy)
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/c/e.flac"])
        #expect(!player.loads.contains { $0.song == "/m/e.mp3" })
        #expect(!harness.core.sent.contains(.playable(asIs: false)))
    }

    @Test func anotherFormatPlaysFromItsOwnFile() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.ogg"))  // the core: as is
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/m/e.ogg"])
        #expect(harness.core.soundAsked == 1)
    }

    @Test func theFileIsAskedForWhenTheSongIsShownNotOnlyAtThePlay() async throws {
        let (harness, model) = try playing(FakePlayer())
        try harness.core.emit(try playingResult(seq: 1))
        #expect(await settled { harness.core.soundAsked == 1 })
        #expect(model.playback.canPlay)
    }

    @Test func aPlayBeforeTheReplyWaitsAndThenStartsOnce() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(120))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        try await Task.sleep(for: .milliseconds(30))
        #expect(!model.playback.playing && player.loads.isEmpty)  // still waiting
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/c/e.flac"] && player.isPlaying)
        #expect(harness.core.soundAsked == 1)  // the wait is that one question
    }

    @Test func aSecondPressWhileItWaitsCallsTheStartOff() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(120))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        model.playback.toggle()
        try await Task.sleep(for: .milliseconds(300))
        #expect(!model.playback.playing && !player.isPlaying)  // no late start
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/c/e.flac"])
    }

    /// Each press while the play waits says the other: Play, Pause, Play wants it to play.
    @Test(arguments: [(3, true), (2, false), (4, false), (5, true)])
    func eachPressWhileItWaitsSaysTheOtherWish(presses: Int, plays: Bool) async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: Self.copy)
        harness.core.hold("playable as_is")
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        for _ in 0..<presses { model.playback.toggle() }
        try await Task.sleep(for: .milliseconds(50))
        #expect(!model.playback.playing && player.loads.isEmpty)  // the reply is still held
        harness.core.release("playable as_is")
        if plays {
            #expect(await settled { model.playback.playing })
            #expect(player.loads.map(\.song) == ["/c/e.flac"] && player.isPlaying)
        } else {
            #expect(await settled { !model.playback.playing && !model.playback.starting })
            #expect(!player.isPlaying)
            model.playback.toggle()  // pressed once more it starts, the wait being over
            #expect(await settled { model.playback.playing })
        }
    }

    @Test func aNewSongWhileItWaitsPlaysNothingOfTheOldOne() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(120))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        try harness.core.emit(try playingResult(seq: 2, song: "/m/other.flac"))
        try await Task.sleep(for: .milliseconds(300))
        #expect(!model.playback.playing && !player.isPlaying && player.loads.isEmpty)
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/m/other.flac"])
    }

    @Test func aClosedSongWhileItWaitsLeavesNothingPlaying() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(120))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        try harness.core.emit(#"{"event": "state", "seq": 2, "state": \#(emptyState)}"#)
        try await Task.sleep(for: .milliseconds(300))
        #expect(!model.playback.playing && !player.isPlaying && player.loads.isEmpty)
    }

    @Test func aStoppedCoreWhileItWaitsLeavesNothingPlaying() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(120))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        harness.core.stop(CoreEnd(reason: .signalled(9), details: []))
        try await Task.sleep(for: .milliseconds(300))
        #expect(!model.playback.playing && !player.isPlaying && player.loads.isEmpty)
        #expect(!model.playback.canPlay)
    }

    @Test func aRefusalIsTheNoticeAndTheNextPlayAsksAgain() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: refusal("“e.mp3” cannot be played."))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { harness.core.soundAsked == 1 })  // quietly, at the show
        #expect(model.notice == nil)
        model.playback.toggle()
        #expect(await settled { model.notice?.text == "“e.mp3” cannot be played." })
        #expect(!model.playback.playing && player.loads.isEmpty)  // never the MP3
        #expect(harness.core.soundAsked == 2)
        harness.core.answer("playable as_is", with: Self.copy)  // there is room again
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(harness.core.soundAsked == 3)
        #expect(player.loads.map(\.song) == ["/c/e.flac"])
    }

    @Test func theSameSongCorrectedKeepsPlayingAndIsNotAskedAgain() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: Self.copy)
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        let fewer = Array(songBars.dropLast())
        try harness.core.emit(try playingResult(seq: 2, song: "/m/e.mp3", bars: fewer))
        #expect(await settled { model.playback.bars.count == songBars.count - 1 })
        #expect(model.playback.playing && player.loads.count == 1)
        model.playback.toggle()  // pause
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(harness.core.soundAsked == 1 && player.loads.count == 1)
    }

    @Test func theSavedVolumesAndThePositionApplyAfterTheWait() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.queue("playable as_is", with: Self.copy, after: .milliseconds(100))
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.seek(to: 5)
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.gains == [Gains(song: 0.7, hits: 1.0)])
        #expect(player.seeks.last == 5 && model.playback.position >= 5)
    }

    @Test func withoutTheInstrumentThatFallsBackToTheCopyNotTheMp3() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: Self.copy)
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        player.unreadable = ["/w/e.wav"]
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2, song: "/m/e.mp3"))
        #expect(await settled { harness.core.actions.contains(.playWithout) })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        #expect(player.loads.map(\.song) == ["/c/e.flac"])  // the song as it was: its copy
        #expect(!model.playback.withoutOn)
    }

    @Test func withoutTheInstrumentPlaysTheMadeFileAndBackToTheCopy() async throws {
        let player = FakePlayer()
        let (harness, model) = try playing(player)
        harness.core.answer("playable as_is", with: Self.copy)
        try harness.core.emit(try playingResult(seq: 1, song: "/m/e.mp3"))
        #expect(await settled { model.playback.canPlay })
        model.playback.toggle()
        #expect(await settled { model.playback.playing })
        model.playback.playWithout()
        try harness.core.emit(withoutEvent(seq: 2, song: "/m/e.mp3"))
        #expect(await settled { player.loads.count == 2 })
        #expect(player.loads[1].song == "/w/e.wav")
        model.playback.playWhole()
        #expect(player.loads.map(\.song) == ["/c/e.flac", "/w/e.wav", "/c/e.flac"])
    }
}
