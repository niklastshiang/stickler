import Foundation

/// What the playback asks the core: where a click or an arrow goes, and how loud each source
/// plays.
extension PlaybackModel {
    func step(by count: Int) {
        guard canStep else { return }
        ask { .step(from: $0, count: count) }
    }

    /// Asks the core where to go from the position and goes there, unless the song changed
    /// meanwhile or a page without bars is shown (the core then refuses, which is not told). The
    /// questions go out one after another, each from where the one before
    /// went, so two quick presses of → go two bars on.
    func ask(_ question: @escaping @MainActor (Double) -> Command) {
        guard let core, let asked = song else { return }
        let before = moves
        moves = Task {
            await before?.value
            guard asked == song, canStep else { return }
            do {
                let reply = try await core.send(question(now)).payload(Seconds.self)
                guard asked == song, let seconds = reply.seconds else { return }
                seek(to: seconds)
            } catch {
                guard canStep else { return }
                refused(error)
            }
        }
    }

    /// Remembers the volumes given and plays at the gains the core answers. The commands go
    /// out one after another in the reader's order, so the core keeps the newest slider value;
    /// an answer that a newer change overtook is dropped.
    @discardableResult
    func changeVolumes(song: Double?, hits: Double?) -> Task<Void, Never> {
        volumeRequest += 1
        let mine = volumeRequest
        let before = volumes
        let next = Task {
            await before?.value
            await applyVolumes(song: song, hits: hits, request: mine)
        }
        volumes = next
        return next
    }

    private func applyVolumes(song: Double?, hits: Double?, request mine: Int) async {
        guard let core else { return }
        do {
            let reply = try await core.send(.volumes(hear: hear, song: song, hits: hits))
                .payload(Gains.self)
            guard mine == volumeRequest, core === self.core else { return }
            gains = reply
            if loaded {
                player?.setGains(reply)
            }
        } catch {
            refused(error)
        }
    }

    func refused(_ error: any Error) {
        if case CoreClientError.refused(let reason) = error {
            tell(Notice(text: reason.message, opens: nil))
        }
    }

    func failed(_ error: any Error) {
        switch error {
        case PlayerError.failed(let message), PlayerError.unreadable(let message):
            tell(Notice(text: message, opens: nil))
        default:
            refused(error)
        }
    }
}
