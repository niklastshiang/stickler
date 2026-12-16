using System.Text.Json;
using System.Text.RegularExpressions;

namespace Stickler.Core.Tests;

/// <summary>Every example line of <c>docs/bridge.md</c> (the same lines the Python doc test
/// checks) reads as the client means it, and every command the client writes is the
/// document's line.</summary>
[TestClass]
public sealed partial class ProtocolDocumentTests
{
    private static readonly string Document =
        File.ReadAllText(Path.Combine(Repo.Root, "docs", "bridge.md")).Replace("\r\n", "\n", StringComparison.Ordinal);

    /// <summary>The example blocks under each <c>##</c> section: (section, the block's lines).</summary>
    private static IEnumerable<(string Section, string Heading, string[] Lines)> Blocks()
    {
        var section = "";
        var heading = "";
        foreach (Match match in Parts().Matches(Document))
        {
            if (match.Groups["section"].Success)
            {
                section = match.Groups["section"].Value.Trim();
            }
            else if (match.Groups["heading"].Success)
            {
                heading = match.Groups["heading"].Value.Trim().Trim('`');
            }
            else
            {
                var lines = match.Groups["json"].Value.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
                yield return (section, heading, lines);
            }
        }
    }

    [TestMethod]
    public void EveryEventReadsAsItsKind()
    {
        var events = Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines).ToList();
        Assert.HasCount(7, events);
        foreach (var line in events)
        {
            var incoming = Incoming.Parse(line);
            Assert.IsNotInstanceOfType<UnknownEvent>(incoming, line);
            Assert.IsNotInstanceOfType<ReplyLine>(incoming, line);
        }
        var state = (StateEvent)Incoming.Parse(events[1]);
        Assert.AreEqual(1, state.Seq);
        Assert.AreEqual(AppState.Empty, state.State);
    }

    [TestMethod]
    public void EveryStateReadsAsAKnownScreenWithItsAbilities()
    {
        var states = Blocks().Where(b => b.Section == "States").ToList();
        Assert.HasCount(8, states);
        foreach (var (_, heading, lines) in states)
        {
            var state = AppState.Parse(lines.Single());
            Assert.AreEqual(heading, state.Screen.Kind);
            Assert.IsNotInstanceOfType<UnknownScreen>(state.Screen);
            Assert.IsTrue(state.Can.Open, heading);
        }
        var shown = AppState.Parse(states.Single(s => s.Heading == "result").Lines[0]);
        var result = (ResultScreen)shown.Screen;
        Assert.IsNull(result.Empty); // a sheet with notes, which can be exported
        Assert.IsTrue(shown.Can is { ExportSheet: true, ExportTrack: true, ShowInstrument: true });
        Assert.AreEqual(Instrument.Drums, result.Side);
        Assert.IsNull(result.Writing);
        Assert.IsFalse(AppState.Parse(states.Single(s => s.Heading == "exporting").Lines[0]).Can.ExportSheet);
        Assert.AreEqual("Survivor · ♩ = 109 · 4/4", result.Subtitle);
        Assert.AreEqual(12, result.Sheet);
        Assert.AreEqual(2.51, result.Bars[1].Start);
        Assert.AreEqual("4/4", string.Join("/", result.Meter));
    }

    [TestMethod]
    public void EveryCommandIsTheDocumentsLineAndItsReplyReads()
    {
        var commands = Blocks().Where(b => b.Section == "Commands").ToList();
        Assert.IsGreaterThanOrEqualTo(30, commands.Count);
        foreach (var (_, name, lines) in commands)
        {
            using var sent = JsonDocument.Parse(lines[0]);
            var id = sent.RootElement.GetProperty("id").GetInt32();
            var command = Build(name, sent.RootElement);
            Assert.AreEqual(name, command.Name);
            using var written = JsonDocument.Parse(command.Line(id));
            Assert.IsTrue(JsonElement.DeepEquals(sent.RootElement, written.RootElement), $"{lines[0]} ≠ {command.Line(id)}");
            var reply = Reply.Parse(lines[1]);
            Assert.AreEqual(id, reply.Id);
            Assert.IsTrue(reply.Ok, name);
        }
    }

    [TestMethod]
    public void EveryCorrectionIsOneKeyOfCorrect()
    {
        string Line(Correction change) => Command.Correct(change).Line(31);
        Assert.AreEqual("""{"id":31,"cmd":"correct","tempo":"half"}""", Line(Correction.HalfTempo));
        Assert.AreEqual("""{"id":31,"cmd":"correct","tempo":"normal"}""", Line(Correction.NormalTempo));
        Assert.AreEqual("""{"id":31,"cmd":"correct","tempo":"double"}""", Line(Correction.DoubleTempo));
        Assert.AreEqual("""{"id":31,"cmd":"correct","beats_per_bar":3}""", Line(Correction.BeatsPerBar(3)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","beats_per_bar_by":-1}""", Line(Correction.BeatsPerBarBy(-1)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","first_one":2}""", Line(Correction.FirstOne(2)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","first_one_by":1}""", Line(Correction.FirstOneBy(1)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","simplify":false}""", Line(Correction.Simplify(false)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","repeats":true}""", Line(Correction.Repeats(true)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","detected":true}""", Line(Correction.Detected));
        Assert.AreEqual("""{"id":31,"cmd":"correct","divided_in":3}""", Line(Correction.DividedIn(3)));
        Assert.AreEqual("""{"id":31,"cmd":"correct","divided_in":0}""", Line(Correction.DividedIn(0)));
    }

    [TestMethod]
    public void TheRepliesWithFieldsReadAsTheirPayloads()
    {
        string ReplyOf(string name) => Blocks().Single(b => b.Section == "Commands" && b.Heading == name).Lines[1];
        var cost = TrackCost.From(Reply.Parse(ReplyOf("track_cost")));
        Assert.AreEqual(8, cost.Minutes);
        Assert.IsTrue(cost.Download);
        Assert.AreEqual("Save the Song Without the Drums?", cost.Question);
        Assert.AreEqual("Choose Where to Save…", cost.Action);
        Assert.AreEqual(
            new FileNames("Eye of the Tiger.musicxml", "Eye of the Tiger.pdf", "Eye of the Tiger (drums).flac", "Eye of the Tiger (without drums).flac"),
            FileNames.From(Reply.Parse(ReplyOf("file_names"))));
        Assert.AreEqual(2213400000, RemovalSizes.From(Reply.Parse(ReplyOf("removal_sizes"))).Everything);
        Assert.AreEqual(12, BackupSummary.From(Reply.Parse(ReplyOf("backup_summary"))).Songs);
        Assert.StartsWith("This removes", UninstallSizes.From(Reply.Parse(ReplyOf("uninstall_sizes"))).KeepText);
        var pages = Pages.From(Reply.Parse(ReplyOf("pages")));
        Assert.AreEqual(1.25, pages.Zoom);
        Assert.AreEqual(800.0, pages.Sheets.Single().Width);
        Assert.AreEqual(new BarBox(2, 310.35, 37.85, 154.9, 72.0), pages.Sheets.Single().Bars[1]);
        Assert.StartsWith("<svg", pages.Sheets.Single().Svg);
        var a4 = A4Pages.From(Reply.Parse(ReplyOf("a4_pages")));
        Assert.AreEqual("Eye of the Tiger", a4.Title);
        Assert.AreEqual(1485.0, a4.Sheets.Single().Height);
        Assert.AreEqual(new SheetSettings(1.0, "100%"), SheetSettings.From(Reply.Parse(ReplyOf("settings"))));
        Assert.AreEqual(new UpdateAsked(true), UpdateAsked.From(Reply.Parse(ReplyOf("check_update"))));
        Assert.AreEqual(new UpdateSettings(false), UpdateSettings.From(Reply.Parse(ReplyOf("settings"))));
        var shown = NewsReply.From(Reply.Parse(ReplyOf("whats_new"))).News!;
        Assert.AreEqual(20, shown.Release);
        Assert.AreEqual(2, shown.Items.Count);
        Assert.AreEqual("Show", shown.NoticeButton);
        Assert.AreEqual(new WhatsNewSetting(false), WhatsNewSetting.From(Reply.Parse(ReplyOf("set_whats_new"))));
        var news = Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines).Select(Incoming.Parse).OfType<NewsEvent>().Single();
        Assert.AreEqual(NewsForm.Window, news.Form);
        Assert.AreEqual(shown.Title, news.News.Title); // the reply is the same object as the event's
        CollectionAssert.AreEqual(shown.Items.ToArray(), news.News.Items.ToArray());
        Assert.IsTrue(Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines).Select(Incoming.Parse).OfType<HelloLine>().Single().Hello.HasNews);
        var update = Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines).Select(Incoming.Parse).OfType<UpdateEvent>().Single();
        Assert.AreEqual(UpdateStatus.Newer, update.Result.Status);
        Assert.AreEqual("Stickler 12 is available", update.Result.Notice);
        Assert.AreEqual(new Zoom(1.25, "125%"), Zoom.From(Reply.Parse(ReplyOf("zoom_in"))));
        Assert.AreEqual(new Zoom(1.5, "150%"), Zoom.From(Reply.Parse(ReplyOf("set_zoom"))));
        Assert.AreEqual(new NotationStyleSetting("gould"), NotationStyleSetting.From(Reply.Parse(ReplyOf("set_notation_style"))));
        Assert.AreEqual(new UncertainNotesSetting(false), UncertainNotesSetting.From(Reply.Parse(ReplyOf("set_uncertain_notes"))));
        Assert.IsTrue(SheetSettings.From(Reply.Parse(ReplyOf("settings"))).UncertainNotes);
        Assert.AreEqual(new CorrectionsShownSetting(true), CorrectionsShownSetting.From(Reply.Parse(ReplyOf("set_corrections_shown"))));
        var made = Blocks().Where(b => b.Section == "Events").SelectMany(b => b.Lines).Select(Incoming.Parse).OfType<WithoutEvent>().Single();
        Assert.AreEqual(Instrument.Drums, made.Instrument);
        Assert.EndsWith("-drums.wav", made.Path);
        var exporting = (ExportingScreen)AppState.Parse(Blocks().Single(b => b.Section == "States" && b.Heading == "exporting").Lines[0]).Screen;
        Assert.AreEqual(ExportPurpose.Track, exporting.Purpose);
        Assert.IsTrue(((ResultScreen)AppState.Parse(Blocks().Single(b => b.Section == "States" && b.Heading == "result").Lines[0]).Screen).HasUncertain);
    }

    [TestMethod]
    public void ThePlaybackRepliesReadAsTheirPayloadsAndTheirCommandsAreTheDocumentsLines()
    {
        string[] Lines(string name) => Blocks().Single(b => b.Section == "Commands" && b.Heading == name).Lines;
        Assert.AreEqual(new Seconds(2.51), Seconds.From(Reply.Parse(Lines("jump")[1])));
        Assert.AreEqual(new Seconds(4.71), Seconds.From(Reply.Parse(Lines("step")[1])));
        Assert.AreEqual(new Seconds(null), Seconds.From(Reply.Parse("{\"id\": 27, \"ok\": true, \"seconds\": null}")));
        Assert.AreEqual(new Gains(0.0, 1.0), Gains.From(Reply.Parse(Lines("volumes")[1])));
        Assert.StartsWith("/Users/me/Library/Caches/Stickler/playable/", Playable.From(Reply.Parse(Lines("playable")[1])).Path);
        Assert.AreEqual(new PlaybackSettings(0.7, 1.0), PlaybackSettings.From(Reply.Parse(Lines("settings")[1])));

        // the typed `volumes` writes the same line as the text one, for each wire name
        Assert.AreEqual(Command.Volumes("hits", 0.6).Line(29), Command.Volumes(Hear.Hits, 0.6).Line(29));
        Assert.AreEqual(Lines("volumes")[0].Replace(" ", "", StringComparison.Ordinal), Command.Volumes(Hear.Hits, 0.6).Line(29));
        Assert.AreEqual(Command.Volumes("song", hits: 0.5).Line(1), Command.Volumes(Hear.Song, hits: 0.5).Line(1));
        Assert.AreEqual(Command.Volumes("both").Line(1), Command.Volumes(Hear.Both).Line(1));
    }

    [TestMethod]
    public void TheErrorReplyOfTheLifetimeSectionReads()
    {
        var replies = Blocks().First(b => b.Section == "Lines and lifetime").Lines;
        Assert.IsTrue(Reply.Parse(replies[0]).Ok);
        var refused = Reply.Parse(replies[1]);
        Assert.AreEqual(new BridgeError("not_now", "This is not possible right now."), refused.Error);
    }

    /// <summary>The client's command for a document line, built from its arguments.</summary>
    private static Command Build(string name, JsonElement line)
    {
        string S(string key) => line.GetProperty(key).GetString()!;
        double D(string key) => line.GetProperty(key).GetDouble();
        bool B(string key) => line.GetProperty(key).GetBoolean();
        bool? OptB(string key) => line.TryGetProperty(key, out var value) ? value.GetBoolean() : null;
        int I(string key) => line.GetProperty(key).GetInt32();
        double? Opt(string key) => line.TryGetProperty(key, out var value) ? value.GetDouble() : null;
        return name switch
        {
            "start" => Command.Start,
            "agree" => Command.Agree(OptB("check_updates")),
            "not_now" => Command.NotNow(OptB("check_updates")),
            "retry_setup" => Command.RetrySetup,
            "open" => Command.Open(S("path")),
            "cancel" => Command.Cancel,
            "retry" => Command.Retry,
            "close" => Command.Close,
            "pages" => Command.Pages(D("width"), Opt("zoom")),
            "a4_pages" => Command.A4Pages,
            "export_musicxml" => Command.ExportMusicXml(S("dest")),
            "track_cost" => Command.TrackCost(Enum.Parse<ExportPurpose>(S("purpose"), ignoreCase: true)),
            "export_track" => Command.ExportTrack(S("dest"), Enum.Parse<ExportPurpose>(S("purpose"), ignoreCase: true)),
            "file_names" => Command.FileNames,
            "backup_name" => Command.BackupName,
            "show_instrument" => Command.ShowInstrument(Enum.Parse<Instrument>(S("instrument"), ignoreCase: true)),
            "forget_recent" => Command.ForgetRecent(S("path")),
            "settings" => Command.Settings,
            "set_zoom" => Command.SetZoom(D("zoom")),
            "zoom_in" => Command.ZoomIn,
            "zoom_out" => Command.ZoomOut,
            "actual_size" => Command.ActualSize,
            "removal_sizes" => Command.RemovalSizes,
            "remove_models" => Command.RemoveModels(B("everything")),
            "back_up" => Command.BackUp(S("dest")),
            "backup_summary" => Command.BackupSummary(S("src")),
            "restore" => Command.Restore(S("src")),
            "uninstall_sizes" => Command.UninstallSizes,
            "uninstall" => Command.Uninstall(B("everything")),
            "jump" => Command.Jump(I("bar"), D("at")),
            "step" => Command.StepBy(D("at"), I("by")),
            "volumes" => Command.Volumes(S("hear"), Opt("song"), Opt("hits")),
            "playable" => Command.Playable(OptB("as_is") ?? false),
            "correct" when S("tempo") == "half" => Command.Correct(Correction.HalfTempo),
            "check_update" => Command.CheckUpdate(B("at_start")),
            "set_check_updates" => Command.SetCheckUpdates(B("on")),
            "whats_new" => Command.WhatsNew,
            "set_whats_new" => Command.SetWhatsNew(B("on")),
            "set_notation_style" => Command.SetNotationStyle(S("style")),
            "play_without" => Command.PlayWithout,
            "set_uncertain_notes" => Command.SetUncertainNotes(B("on")),
            "set_corrections_shown" => Command.SetCorrectionsShown(B("on")),
            "quit" => Command.Quit,
            _ => throw new AssertFailedException($"the client has no command \"{name}\""),
        };
    }

    [GeneratedRegex(@"^## (?<section>[^\n]+)$|^### (?<heading>[^\n]+)$|```json\n(?<json>.*?)```", RegexOptions.Multiline | RegexOptions.Singleline)]
    private static partial Regex Parts();
}
