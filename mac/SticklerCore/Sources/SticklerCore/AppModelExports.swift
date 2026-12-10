import Foundation

/// The exports, one command each, and the cost asked before the song without an instrument
/// (release 18) is made.
extension AppModel {
    public func exportMusicXML(to path: String) { send(.exportMusicXML(dest: path)) }
    public func exportDrumTrack(to path: String) { send(.exportDrumTrack(dest: path)) }
    public func exportPianoTrack(to path: String) { send(.exportPianoTrack(dest: path)) }
    /// The song without the shown instrument, saved.
    public func exportSongWithout(to path: String) { send(.exportSongWithout(dest: path)) }

    /// What making the song without the shown instrument costs: to play it, or (`saving`) to save
    /// it; no minutes when it is there already.
    public func songWithoutCost(saving: Bool) async -> TrackCost? {
        await ask(.songWithoutCost(saving: saving), TrackCost.self)
    }
}
