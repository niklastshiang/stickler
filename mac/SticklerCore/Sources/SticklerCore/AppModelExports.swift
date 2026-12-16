import Foundation

/// The exports, one command each; what they cost is asked before (`trackCost`).
extension AppModel {
    public func exportMusicXML(to path: String) { send(.exportMusicXML(dest: path)) }

    /// The shown side's track (`.track`) or the song without that instrument (`.without`).
    public func exportTrack(to path: String, purpose: Exporting.Purpose) {
        send(.exportTrack(dest: path, purpose: purpose))
    }
}
