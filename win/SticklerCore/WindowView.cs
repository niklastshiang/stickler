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

    /// <summary>What stands over a step list (W5, W16): the core's heading and its sentence.
    /// An empty sentence is shown as no line at all (<see cref="HasText"/>), so it leaves no gap.</summary>
    public sealed record StepsWords(string Heading, string Text)
    {
        public bool HasText => Text.Length > 0;
    }

    /// <summary>The heading and the sentence over the steps of the analysis (the drums' and the
    /// piano's), of every export and of the piano's download; null on every other screen, and on
    /// the download that belongs to no open song (it is the dialog).</summary>
    public static StepsWords? StepsIntro(AppModel model)
    {
        ArgumentNullException.ThrowIfNull(model);
        return model.State.Screen switch
        {
            AnalysingScreen analysing => new StepsWords(analysing.Heading, analysing.Text),
            ExportingScreen exporting => new StepsWords(exporting.Heading, ""),
            SettingUpScreen { OpenSong: not null } settingUp => new StepsWords(settingUp.Heading, settingUp.Text),
            _ => null,
        };
    }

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
}
