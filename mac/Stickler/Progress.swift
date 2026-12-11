import SticklerCore
import SwiftUI

/// What stands over the steps, as keys of the String Catalog: the drums' (M5) or the piano's
/// (M16), which says that the drums stay in reach.
struct StepsWords: Equatable {
    let title: String
    let text: String?

    static func analysing(_ side: Instrument) -> StepsWords {
        side == .piano
            ? StepsWords(
                title: "Writing the Piano Part",
                text: "You can go on with the drums. Stickler tells you when the piano is ready.")
            : StepsWords(title: "Writing the Drum Part", text: "Takes about 15 seconds")
    }

    static let pianoDownload = StepsWords(
        title: "Downloading the Models",
        text: "You can go on with the drums. If this is interrupted, Stickler picks up where it "
            + "stopped the next time you switch to the piano.")

    /// The title follows what the export is for; a line from before release 18 has no purpose.
    static func exporting(_ side: Instrument, _ purpose: Exporting.Purpose?) -> StepsWords {
        let piano = side == .piano
        switch purpose ?? .track {
        case .track:
            return StepsWords(
                title: piano ? "Saving the Piano Track" : "Saving the Drum Track", text: nil)
        case .without:
            return StepsWords(
                title: piano ? "Saving the Song without Piano" : "Saving the Song without Drums",
                text: nil)
        case .play:
            return StepsWords(
                title: piano
                    ? "Preparing the Song without Piano" : "Preparing the Song without Drums",
                text: nil)
        }
    }
}

/// Design screens M5 and M16: what runs, step by step, with Cancel (an analysis, a download, a
/// drum or piano track).
struct StepsPage: View {
    let title: LocalizedStringKey
    let subtitle: LocalizedStringKey?
    let steps: [Step]
    let canCancel: Bool
    let cancel: () -> Void

    var body: some View {
        VStack(spacing: 24) {
            VStack(spacing: 6) {
                Text(title)
                    .font(.title2.bold())
                if let subtitle {
                    Text(subtitle)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 460)
                }
            }
            GroupBox {
                VStack(spacing: 0) {
                    ForEach(Array(steps.enumerated()), id: \.element.id) { index, step in
                        if index > 0 {
                            Divider()
                        }
                        StepRow(step: step)
                    }
                }
            }
            .frame(maxWidth: 460)
            Button("Cancel", action: cancel)
                .controlSize(.large)
                .keyboardShortcut(.cancelAction)
                .disabled(!canCancel)
        }
        .padding(32)
    }
}

struct StepRow: View {
    let step: Step

    var body: some View {
        HStack(spacing: 12) {
            mark
                .frame(width: 20)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: step.label)
                if !step.detail.isEmpty {
                    Text(verbatim: step.detail)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                if step.state == .running, let progress = step.progress {
                    ProgressView(value: progress)
                        .progressViewStyle(.linear)
                }
            }
            Spacer()
            Text(status)
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.vertical, 8)
        .opacity(step.state == .waiting ? 0.6 : 1)
    }

    @ViewBuilder private var mark: some View {
        switch step.state {
        case .done:
            Image(systemName: "checkmark.circle.fill")
                .foregroundStyle(.green)
        case .running:
            ProgressView()
                .controlSize(.small)
        case .waiting:
            Image(systemName: "circle.dotted")
                .foregroundStyle(.tertiary)
        }
    }

    private var status: LocalizedStringKey {
        switch step.state {
        case .done: "Done"
        case .running: "Running"
        case .waiting: "Waiting"
        }
    }
}

/// A song that went wrong: what happened, its technical details, and the way on.
struct FailurePage: View {
    let model: AppModel
    let failure: Failure

    var body: some View {
        TroublePage(
            title: Text(verbatim: failure.title),
            description: Text(verbatim: failure.description),
            details: failure.details
        ) {
            Button("Open Another Song…") { Panels.openSong(model) }
                .controlSize(.large)
                .disabled(!model.state.can.open)
            if model.state.can.retry {
                Button("Try Again") { model.retry() }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
            }
        }
    }
}

/// Design screen M12: a sheet without notes says why in its place (SPEC.md "Say why a sheet is
/// empty"), with the core's texts; the song still plays under it. Centred above the controls.
/// A song without drums offers its piano (M18).
struct EmptySheetPage: View {
    let model: AppModel
    let empty: EmptySheet

    var body: some View {
        ContentUnavailableView {
            Label {
                Text(verbatim: empty.title)
            } icon: {
                Image(systemName: "music.note")
            }
        } description: {
            Text(verbatim: empty.description)
        } actions: {
            HStack(spacing: 12) {
                Button("Open Another Song…") { Panels.openSong(model) }
                    .controlSize(.large)
                    .disabled(!model.state.can.open)
                if model.offersPiano {
                    Button("Write the Piano") { model.show(.piano) }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.large)
                }
            }
        }
        .padding(.bottom, model.playback.canPlay ? Playbar.room : 0)
    }
}

/// The core has ended: the window says so and starts a new one on request.
struct StoppedPage: View {
    let model: AppModel
    let end: CoreEnd

    var body: some View {
        TroublePage(
            title: Text("Stickler Stopped Unexpectedly"),
            description: Text(
                LocalizedStringKey(
                    "The part of Stickler that listens to the songs has ended. A song it was "
                        + "writing has to be opened again; finished ones are kept.")),
            details: end.technicalDetails,
            unfolded: end.neverStarted  // what is missing is the page's message then
        ) {
            Button("Start Again") { model.startAgain() }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
        }
    }
}

/// A warning with a title, a line, "Technical Details" to unfold, and buttons.
struct TroublePage<Actions: View>: View {
    let title: Text
    let description: Text
    let details: String
    /// Whether the details start unfolded.
    var unfolded = false
    @ViewBuilder let actions: () -> Actions
    /// The reader's own folding, once they used it.
    @State private var folding: Bool?

    private var showsDetails: Binding<Bool> {
        // read here, in the page's own drawing, so the page is drawn anew when it changes;
        // the closures hold a Bool and the state's binding, not the view
        let shown = folding ?? unfolded
        let chosen = $folding
        return Binding(get: { shown }, set: { chosen.wrappedValue = $0 })
    }

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "exclamationmark.triangle")
                .font(.system(size: 44))
                .foregroundStyle(.secondary)
            title
                .font(.title2.bold())
            description
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            DisclosureGroup("Technical Details", isExpanded: showsDetails) {
                ScrollView {
                    Text(verbatim: details)
                        .font(.system(.caption, design: .monospaced))
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxHeight: 160)
            }
            .frame(maxWidth: 520)
            HStack(spacing: 12, content: actions)
        }
        .padding(32)
        .frame(maxWidth: 600)
    }
}
