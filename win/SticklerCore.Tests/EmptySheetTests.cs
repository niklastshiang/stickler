namespace Stickler.Core.Tests;

/// <summary>A result without notes (SPEC.md "Say why a sheet is empty", design screen W12): the
/// state's <c>empty</c> and <c>can_export_sheet</c>,
/// and what the window, the exports, the sheet, the bar steps and the corrections make of it,
/// with the core played by <see cref="FakeCore"/> and the playback's fakes.</summary>
[TestClass]
public sealed class EmptySheetTests
{
    private const string NoDrums =
        "{\"reason\": \"no_drums\", \"title\": \"No Drums Found\", \"description\": \"Stickler heard no drums in this song.\"}";

    private const string NoBeat =
        "{\"reason\": \"no_beat\", \"title\": \"No Beat Found\", \"description\": \"Stickler heard drums, but no steady beat.\"}";

    private const string Controls =
        "{\"tempo\": \"normal\", \"beats_per_bar\": 4, \"fewer\": true, \"more\": true, \"first_one\": 1, \"first_one_label\": \"Beat 1\", "
        + "\"earlier\": false, \"later\": true, \"simplify\": true, \"repeats\": true, \"corrected\": false}";

    private const string Bars = "[{\"start\": 0.0, \"end\": 2.0, \"bar\": 1, \"label\": \"Bar 1 of 1\"}]";

    private const string PagesReply =
        "\"ok\": true, \"zoom\": 1.0, \"pages\": [{\"svg\": \"<svg/>\", \"width\": 800.0, \"height\": 300.0, \"bars\": []}]";

    private readonly List<FakeCore> cores = [];

    /// <summary>A result as the core sends it. <paramref name="empty"/> and
    /// <paramref name="exportSheet"/> are the fields' JSON; a sheet with notes has
    /// <paramref name="bars"/> and <paramref name="controls"/>, an empty one neither.</summary>
    private static string Result(
        string empty = NoDrums,
        string exportSheet = "false",
        string song = "Silence",
        string bars = "[]",
        string controls = "null") =>
        BridgeLines.Complete(
            "{\"kind\": \"result\", \"song\": \"C:\\\\Music\\\\" + song + ".wav\", \"title\": \"" + song + "\", \"subtitle\": \"Nobody\", "
            + "\"seconds\": 2.0, \"musicxml\": \"C:\\\\Cache\\\\" + song + ".musicxml\", "
            + $"\"clicks\": null, \"bars\": {bars}, \"controls\": {controls}, \"sheet\": 1, \"empty\": {empty}, "
            + $"\"can_open\": true, \"can_close\": true, \"can_export\": true, \"can_export_sheet\": {exportSheet}, \"can_show_instrument\": false}}");

    /// <summary>A sheet with notes, as the core sends it since <c>empty-sheet</c>.</summary>
    private static string Notes(string song = "Groove") => Result("null", "true", song, Bars, Controls);

    private static string State(int seq, string state) => $"{{\"event\": \"state\", \"seq\": {seq}, \"state\": {state}}}";

    private static Task<bool> Settled(Func<bool> condition) => Recorder.Eventually(condition, 10);

    private (AppModel Model, FakeCore Core) Running()
    {
        var model = new AppModel(
            ["en"],
            _ =>
            {
                var core = new FakeCore();
                cores.Add(core);
                return core;
            },
            work => work(),
            TimeSpan.FromMilliseconds(20));
        model.Launch();
        return (model, cores[^1]);
    }

    private (AppModel Model, FakeCore Core) Showing(string state)
    {
        var (model, core) = Running();
        core.Emit(State(1, state));
        return (model, core);
    }

    private static int PagesAsked(FakeCore core) =>
        core.All.Count(line => line.Contains("\"cmd\":\"pages\"", StringComparison.Ordinal));

    // decoding

    [TestMethod]
    public void AnEmptyResultSaysWhyInTheCoresWordsAndOffersNoSheet()
    {
        var state = AppState.Parse(Result());
        var result = (ResultScreen)state.Screen;
        Assert.AreEqual(new EmptySheet(EmptyReason.NoDrums, "No Drums Found", "Stickler heard no drums in this song."), result.Empty);
        Assert.IsNull(result.Controls);
        Assert.IsEmpty(result.Bars);
        Assert.IsTrue(state.Can.Export); // the drum track
        Assert.IsFalse(state.Can.ExportSheet);

        var beat = (ResultScreen)AppState.Parse(Result(NoBeat)).Screen;
        Assert.AreEqual(EmptyReason.NoBeat, beat.Empty!.Reason);
        Assert.AreEqual("No Beat Found", beat.Empty.Title);
        Assert.AreEqual("Stickler heard drums, but no steady beat.", beat.Empty.Description);
    }

    [TestMethod]
    public void ASheetWithNotesHasNoEmptyPageAndKeepsItsSheetExports()
    {
        var notes = AppState.Parse(Notes());
        Assert.IsNull(((ResultScreen)notes.Screen).Empty);
        Assert.IsTrue(notes.Can.ExportSheet);
        Assert.IsFalse(AppState.Parse(BridgeLines.Complete("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"H\", \"text\": \"T\", \"steps\": []}")).Can.ExportSheet);
        Assert.AreEqual(new Abilities(Open: true), AppState.Parse(BridgeLines.Complete("{\"kind\": \"empty\", \"can_open\": true}")).Can);

        // the core's own say wins over the drum track's
        Assert.IsFalse(AppState.Parse(Result(empty: "null", exportSheet: "false", bars: Bars, controls: Controls)).Can.ExportSheet);
    }

    [TestMethod]
    [DataRow("{\"reason\": \"no_song\", \"title\": \"T\", \"description\": \"D\"}", "false")]
    [DataRow("{\"reason\": \"no_drums\", \"title\": \"T\"}", "false")]
    [DataRow("\"no_drums\"", "false")]
    [DataRow(NoDrums, "\"no\"")]
    public void AnUnknownReasonAMissingTextOrAFieldOfAnotherKindIsUnreadable(string empty, string exportSheet) =>
        Assert.ThrowsExactly<UnreadableLineException>(() => AppState.Parse(Result(empty, exportSheet)));

    // the window

    [TestMethod]
    public void ItsPageStandsInPlaceOfTheSheetUnderTheSongsHeader()
    {
        var (model, core) = Showing(Result());
        Assert.AreEqual(Page.Result, WindowView.Page(model)); // the header and the playback bar stay
        Assert.IsTrue(WindowView.ShowsHeader(model));
        Assert.AreEqual("No Drums Found", WindowView.WhyEmpty(model)!.Title);
        Assert.AreEqual("Silence", model.Title);
        Assert.AreEqual("Nobody", model.Subtitle); // the artist only: the core's line

        core.Emit(State(2, Notes()));
        Assert.IsNull(WindowView.WhyEmpty(model));
        core.Emit(State(3, Result(NoBeat)));
        Assert.AreEqual(EmptyReason.NoBeat, WindowView.WhyEmpty(model)!.Reason);
        core.Emit(State(4, "{\"kind\": \"exporting\", \"song\": \"C:\\\\Music\\\\Silence.wav\", \"title\": \"Silence\", \"subtitle\": \"Nobody\", \"dest\": \"C:\\\\Out\\\\d.flac\", \"heading\": \"H\", \"steps\": []}"));
        Assert.IsNull(WindowView.WhyEmpty(model)); // the drum track's steps
        core.Emit(State(5, Result()));
        Assert.IsNotNull(WindowView.WhyEmpty(model));
        core.Stop(new CoreEnd(CoreEndReason.Exited, 1, "", []));
        Assert.IsNull(WindowView.WhyEmpty(model)); // the stopped page
    }

    [TestMethod]
    public void ExportOffersOnlyTheDrumTrackAndNothingIsCorrected()
    {
        var (empty, _) = Showing(Result());
        Assert.IsTrue(WindowView.CanExport(empty));
        Assert.IsFalse(WindowView.CanExportSheet(empty));
        Assert.IsNull(CorrectionsPane.Controls(empty));
        Assert.IsFalse(CorrectionsPane.Enabled(empty));
        Assert.IsFalse(CorrectionsPane.Presented(true, empty)); // remembered as open, not shown

        var (notes, core) = Showing(Notes());
        Assert.IsTrue(WindowView.CanExportSheet(notes));
        Assert.IsTrue(CorrectionsPane.Enabled(notes));
        core.Stop(new CoreEnd(CoreEndReason.Exited, 1, "", []));
        Assert.IsFalse(WindowView.CanExportSheet(notes));
    }

    [TestMethod]
    public async Task TheSheetsExportsAskNothingButTheDrumTrackIsSavedAsBefore()
    {
        var (model, core) = Showing(Result());
        var ask = new FakeAsk();
        var flows = new Flows(model, ask, Strings.English);
        Assert.IsNotNull(flows.Result);
        Assert.IsNull(flows.SheetResult);
        var printed = 0;
        await flows.ExportPdfAsync((_, _) =>
        {
            printed++;
            return Task.FromResult(true);
        });
        await flows.ExportMusicXmlAsync();
        await flows.OpenWithAsync();
        Assert.IsEmpty(ask.Asked);
        Assert.AreEqual(0, printed);

        core.Answer("track_cost", "\"ok\": true, \"minutes\": 1, \"text\": \"About a minute.\", \"download\": false, \"question\": \"Save the Drum Track?\", \"action\": \"Choose Where to Save…\"");
        core.Answer("file_names", "\"ok\": true, \"musicxml\": \"\", \"pdf\": \"\", \"track\": \"Silence (drums).flac\", \"without\": \"\"");
        await flows.ExportTrackAsync();
        Assert.AreEqual("save Silence (drums).flac [flac,wav]", ask.Asked[1]);
        Assert.IsTrue(await Settled(() => core.Sent.Any(line => line.Contains("export_track", StringComparison.Ordinal))));
        Assert.IsFalse(core.All.Any(line => line.Contains("a4_pages", StringComparison.Ordinal) || line.Contains("export_musicxml", StringComparison.Ordinal)));

        core.Emit(State(2, Notes()));
        Assert.IsNotNull(flows.SheetResult);
        await flows.OpenWithAsync();
        Assert.AreEqual(@"open with C:\Cache\Groove.musicxml", ask.Asked[^1]);
    }

    // the sheet

    [TestMethod]
    public async Task NoPagesAreAskedForAndTheZoomIsOff()
    {
        var (model, core) = Running();
        core.Answer("pages", PagesReply);
        model.Sheet.Resize(800);
        core.Emit(State(1, Notes()));
        Assert.IsTrue(await Settled(() => model.Sheet.Pages.Count == 1));
        Assert.IsTrue(model.Sheet.CanZoom);

        core.Emit(State(2, Result()));
        Assert.IsEmpty(model.Sheet.Pages);
        Assert.IsFalse(model.Sheet.CanZoom);
        model.Sheet.Resize(900);
        await Task.Delay(200); // longer than the settle time
        Assert.AreEqual(1, PagesAsked(core));

        core.Emit(State(3, Notes("Other")));
        Assert.IsTrue(await Settled(() => PagesAsked(core) == 2 && model.Sheet.Pages.Count == 1));
        var asked = core.All.Last(line => line.Contains("\"cmd\":\"pages\"", StringComparison.Ordinal));
        Assert.AreEqual(900.0, System.Text.Json.JsonElement.Parse(asked).GetProperty("width").GetDouble()); // the width it was given meanwhile
    }

    // the playback

    [TestMethod]
    public async Task TheSongPlaysButHasNoBarsToStepThrough()
    {
        var harness = PlaybackHarness.Playing(new FakePlayer());
        harness.Core.Emit(PlaybackHarness.PlayingResult(1, bars: []));
        Assert.IsTrue(await harness.Settled(() => PlaybackMenu.Enabled(harness.Model)));
        Assert.IsTrue(harness.Read(() => harness.Playback.CanPlay));
        Assert.IsFalse(harness.Read(() => harness.Playback.CanStep));
        Assert.IsFalse(harness.Read(() => PlaybackMenu.BarSteps(harness.Model)));
        Assert.IsTrue(harness.Read(() => PlaybackMenu.Enabled(harness.Model, PlaybackKey.Space)));
        Assert.IsTrue(harness.Read(() => PlaybackMenu.Enabled(harness.Model, PlaybackKey.Home)));
        Assert.IsFalse(harness.Read(() => PlaybackMenu.Enabled(harness.Model, PlaybackKey.Left)));
        Assert.IsFalse(harness.Read(() => PlaybackMenu.Enabled(harness.Model, PlaybackKey.Right)));
        Assert.AreEqual("", harness.Read(() => harness.Playback.Label));

        // the keys are not taken (the focus may use them), the bar buttons do nothing
        Assert.IsFalse(harness.Read(() => PlaybackMenu.Press(harness.Model, PlaybackKey.Right)));
        Assert.IsFalse(harness.Read(() => PlaybackMenu.Press(harness.Model, PlaybackKey.Left)));
        harness.Ui(harness.Playback.NextBar);
        harness.Ui(harness.Playback.PreviousBar);
        await harness.Quiet();
        Assert.IsEmpty(harness.Core.Asked("step"));

        // a song with bars steps again
        harness.Core.Emit(PlaybackHarness.PlayingResult(2, song: "/m/f.flac"));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanStep));
        Assert.IsTrue(harness.Read(() => PlaybackMenu.BarSteps(harness.Model)));
        Assert.IsTrue(harness.Read(() => PlaybackMenu.Enabled(harness.Model, PlaybackKey.Right)));
        harness.Core.Emit(PlaybackHarness.EmptyEvent(3));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanStep));
    }
    [TestMethod]
    public void AResultWithoutOneOfItsFieldsIsUnreadableWithTheFieldNamed()
    {
        var line = "{\"event\": \"state\", \"seq\": 1, \"state\": " + Notes() + "}";
        Assert.Contains("empty", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(line, "state.empty"))).Message);
        Assert.Contains("can_export_sheet", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(line, "state.can_export_sheet"))).Message);
        Assert.Contains("bars", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(line, "state.bars"))).Message);
        Assert.Contains("controls", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(line, "state.controls"))).Message);
        Assert.Contains("sheet", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(line, "state.sheet"))).Message);
    }
}
