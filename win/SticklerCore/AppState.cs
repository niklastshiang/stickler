using System.Text.Json;

namespace Stickler.Core;

/// <summary>The <c>can_*</c> fields (<c>docs/bridge.md</c>, "States"): which buttons and menu
/// items are enabled. A field the core does not send means "not allowed", except
/// <c>can_export_sheet</c>: a core from before <c>empty-sheet</c> does not send it, and every
/// result it shows has a sheet to export, so <paramref name="ExportSheet"/> follows
/// <paramref name="Export"/> then.</summary>
/// <param name="Export">There is a result: the Export menu.</param>
/// <param name="ExportSheet">The result has notes: its PDF and MusicXML (SPEC.md "Say why a
/// sheet is empty").</param>
/// <param name="ExportTrack">The drum or piano track can be saved: not while the piano is being
/// written. As <paramref name="Export"/> in a line of a core from before <c>piano-app</c>.</param>
/// <param name="ShowInstrument">The switch "Drums, Piano" works (SPEC.md, module <c>piano-app</c>).</param>
public sealed record Abilities(
    bool Open = false,
    bool Cancel = false,
    bool Retry = false,
    bool Close = false,
    bool Export = false,
    bool Agree = false,
    bool NotNow = false,
    bool RetrySetup = false,
    bool RemoveModels = false,
    bool ExportSheet = false,
    bool ExportTrack = false,
    bool ShowInstrument = false)
{
    internal static Abilities Read(JsonElement s) => new(
        Json.Flag(s, "can_open"),
        Json.Flag(s, "can_cancel"),
        Json.Flag(s, "can_retry"),
        Json.Flag(s, "can_close"),
        Json.Flag(s, "can_export"),
        Json.Flag(s, "can_agree"),
        Json.Flag(s, "can_not_now"),
        Json.Flag(s, "can_retry_setup"),
        Json.Flag(s, "can_remove_models"),
        Json.Has(s, "can_export_sheet") ? Json.Bool(s, "can_export_sheet") : Json.Flag(s, "can_export"),
        Json.Has(s, "can_export_track") ? Json.Bool(s, "can_export_track") : Json.Flag(s, "can_export"),
        Json.Flag(s, "can_show_instrument"));
}

/// <summary>The two sides of a song (SPEC.md, module <c>piano-app</c>; wire names <c>drums</c>,
/// <c>piano</c>).</summary>
public enum Instrument
{
    Drums,
    Piano,
}

/// <summary>Reading and writing an <see cref="Instrument"/>'s wire name.</summary>
internal static class Instruments
{
    public static string Wire(Instrument instrument) => instrument == Instrument.Piano ? "piano" : "drums";

    /// <summary>The field <paramref name="name"/>; null when the core does not send it.</summary>
    public static Instrument? Read(JsonElement s, string name) => Json.OptStr(s, name) switch
    {
        null => null,
        "drums" => Instrument.Drums,
        "piano" => Instrument.Piano,
        var other => throw new UnreadableLineException($"an instrument \"{other}\""),
    };
}

/// <summary>The song a page of its piano stands over: what its header and the playback bar need.</summary>
public sealed record OpenSong(string Title, string Subtitle, double Seconds)
{
    internal static OpenSong Read(JsonElement s) =>
        new(Json.Str(s, "title"), Json.Str(s, "subtitle"), Json.Double(s, "seconds"));
}

public enum StepProgress
{
    Waiting,
    Running,
    Done,
}

/// <summary>A row of the step list (setup, analysis, drum track). <c>Progress</c> is how far the
/// running step is, from 0 to 1 (a download's share of its size, a separation's share of its
/// segments), or null when it does not know; the bar under the row shows it.</summary>
public sealed record StepRow(string Id, string Label, string Detail, StepProgress State, double? Progress = null)
{
    internal static StepRow Read(JsonElement s) => new(
        Json.Str(s, "id"),
        Json.Str(s, "label"),
        Json.Str(s, "detail"),
        Json.Str(s, "state") switch
        {
            "waiting" => StepProgress.Waiting,
            "running" => StepProgress.Running,
            "done" => StepProgress.Done,
            var other => throw new UnreadableLineException($"a step's state \"{other}\""),
        },
        Json.OptDouble(s, "progress"));
}

/// <summary>One missing model on the consent dialog (W1).</summary>
public sealed record Model(string Id, string Name, string Does, string Licence, string Size)
{
    internal static Model Read(JsonElement s) => new(
        Json.Str(s, "id"), Json.Str(s, "name"), Json.Str(s, "does"), Json.Str(s, "licence"), Json.Str(s, "size"));
}

/// <summary>One bar of the song in played order (for the playback module).</summary>
public sealed record SongBar(double Start, double End, int Bar, string Label)
{
    internal static SongBar Read(JsonElement s) => new(
        Json.Double(s, "start"), Json.Double(s, "end"), Json.Int(s, "bar"), Json.Str(s, "label"));
}

/// <summary>A tempo correction: halved, as detected, or doubled (the enum cannot say <c>Double</c>, CA1720; wire names <c>half</c>,
/// <c>normal</c>, <c>double</c>).</summary>
public enum Tempo
{
    Halved,
    Normal,
    Doubled,
}

/// <summary>What the corrections controls show (SPEC.md "Mac corrections", scope 1): the wanted
/// values, the engraved ones where nothing is corrected, all decided by the core.</summary>
/// <param name="Fewer">Whether the bar can lose a beat (1 to 12); <paramref name="More"/> whether it can gain one.</param>
/// <param name="FirstOneLabel">"Beat 2", translated by the core.</param>
/// <param name="Earlier">Whether the first "one" can move to an earlier beat; <paramref name="Later"/> to a later one.</param>
/// <param name="Corrected">"Back to Detected" has something to undo.</param>
public sealed record CorrectionControls(
    Tempo Tempo,
    int BeatsPerBar,
    bool Fewer,
    bool More,
    int FirstOne,
    string FirstOneLabel,
    bool Earlier,
    bool Later,
    bool Simplify,
    bool Repeats,
    bool Corrected,
    int DividedIn = 0) // what a beat divides in: 2, 3, or 0 for "as detected"
{
    internal static CorrectionControls Read(JsonElement s) => new(
        Json.Str(s, "tempo") switch
        {
            "half" => Tempo.Halved,
            "normal" => Tempo.Normal,
            "double" => Tempo.Doubled,
            var other => throw new UnreadableLineException($"a tempo \"{other}\""),
        },
        Json.Int(s, "beats_per_bar"),
        Json.Bool(s, "fewer"),
        Json.Bool(s, "more"),
        Json.Int(s, "first_one"),
        Json.Str(s, "first_one_label"),
        Json.Bool(s, "earlier"),
        Json.Bool(s, "later"),
        Json.Bool(s, "simplify"),
        Json.Bool(s, "repeats"),
        Json.Bool(s, "corrected"),
        // absent in a line of a core from before compound time
        s.TryGetProperty("divided_in", out var parts) && parts.ValueKind == JsonValueKind.Number
            ? parts.GetInt32()
            : 0);
}

/// <summary>Why a result holds no note (SPEC.md "Say why a sheet is empty"): no hit was heard,
/// no piano, or notes but no beat to write them on (wire names <c>no_drums</c>, <c>no_piano</c>,
/// <c>no_beat</c>).</summary>
public enum EmptyReason
{
    NoDrums,
    NoBeat,
    NoPiano,
}

/// <summary>A result without notes (design screen W12): why, and the page's title and sentence,
/// translated by the core as a failure's are.</summary>
public sealed record EmptySheet(EmptyReason Reason, string Title, string Description)
{
    internal static EmptySheet Read(JsonElement s) => new(
        Json.Str(s, "reason") switch
        {
            "no_drums" => EmptyReason.NoDrums,
            "no_beat" => EmptyReason.NoBeat,
            "no_piano" => EmptyReason.NoPiano,
            var other => throw new UnreadableLineException($"an empty sheet's reason \"{other}\""),
        },
        Json.Str(s, "title"),
        Json.Str(s, "description"));
}

/// <summary>What the window shows: one screen of the core's states.</summary>
public abstract record Screen(string Kind)
{
    /// <summary>Which side of the song it belongs to; the drums in a line of an older core.</summary>
    public Instrument Side { get; init; }

    /// <summary>The open song a page of its piano stands over (its consent, steps or failure);
    /// null for everything else.</summary>
    public OpenSong? OpenSong { get; init; }
}

public sealed record EmptyScreen() : Screen("empty");

/// <summary>Something the PC lacks before anything can be downloaded (Windows: Microsoft's Visual C++
/// Redistributable): what to say, where to get it, and the link's words.</summary>
public sealed record Prerequisite(string Text, string Link, string Label)
{
    internal static Prerequisite Read(JsonElement s) =>
        new(Json.Str(s, "text"), Json.Str(s, "link"), Json.Str(s, "label"));
}

/// <summary>The consent: the core's words (<paramref name="Heading"/>, <paramref name="Intro"/>, and
/// <paramref name="Note"/>: how long the piano takes, or the drums' licence).</summary>
public sealed record ConsentScreen(
    string? Song, IReadOnlyList<Model> Models, string TotalSize, string Heading, string Intro, string? Note,
    Prerequisite? Needs = null, bool CheckUpdates = false) : Screen("consent");

public sealed record SettingUpScreen(string? Song, IReadOnlyList<StepRow> Steps, string Heading, string Text)
    : Screen("setting_up");

public sealed record SetupFailedScreen(
    string? Song, IReadOnlyList<StepRow> Steps, string Step, string Server, string Details) : Screen("setup_failed");

public sealed record AnalysingScreen(string Song, string Name, IReadOnlyList<StepRow> Steps, string Heading, string Text)
    : Screen("analysing");

public sealed record ResultScreen(
    string Song,
    string Title,
    string Subtitle,
    string Artist,
    double Seconds,
    int Tempo,
    IReadOnlyList<int> Meter,
    string MusicXml,
    string? Clicks,
    IReadOnlyList<SongBar> Bars,
    int Sheet = 0,
    CorrectionControls? Controls = null,
    bool Correcting = false,
    EmptySheet? Empty = null,
    Instrument? Writing = null, // the side being written behind this one
    bool OtherWritten = false, // the other side has its sheet already
    bool HasUncertain = false) : Screen("result"); // the model was not sure of some notes (release 18)

/// <summary>What an export's steps are for (<c>purpose</c>, release 18): the instrument's track, the
/// song without it saved, or the same made for playback (a <c>without</c> event follows).</summary>
public enum ExportPurpose
{
    Track,
    Without,
    Play,
}

/// <summary>The wire names of the purposes.</summary>
internal static class Purposes
{
    public static string Wire(ExportPurpose purpose) => purpose switch
    {
        ExportPurpose.Without => "without",
        ExportPurpose.Play => "play",
        _ => "track",
    };
}

public sealed record ExportingScreen(
    string Song, string Title, string Subtitle, string Dest, IReadOnlyList<StepRow> Steps, string Heading,
    ExportPurpose Purpose = ExportPurpose.Track) : Screen("exporting");

public enum FailureReason
{
    Unreadable,
    Analysis,
    Export,
}

public sealed record FailedScreen(
    string Song, string Name, FailureReason Reason, string Title, string Description, string Details) : Screen("failed");

/// <summary>A kind this client does not know (a core from a newer release): shown as nothing new.</summary>
public sealed record UnknownScreen(string Name) : Screen(Name);

/// <summary>The core's whole state (<c>docs/bridge.md</c>, "States"). Python decides it; C#
/// only draws it.</summary>
public sealed record AppState(Screen Screen, Abilities Can)
{
    public static AppState Empty { get; } = new(new EmptyScreen(), new Abilities(Open: true));

    public static AppState Parse(string json)
    {
        try
        {
            return Read(Json.Parse(json));
        }
        catch (Exception error) when (error is InvalidOperationException or FormatException or KeyNotFoundException)
        {
            throw new UnreadableLineException("a field of an unexpected kind", error);
        }
    }

    internal static AppState Read(JsonElement s)
    {
        var kind = Json.Str(s, "kind");
        Screen screen = kind switch
        {
            "empty" => new EmptyScreen(),
            "consent" => new ConsentScreen(
                Json.OptStr(s, "song"), Json.List(s, "models", Model.Read), Json.Str(s, "total_size"),
                Json.Str(s, "heading"), Json.Str(s, "intro"), Json.OptStr(s, "note"),
                Json.Has(s, "needs") ? Prerequisite.Read(Json.Field(s, "needs")) : null,
                Json.Flag(s, "check_updates")),
            "setting_up" => new SettingUpScreen(
                Json.OptStr(s, "song"), Json.List(s, "steps", StepRow.Read), Json.Str(s, "heading"), Json.Str(s, "text")),
            "setup_failed" => new SetupFailedScreen(
                Json.OptStr(s, "song"),
                Json.List(s, "steps", StepRow.Read),
                Json.Str(s, "step"),
                Json.Str(s, "server"),
                Json.Str(s, "details")),
            "analysing" => new AnalysingScreen(
                Json.Str(s, "song"), Json.Str(s, "name"), Json.List(s, "steps", StepRow.Read),
                Json.Str(s, "heading"), Json.Str(s, "text")),
            "result" => new ResultScreen(
                Json.Str(s, "song"),
                Json.Str(s, "title"),
                Json.Str(s, "subtitle"),
                Json.Str(s, "artist"),
                Json.Double(s, "seconds"),
                Json.Int(s, "tempo"),
                Json.List(s, "meter", e => e.GetInt32()),
                Json.Str(s, "musicxml"),
                Json.OptStr(s, "clicks"),
                Json.OptList(s, "bars", SongBar.Read),
                Json.OptInt(s, "sheet") ?? 0,
                Json.Has(s, "controls") ? CorrectionControls.Read(Json.Field(s, "controls")) : null,
                Json.Flag(s, "correcting"),
                Json.Has(s, "empty") ? EmptySheet.Read(Json.Field(s, "empty")) : null,
                Instruments.Read(s, "writing"),
                Json.Flag(s, "other_written"),
                Json.Flag(s, "has_uncertain")),
            "exporting" => new ExportingScreen(
                Json.Str(s, "song"),
                Json.Str(s, "title"),
                Json.Str(s, "subtitle"),
                Json.Str(s, "dest"),
                Json.List(s, "steps", StepRow.Read),
                Json.Str(s, "heading"),
                Json.OptStr(s, "purpose") switch
                {
                    null or "track" => ExportPurpose.Track,
                    "without" => ExportPurpose.Without,
                    "play" => ExportPurpose.Play,
                    var other => throw new UnreadableLineException($"an export's purpose \"{other}\""),
                }),
            "failed" => new FailedScreen(
                Json.Str(s, "song"),
                Json.Str(s, "name"),
                Json.Str(s, "reason") switch
                {
                    "unreadable" => FailureReason.Unreadable,
                    "analysis" => FailureReason.Analysis,
                    "export" => FailureReason.Export,
                    var other => throw new UnreadableLineException($"a failure's reason \"{other}\""),
                },
                Json.Str(s, "title"),
                Json.Str(s, "description"),
                Json.Str(s, "details")),
            _ => new UnknownScreen(kind),
        };
        screen = screen with
        {
            Side = Instruments.Read(s, "instrument") ?? Instrument.Drums,
            OpenSong = Json.Has(s, "open_song") ? OpenSong.Read(Json.Field(s, "open_song")) : null,
        };
        return new AppState(screen, Abilities.Read(s));
    }
}
