import SticklerCore
import SwiftUI

/// The two sides of a song (SPEC.md, module `piano-app`, design screen M14): the switch in the
/// toolbar and the View menu's items, Drums (⌘1) and Piano (⌘2).
enum Sides {
    struct Item: Identifiable {
        let side: Instrument
        /// The side's name, a key of the String Catalog.
        let title: String
        /// Pressed with ⌘.
        let key: Character

        var id: Instrument { side }
    }

    static let items = [
        Item(side: .drums, title: "Drums", key: "1"), Item(side: .piano, title: "Piano", key: "2")
    ]
}

/// The switch "Drums, Piano" in the middle of the toolbar. The core's next state moves it; the
/// spinner beside "Piano" turns while the piano is written or its models are downloaded.
struct SideSwitch: View {
    let model: AppModel

    var body: some View {
        HStack(spacing: 6) {
            Picker(
                "Instrument",
                selection: Binding(get: { model.side }, set: { model.show($0) })
            ) {
                ForEach(Sides.items) { item in
                    Text(LocalizedStringKey(item.title))
                        .help(Text(verbatim: "\(localized(item.title)) (⌘\(item.key))"))
                        .tag(item.side)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
            if model.writingPiano {
                ProgressView()
                    .controlSize(.small)
                    .accessibilityLabel(Text("Being written"))
                    .padding(.trailing, 6)
            }
        }
    }
}

/// View › Drums and Piano, the shown one with a checkmark.
struct SideItems: View {
    let model: AppModel

    var body: some View {
        ForEach(Sides.items) { item in
            Toggle(
                LocalizedStringKey(item.title),
                isOn: Binding(
                    get: { model.showsSwitch && model.side == item.side },
                    set: { _ in model.show(item.side) })
            )
            .keyboardShortcut(KeyEquivalent(item.key))
            .disabled(!model.showsSwitch)
        }
    }
}

/// A page in place of the piano's sheet (M16): the song still plays, so the page stays clear of
/// the controls, centred above them, and scrolls in a window too low for it.
struct PageOverSong<Content: View>: View {
    let model: AppModel
    @ViewBuilder let content: Content

    var body: some View {
        // at least as high as the room there is, which centres it: with the scroll view's own
        // anchor for that, macOS drew the toolbar's line above the page's first words
        GeometryReader { room in
            ScrollView {
                content
                    .frame(maxWidth: .infinity, minHeight: room.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .padding(.bottom, model.playback.canPlay ? Playbar.room : 0)
    }
}
