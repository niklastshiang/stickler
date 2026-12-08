import AppKit
import SticklerCore
import SwiftUI

/// A text of the String Catalog (from po/) with its placeholders filled: `%1$@` with a string,
/// `%1$lld` with a count (the catalog picks the plural form for the reader's language).
func localized(_ key: String, _ arguments: any CVarArg...) -> String {
    let format = Bundle.main.localizedString(forKey: key, value: key, table: nil)
    return String(format: format, locale: Locale.current, arguments: arguments)
}

/// The first start's sheets over the empty window (design screens M1–M3) and the piano's over
/// the drums (M15), as the core's state says; only the core's next state closes them.
enum SetupSheet: String, Identifiable {
    case consent, download, failed

    /// One identity for all three, so the sheet stays up from consent to download to a
    /// failure instead of closing and opening again; its content follows the state.
    var id: String { "setup" }

    /// The piano's download is a page of the window: the drums stay in reach meanwhile.
    init?(_ state: AppState) {
        switch state.screen {
        case .consent: self = .consent
        case .settingUp where state.openSong == nil: self = .download
        case .setupFailed: self = .failed
        default: return nil
        }
    }
}

struct SetupSheetView: View {
    let model: AppModel

    var body: some View {
        Group {
            switch model.state.screen {
            case .consent(let consent):
                ConsentSheet(
                    model: model, consent: consent, instrument: model.state.instrument)
            case .settingUp(let settingUp):
                StepsPage(
                    title: "Downloading the Models",
                    subtitle: LocalizedStringKey(
                        "If this is interrupted, Stickler picks up where it stopped the next "
                            + "time you open it."),
                    steps: settingUp.steps, canCancel: model.state.can.cancel,
                    cancel: model.cancel)
            case .setupFailed(let failed):
                SetupFailedSheet(model: model, failed: failed)
            default:
                EmptyView()
            }
        }
        .frame(width: 560)
        .interactiveDismissDisabled()
    }
}

/// The consent's own words: the first start's welcome (M1), or what the piano needs and how
/// long it takes (M15).
struct ConsentWords: Equatable {
    let title: String
    let intro: String
    let note: String?

    init(_ instrument: Instrument, models count: Int) {
        guard instrument == .piano else {
            title = localized("Welcome to Stickler")
            intro = localized(
                "To hear the drums, Stickler needs %1$lld trained models. They are downloaded "
                    + "once; after that, everything runs on this computer, offline.",
                count)
            note = nil
            return
        }
        title = localized(
            count == 1 ? "The Piano Needs One More Model" : "The Piano Needs Two More Models")
        intro = localized(
            count == 1
                ? "To write the piano part, Stickler needs one more trained model. It is "
                    + "downloaded once; after that, everything runs on this computer, offline."
                : "To write the piano part, Stickler needs two more trained models. They are "
                    + "downloaded once; after that, everything runs on this computer, offline.")
        note = localized(
            "Writing the piano takes longer than the drums: about 10 minutes for a song of "
                + "4 minutes, more on a slower computer.")
    }
}

/// M1 and M15: what is downloaded, what each model does, its licence and size; "Not Now" and
/// the download. The box for updates belongs to the first start only.
struct ConsentSheet: View {
    let model: AppModel
    let consent: Consent
    let instrument: Instrument
    @State private var checksUpdates: Bool

    init(model: AppModel, consent: Consent, instrument: Instrument) {
        self.model = model
        self.consent = consent
        self.instrument = instrument
        _checksUpdates = State(initialValue: consent.checkUpdates)  // the core's starting value
    }

    /// What the box says; the piano's consent has none, and the setting stays as it is.
    private var box: Bool? { instrument == .piano ? nil : checksUpdates }

    var body: some View {
        let words = ConsentWords(instrument, models: consent.models.count)
        VStack(spacing: 18) {
            Image(nsImage: NSApplication.shared.applicationIconImage)
                .resizable()
                .frame(width: 64, height: 64)
            Text(verbatim: words.title)
                .font(.title2.bold())
            Text(verbatim: words.intro)
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
            GroupBox {
                VStack(spacing: 0) {
                    ForEach(consent.models, id: \.id) { item in
                        HStack(alignment: .firstTextBaseline) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: "\(item.name) · \(item.does)")
                                if !item.licence.isEmpty {  // the piano's models have no line
                                    Text(verbatim: item.licence)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                            Spacer()
                            Text(verbatim: item.size)
                                .monospacedDigit()
                        }
                        .padding(.vertical, 6)
                        Divider()
                    }
                    HStack {
                        Text("Together, on disk")
                        Spacer()
                        Text(verbatim: localized("about %1$@", consent.totalSize))
                            .font(.headline)
                            .monospacedDigit()
                    }
                    .padding(.vertical, 6)
                }
            }
            if consent.models.contains(where: { $0.id == "adtof" }) {
                Text(
                    LocalizedStringKey(
                        "By downloading, you accept that ADTOF’s model is used for "
                            + "non-commercial purposes only."))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            if let note = words.note {
                Text(verbatim: note)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            if box != nil {
                Toggle("Check for updates at every start", isOn: $checksUpdates)
            }
            HStack {
                Spacer()
                Button("Not Now") { model.notNow(checkUpdates: box) }
                    .keyboardShortcut(.cancelAction)
                    .disabled(!model.state.can.notNow)
                Button(localized("Download %1$@", consent.totalSize)) {
                    model.agree(checkUpdates: box)
                }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!model.state.can.agree)
            }
        }
        .padding(24)
    }
}

/// M3: which server did not answer; what is done stays; "Later" and "Try Again".
struct SetupFailedSheet: View {
    let model: AppModel
    let failed: SetupFailed
    @State private var showsDetails = false

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "wifi.exclamationmark")
                .font(.system(size: 40))
                .foregroundStyle(.secondary)
            Text("A Download Server Is Not Answering")
                .font(.title2.bold())
            Text(
                verbatim: localized(
                    "Stickler could not reach %1$@. Everything that is done stays downloaded.",
                    failed.server)
            )
            .multilineTextAlignment(.center)
            .foregroundStyle(.secondary)
            GroupBox {
                VStack(spacing: 0) {
                    ForEach(Array(failed.steps.enumerated()), id: \.element.id) { index, step in
                        if index > 0 {
                            Divider()
                        }
                        HStack {
                            let done = step.state == .done
                            Image(systemName: done ? "checkmark.circle.fill" : "xmark.circle")
                                .foregroundStyle(done ? .green : .secondary)
                            Text(verbatim: step.label)
                            Spacer()
                            Text(step.state == .done ? "Ready" : "Not reached")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 6)
                    }
                }
            }
            DisclosureGroup("Technical Details", isExpanded: $showsDetails) {
                Text(verbatim: failed.details)
                    .font(.system(.caption, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            HStack {
                Spacer()
                Button("Later") { model.notNow() }
                    .keyboardShortcut(.cancelAction)
                    .disabled(!model.state.can.notNow)
                Button("Try Again") { model.retrySetup() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!model.state.can.retrySetup)
            }
        }
        .padding(24)
    }
}

/// Stickler › "Remove Downloaded Models…": the sizes first, then the question (`Asking`), with
/// the checkbox for everything else.
@MainActor
enum Removal {
    /// The reader chose to remove everything: what macOS keeps for the app goes too, now and
    /// once more when the app quits (it writes the window's place again until then).
    static var everything = false

    static func ask(_ model: AppModel) async {
        guard let sizes = await model.removalSizes(), let everything = Ask.reader.removal(sizes)
        else { return }
        model.removeModels(everything: everything)
        if everything {
            Self.everything = true
            Leftovers.remove()
        }
    }
}

/// What macOS itself keeps for the app outside Stickler's folders, by the app's identifier:
/// its preferences (the window's place), its caches and its saved windows. "Remove Downloaded
/// Models…" with everything removes them too, so that nothing of Stickler is left once the
/// app is in the Bin (SPEC.md, module `mac-package`, success criterion 3).
enum Leftovers {
    static func places(identifier: String, library: URL) -> [URL] {
        [
            "Caches/\(identifier)", "WebKit/\(identifier)", "HTTPStorages/\(identifier)",
            "Saved Application State/\(identifier).savedState",
            "Preferences/\(identifier).plist"
        ].map { library.appendingPathComponent($0) }
    }

    /// Removes them for `identifier` below `library`; what is not there is left out.
    static func remove(
        identifier: String? = Bundle.main.bundleIdentifier,
        library: URL? = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask).first,
        defaults: UserDefaults = .standard
    ) {
        guard let identifier, let library else { return }
        defaults.removePersistentDomain(forName: identifier)
        for place in places(identifier: identifier, library: library) {
            try? FileManager.default.removeItem(at: place)
        }
    }
}
