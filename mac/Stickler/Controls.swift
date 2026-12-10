import AppKit
import SticklerCore
import SwiftUI

/// The Controls menu between View and Window (SPEC.md "Mac playback", scope 6; named as in
/// Apple's Music): Play or Pause (Space), Previous Bar (←), Next Bar (→), Go to the Start
/// (⌥←, as in QuickTime Player; Home too, as on Linux), then Song, Hits and Both with a
/// checkmark. Each item only tells the playback model; it decides.
@MainActor
enum ControlsMenu {
    struct Item: Identifiable {
        /// The item's text, a key of the String Catalog.
        let title: String
        let key: KeyEquivalent
        let modifiers: EventModifiers
        /// Steps through the bars, which a sheet without notes does not have.
        var steps = false
        let act: @MainActor (PlaybackModel) -> Void

        var id: String { title }
    }

    /// The first item says what Space does now.
    static func playTitle(_ playback: PlaybackModel) -> String {
        playback.playing ? "Pause" : "Play"
    }

    static func items(_ playback: PlaybackModel) -> [Item] {
        [
            Item(title: playTitle(playback), key: .space, modifiers: []) { $0.toggle() },
            Item(title: "Previous Bar", key: .leftArrow, modifiers: [], steps: true) {
                $0.previousBar()
            },
            Item(title: "Next Bar", key: .rightArrow, modifiers: [], steps: true) {
                $0.nextBar()
            },
            Item(title: "Go to the Start", key: .leftArrow, modifiers: .option) {
                $0.goToStart()
            }
        ]
    }

    /// What to hear, in the menu's order, with each one's text: the drums' hits, the piano's
    /// notes.
    static func hearing(_ playback: PlaybackModel) -> [(hear: Hear, title: String)] {
        [(.song, "Song"), (.hits, playback.side == .piano ? "Notes" : "Hits"), (.both, "Both")]
    }

    /// Only the song can be heard while the piano is written, and when none was found.
    static func enabled(_ hear: Hear, _ playback: PlaybackModel) -> Bool {
        hear == .song || playback.hasNotes
    }

    /// The item "Without Drums" / "Without Piano" and the switch beside the choices: only a
    /// shown result that plays, and not while only the hits are heard.
    static func withoutEnabled(_ model: AppModel) -> Bool {
        enabled(model) && model.playback.canWithout
    }

    /// What the volume's second slider sets.
    static func volumeTitle(_ playback: PlaybackModel) -> String {
        playback.side == .piano ? "Detected notes" : "Detected hits"
    }

    /// Only a shown result plays.
    static func enabled(_ model: AppModel) -> Bool {
        model.phase == .running && model.playback.canPlay
    }

    /// An item works with a result that plays; Previous Bar and Next Bar need its bars too.
    static func enabled(_ item: Item, _ model: AppModel) -> Bool {
        enabled(model) && (!item.steps || model.playback.canStep)
    }

    /// The Home key (key code 115) without modifiers goes to the start, as on Linux: a menu
    /// item has one key, and ⌥← is the Mac's.
    static let homeKey: UInt16 = 115

    /// Whether a key press is Home for the playback: Home alone, in the app's own window
    /// (not a panel's text field), while a result plays or can play.
    static func goesToStart(
        keyCode: UInt16, modifiers: NSEvent.ModifierFlags, inMainWindow: Bool, canPlay: Bool
    ) -> Bool {
        let held = modifiers.intersection([.command, .option, .control, .shift])
        return keyCode == homeKey && held.isEmpty && inMainWindow && canPlay
    }
}

/// The Controls menu, drawn from `ControlsMenu`.
struct ControlsItems: View {
    let model: AppModel

    var body: some View {
        let enabled = ControlsMenu.enabled(model)
        ForEach(ControlsMenu.items(model.playback)) { item in
            Button(LocalizedStringKey(item.title)) { item.act(model.playback) }
                .keyboardShortcut(item.key, modifiers: item.modifiers)
                .disabled(!ControlsMenu.enabled(item, model))
        }
        Divider()
        HearPicker(playback: model.playback)
            .pickerStyle(.inline)
            .labelsHidden()
            .disabled(!enabled)
        Divider()
        Toggle(LocalizedStringKey(model.playback.withoutTitle), isOn: Without.binding(model))
            .disabled(!ControlsMenu.withoutEnabled(model))
    }
}

/// Song · Hits · Both (the piano's: Song · Notes · Both), in the menu and in the controls.
struct HearPicker: View {
    let playback: PlaybackModel

    var body: some View {
        Picker(
            "What to Hear",
            selection: Binding(get: { playback.hear }, set: { playback.setHear($0) })
        ) {
            ForEach(ControlsMenu.hearing(playback), id: \.hear) { choice in
                Text(LocalizedStringKey(choice.title))
                    .tag(choice.hear)
                    .selectionDisabled(!ControlsMenu.enabled(choice.hear, playback))
            }
        }
    }
}
