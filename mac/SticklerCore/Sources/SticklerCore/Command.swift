import Foundation

/// A command to the core (`docs/bridge.md`, "Commands"). Each gets exactly one reply.
public enum Command: Equatable, Sendable {
    case start
    case agree(checkUpdates: Bool?)
    case notNow(checkUpdates: Bool?)
    case retrySetup
    case open(path: String)
    case cancel
    case retry
    case close
    case pages(width: Double, zoom: Double?)
    case a4Pages
    case exportMusicXML(dest: String)
    case showInstrument(Instrument)
    /// What the shown side's file costs now, with the question to ask and its button: the
    /// instrument's track (`.track`), the song without it saved (`.without`) or made to play
    /// (`.play`).
    case trackCost(Exporting.Purpose)
    /// Saves the shown side's track (`.track`) or the song without it (`.without`).
    case exportTrack(dest: String, purpose: Exporting.Purpose)
    /// The names the save panels propose for the shown side's song.
    case fileNames
    /// Makes the song without the shown instrument for playback; a `without` event follows.
    case playWithout
    case forgetRecent(path: String)
    case settings
    case setZoom(Double)
    case zoomIn
    case zoomOut
    case actualSize
    case removalSizes
    case removeModels(everything: Bool)
    case backUp(dest: String)
    /// The name the save panel proposes for a backup.
    case backupName
    case backupSummary(src: String)
    case restore(src: String)
    case uninstallSizes
    case uninstall(everything: Bool)
    case jump(bar: Int, from: Double)
    case step(from: Double, count: Int)
    case volumes(hear: Hear, song: Double?, hits: Double?)
    /// The file to play for the open song (`asIs`: by the core's rule, an MP3's decoded copy and
    /// any other format's own file), or a decoded copy of a format the player refuses.
    case playable(asIs: Bool)
    case correct(Correction)
    case checkUpdate(atStart: Bool)
    case setCheckUpdates(Bool)
    /// The running release's What's New window, whatever the box says.
    case whatsNew
    /// The window's box: whether What's New comes after an update.
    case setWhatsNew(Bool)
    /// Whether the separators run on the graphics card.
    case setGraphics(Bool)
    /// How drums are written, for every song: "compact" or "gould".
    case setNotationStyle(String)
    /// Whether the notes the model was not sure of are drawn paler, for every song.
    case setUncertainNotes(Bool)
    case quit

    /// What the track's cost or export is for, when the command says.
    var purpose: Exporting.Purpose? {
        switch self {
        case .trackCost(let purpose), .exportTrack(_, let purpose): purpose
        default: nil
        }
    }

    /// The command's name on the wire.
    public var name: String {
        switch self {
        case .start: "start"
        case .agree: "agree"
        case .notNow: "not_now"
        case .retrySetup: "retry_setup"
        case .open: "open"
        case .cancel: "cancel"
        case .retry: "retry"
        case .close: "close"
        case .pages: "pages"
        case .a4Pages: "a4_pages"
        case .exportMusicXML: "export_musicxml"
        case .showInstrument: "show_instrument"
        case .trackCost: "track_cost"
        case .exportTrack: "export_track"
        case .fileNames: "file_names"
        case .playWithout: "play_without"
        case .forgetRecent: "forget_recent"
        case .settings: "settings"
        case .setZoom: "set_zoom"
        case .zoomIn: "zoom_in"
        case .zoomOut: "zoom_out"
        case .actualSize: "actual_size"
        case .removalSizes: "removal_sizes"
        case .removeModels: "remove_models"
        case .backUp: "back_up"
        case .backupName: "backup_name"
        case .backupSummary: "backup_summary"
        case .restore: "restore"
        case .uninstallSizes: "uninstall_sizes"
        case .uninstall: "uninstall"
        case .jump: "jump"
        case .step: "step"
        case .volumes: "volumes"
        case .playable: "playable"
        case .correct: "correct"
        case .checkUpdate: "check_update"
        case .setCheckUpdates: "set_check_updates"
        case .whatsNew: "whats_new"
        case .setWhatsNew: "set_whats_new"
        case .setGraphics: "set_graphics"
        case .setNotationStyle: "set_notation_style"
        case .setUncertainNotes: "set_uncertain_notes"
        case .quit: "quit"
        }
    }

    /// The command as one line (no newline) with its `id`.
    public func line(id: Int) throws -> Data {
        try LineCoding.encoder().encode(CommandWire(id: id, command: self))
    }
}

/// One change from the corrections inspector (`correct`): a value, a stepper's step (counted
/// by the core from its newest values, so quick clicks are never lost), or Back to Detected.
public enum Correction: Equatable, Sendable {
    case tempo(Tempo)
    case beatsPerBar(Int)
    case beatsPerBarBy(Int)
    case firstOne(Int)
    case firstOneBy(Int)
    case simplify(Bool)
    case repeats(Bool)
    /// What a beat divides in: 2, 3, or 0 for "as detected".
    case dividedIn(Int)
    case detected
}

/// A command with its `id`, as the core reads it.
private struct CommandWire: Encodable {
    let id: Int
    let command: Command

    private enum Keys: String, CodingKey {
        case id, cmd, path, dest, src, width, zoom, everything, bar, hear, song, hits, purpose
        case asIs = "as_is"
        case atStart = "at_start", enabled = "on", checkUpdates = "check_updates"
        case from = "at", count = "by"  // the protocol's names
        case tempo, simplify, repeats, detected
        case beatsPerBar = "beats_per_bar", beatsPerBarBy = "beats_per_bar_by"
        case firstOne = "first_one", firstOneBy = "first_one_by"
        case dividedIn = "divided_in"
        case style, instrument
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: Keys.self)
        try container.encode(id, forKey: .id)
        try container.encode(command.name, forKey: .cmd)
        switch command {
        case .open(let path), .forgetRecent(let path):
            try container.encode(path, forKey: .path)
        case .exportMusicXML(let dest), .backUp(let dest), .exportTrack(let dest, _):
            try container.encode(dest, forKey: .dest)
        case .pages(let width, let zoom):
            try container.encode(width, forKey: .width)
            try container.encodeIfPresent(zoom, forKey: .zoom)  // the stored size without
        case .setZoom(let zoom):
            try container.encode(zoom, forKey: .zoom)
        case .removeModels(let everything), .uninstall(let everything):
            try container.encode(everything, forKey: .everything)
        case .backupSummary(let src), .restore(let src):
            try container.encode(src, forKey: .src)
        case .checkUpdate(let atStart):
            try container.encode(atStart, forKey: .atStart)
        case .agree, .notNow, .setCheckUpdates, .setWhatsNew, .setUncertainNotes,
            .setGraphics, .setNotationStyle, .showInstrument, .jump, .step, .volumes,
            .correct, .playable:
            try encodeChoices(command, into: &container)
        default:
            break
        }
        try container.encodeIfPresent(command.purpose, forKey: .purpose)
    }

    /// The commands of settings, playback and corrections, apart so each switch stays short.
    private typealias Box = KeyedEncodingContainer<Keys>

    private func encodeChoices(_ command: Command, into box: inout Box) throws {
        switch command {
        case .agree(let checks), .notNow(let checks):
            try box.encodeIfPresent(checks, forKey: .checkUpdates)  // the welcome page's box
        case .setCheckUpdates(let enabled), .setWhatsNew(let enabled),
            .setUncertainNotes(let enabled), .setGraphics(let enabled):
            try box.encode(enabled, forKey: .enabled)

        case .setNotationStyle(let style):
            try box.encode(style, forKey: .style)
        case .showInstrument(let side):
            try box.encode(side, forKey: .instrument)
        case .jump(let bar, let from):
            try box.encode(bar, forKey: .bar)
            try box.encode(from, forKey: .from)
        case .step(let from, let count):
            try box.encode(from, forKey: .from)
            try box.encode(count, forKey: .count)
        case .playable(let asIs):
            try box.encodeIfPresent(asIs ? true : nil, forKey: .asIs)  // none: a decoded copy
        case .volumes(let hear, let song, let hits):
            try box.encode(hear, forKey: .hear)
            try box.encodeIfPresent(song, forKey: .song)  // the stored volume without
            try box.encodeIfPresent(hits, forKey: .hits)
        case .correct(let change):
            try encode(change, into: &box)
        default:
            break
        }
    }

    private func encode(_ change: Correction, into box: inout Box) throws {
        switch change {
        case .tempo(let tempo): try box.encode(tempo, forKey: .tempo)
        case .beatsPerBar(let beats): try box.encode(beats, forKey: .beatsPerBar)
        case .beatsPerBarBy(let step): try box.encode(step, forKey: .beatsPerBarBy)
        case .firstOne(let beat): try box.encode(beat, forKey: .firstOne)
        case .firstOneBy(let step): try box.encode(step, forKey: .firstOneBy)
        case .simplify(let value): try box.encode(value, forKey: .simplify)
        case .repeats(let value): try box.encode(value, forKey: .repeats)
        case .dividedIn(let parts): try box.encode(parts, forKey: .dividedIn)
        case .detected: try box.encode(true, forKey: .detected)
        }
    }
}
