import SticklerCore
import SwiftUI
import UniformTypeIdentifiers

/// The window: the toolbar with title and Open, and the page the model's phase and the core's
/// state call for.
struct ContentView: View {
    let model: AppModel
    /// The corrections inspector left open or closed (M11), kept across launches.
    @AppStorage(CorrectionsMenu.shownKey) private var correctionsShown = false

    /// The page's least width beside an inspector: the playback controls at their narrowest
    /// (`Playbar.Fit.smallest`) with their margins, in every language. The window's own
    /// least width is `windowWidth`.
    static let minimumWidth = 480.0

    /// The window's least width: 640 points, and with the inspector open the page's least
    /// width beside it (2026-12-03: at 640 points the two overflowed the window and were cut
    /// off at both edges).
    static func windowWidth(inspector: Bool) -> Double {
        inspector ? minimumWidth + CorrectionsInspector.width : 640
    }

    var body: some View {
        page
            .frame(minWidth: Self.minimumWidth, maxWidth: .infinity, maxHeight: .infinity)
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if let notice = model.notice, !controls {
                    NoticeBar(model: model, notice: notice)
                }
            }
            // the controls float over the sheet; the notice sits above them (M10)
            .overlay(alignment: .bottom) {
                if controls {
                    PlaybackOverlay(model: model)
                }
            }
            // the corrections at the trailing edge, with a result only (M11)
            .inspector(isPresented: inspectorShown) {
                if let controls = CorrectionsMenu.controls(model) {
                    CorrectionsInspector(model: model, controls: controls)
                }
            }
            .navigationTitle(model.title)
            .navigationSubtitle(model.subtitle)
            .toolbar {
                if model.showsSwitch {
                    ToolbarItem(placement: .principal) {
                        SideSwitch(model: model)
                    }
                }
                // a correction's notes being written (owner, 2026-11-25: before Open and
                // Export, as the system puts its own items only before the title)
                if CorrectionsMenu.correcting(model) {
                    ToolbarItem(placement: .primaryAction) {
                        ProgressView()
                            .controlSize(.small)
                            .accessibilityLabel(Text("Write the notes"))
                    }
                    .sharedBackgroundVisibility(.hidden)
                }
                // Open and Export in one capsule, as M4 draws them (owner, 2026-11-25): AppKit
                // gives a menu button glass of its own, so two items (or a `ControlGroup`,
                // which it splits into items again) got a glass each; one view is one item
                ToolbarItem(placement: .primaryAction) {
                    HStack(spacing: 0) {
                        Button {
                            Panels.openSong(model)
                        } label: {
                            Label("Open…", systemImage: "folder")
                        }
                        .help(Text("Open a Song"))
                        .disabled(!canOpen)
                        Menu {
                            ExportMenu(model: model)
                        } label: {
                            Label("Export", systemImage: "square.and.arrow.up")
                        }
                        .help(Text("Export"))
                        // said again for VoiceOver: built with the macOS 26 SDK and run on
                        // macOS 27, the menu button's name was its arrow's, "chevron.pulldown"
                        .accessibilityLabel(Text("Export"))
                        .disabled(Exports.result(model) == nil)
                    }
                    .labelStyle(.iconOnly)
                }
                ToolbarSpacer(.fixed, placement: .primaryAction)
                ToolbarItem(placement: .primaryAction) {
                    Toggle(isOn: inspectorShown) {
                        Label("Corrections", systemImage: "sidebar.trailing")
                    }
                    .toggleStyle(.button)
                    .help(Text("Corrections"))
                    .disabled(!CorrectionsMenu.enabled(model))
                }
            }
            .sheet(item: setupSheet) { _ in
                SetupSheetView(model: model)
            }
            .sheet(isPresented: updateShown) {
                UpdateSheet(model: model)
            }
            .sheet(item: newsShown) { news in
                NewsSheet(model: model, news: news)
            }
            .dropDestination(for: URL.self) { urls, _ in
                guard canOpen, let song = urls.first(where: Panels.isSong) else { return false }
                model.open(song.path)
                return true
            }
            .frame(minWidth: Self.windowWidth(inspector: inspectorShown.wrappedValue))
    }

    /// The first start's sheet the core's state calls for; only its next state closes it.
    private var setupSheet: Binding<SetupSheet?> {
        Binding(
            get: { model.phase == .running ? SetupSheet(model.state) : nil },
            set: { _ in })
    }

    /// "Check for Updates…" shows its dialog while the model has one.
    private var updateShown: Binding<Bool> {
        Binding(
            get: { model.update != nil },
            set: { if !$0 { model.closeUpdate() } })
    }

    /// "What's New" shows its window while the model has one.
    private var newsShown: Binding<News?> {
        Binding(
            get: { model.newsSheet },
            set: { if $0 == nil { model.closeNews() } })
    }

    /// The inspector is on the window when left open and there is a result to correct.
    private var inspectorShown: Binding<Bool> {
        Binding(
            get: { CorrectionsMenu.presented(shown: correctionsShown, model) },
            set: { correctionsShown = $0 })
    }

    /// A shown result can be played: its controls are on the window (M10).
    private var controls: Bool {
        model.phase == .running && model.playback.canPlay
    }

    private var canOpen: Bool {
        model.phase == .running && model.state.can.open
    }

    @ViewBuilder private var page: some View {
        switch model.phase {
        case .launching:
            Color.clear  // the core starts with the app; its first state follows at once
        case .stopped(let end):
            StoppedPage(model: model, end: end)
        case .running:
            // the drums stay under the piano's sheets (M15), so this comes first
            if let result = model.result {
                if let empty = result.empty {
                    EmptySheetPage(model: model, empty: empty)
                } else {
                    SheetView(model: model)
                }
            } else if model.state.openSong != nil {
                PageOverSong(model: model) { working }
            } else {
                working
            }
        }
    }

    /// The pages without a result: what runs, what failed, or the empty window.
    @ViewBuilder private var working: some View {
        switch model.state.screen {
        case .analysing(let analysing):
            steps(StepsWords.analysing(model.side), analysing.steps)
        case .settingUp(let settingUp) where model.state.openSong != nil:
            // the piano's download: the reader can go on with the drums, so no sheet holds them
            steps(StepsWords.pianoDownload, settingUp.steps)
        case .exporting(let exporting):
            steps(StepsWords.exporting(model.side, exporting.purpose), exporting.steps)
        case .failed(let failure):
            FailurePage(model: model, failure: failure)
        default:
            EmptyWindowView(model: model)
        }
    }

    private func steps(_ words: StepsWords, _ steps: [Step]) -> some View {
        StepsPage(
            title: LocalizedStringKey(words.title),
            subtitle: words.text.map { LocalizedStringKey($0) },
            steps: steps, canCancel: model.state.can.cancel, cancel: model.cancel)
    }
}

/// The open panels of the window and the File menu.
@MainActor
enum Panels {
    static func openSong(_ model: AppModel) {
        if let song = Ask.reader.song() {
            model.open(song.path)
        }
    }

    /// A dropped file the core can read: a sound file by its type.
    nonisolated static func isSong(_ url: URL) -> Bool {
        UTType(filenameExtension: url.pathExtension)?.conforms(to: .audio) ?? false
    }
}
