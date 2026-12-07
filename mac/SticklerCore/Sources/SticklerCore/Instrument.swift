/// A side of a song (SPEC.md, module `piano-app`): its drums, which every song opens with, or
/// its piano.
public enum Instrument: String, Codable, Sendable, CaseIterable {
    case drums, piano
}

/// The song under a page or a sheet of its piano (`open_song`): what the window's title and the
/// playback controls need of it.
public struct OpenSong: Codable, Equatable, Sendable {
    public var title: String
    public var subtitle: String
    public var seconds: Double

    public init(title: String, subtitle: String, seconds: Double) {
        self.title = title
        self.subtitle = subtitle
        self.seconds = seconds
    }
}

// The two sides in the window (design screens M14 to M18): what the views ask.

extension AppModel {
    /// The result in the window: the shown one, or the drums' under the sheets that ask for the
    /// piano's models (M15) or say that their download failed. Nil on any other page.
    public var result: SongResult? {
        guard phase == .running else { return nil }
        switch state.screen {
        case .result(let result): return result
        case .consent, .setupFailed: return state.openSong == nil ? nil : drums
        default: return nil
        }
    }

    /// The side the window shows; the drums under the piano's sheets.
    public var side: Instrument {
        switch state.screen {
        case .consent, .setupFailed: .drums
        default: state.instrument
        }
    }

    /// The switch "Drums, Piano" is in the toolbar: with a result, and on the pages in place of
    /// the piano's sheet.
    public var showsSwitch: Bool { phase == .running && state.can.showInstrument }

    /// The piano is being written or its models downloaded: a spinner beside "Piano".
    public var writingPiano: Bool {
        guard phase == .running else { return false }
        switch state.screen {
        case .result(let result): return result.writing == .piano
        case .analysing, .settingUp: return state.openSong != nil
        default: return false
        }
    }

    /// "Write the Piano" on the page "No Drums Found" (M18): until it is written or being
    /// written.
    public var offersPiano: Bool {
        guard let result, result.empty?.reason == "no_drums" else { return false }
        return showsSwitch && !writingPiano && result.song != pianoOf
    }
}
