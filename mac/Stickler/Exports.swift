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
            Exports.musicXML(model)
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

/// What the Export items do: where to save (`Asking`) with the GTK app's name, then one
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
        guard let result = sheet(model),
            let dest = Ask.reader.saveLocation(
                named: sheetName(result.song, model.side) + ".pdf", endings: []),
            let pages = await model.a4Pages()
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

    static func musicXML(_ model: AppModel) {
        guard let result = sheet(model),
            let dest = Ask.reader.saveLocation(
                named: sheetName(result.song, model.side) + ".musicxml", endings: [])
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
        guard canSaveTrack(model), let result = result(model) else { return }
        let piano = model.side == .piano
        guard let cost = await (piano ? model.pianoTrackCost() : model.drumTrackCost()) else {
            return
        }
        let question = piano ? "Save the Piano Track?" : "Save the Drum Track?"
        if cost.minutes > 0, !Ask.reader.track(localized(question), cost: cost.text) {
            return
        }
        let name = piano ? pianoTrackName(result.song) : drumTrackName(result.song)
        guard let dest = Ask.reader.saveLocation(named: name, endings: trackEndings) else {
            return
        }
        if piano {
            model.exportPianoTrack(to: dest.path)
        } else {
            model.exportDrumTrack(to: dest.path)
        }
    }

    /// The entry under the track (M21), its second line, the question before saving and the
    /// name the save panel proposes: "Eye of the Tiger (without drums).flac".
    static func withoutTitle(_ side: Instrument) -> String {
        side == .piano ? "Song without Piano…" : "Song without Drums…"
    }

    static func withoutHint(_ side: Instrument) -> String {
        side == .piano
            ? "The song with the piano taken out, as FLAC or WAV"
            : "The song with the drums taken out, as FLAC or WAV"
    }

    static func withoutQuestion(_ side: Instrument) -> String {
        side == .piano ? "Save the Song Without the Piano?" : "Save the Song Without the Drums?"
    }

    static func withoutName(_ song: String, _ side: Instrument) -> String {
        let base = ExportName.base(of: song)
        let name = side == .piano ? "%1$@ (without piano)" : "%1$@ (without drums)"
        return localized(name, base) + ".flac"
    }

    /// The song without the shown instrument, as the track is saved: the cost first with
    /// `saving` (the track's text alone: no word of playing), nothing asked when the file or the
    /// stem is there, then where to save.
    static func songWithout(_ model: AppModel) async {
        guard canSaveTrack(model), let result = result(model) else { return }
        let side = model.side
        guard let cost = await model.songWithoutCost(saving: true) else { return }
        if cost.minutes > 0, !Ask.reader.track(localized(withoutQuestion(side)), cost: cost.text) {
            return
        }
        guard let dest = Ask.reader.saveLocation(
            named: withoutName(result.song, side), endings: trackEndings)
        else { return }
        model.exportSongWithout(to: dest.path)
    }

    /// What a track can be saved as: the app's own ffmpeg writes these two only (SPEC.md,
    /// module `mac-package`, decision 2), while the core would take `.mp3` and `.ogg` too and
    /// fail at the last step, after minutes of separating.
    static let trackEndings = ["flac", "wav"]

    /// The sheet's name without its ending: the song's for the drums, "Eye of the Tiger
    /// (piano)" for the piano, "(piano)" in the reader's language.
    static func sheetName(_ song: String, _ side: Instrument) -> String {
        let base = ExportName.base(of: song)
        return side == .piano ? localized("%1$@ (piano)", base) : base
    }

    /// "Eye of the Tiger (drums).flac", "(drums)" in the reader's language.
    static func drumTrackName(_ song: String) -> String {
        localized("%1$@ (drums)", ExportName.base(of: song)) + ".flac"
    }

    /// "Eye of the Tiger (piano).flac".
    static func pianoTrackName(_ song: String) -> String {
        sheetName(song, .piano) + ".flac"
    }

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
