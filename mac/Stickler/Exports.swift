import AppKit
import SticklerCore
import SwiftUI

/// Design screen M7: the Export menu, in the toolbar and in File. Each item has the GTK
/// menu's second line.
/// The sheet's own items are off for a sheet without notes (SPEC.md "Say why a sheet is
/// empty", decision 1); its drum track can still be saved. The piano's side saves the piano's
/// sheet and track (module `piano-app`); no track is saved while the piano is being written.
struct ExportMenu: View {
    let model: AppModel

    var body: some View {
        let sheet = Exports.sheet(model) != nil
        Button {
            Task { await Exports.pdf(model) }
        } label: {
            Text("Sheet Music (PDF)…")
            Text("To print or to read on a tablet")
        }
        .disabled(!sheet)
        Button {
            Task { await Exports.musicXML(model) }
        } label: {
            Text("MusicXML…")
            Text("To edit in MuseScore or another notation program")
        }
        .disabled(!sheet)
        Button {
            Task { await Exports.track(model) }
        } label: {
            Text(model.side == .piano ? LocalizedStringKey("Piano Track…") : "Drum Track…")
            Text("As FLAC or WAV")
        }
        .disabled(!Exports.canSaveTrack(model))
        Button {
            Task { await Exports.songWithout(model) }
        } label: {
            Text(LocalizedStringKey(Exports.withoutTitle(model.side)))
            Text(LocalizedStringKey(Exports.withoutHint(model.side)))
        }
        .disabled(!Exports.canSaveTrack(model))
        Divider()
        Button {
            Exports.openWith(model)
        } label: {
            Text("Open With…")
            Text("The MusicXML in another program")
        }
        .disabled(!sheet)
    }
}

/// What the Export items do: where to save (`Asking`) under the name the core proposes, then one
/// command.
@MainActor
enum Exports {
    /// The result being shown, if any.
    static func result(_ model: AppModel) -> SongResult? {
        // not while a correction's notes are written: the core would refuse (the old notes)
        if case .result(let result) = model.state.screen, model.state.can.export,
            !result.correcting {
            return result
        }
        return nil
    }

    /// The result being shown if its sheet has notes to print or to save (`can_export_sheet`).
    static func sheet(_ model: AppModel) -> SongResult? {
        model.state.can.exportSheet ? result(model) : nil
    }

    /// The sheet music as an A4 PDF, written by the app (the core engraves the pages).
    static func pdf(_ model: AppModel) async {
        let side = model.side
        // each await can see the reader open another song or switch the side: the name and the
        // pages must be of the one asked about (the panel in between is modal)
        guard let asked = sheet(model), let names = await model.fileNames(),
            stillShown(asked, side, model),
            let dest = Ask.reader.saveLocation(named: names.pdf, endings: []),
            let pages = await model.a4Pages(), stillShown(asked, side, model)
        else { return }
        do {
            try await SheetPDF.make(pages).write(to: dest)
            let saved = localized("Saved “%1$@”", dest.lastPathComponent)
            model.tell(Notice(text: saved, opens: dest.path))
        } catch {
            let failed = localized("Could not save: %1$@", error.localizedDescription)
            model.tell(Notice(text: failed, opens: nil))
        }
    }

    static func musicXML(_ model: AppModel) async {
        let side = model.side
        guard let asked = sheet(model), let names = await model.fileNames(),
            stillShown(asked, side, model),
            let dest = Ask.reader.saveLocation(named: names.musicxml, endings: [])
        else { return }
        model.exportMusicXML(to: dest.path)
    }

    /// Whether the shown side's track can be saved (`can_export_track`).
    static func canSaveTrack(_ model: AppModel) -> Bool {
        result(model) != nil && model.state.can.exportTrack
    }

    /// The shown side's track, the drums' or the piano's: the cost first (a separator may be
    /// downloaded before), then where to save. The piano's costs nothing while the analysis's
    /// separated piano is there: then nothing is asked.
    static func track(_ model: AppModel) async {
        await save(model, .track) { $0.track }
    }

    /// The song without the shown instrument, as the track is saved: the cost first (the
    /// track's text alone: no word of playing), nothing asked when the file or the stem is
    /// there, then where to save.
    static func songWithout(_ model: AppModel) async {
        await save(model, .without) { $0.without }
    }

    /// The entry under the track (M21) and its second line; the question, the file's name and
    /// the cost come from the core.
    static func withoutTitle(_ side: Instrument) -> String {
        side == .piano ? "Song without Piano…" : "Song without Drums…"
    }

    static func withoutHint(_ side: Instrument) -> String {
        side == .piano
            ? "The song with the piano taken out, as FLAC or WAV"
            : "The song with the drums taken out, as FLAC or WAV"
    }

    /// One flow for both: what `purpose` costs, the question when a separation has to run
    /// (the core's words), the name `name` picks, where to save, then the export.
    private static func save(
        _ model: AppModel, _ purpose: Exporting.Purpose, name: (FileNames) -> String
    ) async {
        let side = model.side
        // the cost and the name come in two replies: the reader can switch the side or open
        // another song between them, so the last await checks; the alert and the panel after it
        // are modal, nothing changes while they are up
        guard canSaveTrack(model), let asked = result(model),
            let cost = await model.trackCost(purpose), let names = await model.fileNames(),
            stillShown(asked, side, model)
        else { return }
        if cost.minutes > 0,
            !Ask.reader.separation(cost.question, cost: cost.text, action: cost.action) {
            return
        }
        guard let dest = Ask.reader.saveLocation(named: name(names), endings: trackEndings)
        else { return }
        model.exportTrack(to: dest.path, purpose: purpose)
    }

    /// Whether the song and the side that were asked about are still the ones shown. The reader
    /// can open another song or switch the side while a reply is awaited, and the cost, the name
    /// or the pages the core gave were for the other one. The model takes the core's events in on
    /// the main actor, so the change is seen at an await, never while a modal panel is up.
    static func stillShown(_ asked: SongResult, _ side: Instrument, _ model: AppModel) -> Bool {
        result(model)?.song == asked.song && model.side == side
    }

    /// What a track can be saved as: the app's own ffmpeg writes these two only (SPEC.md,
    /// module `mac-package`, decision 2), while the core would take `.mp3` and `.ogg` too and
    /// fail at the last step, after minutes of separating.
    static let trackEndings = ["flac", "wav"]

    /// The MusicXML in a program the reader picks.
    static func openWith(_ model: AppModel) {
        guard let result = sheet(model), let app = Ask.reader.application() else { return }
        Ask.reader.open(URL(fileURLWithPath: result.musicxml), with: app)
    }
}

/// The bar at the bottom of the window (M7): the newest notice, with "Show in Finder" for a
/// file just saved, or "Show" for the piano that is ready (M17); it goes after a few seconds
/// or with its close button.
struct NoticeBar: View {
    let model: AppModel
    let notice: Notice

    /// A saved file has its tick. The piano's notice has its keys: it is ready, or it could not
    /// be written.
    private var symbol: String {
        if notice.opens != nil { return "checkmark.circle.fill" }
        return notice.shows == .piano ? "pianokeys" : "info.circle"
    }

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: symbol)
                .foregroundStyle(notice.opens == nil ? Color.secondary : Color.green)
            Text(verbatim: notice.text)
                .lineLimit(2)
            Spacer()
            if let opens = notice.opens {
                Button("Show in Finder") {
                    NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: opens)])
                }
            }
            if let side = notice.shows {
                Button("Show") {
                    model.dismissNotice()
                    model.show(side)
                }
                .disabled(!model.showsSwitch)
            }
            if let details = notice.details {
                Button("Details") {
                    model.showUpdate(details)
                }
            }
            if let news = notice.news {
                Button {
                    model.showNews(news)
                } label: {
                    Text(verbatim: news.noticeButton)  // the core's word, translated
                }
            }
            Button {
                model.dismissNotice()
            } label: {
                Image(systemName: "xmark")
            }
            .buttonStyle(.borderless)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(.bar)
        .task(id: model.noticeSerial) {
            let shown = model.noticeSerial
            try? await Task.sleep(for: .seconds(8))
            if model.noticeSerial == shown {
                model.dismissNotice()
            }
        }
    }
}
