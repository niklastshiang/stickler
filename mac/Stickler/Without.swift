import SticklerCore
import SwiftUI

/// Playing the song without its instrument (SPEC.md "Play without your instrument", decisions
/// 1 and 8 to 11; design screens M19 and M20): what the switch beside Song · Hits · Both and the
/// Controls menu's item do. The playback model knows when it works and swaps the song's file;
/// this asks the cost first and the reader's go-ahead when a separation has to run.
@MainActor
enum Without {
    /// The heading of the question before the first separation (M20).
    static func question(_ side: Instrument) -> String {
        side == .piano ? "Play Without the Piano?" : "Play Without the Drums?"
    }

    /// The button that starts the separation.
    static func action(_ side: Instrument) -> String {
        side == .piano ? "Separate the Piano" : "Separate the Drums"
    }

    /// What the switch says to VoiceOver and as a tooltip.
    static func hint(_ side: Instrument) -> String {
        side == .piano ? "Play the song without its piano" : "Play the song without its drums"
    }

    /// The switch or the menu item was chosen. Off is at once; on asks what it costs: nothing
    /// to say when the file or the stem is there, otherwise the question M20 with the cost text
    /// (the core's, which says what follows). The switch turns on when the separation starts.
    static func choose(_ wanted: Bool, _ model: AppModel) async {
        guard wanted else {
            model.playback.playWhole()
            return
        }
        let side = model.side
        guard model.playback.canWithout, !model.playback.withoutOn,
            let cost = await model.songWithoutCost(saving: false)
        else { return }
        if cost.minutes > 0,
            !Ask.reader.separation(
                localized(question(side)), cost: cost.text, action: localized(action(side))) {
            return
        }
        // the reader may have moved on while the alert was up: the model asks again
        guard model.side == side else { return }
        model.playback.playWithout()
    }

    /// The switch as a binding: reading shows the wish, setting runs `choose`.
    static func binding(_ model: AppModel) -> Binding<Bool> {
        Binding(
            get: { model.playback.withoutOn },
            set: { wanted in Task { await Without.choose(wanted, model) } })
    }
}
