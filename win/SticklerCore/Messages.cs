using System.Text.Json;

namespace Stickler.Core;

/// <summary>The protocol this client speaks (<c>docs/bridge.md</c>).</summary>
public static class BridgeProtocol
{
    public const int Version = 1;
}

/// <summary>The core's first line.</summary>
public sealed record Hello(int Protocol, string Version, string Language, bool HasNews, GraphicsChoice? Graphics = null);

/// <summary>The choice of the graphics card (SPEC.md, module <c>graphics-card</c>), in the core's words:
/// <c>Label</c> for the box and the menu entry, <c>Detail</c> under the box; <c>On</c> as it is stored.</summary>
public sealed record GraphicsChoice(string Label, string Detail, bool On)
{
    internal static GraphicsChoice? ReadOrNull(JsonElement holder) => Json.Opt(
        holder, "graphics", s => new GraphicsChoice(Json.Str(s, "label"), Json.Str(s, "detail"), Json.Bool(s, "on")));
}

/// <summary>What the What's New window says (<c>news</c> event and <c>whats_new</c> reply,
/// <c>docs/bridge.md</c>), translated by the core and shown as it is: the title is also the
/// notice's text, <c>On</c> is the box.</summary>
public sealed record NewsContent(
    string Title,
    string Headline,
    IReadOnlyList<string> Items,
    string Checkbox,
    bool On,
    string Button,
    string Notice,
    string NoticeButton)
{
    internal static NewsContent Read(JsonElement s) => new(
        Json.Str(s, "title"),
        Json.Str(s, "headline"),
        Json.List(s, "items", item => item.ValueKind == JsonValueKind.String ? item.GetString()! : throw new UnreadableLineException("a news item is not text")),
        Json.Str(s, "checkbox"),
        Json.Bool(s, "on"),
        Json.Str(s, "button"),
        Json.Str(s, "notice"),
        Json.Str(s, "notice_button"));
}

/// <summary>Where the core says What's New belongs (<c>form</c> of the <c>news</c> event).</summary>
public enum NewsForm
{
    /// <summary>The empty page is shown: the window opens over it.</summary>
    Window,

    /// <summary>A song's result is shown: a notice with "Show" first.</summary>
    Notice,
}

/// <summary>A recent song (<c>recent</c>): a missing one can only be removed.</summary>
public sealed record RecentRow(string Path, string Title, string Detail, bool Missing)
{
    internal static RecentRow Read(JsonElement s) =>
        new(Json.Str(s, "path"), Json.Str(s, "title"), Json.Str(s, "detail"), Json.Bool(s, "missing"));
}

/// <summary>A short message (the flyout after saving, other notes); <c>Opens</c> a file just saved;
/// <c>Update</c> a newer release, whose "Details" open the update dialog without asking again;
/// <c>Shows</c> the side the message is about ("The piano part is ready"), to switch to;
/// <c>News</c> the What's New window its "Show" opens.</summary>
public sealed record Notice(string Text, string? Opens, UpdateResult? Update = null, Instrument? Shows = null, NewsContent? News = null);

/// <summary>The result of a check for updates (<c>update</c> event, <c>docs/bridge.md</c>); the
/// texts are translated by the core and shown as they are.</summary>
public sealed record UpdateResult(
    UpdateStatus Status, int Current, string Url, string Heading, string Body, string Notice, bool Show)
{
    internal static UpdateResult Read(JsonElement s) => new(
        Json.Str(s, "status") switch
        {
            "newer" => UpdateStatus.Newer,
            "current" => UpdateStatus.Current,
            "failed" => UpdateStatus.Failed,
            var other => throw new UnreadableLineException($"an update's status \"{other}\""),
        },
        Json.Int(s, "current"),
        Json.Str(s, "url"),
        Json.Str(s, "heading"),
        Json.Str(s, "body"),
        Json.Str(s, "notice"),
        Json.Bool(s, "show"));
}

public enum UpdateStatus
{
    Newer,
    Current,
    Failed,
}

/// <summary>An error reply (<c>docs/bridge.md</c>, "Errors"); the message is translated.</summary>
public sealed record BridgeError(string Code, string Message);

/// <summary>One line from the core.</summary>
public abstract record Incoming
{
    /// <summary>Reads one line; a line that is neither an event nor a reply is an
    /// <see cref="UnreadableLineException"/>.</summary>
    public static Incoming Parse(string line)
    {
        try
        {
            return Read(Json.Parse(line));
        }
        catch (Exception error) when (error is InvalidOperationException or FormatException or KeyNotFoundException)
        {
            throw new UnreadableLineException("a field of an unexpected kind", error);
        }
    }

    private static Incoming Read(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            throw new UnreadableLineException("not a JSON object");
        }
        if (Json.Has(root, "event"))
        {
            var name = Json.Str(root, "event");
            if (name == "hello")
            {
                // a core of another protocol is refused (CoreClient) before its other fields are read
                var protocol = Json.Int(root, "protocol");
                return new HelloLine(protocol != BridgeProtocol.Version
                    ? new Hello(protocol, "", "", false)
                    : new Hello(
                        protocol,
                        Json.Str(root, "version"),
                        Json.Str(root, "language"),
                        Json.Bool(root, "has_news"),
                        GraphicsChoice.ReadOrNull(root)));
            }
            var seq = Json.Int(root, "seq");
            return name switch
            {
                "state" => new StateEvent(seq, AppState.Read(Json.Field(root, "state"))),
                "recent" => new RecentEvent(seq, Json.List(root, "rows", RecentRow.Read)),
                "notice" => new NoticeEvent(seq, new Notice(
                    Json.Str(root, "text"), Json.OptStr(root, "opens"), Shows: Instruments.ReadOrNull(root, "shows"))),
                "without" => new WithoutEvent(seq, Json.Str(root, "song"), Instruments.Read(root, "instrument"), Json.Str(root, "path")),
                "update" => new UpdateEvent(seq, Json.Bool(root, "at_start"), UpdateResult.Read(Json.Field(root, "result"))),
                "news" => new NewsEvent(
                    seq,
                    Json.Str(root, "form") switch
                    {
                        "window" => NewsForm.Window,
                        "notice" => NewsForm.Notice,
                        var other => throw new UnreadableLineException($"a news form \"{other}\""),
                    },
                    NewsContent.Read(Json.Field(root, "news"))),
                _ => new UnknownEvent(seq, name),
            };
        }
        if (Json.Has(root, "ok"))
        {
            return new ReplyLine(Reply.Read(root));
        }
        throw new UnreadableLineException("neither an event nor a reply");
    }
}

public sealed record HelloLine(Hello Hello) : Incoming;

public sealed record StateEvent(int Seq, AppState State) : Incoming;

public sealed record RecentEvent(int Seq, IReadOnlyList<RecentRow> Rows) : Incoming;

public sealed record NoticeEvent(int Seq, Notice Notice) : Incoming;

/// <summary>The answer to <c>check_update</c>, which came later; <c>AtStart</c> repeats the command's flag.</summary>
public sealed record UpdateEvent(int Seq, bool AtStart, UpdateResult Result) : Incoming;

/// <summary>What's New is due and the core is quiet (release 20): the window over the empty page, or a
/// notice for a song's result. Sent at most once per start.</summary>
public sealed record NewsEvent(int Seq, NewsForm Form, NewsContent News) : Incoming;

/// <summary>The song without the instrument is ready to play (release 18): made for <c>Song</c> and
/// <c>Instrument</c>, a WAV in the app's cache; played only while that song and side are shown.</summary>
public sealed record WithoutEvent(int Seq, string Song, Instrument Instrument, string Path) : Incoming;

/// <summary>An event this client does not know (a core from a newer release).</summary>
public sealed record UnknownEvent(int Seq, string Name) : Incoming;

public sealed record ReplyLine(Reply Reply) : Incoming;

/// <summary>The answer to one command. Its fields beyond <c>id</c>, <c>ok</c> and <c>error</c>
/// depend on the command: read them with the payload types' <c>From</c>.</summary>
public sealed class Reply
{
    private Reply(int? id, BridgeError? error, JsonElement fields)
    {
        Id = id;
        Error = error;
        Fields = fields;
    }

    /// <summary><c>null</c> when the core could not read the command's <c>id</c>.</summary>
    public int? Id { get; }

    public BridgeError? Error { get; }

    public bool Ok => Error is null;

    /// <summary>The whole reply as the core sent it.</summary>
    public JsonElement Fields { get; }

    public static Reply Parse(string line) => Read(Json.Parse(line));

    internal static Reply Read(JsonElement root)
    {
        BridgeError? error = null;
        if (!Json.Bool(root, "ok"))
        {
            error = Json.Has(root, "error")
                ? new BridgeError(Json.Str(Json.Field(root, "error"), "code"), Json.Str(Json.Field(root, "error"), "message"))
                : new BridgeError("internal", "");
        }
        return new Reply(Json.OptInt(root, "id"), error, root);
    }
}

/// <summary><c>track_cost</c>: what the track, or the song without its instrument, costs, said before
/// it starts, with the dialog's heading (<paramref name="Question"/>) and button (<paramref name="Action"/>).
/// 0 minutes: nothing to ask, the file or the separated stem is there.</summary>
public sealed record TrackCost(int Minutes, string Text, bool Download, string Question, string Action)
{
    public static TrackCost From(Reply reply) => new(
        Json.Int(reply.Fields, "minutes"),
        Json.Str(reply.Fields, "text"),
        Json.Bool(reply.Fields, "download"),
        Json.Str(reply.Fields, "question"),
        Json.Str(reply.Fields, "action"));
}

/// <summary><c>file_names</c>: the names the save dialogs propose, in the reader's language.</summary>
public sealed record FileNames(string MusicXml, string Pdf, string Track, string Without)
{
    public static FileNames From(Reply reply) => new(
        Json.Str(reply.Fields, "musicxml"),
        Json.Str(reply.Fields, "pdf"),
        Json.Str(reply.Fields, "track"),
        Json.Str(reply.Fields, "without"));
}

/// <summary><c>removal_sizes</c>: what "Remove Downloaded Models…" frees.</summary>
public sealed record RemovalSizes(string ModelsText)
{
    public static RemovalSizes From(Reply reply) => new(Json.Str(reply.Fields, "models_text"));
}

/// <summary><c>uninstall_sizes</c>: what "Uninstall Stickler…" frees.</summary>
public sealed record UninstallSizes(string KeepText)
{
    public static UninstallSizes From(Reply reply) => new(Json.Str(reply.Fields, "keep_text"));
}

/// <summary><c>backup_summary</c>: what a backup holds, with the restore's question.</summary>
public sealed record BackupSummary(string Text)
{
    public static BackupSummary From(Reply reply) => new(Json.Str(reply.Fields, "text"));
}

/// <summary>A written bar's rectangle on a page, in page pixels.</summary>
public sealed record BarBox(int Bar, double X, double Y, double Width, double Height)
{
    internal static BarBox Read(JsonElement s) => new(
        Json.Int(s, "bar"), Json.Double(s, "x"), Json.Double(s, "y"), Json.Double(s, "width"), Json.Double(s, "height"));
}

/// <summary>One engraved page: its SVG, its size in CSS pixels and its bars.</summary>
public sealed record SheetPage(string Svg, double Width, double Height, IReadOnlyList<BarBox> Bars)
{
    internal static SheetPage Read(JsonElement s) => new(
        Json.Str(s, "svg"), Json.Double(s, "width"), Json.Double(s, "height"), Json.List(s, "bars", BarBox.Read));
}

/// <summary><c>pages</c>: the sheet music at a width and note size.</summary>
public sealed record Pages(double Zoom, IReadOnlyList<SheetPage> Sheets)
{
    public static Pages From(Reply reply) =>
        new(Json.Double(reply.Fields, "zoom"), Json.List(reply.Fields, "pages", SheetPage.Read));
}

/// <summary><c>a4_pages</c>: the pages of the PDF (each A4 in its proportions) and its title.</summary>
public sealed record A4Pages(string Title, IReadOnlyList<SheetPage> Sheets)
{
    public static A4Pages From(Reply reply) =>
        new(Json.Str(reply.Fields, "title"), Json.List(reply.Fields, "pages", SheetPage.Read));
}

/// <summary><c>set_zoom</c>, <c>zoom_in</c>, <c>zoom_out</c>, <c>actual_size</c>: the new note size.</summary>
public sealed record Zoom(double Size, string Percent)
{
    public static Zoom From(Reply reply) =>
        new(Json.Double(reply.Fields, "zoom"), Json.Str(reply.Fields, "percent"));
}

/// <summary><c>settings</c>: the stored note size as the menu shows it and how drums are
/// written, "compact" or "gould" (the other settings are the playback's).</summary>
public sealed record SheetSettings(double Zoom, string Percent, string NotationStyle, bool UncertainNotes, bool CorrectionsShown)
{
    public static SheetSettings From(Reply reply) =>
        new(Json.Double(reply.Fields, "zoom"), Json.Str(reply.Fields, "percent"),
            Json.Str(reply.Fields, "notation_style"),
            Json.Bool(reply.Fields, "uncertain_notes"),
            Json.Bool(reply.Fields, "corrections_shown"));
}

/// <summary><c>set_corrections_shown</c>: the value now stored (the old one when it could not be saved).</summary>
public sealed record CorrectionsShownSetting(bool On)
{
    public static CorrectionsShownSetting From(Reply reply) => new(Json.Bool(reply.Fields, "corrections_shown"));
}

/// <summary><c>set_uncertain_notes</c>: the value now stored (the old one when it could not be saved).</summary>
public sealed record UncertainNotesSetting(bool On)
{
    public static UncertainNotesSetting From(Reply reply) => new(Json.Bool(reply.Fields, "uncertain_notes"));
}

/// <summary><c>set_notation_style</c>: the style now stored (the old one when it could not be saved).</summary>
public sealed record NotationStyleSetting(string Style)
{
    public static NotationStyleSetting From(Reply reply) => new(Json.Str(reply.Fields, "notation_style"));
}

/// <summary><c>settings</c>: the two volume sliders' stored values, 0 to 1 (the sheet reads the
/// note size from the same reply).</summary>
public sealed record PlaybackSettings(double SongVolume, double HitsVolume)
{
    public static PlaybackSettings From(Reply reply) =>
        new(Json.Double(reply.Fields, "song_volume"), Json.Double(reply.Fields, "hits_volume"));
}

/// <summary><c>jump</c>, <c>step</c>: the time to go to; <c>null</c> when the song never plays the bar.</summary>
public sealed record Seconds(double? Value)
{
    public static Seconds From(Reply reply) => new(Json.OptDouble(reply.Fields, "seconds"));
}

/// <summary><c>volumes</c>: the gains to play the song and the clicks with, 0 to 1.</summary>
public sealed record Gains(double Song, double Hits)
{
    public static Gains From(Reply reply) =>
        new(Json.Double(reply.Fields, "song"), Json.Double(reply.Fields, "hits"));
}

/// <summary><c>playable</c>: a copy of the song the player can read.</summary>
public sealed record Playable(string Path)
{
    public static Playable From(Reply reply) => new(Json.Str(reply.Fields, "path"));
}

/// <summary><c>whats_new</c>: the running release's news for the menu entry; null for a release without.</summary>
public sealed record NewsReply(NewsContent? News)
{
    public static NewsReply From(Reply reply) => new(Json.Opt(reply.Fields, "news", NewsContent.Read));
}

/// <summary><c>set_whats_new</c>: the value now stored (the old one when it could not be saved).</summary>
public sealed record WhatsNewSetting(bool On)
{
    public static WhatsNewSetting From(Reply reply) => new(Json.Bool(reply.Fields, "whats_new"));
}

/// <summary><c>set_graphics</c>: the choice as it is now stored; null without a card.</summary>
public sealed record GraphicsSetting(GraphicsChoice? Choice)
{
    public static GraphicsSetting From(Reply reply) => new(GraphicsChoice.ReadOrNull(reply.Fields));
}

/// <summary><c>check_update</c>: whether the core asks (false: at start with the option off).</summary>
public sealed record UpdateAsked(bool Checking)
{
    public static UpdateAsked From(Reply reply) => new(Json.Bool(reply.Fields, "checking"));
}

/// <summary><c>settings</c>: whether "Check at every start" is on.</summary>
public sealed record UpdateSettings(bool CheckUpdates)
{
    public static UpdateSettings From(Reply reply) => new(Json.Bool(reply.Fields, "check_updates"));
}
