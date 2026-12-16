using System.Text.Json.Nodes;

namespace Stickler.Core.Tests;

/// <summary>Playing without the instrument, exporting the song without it and the switch "Uncertain
/// Notes" (SPEC.md "Play without your instrument, and uncertain notes", release 18, decisions 8 to
/// 13), with the core and the player played by the fakes of the playback tests.</summary>
[TestClass]
public sealed class WithoutTests
{
    private const string Song = "/m/e.flac";
    private const string Made = "/cache/without/e-drums.wav";

    private static string WithoutLine(int seq, string song = Song, string instrument = "drums", string path = Made) =>
        $"{{\"event\": \"without\", \"seq\": {seq}, \"song\": \"{song}\", \"instrument\": \"{instrument}\", \"path\": \"{path}\"}}";

    private static string Result(int seq, string instrument = "drums", string song = Song, bool uncertain = false, string extra = "") =>
        $"{{\"event\": \"state\", \"seq\": {seq}, \"state\": {{\"kind\": \"result\", \"instrument\": \"{instrument}\", \"song\": \"{song}\", "
        + "\"title\": \"E\", \"subtitle\": \"S\", \"artist\": \"\", \"seconds\": 12.0, \"tempo\": 109, \"meter\": [4, 4], "
        + $"\"musicxml\": \"/c/{instrument}.musicxml\", \"clicks\": \"/c/{instrument}.wav\", \"bars\": [], \"has_uncertain\": {(uncertain ? "true" : "false")}, \"can_open\": true, \"can_close\": true, \"can_export\": true{extra}}}}}";

    private static string Exporting(int seq, string purpose) =>
        $"{{\"event\": \"state\", \"seq\": {seq}, \"state\": {{\"kind\": \"exporting\", \"song\": \"{Song}\", \"title\": \"E\", \"subtitle\": \"S\", \"dest\": \"/cache/without/e-drums.wav\", \"purpose\": \"{purpose}\", \"heading\": \"H\", \"steps\": []}}}}";

    private static async Task<PlaybackHarness> Ready(FakePlayer player)
    {
        var harness = PlaybackHarness.Playing(player);
        harness.Core.Emit(Result(1));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
        return harness;
    }

    private static async Task<PlaybackHarness> Playing(FakePlayer player)
    {
        var harness = await Ready(player);
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        return harness;
    }

    [TestMethod]
    public async Task TheSwitchWorksWithAResultAndIsOffAtFirst()
    {
        var harness = PlaybackHarness.Playing(new FakePlayer());
        Assert.IsFalse(harness.Read(() => harness.Playback.CanWithout));
        harness.Core.Emit(Result(1));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanWithout));
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
    }

    [TestMethod]
    public async Task TheSwitchWaitsWhileThePianoOrACorrectionIsBeingWrittenAndOnItsPageAndWithoutAPlayer()
    {
        var harness = await Ready(new FakePlayer());
        harness.Core.Emit(Result(2, extra: ", \"writing\": \"piano\""));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanWithout));
        harness.Core.Emit(Result(3, extra: ", \"correcting\": true"));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanWithout));
        harness.Core.Emit(Result(4));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanWithout));

        var silent = new PlaybackHarness(null);
        silent.Ui(silent.Model.Launch);
        silent.Core.Emit(Result(1));
        silent.Flush();
        Assert.IsFalse(silent.Read(() => silent.Playback.CanWithout));
    }

    [TestMethod]
    public async Task HitsOnlyGreysTheSwitchOutAndKeepsItsState()
    {
        var player = new FakePlayer();
        var harness = await Ready(player);
        harness.Ui(harness.Playback.PlayWithout);
        Assert.IsTrue(harness.Read(() => harness.Playback.Without));

        harness.Ui(() => harness.Playback.SetHear(Hear.Hits));
        Assert.IsFalse(harness.Read(() => harness.Playback.CanWithout));
        Assert.IsTrue(harness.Read(() => harness.Playback.Without));
        harness.Ui(() => harness.Playback.SetHear(Hear.Song));
        Assert.IsTrue(harness.Read(() => harness.Playback.CanWithout));
        Assert.IsTrue(harness.Read(() => harness.Playback.Without));
    }

    [TestMethod]
    public async Task TurningItOnAsksTheCoreAndPlaysTheMadeFileWhereTheSongWasThenTheOriginalAgain()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        player.Position = 4.5;

        harness.Ui(harness.Playback.PlayWithout);
        await harness.Quiet();
        Assert.AreEqual(1, harness.Count("play_without"));
        Assert.HasCount(1, player.Loads); // nothing yet: the file is not made

        harness.Core.Emit(WithoutLine(2));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2));
        Assert.AreEqual((Made, "/c/drums.wav"), player.Loads[1]);
        Assert.AreEqual(4.5, player.Seeks[^1]); // where it was
        Assert.IsTrue(player.IsPlaying);

        harness.Ui(harness.Playback.StopWithout);
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
        Assert.AreEqual((Song, "/c/drums.wav"), player.Loads[2]);
        Assert.IsTrue(player.IsPlaying);
        Assert.AreEqual(1, harness.Count("play_without")); // turning it off asks the core nothing
    }

    [TestMethod]
    public async Task TheSongIsLoadedAsTheMadeFileWhenItWasNotLoadedBefore()
    {
        var player = new FakePlayer();
        var harness = await Ready(player);
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(2));
        await harness.Quiet();
        Assert.IsEmpty(player.Loads); // not loaded, so nothing to swap

        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual((Made, "/c/drums.wav"), player.Loads.Single());

        // turned off, the song itself was never opened: the player lets go and plays on from the same place
        player.Position = 3;
        harness.Ui(harness.Playback.StopWithout);
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2 && harness.Playback.Playing));
        Assert.AreEqual(Song, player.Loads[1].Song);
        Assert.AreEqual(1, player.Releases);
        Assert.AreEqual(3.0, player.Seeks[^1]);
    }

    [TestMethod]
    public async Task AFileMadeForAnotherSongSideOrAnOffSwitchIsNotPlayed()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        harness.Core.Emit(WithoutLine(2)); // the switch is off
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(3, song: "/m/other.flac"));
        harness.Core.Emit(WithoutLine(4, instrument: "piano"));
        await harness.Quiet();
        Assert.HasCount(1, player.Loads);

        harness.Ui(harness.Playback.StopWithout); // off again before the file comes
        harness.Core.Emit(WithoutLine(5));
        await harness.Quiet();
        Assert.HasCount(1, player.Loads);
    }

    [TestMethod]
    public async Task AnotherSongOrTheOtherInstrumentTurnsItOffAndTheSongPlaysAgain()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(2));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2));

        harness.Core.Emit(Result(3, instrument: "piano")); // the other side: other clicks as well
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Without));
        Assert.AreEqual((Song, "/c/piano.wav"), player.Loads[^1]);

        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(4, instrument: "piano", path: "/cache/without/e-piano.wav"));
        Assert.IsTrue(await harness.Settled(() => player.Loads[^1].Song == "/cache/without/e-piano.wav"));
        harness.Core.Emit(Result(5, song: "/m/other.flac"));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Without));
        harness.Core.Emit(EmptyState(6));
        harness.Flush();
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
    }

    private static string EmptyState(int seq) => PlaybackHarness.EmptyEvent(seq);

    [TestMethod]
    public async Task SwitchingTheSideWithTheSameClicksPlaysTheSongAgain()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(2));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2));
        // the other side has the same clicks file: only the song changes back
        harness.Core.Emit(Result(3, instrument: "piano").Replace("/c/piano.wav", "/c/drums.wav", StringComparison.Ordinal));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 3));
        Assert.AreEqual((Song, "/c/drums.wav"), player.Loads[2]);
    }

    [TestMethod]
    public async Task ARefusedPlayWithoutTurnsTheSwitchOffAndSaysWhy()
    {
        var harness = await Ready(new FakePlayer());
        var gate = new Gate();
        harness.Core.Queue("play_without", PlaybackHarness.Refusal("Not now."), gate.Opened);
        harness.Ui(harness.Playback.PlayWithout);
        Assert.IsTrue(harness.Read(() => harness.Playback.Without)); // on from the press
        gate.Release();
        await harness.Quiet();
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
        Assert.AreEqual("Not now.", harness.Read(() => harness.Model.Notice)?.Text);
    }

    [TestMethod]
    public async Task CancelOnTheStepsThatMakeItTurnsTheSwitchOffButNotTheTrackExportsCancel()
    {
        var harness = await Ready(new FakePlayer());
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(Exporting(2, "play"));
        harness.Flush();
        Assert.IsTrue(harness.Read(() => harness.Playback.Without));
        harness.Ui(harness.Model.Cancel);
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
        Assert.IsTrue(await harness.Settled(() => harness.Count("cancel") == 1));

        harness.Core.Emit(Result(3));
        harness.Flush();
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(Exporting(4, "track"));
        harness.Flush();
        harness.Ui(harness.Model.Cancel);
        Assert.IsTrue(harness.Read(() => harness.Playback.Without));
        Assert.IsTrue(await harness.Settled(() => harness.Count("cancel") == 2));
    }

    [TestMethod]
    public async Task TheMadeFileIsTakenAfterTheStepsToo()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(Exporting(2, "play"));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Playing)); // paused for the steps
        harness.Core.Emit(Result(3));
        harness.Core.Emit(WithoutLine(4));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2));
        Assert.AreEqual(Made, player.Loads[1].Song);
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
    }

    [TestMethod]
    public async Task AMadeFileTheSystemCannotReadLeavesTheSongPlaying()
    {
        var player = new FakePlayer();
        var harness = PlaybackHarness.Playing(player);
        player.Unreadable(Made);
        harness.Core.Emit(Result(1));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(WithoutLine(2));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
        Assert.AreEqual(Song, player.Loads.Single().Song);
    }

    // the Playback menu and the bar's toggle

    [TestMethod]
    public async Task TheMenuEntryFollowsTheShownInstrumentAndIsCheckedWhenOn()
    {
        var harness = await Ready(new FakePlayer());
        var drums = harness.Read(() => PlaybackMenu.Without(harness.Playback, Strings.English));
        Assert.AreEqual(new PlaybackMenu.WithoutToggle("Without Drums", "Play the song without its drums", false, true), drums);
        harness.Ui(harness.Playback.PlayWithout);
        Assert.IsTrue(harness.Read(() => PlaybackMenu.Without(harness.Playback, Strings.English)).IsChecked);
        harness.Core.Emit(Result(2, instrument: "piano"));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Side == Instrument.Piano));
        var piano = harness.Read(() => PlaybackMenu.Without(harness.Playback, Strings.English));
        Assert.AreEqual(new PlaybackMenu.WithoutToggle("Without Piano", "Play the song without its piano", false, true), piano);
    }

    [TestMethod]
    public async Task TheMenuEntryIsDisabledWhileHitsIsChosen()
    {
        var harness = await Ready(new FakePlayer());
        harness.Ui(() => harness.Playback.SetHear(Hear.Hits));
        Assert.IsFalse(harness.Read(() => PlaybackMenu.Without(harness.Playback, Strings.English)).IsEnabled);
    }

    [TestMethod]
    public void TheNewTextsAreTranslated()
    {
        var german = Strings.Load(Path.Combine(Repo.Root, "win", "Stickler", "Strings"), ["de-DE"]);
        foreach (var text in new[]
        {
            "Without Drums", "Without Piano", "Play the song without its drums", "Play the song without its piano",
            "Song without Drums…", "Song without Piano…",
            "Uncertain Notes", "Paler on the screen, not in the PDF",
        })
        {
            Assert.AreNotEqual(text, german.Text(text), text);
        }
    }

    // the flows

    private sealed class Flow
    {
        public Flow(PlaybackHarness harness)
        {
            Harness = harness;
            Ask = new FakeAsk();
            Flows = new Flows(harness.Model, Ask, Strings.English);
        }

        public PlaybackHarness Harness { get; }

        public FakeAsk Ask { get; }

        public Flows Flows { get; }
    }

    private const string Free =
        "\"ok\": true, \"minutes\": 0, \"text\": \"\", \"download\": false, \"question\": \"Play Without the Drums?\", \"action\": \"Separate the Drums\"";

    private const string Names =
        "\"ok\": true, \"musicxml\": \"e.musicxml\", \"pdf\": \"e.pdf\", \"track\": \"e (drums).flac\", \"without\": \"e (without drums).flac\"";

    private static async Task<Flow> Flowing(string cost = Free)
    {
        var harness = await Ready(new FakePlayer());
        harness.Core.Answer("track_cost", cost);
        harness.Core.Answer("file_names", Names);
        return new Flow(harness);
    }

    private const string Costly =
        "\"ok\": true, \"minutes\": 8, \"text\": \"About 8 minutes. Afterwards the song plays without its drums at once.\", \"download\": true, "
        + "\"question\": \"Play Without the Drums?\", \"action\": \"Separate the Drums\"";

    private const string CostlyPiano =
        "\"ok\": true, \"minutes\": 8, \"text\": \"About 8 minutes.\", \"download\": true, "
        + "\"question\": \"Play Without the Piano?\", \"action\": \"Separate the Piano\"";

    [TestMethod]
    public async Task WhenNothingIsToBeSeparatedItPlaysWithoutAskingAnything()
    {
        var flow = await Flowing();
        await flow.Flows.PlayWithoutAsync(on: true);
        Assert.IsEmpty(flow.Ask.Asked);
        Assert.IsTrue(flow.Harness.Read(() => flow.Harness.Playback.Without));
        Assert.AreEqual("""{"id":0,"cmd":"track_cost","purpose":"play"}""", flow.Harness.Core.Asked("track_cost").Single());
        await flow.Harness.Quiet();
        Assert.AreEqual(1, flow.Harness.Count("play_without"));
    }

    [TestMethod]
    public async Task TheFirstSeparationOfTheDrumsAsksW20sQuestionAndCancelLeavesTheSwitchOff()
    {
        var flow = await Flowing(Costly);
        flow.Ask.Yes = false;
        await flow.Flows.PlayWithoutAsync(on: true);
        Assert.AreEqual(
            "confirm Play Without the Drums? | About 8 minutes. Afterwards the song plays without its drums at once. | Separate the Drums",
            flow.Ask.Asked.Single());
        Assert.IsFalse(flow.Harness.Read(() => flow.Harness.Playback.Without));
        Assert.AreEqual(0, flow.Harness.Count("play_without"));

        flow.Ask.Yes = true;
        await flow.Flows.PlayWithoutAsync(on: true);
        Assert.IsTrue(flow.Harness.Read(() => flow.Harness.Playback.Without));
        await flow.Harness.Quiet();
        Assert.AreEqual(1, flow.Harness.Count("play_without"));
    }

    [TestMethod]
    public async Task ThePianoAsksWithItsOwnWords()
    {
        var flow = await Flowing(CostlyPiano);
        flow.Harness.Core.Emit(Result(2, instrument: "piano"));
        Assert.IsTrue(await flow.Harness.Settled(() => flow.Harness.Playback.Side == Instrument.Piano));
        await flow.Flows.PlayWithoutAsync(on: true);
        StringAssert.StartsWith(flow.Ask.Asked.Single(), "confirm Play Without the Piano? | ");
        StringAssert.EndsWith(flow.Ask.Asked.Single(), "| Separate the Piano");
    }

    [TestMethod]
    public async Task AQuestionLeftOpenWhileTheSongChangesStartsNothing()
    {
        var flow = await Flowing(Costly);
        flow.Ask.OnConfirm = () =>
        {
            flow.Harness.Core.Emit(Result(2, song: "/m/other.flac"));
            flow.Harness.Flush();
        };
        await flow.Flows.PlayWithoutAsync(on: true);
        flow.Harness.Flush();
        Assert.IsFalse(flow.Harness.Read(() => flow.Harness.Playback.Without));
        Assert.AreEqual(0, flow.Harness.Count("play_without"));
    }

    [TestMethod]
    public async Task ATrackOrASongWithoutItIsNotSavedWhenTheSongOrTheSideChangedWhileADialogWasOpen()
    {
        var flow = await Flowing(Costly);
        flow.Ask.OnConfirm = () => Changed(flow, Result(2, song: "/m/other.flac"));
        await flow.Flows.ExportSongWithoutAsync();
        Assert.HasCount(2, flow.Ask.Asked); // the question and the save dialog were up
        Assert.AreEqual(0, flow.Harness.Count("export_track"));

        flow = await Flowing();
        flow.Ask.OnSave = () => Changed(flow, Result(2, instrument: "piano"));
        await flow.Flows.ExportTrackAsync();
        Assert.HasCount(1, flow.Ask.Asked);
        Assert.AreEqual(0, flow.Harness.Count("export_track"));

        flow = await Flowing();
        flow.Ask.OnSave = () => Changed(flow, Result(2, instrument: "piano"));
        await flow.Flows.ExportMusicXmlAsync();
        Assert.HasCount(1, flow.Ask.Asked);
        Assert.AreEqual(0, flow.Harness.Count("export_musicxml"));

        flow = await Flowing();
        await flow.Flows.ExportTrackAsync(); // nothing changed: it is saved
        Assert.IsTrue(await flow.Harness.Settled(() => flow.Harness.Count("export_track") == 1));
    }

    private static void Changed(Flow flow, string line)
    {
        flow.Harness.Core.Emit(line);
        flow.Harness.Flush();
    }

    [TestMethod]
    public async Task ARefusedCostOrNoResultAsksNothing()
    {
        var flow = await Flowing(PlaybackHarness.Refusal("No."));
        await flow.Flows.PlayWithoutAsync(on: true);
        Assert.IsEmpty(flow.Ask.Asked);
        Assert.IsFalse(flow.Harness.Read(() => flow.Harness.Playback.Without));

        var none = new Flow(PlaybackHarness.Playing(new FakePlayer()));
        await none.Flows.PlayWithoutAsync(on: true);
        await none.Flows.ExportSongWithoutAsync();
        Assert.IsEmpty(none.Ask.Asked);
        Assert.AreEqual(0, none.Harness.Count("track_cost"));
    }

    [TestMethod]
    public async Task TurningItOffNeedsNoQuestion()
    {
        var flow = await Flowing();
        await flow.Flows.PlayWithoutAsync(on: true);
        await flow.Flows.PlayWithoutAsync(on: false);
        Assert.IsFalse(flow.Harness.Read(() => flow.Harness.Playback.Without));
        Assert.AreEqual(1, flow.Harness.Count("track_cost"));
    }

    [TestMethod]
    public async Task TheSongWithoutTheDrumsIsSavedLikeTheTrackWithTheTracksCostText()
    {
        var flow = await Flowing("\"ok\": true, \"minutes\": 8, \"text\": \"About 8 minutes.\", \"download\": true, \"question\": \"Save the Song Without the Drums?\", \"action\": \"Choose Where to Save…\"");
        await flow.Flows.ExportSongWithoutAsync();
        Assert.AreEqual("""{"id":0,"cmd":"track_cost","purpose":"without"}""", flow.Harness.Core.Asked("track_cost").Single());
        Assert.AreEqual("confirm Save the Song Without the Drums? | About 8 minutes. | Choose Where to Save…", flow.Ask.Asked[0]);
        Assert.AreEqual("save e (without drums).flac [flac,wav]", flow.Ask.Asked[1]);
        Assert.IsTrue(await flow.Harness.Settled(() => flow.Harness.Count("export_track") == 1));
        Assert.AreEqual(Command.ExportTrack(@"C:\Out\file", ExportPurpose.Without).Line(0), flow.Harness.Core.Asked("export_track").Single());

        flow.Ask.Yes = false;
        await flow.Flows.ExportSongWithoutAsync();
        Assert.HasCount(3, flow.Ask.Asked); // no save dialog after Cancel
        Assert.AreEqual(1, flow.Harness.Count("export_track"));
    }

    [TestMethod]
    public async Task ThePianosSongWithoutItAsksNothingWhileItsStemIsThereAndAskForTheNameOnly()
    {
        var flow = await Flowing();
        flow.Harness.Core.Answer("file_names", "\"ok\": true, \"musicxml\": \"\", \"pdf\": \"\", \"track\": \"\", \"without\": \"e (without piano).flac\"");
        flow.Harness.Core.Emit(Result(2, instrument: "piano"));
        Assert.IsTrue(await flow.Harness.Settled(() => flow.Harness.Playback.Side == Instrument.Piano));
        await flow.Flows.ExportSongWithoutAsync();
        Assert.AreEqual("save e (without piano).flac [flac,wav]", flow.Ask.Asked.Single());
        Assert.IsTrue(await flow.Harness.Settled(() => flow.Harness.Count("export_track") == 1));
        Assert.AreEqual(Command.ExportTrack(@"C:\Out\file", ExportPurpose.Without).Line(0), flow.Harness.Core.Asked("export_track").Single());
        flow.Ask.Save = null;
        await flow.Flows.ExportSongWithoutAsync();
        await flow.Harness.Quiet();
        Assert.AreEqual(1, flow.Harness.Count("export_track"));
    }

    // uncertain notes

    [TestMethod]
    public void TheSettingsAndTheStatesCarryTheUncertainNotes()
    {
        Assert.IsTrue(SheetSettings.From(Reply.Parse(BridgeLines.Reply("settings", "\"ok\": true, \"uncertain_notes\": true"))).UncertainNotes);
        Assert.IsFalse(SheetSettings.From(Reply.Parse(BridgeLines.Reply("settings", "\"ok\": true, \"uncertain_notes\": false"))).UncertainNotes);
        Assert.AreEqual("""{"id":3,"cmd":"set_uncertain_notes","on":true}""", Command.SetUncertainNotes(true).Line(3));
        Assert.AreEqual("""{"id":3,"cmd":"track_cost","purpose":"without"}""", Command.TrackCost(ExportPurpose.Without).Line(3));
        Assert.AreEqual("""{"id":3,"cmd":"track_cost","purpose":"play"}""", Command.TrackCost(ExportPurpose.Play).Line(3));
        Assert.AreEqual("""{"id":3,"cmd":"export_track","dest":"/d/e.flac","purpose":"without"}""", Command.ExportTrack("/d/e.flac", ExportPurpose.Without).Line(3));
        Assert.AreEqual("""{"id":3,"cmd":"file_names"}""", Command.FileNames.Line(3));
        Assert.AreEqual("""{"id":3,"cmd":"backup_name"}""", Command.BackupName.Line(3));
        var shown = (ResultScreen)((StateEvent)Incoming.Parse(BridgeLines.Complete(Result(1, uncertain: true)))).State.Screen;
        Assert.IsTrue(shown.HasUncertain);
        Assert.IsFalse(((ResultScreen)((StateEvent)Incoming.Parse(BridgeLines.Complete(Result(1)))).State.Screen).HasUncertain);
        foreach (var (purpose, expected) in new[] { ("track", ExportPurpose.Track), ("without", ExportPurpose.Without), ("play", ExportPurpose.Play) })
        {
            Assert.AreEqual(expected, ((ExportingScreen)((StateEvent)Incoming.Parse(BridgeLines.Complete(Exporting(1, purpose)))).State.Screen).Purpose);
        }
        var without = JsonNode.Parse(BridgeLines.Complete(Exporting(1, "track")))!;
        without["state"]!.AsObject().Remove("purpose");
        Assert.Contains("purpose", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(without.ToJsonString())).Message);
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Complete(Exporting(1, "soon"))));
    }

    [TestMethod]
    public async Task TheSwitchIsShownOnTheDrumsSheetAndWorksForASongWithUncertainNotes()
    {
        var harness = PlaybackHarness.Playing(new FakePlayer());
        Assert.IsTrue(harness.Read(() => CorrectionsPane.ShowsUncertain(harness.Model))); // the drums are the side before any song
        Assert.IsFalse(harness.Read(() => CorrectionsPane.UncertainEnabled(harness.Model)));
        harness.Core.Emit(Result(1, uncertain: true));
        Assert.IsTrue(await harness.Settled(() => CorrectionsPane.UncertainEnabled(harness.Model)));
        harness.Core.Emit(Result(2));
        Assert.IsTrue(await harness.Settled(() => !CorrectionsPane.UncertainEnabled(harness.Model)));
        harness.Core.Emit(Result(3, instrument: "piano", uncertain: true));
        Assert.IsTrue(await harness.Settled(() => !CorrectionsPane.ShowsUncertain(harness.Model)));
    }
}
