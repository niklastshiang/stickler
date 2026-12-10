import Foundation

/// Playing the song without its instrument (SPEC.md "Play without your instrument", decisions 1
/// and 8 to 11): the switch beside Song · Hits · Both. The core makes the file; this model swaps
/// the song's source to it, where the song was, and back. The clicks stay as they are.
extension PlaybackModel {
    /// The switch's text follows the side shown.
    public var withoutTitle: String { side == .piano ? "Without Piano" : "Without Drums" }

    /// The switch and the Controls menu's item work: with a result whose instrument is not
    /// being written, and not while only the hits are heard (the switch keeps its state then).
    public var canWithout: Bool { canPlay && withoutPossible && hear != .hits }

    /// The reader turned it on (after the cost question, if there was one): the song plays
    /// without the shown instrument as soon as the core has made it. A core that refuses turns
    /// it off again, with its reason as the notice.
    public func playWithout() {
        guard canWithout, !withoutOn, let core, let asked = song else { return }
        withoutOn = true
        Task {
            do {
                _ = try await core.send(.playWithout)
            } catch {
                guard asked == song, core === self.core else { return }
                giveUpWithout(error)
            }
        }
    }

    /// The reader turned it off: the whole song, from where it is.
    public func playWhole() {
        guard withoutOn else { return }
        withoutOn = false
        guard withoutFile != nil else { return }  // still being made: nothing was swapped
        withoutFile = nil
        loadAgain()
    }

    /// The core made the song without an instrument: played only while that song and that side
    /// are shown and the reader still wants it.
    func withoutReady(_ ready: WithoutReady) {
        guard withoutOn, ready.song == song, ready.instrument == side else { return }
        withoutFile = URL(fileURLWithPath: ready.path)
        loadAgain()
    }

    /// A notice while the song is being made and nothing came: it could not be made (a failure
    /// without steps is only a notice), so the switch goes off.
    func noticeCame() {
        if withoutOn, withoutFile == nil {
            withoutOn = false
        }
    }

    /// Back to the whole song, saying why when there is a reason.
    func giveUpWithout(_ error: any Error) {
        withoutOn = false
        withoutFile = nil
        failed(error)
    }
}
