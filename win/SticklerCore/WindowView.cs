using System.Globalization;

namespace Stickler.Core;

/// <summary>Which page the window shows (design screens W4, W5, the error page, the stopped core).</summary>
public enum Page
{
    /// <summary>The core ended or did not start: "Stickler Stopped Unexpectedly".</summary>
    Stopped,

    /// <summary>The drop area and the recent songs (W4); the setup dialogs lie over it.</summary>
    Empty,

    /// <summary>The step list of an analysis or a drum track export (W5).</summary>
    Steps,

    /// <summary>What went wrong with a song, "Technical Details", "Try Again".</summary>
    Failed,

    /// <summary>The sheet music (until <c>win-sheet</c>, the grey desk).</summary>
    Result,
}

/// <summary>The first start's dialog over the empty window (W1–W3), as the core's state says.</summary>
public enum SetupDialog
{
    None,
    Consent,
    Download,
    Failed,
}

/// <summary>What the window shows for the model's state (SPEC.md, module <c>win-shell</c>):
/// decided here, without WinUI, so it is tested on every system; the XAML only draws it.</summary>
public static class WindowView
{
    public static Page Page(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        if (model.Phase == Phase.Stopped)
        {
            return Core.Page.Stopped;
        }
        return model.State.Screen switch
        {
            AnalysingScreen or ExportingScreen => Core.Page.Steps,
            // the piano's download: the reader can go on with the drums, so no dialog holds them
            SettingUpScreen { OpenSong: not null } => Core.Page.Steps,
            FailedScreen => Core.Page.Failed,
            // the piano's consent lies over the drums (W15), as does its failed download
            ResultScreen or { OpenSong: not null } => Core.Page.Result,
            _ => Core.Page.Empty,
        };
    }

    /// <summary>None once the core has stopped: its page and "Start Again" must stay reachable.</summary>
    public static SetupDialog Dialog(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        if (model.Phase != Phase.Running)
        {
            return SetupDialog.None;
        }
        return model.State.Screen switch
        {
            ConsentScreen => SetupDialog.Consent,
            SettingUpScreen { OpenSong: null } => SetupDialog.Download,
            SetupFailedScreen => SetupDialog.Failed,
            _ => SetupDialog.None,
        };
    }

    /// <summary>The header with the song's title and Open and Export: only once a song is open
    /// (W4 has none; File › Open… and the drop area are enough there).</summary>
    public static bool ShowsHeader(AppModel model) =>
        Page(model) is Core.Page.Steps or Core.Page.Failed or Core.Page.Result;

    /// <summary>The playback bar: under a result and under the pages of the song's piano (W16).</summary>
    public static bool ShowsPlaybar(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return Page(model) is Core.Page.Result || (model.Phase == Phase.Running && model.State.Screen.OpenSong is not null);
    }

    /// <summary>The switch "Drums, Piano" (W14) stands in the header: with a result, and on the
    /// pages in place of the piano's sheet.</summary>
    public static bool ShowsSwitch(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.Phase == Phase.Running && model.State.Can.ShowInstrument;
    }

    /// <summary>The side the window shows; the drums under the piano's dialogs.</summary>
    public static Instrument Side(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.Result?.Side ?? model.State.Screen.Side;
    }

    /// <summary>The piano is being written or its models downloaded: a ring beside "Piano".</summary>
    public static bool WritingPiano(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.Phase == Phase.Running && model.State.Screen
            is ResultScreen { Writing: Instrument.Piano }
            or AnalysingScreen { OpenSong: not null }
            or SettingUpScreen { OpenSong: not null };
    }

    /// <summary>"Write the Piano" on the page "No Drums Found" (W18): until it is written or being
    /// written.</summary>
    public static bool OffersPiano(AppModel model) =>
        WhyEmpty(model) is { Reason: EmptyReason.NoDrums } && ShowsSwitch(model) && !WritingPiano(model) && model.Result is { OtherWritten: false };

    /// <summary>The heading and the sentence over the steps of the piano's analysis and download
    /// (W16); null for the drums', which have none.</summary>
    public static (string Title, string Text)? StepsIntro(AppModel model, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(model);
        ArgumentNullException.ThrowIfNull(strings);
        return model.State.Screen switch
        {
            AnalysingScreen { OpenSong: not null } => (
                strings.Text("Writing the Piano Part"),
                strings.Text("You can go on with the drums. Stickler tells you when the piano is ready.")),
            SettingUpScreen { OpenSong: not null } => (
                strings.Text("Downloading the Models"),
                strings.Text("You can go on with the drums. If this is interrupted, Stickler picks up where it stopped the next time you switch to the piano.")),
            _ => null,
        };
    }

    /// <summary>Whether Export (and Print) can be used: the core allows it, and no correction's
    /// notes are being written, when it would refuse (the old notes; the Mac's
    /// <c>Exports.result</c>).</summary>
    public static bool CanExport(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.Phase == Phase.Running
            && model.State.Can.Export
            && model.State.Screen is not ResultScreen { Correcting: true };
    }

    /// <summary>Whether Export's PDF and MusicXML (and Open With…) can be used: as
    /// <see cref="CanExport"/>, and the result has notes (an empty page helps no one; the drum
    /// track stays).</summary>
    public static bool CanExportSheet(AppModel model) => CanExport(model) && model.State.Can.ExportSheet;

    /// <summary>Whether the drum or piano track can be saved: as <see cref="CanExport"/>, and no
    /// piano is being written (two models at once need too much memory).</summary>
    public static bool CanExportTrack(AppModel model) => CanExport(model) && model.State.Can.ExportTrack;

    /// <summary>Why the shown result has no notes (W12): its page stands in place of the sheet,
    /// the playback bar stays. Null for a sheet with notes, and on any other page.</summary>
    public static EmptySheet? WhyEmpty(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.Result?.Empty;
    }

    /// <summary>A step row's state in words, as the other apps say it.</summary>
    public static string StepState(StepProgress state, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(strings);
        return strings.Text(state switch
        {
            StepProgress.Done => "Done",
            StepProgress.Running => "Running",
            _ => "Waiting",
        });
    }

    /// <summary>The consent's heading: the first start's welcome (W1), or what the piano needs (W15).</summary>
    public static string ConsentTitle(ConsentScreen consent, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(consent);
        ArgumentNullException.ThrowIfNull(strings);
        return strings.Text(consent.Side switch
        {
            Instrument.Piano when consent.Models.Count == 1 => "The Piano Needs One More Model",
            Instrument.Piano => "The Piano Needs Two More Models",
            _ => "Welcome to Stickler",
        });
    }

    /// <summary>The consent's first lines: how many models, downloaded once (W1, W15).</summary>
    public static string ConsentIntro(ConsentScreen consent, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(consent);
        ArgumentNullException.ThrowIfNull(strings);
        var count = consent.Models.Count;
        if (consent.Side == Instrument.Piano)
        {
            return strings.Text(count == 1
                ? "To write the piano part, Stickler needs one more trained model. It is downloaded once; after that, everything runs on this computer, offline."
                : "To write the piano part, Stickler needs two more trained models. They are downloaded once; after that, everything runs on this computer, offline.");
        }
        return strings.Plural(
            "To hear the drums, Stickler needs a trained model. It is downloaded once; after that, everything runs on this computer, offline.",
            count,
            ("count", count.ToString(CultureInfo.CurrentCulture)));
    }

    /// <summary>How long the piano takes, said before its download (W15); null for the drums.</summary>
    public static string? ConsentNote(ConsentScreen consent, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(consent);
        ArgumentNullException.ThrowIfNull(strings);
        return consent.Side == Instrument.Piano
            ? strings.Text("Writing the piano takes longer than the drums: about 10 minutes for a song of 4 minutes, more on a slower computer.")
            : null;
    }

    /// <summary>ADTOF's licence allows non-commercial use only: said under the list when it is downloaded.</summary>
    public static bool NamesNonCommercialUse(ConsentScreen consent)
    {
        ArgumentNullException.ThrowIfNull(consent);
        return consent.Models.Any(m => m.Id == "adtof");
    }

    /// <summary>The song's file name without its ending: the start of every export's name.</summary>
    public static string BaseName(string song) => Path.GetFileNameWithoutExtension(song.Replace('\\', '/').Split('/')[^1]);

    /// <summary>The sheet's name: the song's for the drums, "Eye of the Tiger (piano)" for the piano.</summary>
    public static string SheetName(string song, Instrument side, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(strings);
        return side == Instrument.Piano ? strings.Text("{title} (piano)", ("title", BaseName(song))) : BaseName(song);
    }

    public static string MusicXmlName(string song, Instrument side, Strings strings) => SheetName(song, side, strings) + ".musicxml";

    public static string PdfName(string song, Instrument side, Strings strings) => SheetName(song, side, strings) + ".pdf";

    /// <summary>"Eye of the Tiger (piano).flac".</summary>
    public static string PianoTrackName(string song, Strings strings) => SheetName(song, Instrument.Piano, strings) + ".flac";

    /// <summary>"Eye of the Tiger (drums).flac", "(drums)" in the reader's language.</summary>
    public static string DrumTrackName(string song, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(strings);
        return strings.Text("{title} (drums)", ("title", BaseName(song))) + ".flac";
    }

    /// <summary>"Eye of the Tiger (without drums).flac" or "(without piano)": the song without the shown instrument.</summary>
    public static string SongWithoutName(string song, Instrument side, Strings strings)
    {
        ArgumentNullException.ThrowIfNull(strings);
        var title = BaseName(song);
        return strings.Text(side == Instrument.Piano ? "{title} (without piano)" : "{title} (without drums)", ("title", title)) + ".flac";
    }

    /// <summary>The backup's name the save dialog proposes, as the GTK and Mac apps'.</summary>
    public static string BackupName(DateOnly day) =>
        $"Stickler Backup {day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)}.zip";
}
