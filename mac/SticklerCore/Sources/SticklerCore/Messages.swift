import Foundation

/// The coders for every line (`docs/bridge.md`: snake_case keys).
enum LineCoding {
    static func decoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }

    static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return encoder
    }
}

/// One line from the core.
public enum Incoming: Equatable, Sendable {
    case hello(Hello)
    case event(seq: Int, Event)
    case reply(Reply)

    /// A line that is neither an event nor a reply: the core and the app disagree.
    public struct Unreadable: Error, Equatable {
        public let line: String

        init(_ line: Data) {
            self.line = String(bytes: line, encoding: .utf8) ?? "(not UTF-8)"
        }
    }

    public init(line: Data) throws {
        let decoder = LineCoding.decoder()
        let head: Head
        do {
            head = try decoder.decode(Head.self, from: line)
        } catch {
            throw Unreadable(line)
        }
        switch (head.event, head.ok) {
        case ("hello"?, _):
            self = .hello(try decoder.decode(Hello.self, from: line))
        case (let name?, _):
            let seq = head.seq ?? 0
            let event = try Self.event(named: name, from: line)
            self = .event(seq: seq, event)
        case (nil, _?):
            self = .reply(try Reply(line: line))
        case (nil, nil):
            throw Unreadable(line)
        }
    }

    private static func event(named name: String, from line: Data) throws -> Event {
        let decoder = LineCoding.decoder()
        switch name {
        case "state": return .state(try decoder.decode(StateEvent.self, from: line).state)
        case "recent": return .recent(try decoder.decode(RecentEvent.self, from: line).rows)
        case "notice": return .notice(try decoder.decode(Notice.self, from: line))
        case "without": return .without(try decoder.decode(WithoutReady.self, from: line))
        case "update":
            let update = try decoder.decode(UpdateEvent.self, from: line)
            return .update(atStart: update.atStart, update.result)
        case "news":
            let news = try decoder.decode(NewsEvent.self, from: line)
            guard let form = NewsForm(rawValue: news.form) else { return .unknown(name: name) }
            return .news(form: form, news.news)
        default: return .unknown(name: name)
        }
    }

    private struct Head: Decodable {
        let event: String?
        let seq: Int?
        let ok: Bool?
    }

    private struct StateEvent: Decodable { let state: AppState }

    private struct RecentEvent: Decodable { let rows: [RecentRow] }

    private struct NewsEvent: Decodable {
        let form: String
        let news: News
    }

    private struct UpdateEvent: Decodable {
        let atStart: Bool
        let result: UpdateResult
    }
}

/// The core's first line.
public struct Hello: Decodable, Equatable, Sendable {
    public var `protocol`: Int
    public var version: String
    public var language: String
    /// The running release has news: the menu entry "What's New…" is on. A core that does not
    /// say so has none.
    public var hasNews: Bool

    private enum CodingKeys: String, CodingKey { case `protocol`, version, language, hasNews }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        `protocol` = try container.decode(Int.self, forKey: .protocol)
        version = try container.decode(String.self, forKey: .version)
        language = try container.decode(String.self, forKey: .language)
        hasNews = try container.decodeIfPresent(Bool.self, forKey: .hasNews) ?? false
    }
}

public enum Event: Equatable, Sendable {
    case state(AppState)
    case recent([RecentRow])
    case notice(Notice)
    /// The answer to `check_update`, later than its reply.
    case update(atStart: Bool, UpdateResult)
    /// The song without the shown instrument is ready to play (the answer to `play_without`).
    case without(WithoutReady)
    /// What's New is due and the core is quiet (SPEC.md "What's New after an update").
    case news(form: NewsForm, News)
    /// An event this client does not know (a core from a newer release).
    case unknown(name: String)
}

/// The song without an instrument, made for playback: `song` and `instrument` say what it was
/// made for, so it is played only while that song and that side are still shown.
public struct WithoutReady: Decodable, Equatable, Sendable {
    public var song: String
    public var instrument: Instrument
    public var path: String

    public init(song: String, instrument: Instrument, path: String) {
        self.song = song
        self.instrument = instrument
        self.path = path
    }
}

/// A recent song (`recent`): `missing` rows can only be removed.
public struct RecentRow: Decodable, Equatable, Sendable {
    public var path: String
    public var title: String
    public var detail: String
    public var missing: Bool
}

/// A short message (a toast in GTK, the bar at the bottom here); `opens` a file just saved;
/// `shows` the side of the song it is about ("The piano part is ready"); `details` the update
/// the notice tells of (the app's own, never the core's), which its "Details" button shows.
public struct Notice: Decodable, Equatable, Sendable {
    public var text: String
    public var opens: String?
    public var shows: Instrument?
    public var details: UpdateResult?
    /// The news the notice tells of (the app's own), which its "Show" opens.
    public var news: News?

    public init(
        text: String, opens: String?, shows: Instrument? = nil, details: UpdateResult? = nil,
        news: News? = nil
    ) {
        self.text = text
        self.opens = opens
        self.shows = shows
        self.details = details
        self.news = news
    }

    private enum CodingKeys: String, CodingKey { case text, opens, shows }
}

/// The answer to one command. Its fields beyond `id`, `ok` and `error` depend on the command:
/// read them with `payload(_:)`.
public struct Reply: Equatable, Sendable {
    /// `nil` when the core could not read the command's `id` (`bad_request`).
    public let id: Int?
    public let error: BridgeError?
    private let line: Data

    public var ok: Bool { error == nil }

    init(line: Data) throws {
        let head = try LineCoding.decoder().decode(Head.self, from: line)
        id = head.id
        error = head.ok ? nil : head.error ?? BridgeError(code: .internal, message: "")
        self.line = line
    }

    /// The reply's fields as `T` (`Pages`, `TrackCost`, …).
    public func payload<T: Decodable>(_ type: T.Type) throws -> T {
        try LineCoding.decoder().decode(type, from: line)
    }

    private struct Head: Decodable {
        let id: Int?
        let ok: Bool
        let error: BridgeError?
    }
}

/// An error reply (`docs/bridge.md`, "Errors"); `message` is translated and can be shown.
public struct BridgeError: Decodable, Equatable, Sendable, Error {
    public enum Code: Equatable, Sendable, Decodable {
        case badRequest, unknownCommand, badArgument, notNow, `internal`
        case other(String)

        static let names: [(Code, String)] = [
            (.badRequest, "bad_request"), (.unknownCommand, "unknown_command"),
            (.badArgument, "bad_argument"), (.notNow, "not_now"), (.internal, "internal")
        ]

        public var name: String {
            if case .other(let name) = self { return name }
            return Self.names.first { $0.0 == self }.map(\.1) ?? ""
        }

        public init(from decoder: any Decoder) throws {
            let name = try decoder.singleValueContainer().decode(String.self)
            self = Self.names.first { $0.1 == name }?.0 ?? .other(name)
        }
    }

    public var code: Code
    public var message: String
}
