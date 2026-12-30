import Foundation
import Observation

/// What the app needs of the core (`CoreClient`; a fake in tests).
public protocol Core: AnyObject, Sendable {
    func start(
        onEvent: @escaping @Sendable (Incoming) -> Void,
        onEnd: @escaping @Sendable (CoreEnd) -> Void)
    func send(_ command: Command) async throws -> Reply
    func quit(seconds: Double) async
}

extension CoreClient: Core {}

/// The window's model (SPEC.md, module `mac-shell`): the core's latest state, the recent
/// songs, the newest notice, and whether the core runs. It forwards every action as one
/// command and decides no flow itself; the core does.
@MainActor @Observable
public final class AppModel {
    public enum Phase: Equatable {
        /// Before `launch`: no core yet, and nothing to show.
        case launching
        case running
        /// The core ended or did not start (a part of the app is missing): the page
        /// "Stickler Stopped Unexpectedly".
        case stopped(CoreEnd)
    }

    /// What the update dialog shows: the check running, or its result.
    public enum UpdateDialog: Equatable, Sendable {
        case checking
        case result(UpdateResult)
    }

    public private(set) var phase: Phase = .launching
    public private(set) var state = AppState.empty
    public private(set) var recent: [RecentRow] = []
    /// The newest notice; the window shows it until it is dismissed or a newer one comes.
    public private(set) var notice: Notice? {
        didSet { noticeSerial += 1 }
    }
    /// Counts the notices, so a second one that says the same still restarts its timer.
    public private(set) var noticeSerial = 0
    /// The dialog of "Check for Updates…" while there is one (SPEC.md "Check for updates").
    public private(set) var update: UpdateDialog?
    /// "Check at every start", as the core stores it.
    public private(set) var checkUpdates = false
    /// The running release has news (`hello`): the menu entry "What's New…" is on.
    public private(set) var hasNews = false
    /// The graphics card (`hello`, then `set_graphics`): the box and the menu entry; none, nothing.
    public internal(set) var graphics: GraphicsChoice?
    /// The What's New window while there is one (SPEC.md "What's New after an update").
    public internal(set) var newsSheet: News?
    /// The window's box, changed at once.
    public internal(set) var newsOn = false
    /// The box's last value known to be stored: the core's at the last `news`, then its replies.
    var newsStored: Bool?
    /// The core's language (`hello`).
    public private(set) var language: String?
    /// The sheet music of the shown result (module `mac-sheet`).
    public let sheet: SheetModel
    /// Playing the shown result (SPEC.md "Mac playback").
    public let playback: PlaybackModel

    /// Where builds before `mac-package` kept the answer to "Where Is Stickler?".
    public static let formerFolderKey = "SticklerFolder"

    /// The window's title, as the GTK window's header: the song once it has one, else the app.
    public var title: String {
        if let song = state.openSong { return song.title }
        return switch state.screen {
        case .result(let result): result.title
        case .exporting(let exporting): exporting.title
        case .analysing(let analysing): analysing.name
        case .failed(let failure): failure.name
        default: "Stickler"
        }
    }

    /// The line under the title: artist, tempo and time signature of a result.
    public var subtitle: String {
        if let song = state.openSong { return song.subtitle }
        return switch state.screen {
        case .result(let result): result.subtitle
        case .exporting(let exporting): exporting.subtitle
        default: ""
        }
    }

    private let defaults: UserDefaults
    private let languages: [String]
    private let makeCore: @Sendable ([String]) -> any Core
    private(set) var core: (any Core)?
    private var listener: Task<Void, Never>?
    private var outbox: AsyncStream<Command>.Continuation?  // commands, in the reader's order
    private var lastSeq = 0
    /// An `open` was sent and no state but the empty one has come since: the core may call the
    /// page empty although a song is on its way, so a `window` event must not open the sheet.
    var songOnItsWay = false
    /// The news that came as a window while a song was on its way: its notice waits for the
    /// song's result.
    var heldNews: News?
    /// The open song's drums, also while a page of its piano is shown.
    private(set) var drums: SongResult?

    /// `settle`: how long the sheet's width must hold before its pages are asked for.
    /// `makeCore` builds a core for the reader's languages: the app's own (`CoreClient.app`).
    /// `player` plays the result (none: the controls stay off); `tick` is how often its
    /// position is read while it plays.
    public init(
        defaults: UserDefaults = .standard,
        languages: [String] = Locale.preferredLanguages,
        settle: Duration = .milliseconds(300),
        player: (any Playing)? = nil,
        tick: Duration = .milliseconds(50),
        makeCore: @escaping @Sendable ([String]) -> any Core = { CoreClient.app(languages: $0) }
    ) {
        self.defaults = defaults
        self.languages = languages
        self.makeCore = makeCore
        // the sheet's refusals show as the window's notice
        let tell = Refusals()
        sheet = SheetModel(settle: settle) { tell.model?.refused($0) }
        playback = PlaybackModel(player: player, tick: tick) { tell.model?.tell($0) }
        tell.model = self
    }

    /// Lets the sheet reach the model it belongs to, once that exists.
    @MainActor private final class Refusals {
        weak var model: AppModel?
    }

    // the core

    /// At launch: the app's core starts. The folder an earlier build asked for is forgotten.
    /// `song`: a file handed over at launch (double click, Open With), opened after `start`.
    public func launch(song: String? = nil) {
        defaults.removeObject(forKey: Self.formerFolderKey)
        startCore(makeCore(languages), song: song)
    }

    /// "Start Again" on the stopped page: a new core.
    public func startAgain() {
        startCore(makeCore(languages))
    }

    /// Quitting: the core ends politely (at most 3 s, then it is terminated).
    public func quit() async {
        await letGo()?.quit(seconds: 3)
    }

    /// Stops listening to the current core and sending to it; returns it for ending.
    private func letGo() -> (any Core)? {
        listener?.cancel()
        listener = nil
        outbox?.finish()
        outbox = nil
        sheet.attach(nil)
        playback.attach(nil)
        defer { core = nil }
        return core
    }

    private enum Signal: Sendable {
        case incoming(Incoming)
        case ended(CoreEnd)
    }

    private func startCore(_ next: any Core, song: String? = nil) {
        // a core still running is let go and told to quit, politely and in the background:
        // two cores would share the same settings, recent songs and cache
        if let old = letGo() {
            Task { await old.quit(seconds: 3) }
        }
        core = next
        state = .empty
        drums = nil
        lastSeq = 0
        notice = nil
        update = nil
        hasNews = false
        graphics = nil
        newsSheet = nil
        songOnItsWay = false
        heldNews = nil
        newsStored = nil
        phase = .running
        sheet.attach(next)
        playback.attach(next)
        // one stream keeps the core's order; separate tasks per event would not
        let (signals, feed) = AsyncStream<Signal>.makeStream()
        listener = Task { [weak self] in
            for await signal in signals {
                self?.handle(signal, from: next)
            }
        }
        // one sender keeps the reader's order; a task per command would not
        let (commands, post) = AsyncStream<Command>.makeStream()
        outbox = post
        Task { [weak self] in
            for await command in commands {
                do {
                    _ = try await next.send(command)
                } catch {
                    if case .open = command { self?.openRefused() }
                    self?.refused(error)
                }
            }
        }
        next.start(
            onEvent: { feed.yield(.incoming($0)) },
            onEnd: {
                feed.yield(.ended($0))
                feed.finish()
            })
        send(.start)
        if let song { open(song) }  // after `start`, as the core reads them in order
        send(.checkUpdate(atStart: true))  // the core asks only when the reader turned it on
    }

    private func handle(_ signal: Signal, from source: any Core) {
        guard source === core else { return }  // a core replaced by "Start Again"
        switch signal {
        case .incoming(.hello(let hello)):
            language = hello.language
            hasNews = hello.hasNews
            graphics = hello.graphics
        case .incoming(.event(let seq, let event)):
            guard seq > lastSeq else { return }  // a late event
            lastSeq = seq
            apply(event)
        case .incoming(.reply):
            break  // replies go to their `send`
        case .ended(let end):
            _ = letGo()
            phase = .stopped(end)
        }
    }

    private func apply(_ event: Event) {
        switch event {
        case .state(let next):
            remember(next)
            state = next
            sheet.show(next)
            playback.show(next, drums: drums)
            stateChanged()
        case .recent(let rows): recent = rows
        case .notice(let next):
            notice = next
            playback.noticeCame()
        case .without(let ready): playback.withoutReady(ready)
        case .update(let atStart, let result): updated(result, atStart: atStart)
        case .news(let form, let news): came(news, as: form)
        case .unknown: break
        }
    }

    /// The open song's drums; forgotten with the song.
    private func remember(_ next: AppState) {
        switch next.screen {
        case .result(let result):
            if next.instrument == .drums {
                drums = result
            }
        case .exporting:
            break
        default:
            guard next.openSong == nil else { return }
            drums = nil
            if notice?.shows != nil {
                notice = nil  // its "Show" would write the next song's piano
            }
        }
    }

    /// A check's result: at start a newer release not shown before becomes the notice with its
    /// "Details"; from the menu it fills the dialog, if the reader did not cancel it.
    private func updated(_ result: UpdateResult, atStart: Bool) {
        if atStart {
            if result.show {
                notice = Notice(text: result.notice, opens: nil, details: result)
            }
        } else if update != nil {
            update = .result(result)
        }
    }

    // what the reader does: one command each

    public func open(_ path: String) {
        songOnItsWay = true
        send(.open(path: path))
    }
    public func cancel() { send(.cancel) }
    public func retry() { send(.retry) }
    public func close() { send(.close) }
    /// "Download" on the welcome page, with the box "Check for updates at every start"; the
    /// piano's consent has no box.
    public func agree(checkUpdates: Bool?) { send(.agree(checkUpdates: checkUpdates)) }
    /// "Not Now" on the welcome page (with the box), or "Later" after a failed download (none).
    public func notNow(checkUpdates: Bool? = nil) { send(.notNow(checkUpdates: checkUpdates)) }
    public func retrySetup() { send(.retrySetup) }
    public func forget(_ path: String) { send(.forgetRecent(path: path)) }
    /// The switch "Drums, Piano": the core shows the side, writes it or asks for its models.
    /// Nothing for the side shown already.
    public func show(_ wanted: Instrument) {
        guard wanted != side else { return }
        send(.showInstrument(wanted))
    }
    public func removeModels(everything: Bool) { send(.removeModels(everything: everything)) }
    public func backUp(to path: String) { send(.backUp(dest: path)) }
    public func restore(from path: String) { send(.restore(src: path)) }
    /// One change from the corrections inspector (SPEC.md "Mac corrections"); the core shows
    /// it at once and writes the notes once the changes pause.
    public func correct(_ change: Correction) { send(.correct(change)) }

    /// File › Open Recent › Clear Menu: every recent song forgotten.
    public func clearRecent() {
        for row in recent {
            forget(row.path)
        }
    }

    /// A notice of the app's own (a PDF it wrote itself), shown like the core's.
    public func tell(_ notice: Notice) {
        self.notice = notice
    }

    public func dismissNotice() {
        notice = nil
    }

    func send(_ command: Command) {
        outbox?.yield(command)
    }
}

// asking the core

extension AppModel {
    func ask<T: Decodable & Sendable>(_ command: Command, _ type: T.Type) async -> T? {
        guard let core else { return nil }
        do {
            return try await core.send(command).payload(type)
        } catch {
            refused(error)
            return nil
        }
    }

    /// A refused command says why (translated by the core); a stopped core shows its page.
    func refused(_ error: any Error) {
        if case CoreClientError.refused(let reason) = error {
            notice = Notice(text: reason.message, opens: nil)
        }
    }
}

// Check for Updates…

extension AppModel {
    /// Stickler › "Check for Updates…": the dialog opens at once and the core asks GitHub; its
    /// result arrives as an event. Also "Try Again".
    public func checkForUpdates() async {
        guard newsSheet == nil else { return }  // never two sheets
        update = .checking
        if let settings = await ask(.settings, Settings.self) {
            checkUpdates = settings.checkUpdates
        }
        let asked = await ask(.checkUpdate(atStart: false), Checking.self)
        if asked?.checking != true, update == .checking {
            update = nil  // refused (its reason is the notice): no dialog waits for nothing
        }
    }

    /// The notice's "Details": the dialog with the result the notice told of, asking nobody.
    public func showUpdate(_ result: UpdateResult) {
        guard newsSheet == nil else { return }
        update = .result(result)
        dismissNotice()
    }

    /// "Cancel", "Close" or the end of the dialog; a result still to come is dropped.
    public func closeUpdate() {
        update = nil
    }

    /// The box "Check at every start".
    public func setCheckUpdates(_ enabled: Bool) {
        checkUpdates = enabled
        send(.setCheckUpdates(enabled))
    }
}
