import Foundation
import Testing

@testable import SticklerCore

/// A core that records the commands and answers as told; the test sends its events.
final class FakeCore: Core, @unchecked Sendable {
    private let lock = NSLock()
    private var commands: [Command] = []
    // command name → reply line without id, and how late it comes
    private var answers: [String: (fields: String, delay: Duration)] = [:]
    private var queued: [String: [(String, Duration)]] = [:]  // one-off replies, in order
    private var event: (@Sendable (Incoming) -> Void)?
    private var end: (@Sendable (CoreEnd) -> Void)?
    private(set) var quitWith: Double?
    private var shown: String?  // the song of the newest state: a `playable` as is answers it
    private var holding: Set<String> = []  // commands whose reply waits for `release`
    private var waiting: [String: [CheckedContinuation<Void, Never>]] = [:]

    var sent: [Command] { lock.withLock { commands } }
    /// The commands without the sheet's `settings` and the check at start, which run beside them.
    var actions: [Command] {
        sent.filter {
            $0 != .settings && $0 != .checkUpdate(atStart: true) && $0 != .playable(asIs: true)
        }
    }

    /// How many times the file to play was asked for.
    var soundAsked: Int { sent.filter { $0 == .playable(asIs: true) }.count }

    /// The reply's fields after `"id": …, ` for `command`, e.g. `"ok": true, "minutes": 3`.
    /// `playable` as is has its own name, `playable as_is`; left unanswered it says the shown
    /// song itself (the file of a format the player reads).
    /// `delay`: every such reply comes that long after the command. Unlike `queue`, it does not
    /// matter which of several askers of the same command (the sheet and the playback both ask
    /// `settings` when a core starts) reaches the core first: they all get this answer.
    func answer(_ command: String, with fields: String, after delay: Duration = .zero) {
        lock.withLock { answers[command] = (fields, delay) }
    }

    /// The reply to `command` is held back until `release`, however many ask meanwhile: a test
    /// that decides when the answer comes, not a delay that races the test's own steps.
    func hold(_ command: String) {
        lock.withLock { _ = holding.insert(command) }
    }

    /// Lets every held reply to `command` go, and the later ones too.
    func release(_ command: String) {
        let waiters = lock.withLock {
            holding.remove(command)
            return waiting.removeValue(forKey: command) ?? []
        }
        for waiter in waiters { waiter.resume() }
    }

    private func held(_ key: String) async {
        guard lock.withLock({ holding.contains(key) }) else { return }
        await withCheckedContinuation { waiter in
            let release = lock.withLock {
                guard holding.contains(key) else { return true }
                waiting[key, default: []].append(waiter)
                return false
            }
            if release { waiter.resume() }
        }
    }

    private static func key(_ command: Command) -> String {
        command == .playable(asIs: true) ? "playable as_is" : command.name
    }

    func start(
        onEvent: @escaping @Sendable (Incoming) -> Void,
        onEnd: @escaping @Sendable (CoreEnd) -> Void
    ) {
        lock.withLock {
            event = onEvent
            end = onEnd
        }
    }

    /// The next `command` gets `fields` after `delay`; later ones get `answer`'s again.
    func queue(_ command: String, with fields: String, after delay: Duration = .zero) {
        lock.withLock { queued[command, default: []].append((fields, delay)) }
    }

    func send(_ command: Command) async throws -> Reply {
        let key = Self.key(command)
        let (fields, delay) = lock.withLock {
            commands.append(command)
            if var waiting = queued[key], !waiting.isEmpty {
                let next = waiting.removeFirst()
                queued[key] = waiting
                return next
            }
            if let answered = answers[key] {
                return answered
            }
            if command == .playable(asIs: true), let shown {
                return (#""ok": true, "path": "\#(shown)""#, Duration.zero)
            }
            return (#""ok": true"#, Duration.zero)
        }
        // the line is made before the wait, so the reply comes when the test says, not later
        let line = fields == "not running" ? "" : BridgeLines.reply(key, fields)
        if delay > .zero {
            try await Task.sleep(for: delay)
        }
        await held(key)
        if fields == "not running" {
            throw CoreClientError.notRunning
        }
        let reply = try Reply(line: Data(line.utf8))
        if let error = reply.error {
            throw CoreClientError.refused(error)
        }
        return reply
    }

    func quit(seconds: Double) async {
        lock.withLock { quitWith = seconds }
    }

    /// Sends `line` as the core would.
    func emit(_ line: String) throws {
        let incoming = try Incoming(line: Data(BridgeLines.complete(line).utf8))
        if case .event(_, .state(let state)) = incoming, case .result(let result) = state.screen {
            lock.withLock { shown = result.song }
        }
        lock.withLock { event }?(incoming)
    }

    func stop(_ how: CoreEnd) {
        lock.withLock { end }?(how)
    }
}

/// Builds models with fake cores.
@MainActor
final class Harness {
    let defaults: UserDefaults
    private let made = Made()

    final class Made: @unchecked Sendable {
        let lock = NSLock()
        var cores: [FakeCore] = []
        var languages: [[String]] = []
        var preset: [String: String] = [:]
        var late: [String: (String, Duration)] = [:]
    }

    /// Every core made from now on answers `command` with `fields` (see `FakeCore.answer`).
    func preset(_ command: String, with fields: String) {
        made.lock.withLock { made.preset[command] = fields }
    }

    /// Every core made from now on answers its first `command` with `fields` after `delay`.
    func preset(_ command: String, with fields: String, after delay: Duration) {
        made.lock.withLock { made.late[command] = (fields, delay) }
    }

    var cores: [FakeCore] { made.lock.withLock { made.cores } }
    /// The languages each core was made with.
    var languages: [[String]] { made.lock.withLock { made.languages } }
    var core: FakeCore { cores[cores.count - 1] }

    init() throws {
        defaults = try #require(UserDefaults(suiteName: "stickler-test-\(UUID().uuidString)"))
    }

    func model(
        settle: Duration = .milliseconds(300), player: (any Playing)? = nil,
        tick: Duration = .milliseconds(5)
    ) -> AppModel {
        let made = made
        let wanted = ["de-DE", "en"]
        return AppModel(
            defaults: defaults, languages: wanted, settle: settle, player: player, tick: tick
        ) { languages in
            let core = FakeCore()
            made.lock.withLock {
                for (command, fields) in made.preset {
                    core.answer(command, with: fields)
                }
                for (command, (fields, delay)) in made.late {
                    core.queue(command, with: fields, after: delay)
                }
                made.cores.append(core)
                made.languages.append(languages)
            }
            return core
        }
    }
}

/// Lets the model's listener run until `condition` holds: `tries` times 5 ms at most (more
/// for a real process, which a busy runner starts slowly).
@MainActor
func settled(tries: Int = 500, _ condition: () -> Bool) async -> Bool {
    for _ in 0..<tries {
        if condition() { return true }
        try? await Task.sleep(for: .milliseconds(5))
    }
    return condition()
}

let emptyState = #"{"kind": "empty", "can_open": true}"#
let analysing = #"{"kind": "analysing", "song": "/m/a.flac", "name": "a", "heading": "H", "#
    + #""text": "T", "steps": [], "#
    + #""can_open": true, "can_cancel": true}"#
