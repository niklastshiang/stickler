import Foundation

/// Which file the player gets (SPEC.md, module `same-audio`, decision 5): the core's answer to
/// `playable` as is, and the load that uses it.
extension PlaybackModel {
    /// Loads the song, or the core's copy when the system cannot read it; false when neither
    /// plays (the reader is told why).
    func load(_ song: String, into player: any Playing) async -> Bool {
        var held: URL
        do {
            guard let sound = try await soundFile(of: song) else { return false }  // moved on
            held = sound
        } catch {
            failed(error)  // the copy cannot be made: never the song itself, which would be off
            return false
        }
        do {
            try player.load(song: withoutFile ?? held, clicks: notes)
        } catch where withoutFile != nil {
            giveUpWithout(error)  // the song plays as it was
            return await load(song, into: player)
        } catch PlayerError.unreadable {
            guard let core else { return false }
            do {
                let copy = try await core.send(.playable(asIs: false)).payload(Playable.self)
                guard song == self.song else { return false }
                held = URL(fileURLWithPath: copy.path)
                sound = held
                try player.load(song: withoutFile ?? held, clicks: notes)  // the other side's
            } catch {
                failed(error)
                return false
            }
        } catch {
            failed(error)
            return false
        }
        loaded = true
        file = held
        if let gains {
            player.setGains(gains)
        }
        return true
    }

    /// The file to play for `song`, as the core says (SPEC.md, module `same-audio`, decision 5):
    /// an MP3's decoded copy, any other format's own file. Asked once for a song, as soon as it
    /// is shown, so the first play seldom waits; nil when the song or the core changed
    /// meanwhile. Throws what the core refuses (a copy that cannot be made).
    func soundFile(of song: String) async throws -> URL? {
        if let preparing {
            await preparing.value
        }
        guard song == self.song, let core else { return nil }
        if let sound {
            return sound
        }
        let reply = try await core.send(.playable(asIs: true)).payload(Playable.self)
        guard core === self.core, song == self.song else { return nil }
        let made = URL(fileURLWithPath: reply.path)
        sound = made
        return made
    }

    /// Asks for the song's file at once, quietly: a refusal is told at the first play, which
    /// asks again.
    func prepare() {
        guard player != nil, let core, let song else { return }
        preparing = Task { [weak self] in
            let reply = try? await core.send(.playable(asIs: true)).payload(Playable.self)
            guard let self, let reply, core === self.core, song == self.song else { return }
            self.sound = URL(fileURLWithPath: reply.path)
            self.preparing = nil
        }
    }
}
