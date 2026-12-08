import SticklerCore
import SwiftUI

/// Design screen M4: drop or open a song, and the recent songs.
struct EmptyWindowView: View {
    let model: AppModel

    var body: some View {
        // ten recent songs are taller than a window of the least height (480): then the page
        // scrolls, as Windows' W4 does; when it fits it stays centred (2026-12-03: the note
        // at the top and the last songs were cut off, and nothing scrolled)
        ViewThatFits(in: .vertical) {
            content
            ScrollView {
                content
                    .frame(maxWidth: .infinity)
            }
        }
    }

    private var content: some View {
        VStack(spacing: 28) {
            ContentUnavailableView {
                Label("Drop a Song Here", systemImage: "music.note")
            } description: {
                Text(
                    LocalizedStringKey(
                        "Stickler listens to a song and writes its drums as sheet music, and "
                            + "its piano if you like. MP3, M4A, FLAC, WAV or OGG; the drums take "
                            + "about 15 seconds."))
            } actions: {
                Button("Open a Song…") { Panels.openSong(model) }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .disabled(!model.state.can.open)
            }
            .fixedSize(horizontal: false, vertical: true)
            if !model.recent.isEmpty {
                RecentSongs(model: model)
                    .frame(maxWidth: 520)
            }
        }
        .padding(32)
    }
}

/// The recent songs: a click opens one; a song whose file is gone can only be removed.
struct RecentSongs: View {
    let model: AppModel

    var body: some View {
        GroupBox {
            VStack(spacing: 0) {
                ForEach(Array(model.recent.enumerated()), id: \.element.path) { index, row in
                    if index > 0 {
                        Divider()
                    }
                    RecentRowView(model: model, row: row)
                }
            }
        } label: {
            Text("Recent")
                .font(.headline)
        }
    }
}

struct RecentRowView: View {
    let model: AppModel
    let row: RecentRow

    var body: some View {
        if row.missing {
            content
        } else {
            // a button, not a tap gesture: VoiceOver names and presses it, the keyboard
            // reaches it (2026-12-03: the rows were bare texts in the accessibility tree)
            Button {
                model.open(row.path)
            } label: {
                content
            }
            .buttonStyle(.plain)
            .disabled(!model.state.can.open)
        }
    }

    private var content: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: row.title)
                Text(verbatim: row.detail)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            if row.missing {
                Button {
                    model.forget(row.path)
                } label: {
                    Image(systemName: "trash")
                }
                .buttonStyle(.borderless)
                .help(Text("Remove from the List"))
                .accessibilityLabel(Text("Remove from the List"))  // not the icon's "Trash"
            } else {
                Image(systemName: "chevron.forward")
                    .foregroundStyle(.tertiary)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, 6)
        .contentShape(Rectangle())
        .opacity(row.missing ? 0.5 : 1)
    }
}
