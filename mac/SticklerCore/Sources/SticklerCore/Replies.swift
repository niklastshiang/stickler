import Foundation

/// The fields of the replies that carry more than `ok` (`Reply.payload(_:)`).

/// A written bar's rectangle on a page, in page pixels (a click on it jumps there).
public struct BarBox: Decodable, Equatable, Sendable {
    public var bar: Int
    public var x: Double
    public var y: Double
    public var width: Double
    public var height: Double

    public init(bar: Int, x: Double, y: Double, width: Double, height: Double) {
        self.bar = bar
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }
}

/// One engraved page: its SVG, its size and its bars.
public struct Page: Decodable, Equatable, Sendable {
    public var svg: String
    public var width: Double
    public var height: Double
    public var bars: [BarBox]
}

/// `pages`: the sheet music at a width and note size.
public struct Pages: Decodable, Equatable, Sendable {
    public var zoom: Double
    public var pages: [Page]
}

/// `a4_pages`: the pages of the PDF and its title.
public struct A4Pages: Decodable, Equatable, Sendable {
    public var title: String
    public var pages: [Page]
}

/// `track_cost`: what the shown side's file costs, said before it starts, with the heading of the
/// question and the button that goes on. The piano's is usually 0 minutes: the analysis
/// separated it already; so is the song without an instrument once it was made (`text` is then
/// empty). The question is asked only when `minutes` is more than 0.
public struct TrackCost: Decodable, Equatable, Sendable {
    public var minutes: Int
    public var text: String
    public var download: Bool
    public var question: String
    public var action: String
}

/// `file_names`: what the save panels propose for the shown side's song.
public struct FileNames: Decodable, Equatable, Sendable {
    public var musicxml: String
    public var pdf: String
    public var track: String
    public var without: String
}

/// `backup_name`: what the save panel proposes for a backup.
public struct BackupName: Decodable, Equatable, Sendable {
    public var name: String
}

/// `settings`: the stored settings, the note size as the menu shows it.
public struct Settings: Decodable, Equatable, Sendable {
    public var zoom: Double
    public var songVolume: Double
    public var hitsVolume: Double
    public var checkUpdates: Bool
    /// How drums are written: "compact" or "gould".
    public var notationStyle: String
    /// Whether uncertain notes are drawn paler.
    public var uncertainNotes: Bool
    public var percent: String
}

/// `check_update`: whether the core asks GitHub (`false` for the check at start while that is
/// off); the result follows as the `update` event.
public struct Checking: Decodable, Equatable, Sendable {
    public var checking: Bool
}

/// `set_check_updates`: the remembered state of "Check at every start".
public struct CheckUpdatesSetting: Decodable, Equatable, Sendable {
    public var checkUpdates: Bool
}

/// `set_notation_style`: the style now stored (the old one when it could not be saved).
public struct NotationStyleSetting: Decodable, Equatable, Sendable {
    public var notationStyle: String
}

/// `set_whats_new`: the value now stored (the old one when it could not be saved).
public struct WhatsNewSetting: Decodable, Equatable, Sendable {
    public var whatsNew: Bool
}

/// `set_uncertain_notes`: the value now stored (the old one when it could not be saved).
public struct UncertainNotesSetting: Decodable, Equatable, Sendable {
    public var uncertainNotes: Bool
}

/// A release number as the core sends it (`docs/bridge.md`): a JSON number, or text when it has
/// a minor part (as a number 22.10 would be 22.1).
public struct ReleaseNumber: Decodable, Hashable, Sendable, ExpressibleByIntegerLiteral {
    public var text: String

    public init(_ text: String) {
        self.text = text
    }

    public init(integerLiteral value: Int) {
        text = String(value)
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let number = try? container.decode(Int.self) {
            text = String(number)
        } else {
            text = try container.decode(String.self)
        }
    }
}

/// The result of a check (the `update` event): `status` is `newer`, `current` or `failed`;
/// `heading`, `body` and `notice` are translated by the core and shown as they are.
public struct UpdateResult: Decodable, Equatable, Sendable {
    public var status: String
    public var current: ReleaseNumber
    public var url: String
    public var heading: String
    public var body: String
    public var notice: String
    public var show: Bool

    public init(
        status: String, current: ReleaseNumber, url: String, heading: String, body: String,
        notice: String, show: Bool
    ) {
        self.status = status
        self.current = current
        self.url = url
        self.heading = heading
        self.body = body
        self.notice = notice
        self.show = show
    }
}

/// `set_zoom`, `zoom_in`, `zoom_out`, `actual_size`: the new note size.
public struct Zoom: Decodable, Equatable, Sendable {
    public var zoom: Double
    public var percent: String
}

/// `removal_sizes`: what "Remove Downloaded Models…" frees, and the dialog's text for both.
public struct RemovalSizes: Decodable, Equatable, Sendable {
    public var modelsText: String
    public var everythingText: String

    public init(modelsText: String, everythingText: String) {
        self.modelsText = modelsText
        self.everythingText = everythingText
    }
}

/// `uninstall_sizes`: what "Uninstall Stickler…" frees, and the dialog's text for both.
public struct UninstallSizes: Decodable, Equatable, Sendable {
    public var keepText: String
    public var everythingText: String

    public init(keepText: String, everythingText: String) {
        self.keepText = keepText
        self.everythingText = everythingText
    }
}

/// `jump`, `step`: the time to go to; nil when the song never plays the bar.
public struct Seconds: Decodable, Equatable, Sendable {
    public var seconds: Double?

    public init(seconds: Double?) {
        self.seconds = seconds
    }
}

/// `volumes`: the gains to play the song and the clicks with, 0 to 1.
public struct Gains: Decodable, Equatable, Sendable {
    public var song: Double
    public var hits: Double

    public init(song: Double, hits: Double) {
        self.song = song
        self.hits = hits
    }
}

/// `playable`: a copy of the song the player can read.
public struct Playable: Decodable, Equatable, Sendable {
    public var path: String
}

/// A reply that carries nothing but its `ok` (`uninstall`).
public struct Done: Decodable, Equatable, Sendable {}

/// `backup_summary`: the restore's question.
public struct BackupSummary: Decodable, Equatable, Sendable {
    public var text: String
}
