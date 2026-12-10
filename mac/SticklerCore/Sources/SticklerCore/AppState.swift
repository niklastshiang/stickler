/// What the window shows (`docs/bridge.md`, "States"): one screen and the commands it allows.
/// Python decides it; Swift only draws it.
public struct AppState: Codable, Equatable, Sendable {
    public var screen: Screen
    public var can: Abilities
    /// The side of the song it belongs to; the drums in a line from before `piano-app`.
    public var instrument: Instrument
    /// The song under the pages and the sheets of its piano; nil for the drums' own.
    public var openSong: OpenSong?

    public init(
        screen: Screen, can: Abilities, instrument: Instrument = .drums, openSong: OpenSong? = nil
    ) {
        self.screen = screen
        self.can = can
        self.instrument = instrument
        self.openSong = openSong
    }

    public static let empty = AppState(screen: .empty, can: Abilities(open: true))

    private enum Keys: String, CodingKey { case kind, instrument, openSong }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: Keys.self)
        let kind = try container.decode(String.self, forKey: .kind)
        can = try Abilities(from: decoder)
        instrument = try container.decodeIfPresent(Instrument.self, forKey: .instrument) ?? .drums
        openSong = try container.decodeIfPresent(OpenSong.self, forKey: .openSong)
        switch kind {
        case "empty": screen = .empty
        case "consent": screen = .consent(try Consent(from: decoder))
        case "setting_up": screen = .settingUp(try SettingUp(from: decoder))
        case "setup_failed": screen = .setupFailed(try SetupFailed(from: decoder))
        case "analysing": screen = .analysing(try Analysing(from: decoder))
        case "result": screen = .result(try SongResult(from: decoder))
        case "exporting": screen = .exporting(try Exporting(from: decoder))
        case "failed": screen = .failed(try Failure(from: decoder))
        default: screen = .unknown(kind: kind)  // a newer core: shown as nothing new
        }
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: Keys.self)
        try container.encode(screen.kind, forKey: .kind)
        try can.encode(to: encoder)
        try encodeSide(into: &container)
        switch screen {
        case .empty, .unknown: break
        case .consent(let fields): try fields.encode(to: encoder)
        case .settingUp(let fields): try fields.encode(to: encoder)
        case .setupFailed(let fields): try fields.encode(to: encoder)
        case .analysing(let fields): try fields.encode(to: encoder)
        case .result(let fields): try fields.encode(to: encoder)
        case .exporting(let fields): try fields.encode(to: encoder)
        case .failed(let fields): try fields.encode(to: encoder)
        }
    }

    /// The side as the core sends it: the empty window has none, and a result and an export
    /// need no open song, they have their own title.
    private func encodeSide(into container: inout KeyedEncodingContainer<Keys>) throws {
        switch screen {
        case .empty, .unknown: return
        case .result, .exporting: break
        default: try container.encode(openSong, forKey: .openSong)  // null for the drums
        }
        try container.encode(instrument, forKey: .instrument)
    }
}

public enum Screen: Equatable, Sendable {
    case empty
    case consent(Consent)
    case settingUp(SettingUp)
    case setupFailed(SetupFailed)
    case analysing(Analysing)
    case result(SongResult)
    case exporting(Exporting)
    case failed(Failure)
    /// A kind this client does not know (a core from a newer release).
    case unknown(kind: String)

    /// The `kind` as the core names it.
    public var kind: String {
        switch self {
        case .empty: "empty"
        case .consent: "consent"
        case .settingUp: "setting_up"
        case .setupFailed: "setup_failed"
        case .analysing: "analysing"
        case .result: "result"
        case .exporting: "exporting"
        case .failed: "failed"
        case .unknown(let kind): kind
        }
    }
}

/// A row of the step list (setup, analysis, drum track).
public struct Step: Codable, Equatable, Sendable {
    public enum Progress: String, Codable, Sendable { case waiting, running, done }

    public var id: String
    public var label: String
    public var detail: String
    public var state: Progress
}

/// One missing model on the consent sheet (M1).
public struct Model: Codable, Equatable, Sendable {
    public var id: String
    public var name: String
    public var does: String
    public var licence: String
    public var size: String
}

/// What the computer lacks before anything can be downloaded (docs/bridge.md, `consent`): only
/// Windows sets it; the Mac app carries it and shows nothing for it.
public struct Prerequisite: Codable, Equatable, Sendable {
    public var text: String
    public var link: String
    public var label: String
}

public struct Consent: Codable, Equatable, Sendable {
    public var song: String?
    public var models: [Model]
    public var totalSize: String
    public var needs: Prerequisite?
    /// The box "Check for updates at every start": its starting value.
    public var checkUpdates: Bool

    /// `song` is sent as `null` when no song waits, as the core does.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(song, forKey: .song)
        try container.encode(models, forKey: .models)
        try container.encode(totalSize, forKey: .totalSize)
        try container.encode(needs, forKey: .needs)
        try container.encode(checkUpdates, forKey: .checkUpdates)
    }
}

public struct SettingUp: Codable, Equatable, Sendable {
    public var song: String?
    public var steps: [Step]

    /// `song` is sent as `null` when no song waits, as the core does.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(song, forKey: .song)
        try container.encode(steps, forKey: .steps)
    }
}

public struct SetupFailed: Codable, Equatable, Sendable {
    public var song: String?
    public var steps: [Step]
    public var step: String
    public var server: String
    public var details: String

    /// `song` is sent as `null` when no song waits, as the core does.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(song, forKey: .song)
        try container.encode(steps, forKey: .steps)
        try container.encode(step, forKey: .step)
        try container.encode(server, forKey: .server)
        try container.encode(details, forKey: .details)
    }
}

public struct Analysing: Codable, Equatable, Sendable {
    public var song: String
    public var name: String
    public var steps: [Step]
}

/// The corrections' wanted values, `nil` where nothing is corrected.
public struct Corrections: Codable, Equatable, Sendable {
    public var tempo: String
    public var beatsPerBar: Int?
    public var firstDownbeat: Int?
    public var simplify: Bool
    public var repeats: Bool
    /// What a beat divides in (2 or 3); `nil` as detected and in a line from an older core.
    public var dividedIn: Int?

    private enum CodingKeys: String, CodingKey {
        case tempo, beatsPerBar, firstDownbeat, simplify, repeats, dividedIn
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(tempo, forKey: .tempo)
        try container.encode(beatsPerBar, forKey: .beatsPerBar)  // null, as the core sends it
        try container.encode(firstDownbeat, forKey: .firstDownbeat)
        try container.encode(simplify, forKey: .simplify)
        try container.encode(repeats, forKey: .repeats)
        try container.encode(dividedIn, forKey: .dividedIn)
    }
}

/// A tempo correction: half, as detected, or double.
public enum Tempo: String, Codable, Sendable, CaseIterable {
    case half, normal, double
}

/// What the corrections inspector shows (SPEC.md "Mac corrections", scope 1): the wanted
/// values, the engraved ones where nothing is corrected, decided by the core.
public struct CorrectionControls: Codable, Equatable, Sendable {
    public var tempo: Tempo
    public var beatsPerBar: Int
    /// Whether the bar can lose or gain a beat (1 to 12).
    public var fewer: Bool
    public var more: Bool
    public var firstOne: Int
    /// "Beat 2", translated.
    public var firstOneLabel: String
    /// Whether the first "one" can move to an earlier or a later beat.
    public var earlier: Bool
    public var later: Bool
    public var simplify: Bool
    public var repeats: Bool
    /// "Back to Detected" has something to undo.
    public var corrected: Bool
    /// What a beat divides in (SPEC.md "Compound time"): 2, 3, or 0 for "as detected"; nil in
    /// a line from before `compound-time`.
    public var dividedIn: Int?

    public init(
        tempo: Tempo, beatsPerBar: Int, fewer: Bool, more: Bool, firstOne: Int,
        firstOneLabel: String, earlier: Bool, later: Bool, simplify: Bool, repeats: Bool,
        corrected: Bool, dividedIn: Int? = nil
    ) {
        self.tempo = tempo
        self.beatsPerBar = beatsPerBar
        self.fewer = fewer
        self.more = more
        self.firstOne = firstOne
        self.firstOneLabel = firstOneLabel
        self.earlier = earlier
        self.later = later
        self.simplify = simplify
        self.repeats = repeats
        self.corrected = corrected
        self.dividedIn = dividedIn
    }
}

/// A finished analysis (`result`).
public struct SongResult: Codable, Equatable, Sendable {
    public var song: String
    public var title: String
    public var subtitle: String
    public var artist: String
    public var seconds: Double
    public var tempo: Int
    public var meter: [Int]
    public var musicxml: String
    public var corrections: Corrections
    public var correcting: Bool
    /// The detected hits as clicks, as long as the song; nil when there are none.
    public var clicks: String?
    /// The song's bars in played order (`docs/bridge.md`, `result`).
    public var bars: [SongBar] = []
    /// What the corrections inspector shows; nil in a line from before `mac-corrections`.
    public var controls: CorrectionControls?
    /// Changes with every new notation shown, not when a correction starts: new pages then.
    public var sheet = 0
    /// Why the sheet holds no note; nil for a sheet with notes, or in a line from before
    /// `empty-sheet`.
    public var empty: EmptySheet?
    /// Compound time: `tempo` counts dotted quarters; false in a line from an older core.
    public var dotted = false
    /// The piano while it is being written behind the drums; nil otherwise.
    public var writing: Instrument?
    /// The other side has its sheet already; false in a line from before `piano-app`.
    public var otherWritten = false
    /// The model was not sure of some notes (drums by Fast): "Uncertain Notes" can be switched;
    /// false in a line from an older core.
    public var hasUncertain = false
}

extension SongResult {
    private enum Keys: String, CodingKey {
        case song, title, subtitle, artist, seconds, tempo, meter, musicxml, corrections
        case correcting, clicks, bars, controls, sheet, empty, dotted, writing, otherWritten
        case hasUncertain
    }

    /// `clicks` and `bars` came with `mac-playback`: an older line without them plays nothing;
    /// `controls` and `sheet` with `mac-corrections`: without them nothing can be corrected;
    /// `empty` with `empty-sheet`: without it the sheet has notes.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: Keys.self)
        song = try container.decode(String.self, forKey: .song)
        title = try container.decode(String.self, forKey: .title)
        subtitle = try container.decode(String.self, forKey: .subtitle)
        artist = try container.decode(String.self, forKey: .artist)
        seconds = try container.decode(Double.self, forKey: .seconds)
        tempo = try container.decode(Int.self, forKey: .tempo)
        meter = try container.decode([Int].self, forKey: .meter)
        musicxml = try container.decode(String.self, forKey: .musicxml)
        corrections = try container.decode(Corrections.self, forKey: .corrections)
        correcting = try container.decode(Bool.self, forKey: .correcting)
        clicks = try container.decodeIfPresent(String.self, forKey: .clicks)
        bars = try container.decodeIfPresent([SongBar].self, forKey: .bars) ?? []
        controls = try container.decodeIfPresent(CorrectionControls.self, forKey: .controls)
        sheet = try container.decodeIfPresent(Int.self, forKey: .sheet) ?? 0
        empty = try container.decodeIfPresent(EmptySheet.self, forKey: .empty)
        dotted = try container.decodeIfPresent(Bool.self, forKey: .dotted) ?? false
        writing = try container.decodeIfPresent(Instrument.self, forKey: .writing)
        otherWritten = try container.decodeIfPresent(Bool.self, forKey: .otherWritten) ?? false
        hasUncertain = try container.decodeIfPresent(Bool.self, forKey: .hasUncertain) ?? false
    }

    /// `clicks`, `controls`, `empty` and `writing` are sent as `null` when there are none, as
    /// the core does.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: Keys.self)
        try container.encode(song, forKey: .song)
        try container.encode(title, forKey: .title)
        try container.encode(subtitle, forKey: .subtitle)
        try container.encode(artist, forKey: .artist)
        try container.encode(seconds, forKey: .seconds)
        try container.encode(tempo, forKey: .tempo)
        try container.encode(meter, forKey: .meter)
        try container.encode(musicxml, forKey: .musicxml)
        try container.encode(corrections, forKey: .corrections)
        try container.encode(correcting, forKey: .correcting)
        try container.encode(clicks, forKey: .clicks)
        try container.encode(bars, forKey: .bars)
        try container.encode(controls, forKey: .controls)
        try container.encode(sheet, forKey: .sheet)
        try container.encode(empty, forKey: .empty)
        try container.encode(dotted, forKey: .dotted)
        try container.encode(writing, forKey: .writing)
        try container.encode(otherWritten, forKey: .otherWritten)
        if hasUncertain {
            try container.encode(true, forKey: .hasUncertain)  // older cores send none
        }
    }
}

/// One bar of the song in played order: when it sounds, the written bar it is engraved as
/// (`BarBox.bar`), and what the controls say while it sounds ("Bar 3 of 110").
public struct SongBar: Codable, Equatable, Sendable {
    public var start: Double
    public var end: Double
    public var bar: Int
    public var label: String

    public init(start: Double, end: Double, bar: Int, label: String) {
        self.start = start
        self.end = end
        self.bar = bar
        self.label = label
    }
}

public struct Exporting: Codable, Equatable, Sendable {
    /// What is separated for: the instrument's track, the song without it saved at `dest`, or
    /// the same made for playback (`dest` is then the app's cache file).
    public enum Purpose: String, Codable, Sendable { case track, without, play }

    public var song: String
    public var title: String
    public var subtitle: String
    public var dest: String
    /// nil in a line from before release 18.
    public var purpose: Purpose?
    public var steps: [Step]
}

/// Something went wrong with a song (`failed`).
public struct Failure: Codable, Equatable, Sendable {
    public enum Reason: String, Codable, Sendable { case unreadable, analysis, export }

    public var song: String
    public var name: String
    public var reason: Reason
    public var title: String
    public var description: String
    public var details: String
}
