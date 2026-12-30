using System.Text;
using System.Text.Json;

namespace Stickler.Core;

/// <summary>One command to the core (<c>docs/bridge.md</c>, "Commands"): its name and its
/// arguments in the order they are written.</summary>
public sealed class Command
{
    private readonly (string Name, object? Value)[] arguments;

    private Command(string name, params (string, object?)[] arguments)
    {
        Name = name;
        this.arguments = arguments;
    }

    public string Name { get; }

    public IReadOnlyList<(string Name, object? Value)> Arguments => arguments;

    public static Command Start { get; } = new("start");
    /// <summary><c>agree</c>: <paramref name="checkUpdates"/> is the welcome page's box, given from the consent page only.</summary>
    public static Command Agree(bool? checkUpdates = null) => WithUpdates("agree", checkUpdates);

    /// <summary><c>not_now</c>: <paramref name="checkUpdates"/> as with <see cref="Agree"/>; "Later" after a failed download sends none.</summary>
    public static Command NotNow(bool? checkUpdates = null) => WithUpdates("not_now", checkUpdates);

    private static Command WithUpdates(string name, bool? checkUpdates) =>
        checkUpdates is { } on ? new(name, ("check_updates", on)) : new(name);

    public static Command RetrySetup { get; } = new("retry_setup");
    public static Command Cancel { get; } = new("cancel");
    public static Command Retry { get; } = new("retry");
    public static Command Close { get; } = new("close");
    public static Command A4Pages { get; } = new("a4_pages");

    /// <summary><c>file_names</c>: the names the save dialogs propose for the shown side's files.</summary>
    public static Command FileNames { get; } = new("file_names");

    /// <summary><c>backup_name</c>: the name the backup's save dialog proposes.</summary>
    public static Command BackupName { get; } = new("backup_name");
    public static Command Settings { get; } = new("settings");
    public static Command ZoomIn { get; } = new("zoom_in");
    public static Command ZoomOut { get; } = new("zoom_out");
    public static Command ActualSize { get; } = new("actual_size");
    public static Command RemovalSizes { get; } = new("removal_sizes");
    public static Command UninstallSizes { get; } = new("uninstall_sizes");

    /// <summary><c>playable</c>: with <paramref name="asIs"/> the file to play for the open song by the core's
    /// rule (an MP3's decoded copy, any other format's own file); without it a decoded copy of a format
    /// the player refuses.</summary>
    public static Command Playable(bool asIs) => asIs ? new("playable", ("as_is", true)) : new("playable");

    public static Command Quit { get; } = new("quit");

    public static Command Open(string path) => new("open", ("path", path));

    public static Command ExportMusicXml(string dest) => new("export_musicxml", ("dest", dest));

    /// <summary><c>track_cost</c>: what the shown side's track, or the song without its instrument to
    /// save or to play, costs now, with the question and the button the dialog shows.</summary>
    public static Command TrackCost(ExportPurpose purpose) => new("track_cost", ("purpose", Purposes.Wire(purpose)));

    /// <summary><c>export_track</c>: the shown side's track, or the song without its instrument
    /// (<paramref name="purpose"/> <see cref="ExportPurpose.Track"/> or <see cref="ExportPurpose.Without"/>).</summary>
    public static Command ExportTrack(string dest, ExportPurpose purpose) =>
        new("export_track", ("dest", dest), ("purpose", Purposes.Wire(purpose)));

    /// <summary><c>play_without</c>: makes the song without the shown instrument for playback.</summary>
    public static Command PlayWithout { get; } = new("play_without");

    /// <summary><c>set_uncertain_notes</c>: whether the notes the model was not sure of are drawn paler.</summary>
    public static Command SetUncertainNotes(bool on) => new("set_uncertain_notes", ("on", on));

    /// <summary><c>set_corrections_shown</c>: whether the corrections pane is open, kept for the next start.</summary>
    public static Command SetCorrectionsShown(bool on) => new("set_corrections_shown", ("on", on));

    /// <summary><c>show_instrument</c>: the switch "Drums, Piano".</summary>
    public static Command ShowInstrument(Instrument instrument) =>
        new("show_instrument", ("instrument", Instruments.Wire(instrument)));

    public static Command ForgetRecent(string path) => new("forget_recent", ("path", path));

    public static Command Pages(double width, double? zoom = null) =>
        zoom is null ? new("pages", ("width", width)) : new("pages", ("width", width), ("zoom", zoom));

    public static Command SetZoom(double zoom) => new("set_zoom", ("zoom", zoom));

    public static Command RemoveModels(bool everything) => new("remove_models", ("everything", everything));

    public static Command BackUp(string dest) => new("back_up", ("dest", dest));

    public static Command BackupSummary(string src) => new("backup_summary", ("src", src));

    public static Command Restore(string src) => new("restore", ("src", src));

    public static Command Uninstall(bool everything) => new("uninstall", ("everything", everything));

    /// <summary><c>check_update</c>: from the menu it always asks; <paramref name="atStart"/> only when the option is on.</summary>
    public static Command CheckUpdate(bool atStart = false) => new("check_update", ("at_start", atStart));

    public static Command SetCheckUpdates(bool on) => new("set_check_updates", ("on", on));

    /// <summary><c>whats_new</c> (release 20): the running release's news, for the menu entry.</summary>
    public static Command WhatsNew { get; } = new("whats_new");

    /// <summary><c>set_whats_new</c>: the box "Show what's new after an update".</summary>
    public static Command SetWhatsNew(bool on) => new("set_whats_new", ("on", on));

    /// <summary><c>set_graphics</c>: whether the separators run on the graphics card.</summary>
    public static Command SetGraphics(bool on) => new("set_graphics", ("on", on));

    /// <summary><c>set_notation_style</c>: how drums are written, for every song ("compact" or "gould").</summary>
    public static Command SetNotationStyle(string style) => new("set_notation_style", ("style", style));

    public static Command Jump(int bar, double at) => new("jump", ("bar", bar), ("at", at));

    public static Command StepBy(double at, int by) => new("step", ("at", at), ("by", by));

    /// <summary><c>correct</c>: exactly one change from the corrections controls.</summary>
    public static Command Correct(Correction change) => new("correct", (change.Key, change.Value));

    /// <summary><c>volumes</c>: <paramref name="hear"/> is <c>song</c>, <c>hits</c> or <c>both</c>;
    /// a slider's new value only when it moved.</summary>
    public static Command Volumes(string hear, double? song = null, double? hits = null)
    {
        var given = new List<(string, object?)> { ("hear", hear) };
        if (song is not null)
        {
            given.Add(("song", song));
        }
        if (hits is not null)
        {
            given.Add(("hits", hits));
        }
        return new Command("volumes", [.. given]);
    }

    /// <summary><c>volumes</c> for what to hear: its wire name is the lower-case one of <paramref name="hear"/>.</summary>
    public static Command Volumes(Hear hear, double? song = null, double? hits = null) =>
        Volumes(hear switch { Hear.Song => "song", Hear.Hits => "hits", _ => "both" }, song, hits);

    /// <summary>The command as one UTF-8 JSON line for <paramref name="id"/>, without the
    /// newline (the client adds <c>\n</c>, never <c>\r\n</c>).</summary>
    public string Line(int id)
    {
        using var buffer = new MemoryStream();
        using (var writer = new Utf8JsonWriter(buffer))
        {
            writer.WriteStartObject();
            writer.WriteNumber("id", id);
            writer.WriteString("cmd", Name);
            foreach (var (name, value) in arguments)
            {
                switch (value)
                {
                    case string text:
                        writer.WriteString(name, text);
                        break;
                    case bool flag:
                        writer.WriteBoolean(name, flag);
                        break;
                    case int number:
                        writer.WriteNumber(name, number);
                        break;
                    case double number:
                        writer.WriteNumber(name, number);
                        break;
                    default:
                        writer.WriteNull(name);
                        break;
                }
            }
            writer.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }

    public override string ToString() => Line(0);
}

/// <summary>One change of <c>correct</c> (as the Mac's <c>Correction</c>): a value, a stepper's
/// step (counted by the core from its newest values, so quick clicks are never lost), or Back
/// to Detected.</summary>
public sealed class Correction
{
    private Correction(string key, object value)
    {
        Key = key;
        Value = value;
    }

    public string Key { get; }

    public object Value { get; }

    public static Correction Detected { get; } = new("detected", true);

    public static Correction HalfTempo { get; } = new("tempo", "half");

    public static Correction NormalTempo { get; } = new("tempo", "normal");

    public static Correction DoubleTempo { get; } = new("tempo", "double");

    public static Correction BeatsPerBar(int beats) => new("beats_per_bar", beats);

    public static Correction BeatsPerBarBy(int step) => new("beats_per_bar_by", step);

    public static Correction FirstOne(int beat) => new("first_one", beat);

    public static Correction FirstOneBy(int step) => new("first_one_by", step);

    public static Correction Simplify(bool on) => new("simplify", on);

    public static Correction Repeats(bool on) => new("repeats", on);

    /// <summary>What a beat divides in: 2, 3, or 0 for "as detected".</summary>
    public static Correction DividedIn(int parts) => new("divided_in", parts);
}
