import Foundation
import Observation

/// Playback (SPEC.md "Mac playback", scope 2; GTK's `ui/playbar.py`): the controls' state and
/// what each control does. The core decides where a click or an arrow goes and how loud each
/// source plays; this model asks it and drives the player.
@MainActor @Observable
public final class PlaybackModel {
    public private(set) var playing = false
    /// Where the song is, in seconds.
    public private(set) var position = 0.0 {
        didSet { follow() }
    }
    /// The song's length in seconds.
    public private(set) var length = 0.0
    /// The song's bars in played order.
    public private(set) var bars: [SongBar] = [] {
        didSet { follow() }
    }
    /// What is heard: the reader's choice, or the song alone while there are no notes.
    public var hear: Hear { hasNotes ? chosen : .song }
    /// The side of the song whose notes are heard (SPEC.md, module `piano-app`).
    public private(set) var side = Instrument.drums
    /// There is something to hear beside the song: not while the piano is being written, and
    /// not when none was found.
    public private(set) var hasNotes = true
    /// The volume sliders, 0 to 1 (remembered by the core for every song).
    public private(set) var songVolume = 0.7
    public private(set) var hitsVolume = 1.0
    /// "Without Drums" / "Without Piano" is on: wanted from the moment it was chosen.
    public internal(set) var withoutOn = false

    /// A result is shown and there is a player: the controls and the Controls menu work.
    public var canPlay: Bool { song != nil && onScreen && player != nil }
    /// Previous Bar and Next Bar work: the song plays and has bars (a sheet without notes has
    /// none).
    public var canStep: Bool { canPlay && !bars.isEmpty }
    /// "Bar 2 of 110".
    public var label: String { Timeline.label(bars, at: position) }
    /// "0:06".
    public var time: String { Timeline.clock(position) }
    /// "4:06".
    public var lengthText: String { Timeline.clock(length) }
    /// The written bar to mark on the sheet; nil when none sounds. It changes only when the
    /// bar does, so the sheet is not drawn again at every tick.
    public private(set) var marked: Int?

    // not private: PlaybackCore.swift asks the core with them
    let player: (any Playing)?
    private let tick: Duration
    let tell: @MainActor (Notice) -> Void
    private(set) var core: (any Core)?
    private(set) var song: String? {
        didSet { follow() }
    }
    private var clicks: String?
    private var file: URL?  // what the player holds: the song, or the core's copy of it
    private var chosen = Hear.both
    private var onScreen = false  // the result is shown, not an export's steps
    private(set) var loaded = false  // the player holds this song
    var withoutFile: URL?  // the song without the shown instrument, once it is made
    var withoutPossible = false  // a result whose instrument is not being written
    private var atEnd = false  // played to the end: play starts again at 0
    private var starting = false  // a play waits for the core (a copy, the gains)
    private var called = false  // a second press called off a play that still waits
    var moves: Task<Void, Never>?  // the last `step` or `jump`, sent in order
    var gains: Gains?  // the core's newest answer
    var volumeRequest = 0  // older answers are dropped
    var volumes: Task<Void, Never>?  // the last `volumes` command, sent in order
    private var ticking: Task<Void, Never>?

    /// `tick`: how often the position is read while playing (GTK: 50 ms). `tell` shows a
    /// notice in the window.
    init(player: (any Playing)?, tick: Duration, tell: @escaping @MainActor (Notice) -> Void) {
        self.player = player
        self.tick = tick
        self.tell = tell
        player?.paused = { [weak self] why in self?.pausedByItself(why) }
    }

    // what the app model tells it

    /// A new core (or none): nothing plays; the stored volumes are read.
    func attach(_ next: (any Core)?) {
        core = next
        gains = nil
        forgetSong()
        guard let next else { return }
        let asked = volumeRequest
        Task {
            do {
                let settings = try await next.send(.settings).payload(Settings.self)
                // a core replaced meanwhile, or a slider the reader moved before the answer
                guard next === core, asked == volumeRequest else { return }
                songVolume = settings.songVolume
                hitsVolume = settings.hitsVolume
            } catch {
                refused(error)
            }
        }
    }

    // what the reader does

    /// Play or Pause (Space).
    public func toggle() {
        guard canPlay else { return }
        if playing {
            pause()
        } else if starting {
            called = true  // pressed again while it waits: it does not start
        } else {
            Task { await start() }
        }
    }

    /// Moves to `seconds`, kept inside the song; playing goes on from there.
    public func seek(to seconds: Double) {
        guard song != nil else { return }
        let target = min(max(seconds, 0), length)
        atEnd = false
        if loaded {
            player?.seek(to: target)
        }
        position = target
    }

    /// Go to the Start (⌥←, Home).
    public func goToStart() {
        guard canPlay else { return }
        seek(to: 0)
    }

    /// Previous Bar (←).
    public func previousBar() { step(by: -1) }
    /// Next Bar (→).
    public func nextBar() { step(by: 1) }

    /// A click on written bar `bar`: its next pass (the core's rule); stopped, the position
    /// moves there without playing.
    public func jump(toBar bar: Int) {
        guard canPlay else { return }
        ask { .jump(bar: bar, from: $0) }
    }

    public func setHear(_ next: Hear) {
        guard hasNotes else { return }  // only the song can be heard
        chosen = next
        changeVolumes(song: nil, hits: nil)
    }

    public func setSongVolume(_ value: Double) {
        songVolume = value
        changeVolumes(song: value, hits: nil)
    }

    public func setHitsVolume(_ value: Double) {
        hitsVolume = value
        changeVolumes(song: nil, hits: value)
    }

    // the player

    var now: Double { loaded ? (player?.position ?? position) : position }

    private func start() async {
        guard let player, let song, !starting else { return }
        starting = true
        called = false
        defer { starting = false }
        if !loaded {
            guard await load(song, into: player) else { return }
        }
        if gains == nil {
            await changeVolumes(song: nil, hits: nil).value
        }
        guard song == self.song, loaded, onScreen, !called else { return }  // closed, called off
        if atEnd {
            atEnd = false
            position = 0
        }
        player.seek(to: position)
        do {
            try player.play()
        } catch {
            failed(error)
            return
        }
        guard !atEnd else { return }  // nothing was left to play: it ended at once
        playing = true
        startTicking()
    }

    /// Loads the song, or the core's copy when the system cannot read it; false when neither
    /// plays (the reader is told why).
    private func load(_ song: String, into player: any Playing) async -> Bool {
        var held = URL(fileURLWithPath: song)
        do {
            try player.load(song: withoutFile ?? held, clicks: notes)
        } catch where withoutFile != nil {
            giveUpWithout(error)  // the song plays as it was
            return await load(song, into: player)
        } catch PlayerError.unreadable {
            guard let core else { return false }
            do {
                let copy = try await core.send(.playable).payload(Playable.self)
                guard song == self.song else { return false }
                held = URL(fileURLWithPath: copy.path)
                try player.load(song: withoutFile ?? held, clicks: notes)  // the other side's
            } catch {
                failed(error)
                return false
            }
        } catch {
            failed(error)
            return false
        }
        loaded = true
        file = held
        if let gains {
            player.setGains(gains)
        }
        return true
    }

    /// The shown side's notes as sound: the drums' clicks, the piano's tones.
    private var notes: URL? { clicks.map { URL(fileURLWithPath: $0) } }

    private func pause() {
        player?.pause()
        position = now
        playing = false
        stopTicking()
    }

    private func pausedByItself(_ why: PlayerPause) {
        position = now
        playing = false
        stopTicking()
        if why == .ended {
            atEnd = true
        }
    }

    /// Nothing plays or is loaded; the controls show the start.
    private func forgetSong() {
        stopTicking()
        if loaded || playing {
            player?.stop()
        }
        loaded = false
        playing = false
        atEnd = false
        song = nil
        clicks = nil
        file = nil
        withoutOn = false
        withoutFile = nil
        withoutPossible = false
        side = .drums
        setNotes(true)
        onScreen = false
        position = 0
        length = 0
        bars = []
    }

    private func startTicking() {
        stopTicking()
        ticking = Task { [weak self, tick] in
            while !Task.isCancelled {
                guard let self else { return }
                self.position = self.now
                try? await Task.sleep(for: tick)
            }
        }
    }

    /// The sounding bar's written number, set when it changes.
    private func follow() {
        let next = song == nil ? nil : Timeline.written(bars, at: position)
        if next != marked {
            marked = next
        }
    }

    private func stopTicking() {
        ticking?.cancel()
        ticking = nil
    }
}

// what is shown

extension PlaybackModel {
    /// The core's new state: a new song starts stopped at 0; a correction of the same song goes
    /// on with its new bars, its other side with that side's notes, and a page of its piano with
    /// the song alone; an export or a failure pauses; any other screen stops playback. Under the piano's
    /// sheets (its consent, a failed download), which follow one of its pages, `drums` is heard
    /// again.
    func show(_ state: AppState, drums: SongResult?) {
        switch (state.screen, state.openSong) {
        case (.result(let result), _):
            showResult(result, side: state.instrument)
        case (.consent, _?), (.setupFailed, _?):
            if let drums {
                showResult(drums, side: .drums)
            }
        case (.analysing(let page), let open?):
            showPage(page.song, open)
        case (.settingUp(let page), let open?):
            showPage(page.song ?? song, open)
        case (.failed, _?):
            // a failed analysis or export: nothing to hear or to leave out; as an export, the
            // song pauses and stays loaded
            onScreen = false
            if playing {
                pause()
            }
        case (_, _?):
            break
        case (.exporting, nil):
            onScreen = false
            if playing {
                pause()
            }
        default:
            forgetSong()
        }
    }

    private func showResult(_ result: SongResult, side shown: Instrument) {
        let found = shown == .drums || result.empty == nil
        showSong(result.song, side: shown, clicks: result.clicks, notes: found)
        withoutPossible = result.writing == nil
        bars = result.bars
        length = result.seconds
    }

    /// A page in place of the piano's sheet: the song plays alone, without bars.
    private func showPage(_ path: String?, _ open: OpenSong) {
        guard let path else { return }
        showSong(path, side: .piano, clicks: nil, notes: false)
        withoutPossible = false
        bars = []
        length = open.seconds
    }

    private func showSong(
        _ path: String, side shown: Instrument, clicks next: String?, notes: Bool
    ) {
        if path != song {
            forgetSong()
            song = path
        }
        onScreen = true
        // the other instrument's sheet: the whole song again
        let whole = side != shown && withoutFile != nil
        if side != shown {
            withoutOn = false
            withoutFile = nil
        }
        side = shown
        setNotes(notes)
        if next != clicks || whole {
            clicks = next
            loadAgain()
        }
    }

    private func setNotes(_ found: Bool) {
        let before = hear
        hasNotes = found
        if hear != before, gains != nil {
            changeVolumes(song: nil, hits: nil)
        }
    }

    /// Other notes for the song the player holds: it goes on where it was.
    func loadAgain(from earlier: Double? = nil) {
        guard loaded, let player, let file else { return }  // the next play loads them
        let place = earlier ?? now
        do {
            try player.load(song: withoutFile ?? file, clicks: notes)
            if let gains {
                player.setGains(gains)
            }
            player.seek(to: place)
            if playing {
                try player.play()
            }
            position = now
        } catch where withoutFile != nil {
            giveUpWithout(error)  // the song plays as it was, from where it was
            loadAgain(from: place)
        } catch {
            loaded = false  // the next play tries again
            playing = false
            stopTicking()
            position = place
            failed(error)
        }
    }
}
