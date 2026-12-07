import Foundation

/// Why the player paused by itself.
public enum PlayerPause: Sendable {
    /// The song played to its end.
    case ended
    /// The sound output changed (headphones unplugged, another device): paused, not lost.
    case interrupted
}

/// What the player cannot do; its message is shown as the window's notice.
public enum PlayerError: Error, Equatable {
    /// The system cannot read the file's format: the core decodes a copy of a song
    /// (`playable`); the message is shown when the copy cannot be read either.
    case unreadable(message: String)
    /// Anything else (no sound device, a broken file), said in words for the reader.
    case failed(message: String)
}

/// What plays the sound (the app's AVAudioEngine, `ui/player.py` in GTK; a fake in tests):
/// the song and the clicks together on one clock.
@MainActor
public protocol Playing: AnyObject {
    /// Loads the song and, when there is one, the clicks; stopped at 0. Throws `PlayerError`.
    func load(song: URL, clicks: URL?) throws
    func play() throws
    func pause()
    func seek(to seconds: Double)
    /// Where it is now, in seconds of the song.
    var position: Double { get }
    func setGains(_ gains: Gains)
    /// Lets go of everything: nothing plays or holds the sound device any more.
    func stop()
    /// Told when it paused by itself.
    var paused: (@MainActor (PlayerPause) -> Void)? { get set }
}
