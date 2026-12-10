namespace Stickler.Core;

/// <summary>What only Windows can answer: the file dialogs, the questions, Explorer and
/// "Open with". The app answers with WinUI; the tests with a fake.</summary>
public interface IAsk
{
    /// <summary>Where to save <paramref name="name"/>; one of <paramref name="endings"/>
    /// (without the dot) when given. Null when the reader cancels.</summary>
    Task<string?> SaveFileAsync(string name, IReadOnlyList<string> endings);

    /// <summary>A file to open, of <paramref name="endings"/> (all files when empty).</summary>
    Task<string?> OpenFileAsync(IReadOnlyList<string> endings);

    /// <summary>A question with a main button and Cancel; true for the main button.</summary>
    Task<bool> ConfirmAsync(string title, string text, string action);

    /// <summary>A question with a checkbox: null for Cancel, else whether the box was ticked.</summary>
    Task<bool?> ConfirmWithBoxAsync(string title, string text, string action, string box);

    /// <summary>Windows' "Open with" chooser for <paramref name="file"/>.</summary>
    Task OpenWithAsync(string file);
}

/// <summary>The flows of the File and Export menus (SPEC.md, module <c>win-shell</c>, scope 2):
/// the questions and dialogs in the order the Mac and GTK apps ask them; the core does the work.</summary>
public sealed class Flows
{
    /// <summary>What a drum or piano track can be saved as: the app's ffmpeg writes these (as on the Mac).</summary>
    public static readonly IReadOnlyList<string> TrackEndings = ["flac", "wav"];

    /// <summary>The song files Stickler opens (<c>paths.AUDIO_SUFFIXES</c>).</summary>
    public static readonly IReadOnlyList<string> SongEndings = ["mp3", "flac", "wav", "ogg", "oga", "opus", "m4a", "aac", "aif", "aiff"];

    private readonly AppModel model;
    private readonly IAsk ask;
    private readonly Strings strings;

    public Flows(AppModel model, IAsk ask, Strings strings)
    {
        this.model = model;
        this.ask = ask;
        this.strings = strings;
    }

    /// <summary>The result being shown, if it can be exported (not while a correction's notes
    /// are written).</summary>
    public ResultScreen? Result =>
        model.State is { Screen: ResultScreen result, Can.Export: true } && !result.Correcting ? result : null;

    /// <summary><see cref="Result"/> when its sheet can be exported: one with notes (the core
    /// refuses the PDF's pages and the MusicXML of an empty one).</summary>
    public ResultScreen? SheetResult => model.State.Can.ExportSheet ? Result : null;

    public async Task OpenSongAsync()
    {
        if (await ask.OpenFileAsync(SongEndings).ConfigureAwait(true) is { } song)
        {
            model.Open(song);
        }
    }

    public async Task ExportMusicXmlAsync()
    {
        if (SheetResult is { } result
            && await ask.SaveFileAsync(WindowView.MusicXmlName(result.Song, result.Side, strings), ["musicxml"]).ConfigureAwait(true) is { } dest)
        {
            model.ExportMusicXml(dest);
        }
    }

    /// <summary>The shown side's track (the drums' or the piano's): the cost first (a separator may
    /// be downloaded before), then where to save. The piano's costs nothing while the analysis's
    /// separated piano is there: then nothing is asked.</summary>
    public async Task ExportTrackAsync()
    {
        if (Result is not { } result || !model.State.Can.ExportTrack)
        {
            return;
        }
        var piano = result.Side == Instrument.Piano;
        var asked = piano ? model.PianoTrackCostAsync() : model.DrumTrackCostAsync();
        if (await asked.ConfigureAwait(true) is not { } cost)
        {
            return;
        }
        var title = strings.Text(piano ? "Save the Piano Track?" : "Save the Drum Track?");
        if (cost.Minutes > 0 && !await ask.ConfirmAsync(title, cost.Text, strings.Text("Choose Where to Save…")).ConfigureAwait(true))
        {
            return;
        }
        var name = piano ? WindowView.PianoTrackName(result.Song, strings) : WindowView.DrumTrackName(result.Song, strings);
        if (await ask.SaveFileAsync(name, TrackEndings).ConfigureAwait(true) is not { } dest)
        {
            return;
        }
        if (piano)
        {
            model.ExportPianoTrack(dest);
        }
        else
        {
            model.ExportDrumTrack(dest);
        }
    }

    /// <summary>"Song without Drums…" ("…Piano…", release 18): as <see cref="ExportTrackAsync"/>, with the
    /// cost of the song without the instrument (the track's text alone), then where to save.</summary>
    public async Task ExportSongWithoutAsync()
    {
        if (Result is not { } result || !model.State.Can.ExportTrack)
        {
            return;
        }
        var piano = result.Side == Instrument.Piano;
        if (await model.WithoutCostAsync(saving: true).ConfigureAwait(true) is not { } cost)
        {
            return;
        }
        var title = strings.Text(piano ? "Save the Song without Piano?" : "Save the Song without Drums?");
        if (cost.Minutes > 0 && !await ask.ConfirmAsync(title, cost.Text, strings.Text("Choose Where to Save…")).ConfigureAwait(true))
        {
            return;
        }
        if (await ask.SaveFileAsync(WindowView.SongWithoutName(result.Song, result.Side, strings), TrackEndings).ConfigureAwait(true) is { } dest)
        {
            model.ExportSongWithout(dest);
        }
    }

    /// <summary>The toggle "Without Drums" ("…Piano", release 18) was switched by the reader. Off:
    /// the song again. On: the cost first, and when a separation must run (the drums' first time,
    /// or the piano's after a restored backup) the question W20 with its text; the toggle turns
    /// on when the separation starts, and stays off for Cancel.</summary>
    public async Task PlayWithoutAsync(bool on)
    {
        var playback = model.Playback;
        if (!on)
        {
            playback.StopWithout();
            return;
        }
        if (Result is not { } result || !playback.CanWithout)
        {
            return;
        }
        var piano = result.Side == Instrument.Piano;
        if (await model.WithoutCostAsync(saving: false).ConfigureAwait(true) is not { } cost)
        {
            return;
        }
        if (cost.Minutes > 0
            && !await ask.ConfirmAsync(
                strings.Text(piano ? "Play Without the Piano?" : "Play Without the Drums?"),
                cost.Text,
                strings.Text(piano ? "Separate the Piano" : "Separate the Drums")).ConfigureAwait(true))
        {
            return;
        }
        // the question can stay open while the song is closed or the other side is shown
        if (Result is { } now && now.Song == result.Song && now.Side == result.Side)
        {
            playback.PlayWithout();
        }
    }

    /// <summary>Sheet Music (PDF)… (module <c>win-sheet</c>, scope 4): where to save, the core's
    /// A4 pages, then <paramref name="print"/> writes them to a file of its own beside the chosen
    /// one (so the move is a rename on the same drive, and the file gets that folder's
    /// permissions), which takes the chosen file's place only when it is whole: a failure leaves
    /// no half file and keeps one that was there. <paramref name="print"/> is WebView2's in the
    /// app; false or an exception is told with its reason, never ends the app.</summary>
    public async Task ExportPdfAsync(Func<A4Pages, string, Task<bool>> print)
    {
        ArgumentNullException.ThrowIfNull(print);
        if (SheetResult is not { } result
            || await ask.SaveFileAsync(WindowView.PdfName(result.Song, result.Side, strings), ["pdf"]).ConfigureAwait(true) is not { } dest)
        {
            return;
        }
        A4Pages? pages;
        try
        {
            pages = await model.A4PagesAsync().ConfigureAwait(true);
        }
        catch (UnreadableLineException error)
        {
            model.Tell(new Notice(strings.Text("Could not save: {reason}", ("reason", error.Message)), null));
            return;
        }
        if (pages is null)
        {
            return;
        }
        var part = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(dest))!, $".{Path.GetFileName(dest)}.{Guid.NewGuid():N}.part");
        try
        {
            if (!await print(pages, part).ConfigureAwait(true))
            {
                // Windows' own words for a write that failed (ERROR_WRITE_FAULT), in its language
                throw new IOException(new System.ComponentModel.Win32Exception(29).Message);
            }
            File.Move(part, dest, overwrite: true);
            model.Tell(new Notice(strings.Text("Saved “{name}”", ("name", Path.GetFileName(dest))), dest));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidOperationException or ArgumentException or System.Runtime.InteropServices.COMException)
        {
            model.Tell(new Notice(strings.Text("Could not save: {reason}", ("reason", error.Message)), null));
        }
        finally
        {
            try
            {
                File.Delete(part);
            }
            catch (Exception locked) when (locked is IOException or UnauthorizedAccessException)
            {
                // a print that ran out of time may still hold it: the leftover is only ours
            }
        }
    }

    /// <summary>The MusicXML in a program the reader picks; not that of an empty sheet.</summary>
    public async Task OpenWithAsync()
    {
        if (SheetResult is { } result)
        {
            await ask.OpenWithAsync(result.MusicXml).ConfigureAwait(true);
        }
    }

    public async Task BackUpAsync(DateOnly today)
    {
        if (await ask.SaveFileAsync(WindowView.BackupName(today), ["zip"]).ConfigureAwait(true) is { } dest)
        {
            model.BackUp(dest);
        }
    }

    /// <summary>Which file, then the question with what it holds; the core restores it.</summary>
    public async Task RestoreAsync()
    {
        if (await ask.OpenFileAsync(["zip"]).ConfigureAwait(true) is not { } src
            || await model.BackupSummaryAsync(src).ConfigureAwait(true) is not { } summary)
        {
            return;
        }
        if (await ask.ConfirmAsync(strings.Text("Restore Backup?"), summary.Text, strings.Text("Restore")).ConfigureAwait(true))
        {
            model.Restore(src);
        }
    }

    /// <summary>The sizes first, then the question with the checkbox for everything else.</summary>
    public async Task RemoveModelsAsync()
    {
        if (await model.RemovalSizesAsync().ConfigureAwait(true) is not { } sizes)
        {
            return;
        }
        var everything = await ask.ConfirmWithBoxAsync(
            strings.Text("Remove Downloaded Models?"),
            sizes.ModelsText,
            strings.Text("Remove"),
            strings.Text("Also remove settings, recent songs and corrections")).ConfigureAwait(true);
        if (everything is { } all)
        {
            model.RemoveModels(all);
        }
    }
}
