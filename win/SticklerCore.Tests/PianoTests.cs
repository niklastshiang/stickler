namespace Stickler.Core.Tests;

/// <summary>The piano beside the drums (SPEC.md, module <c>piano-app</c>, design screens W14 to
/// W18): what the states carry, and what the window, the exports, the
/// sheet, the playback and the corrections make of it.</summary>
[TestClass]
public sealed class PianoTests
{
    private const string Open = "\"open_song\": {\"title\": \"Tiger\", \"subtitle\": \"Survivor\", \"seconds\": 12.0}";
    private const string Over = "\"instrument\": \"piano\", " + Open + ", \"song\": \"/m/e.flac\", \"can_show_instrument\": true, \"can_open\": true, ";
    private const string Step = "[{\"id\": \"separate\", \"label\": \"Separate the piano\", \"detail\": \"\", \"state\": \"running\", \"progress\": null}]";
    private const string Analysing = "{\"kind\": \"analysing\", " + Over + "\"name\": \"e\", \"heading\": \"Writing the Piano Part\", \"text\": \"You can go on with the drums.\", \"steps\": " + Step + ", \"can_cancel\": true}";
    private const string SettingUp = "{\"kind\": \"setting_up\", " + Over + "\"heading\": \"Downloading the Models\", \"text\": \"You can go on with the drums.\", \"steps\": " + Step + ", \"can_cancel\": true}";
    private const string SetupFailed = "{\"kind\": \"setup_failed\", " + Over + "\"steps\": " + Step + ", \"step\": \"separate\", \"server\": \"s\", \"details\": \"d\"}";
    private const string Failed = "{\"kind\": \"failed\", " + Over + "\"name\": \"e\", \"reason\": \"analysis\", \"title\": \"T\", \"description\": \"D\", \"details\": \"x\", \"can_retry\": true}";
    private const string Consent = "{\"kind\": \"consent\", " + Over + "\"heading\": \"The Piano Needs Two More Models\", "
        + "\"intro\": \"To write the piano part, Stickler needs two more trained models.\", "
        + "\"note\": \"Writing the piano takes longer than the drums.\", \"total_size\": \"3 GB\", \"models\": ["
        + "{\"id\": \"roformer_piano\", \"name\": \"BS-RoFormer\", \"does\": \"separates the piano\", \"licence\": \"L\", \"size\": \"2 GB\"}, "
        + "{\"id\": \"transkun\", \"name\": \"Transkun\", \"does\": \"writes its notes\", \"licence\": \"MIT\", \"size\": \"1 GB\"}], \"can_agree\": true, \"can_not_now\": true}";
    private const string Controls =
        "{\"tempo\": \"normal\", \"beats_per_bar\": 4, \"fewer\": true, \"more\": true, \"first_one\": 1, \"first_one_label\": \"Beat 1\", "
        + "\"earlier\": false, \"later\": true, \"simplify\": true, \"repeats\": true, \"corrected\": false}";
    private const string Bar = "[{\"start\": 0.0, \"end\": 12.0, \"bar\": 1, \"label\": \"Bar 1 of 1\"}]";

    private readonly FakeCore core = new();
    private int seq;

    private static string Result(
        string side = "drums", string? writing = null, string? empty = null, int sheet = 1, bool track = true, string song = "/m/e.flac", bool other = false)
    {
        var clicks = side == "piano" ? "/c/e.piano.wav" : "/c/e.wav";
        var why = empty is null ? "null" : $"{{\"reason\": \"{empty}\", \"title\": \"Nothing\", \"description\": \"D\"}}";
        return $"{{\"kind\": \"result\", \"instrument\": \"{side}\", \"writing\": {(writing is null ? "null" : $"\"{writing}\"")}, \"other_written\": {(other ? "true" : "false")}, \"song\": \"{song}\", "
            + $"\"title\": \"Tiger\", \"subtitle\": \"{side}\", \"artist\": \"\", \"seconds\": 12.0, \"tempo\": 109, \"meter\": [4, 4], "
            + $"\"musicxml\": \"/c/e.{side}.musicxml\", \"clicks\": {(empty is null ? $"\"{clicks}\"" : "null")}, \"bars\": {(empty is null ? Bar : "[]")}, "
            + $"\"controls\": {(empty is null ? Controls : "null")}, \"empty\": {why}, \"sheet\": {sheet}, \"can_open\": true, \"can_close\": true, \"can_export\": true, "
            + $"\"can_export_sheet\": {(empty is null ? "true" : "false")}, \"can_export_track\": {(track ? "true" : "false")}, \"can_show_instrument\": true}}";
    }

    private static AppState Parse(string state) => AppState.Parse(BridgeLines.Complete(state));

    private static string Event(int number, string state) => $"{{\"event\": \"state\", \"seq\": {number}, \"state\": {state}}}";

    private AppModel Launched()
    {
        var model = new AppModel(["en"], _ => core, work => work(), TimeSpan.FromMilliseconds(20));
        model.Launch();
        return model;
    }

    private void Show(string state) => core.Emit(Event(++seq, state));

    // decoding

    [TestMethod]
    public void AStateSaysItsSideTheOpenSongAndWhatIsBeingWritten()
    {
        var piano = Parse(Result("piano"));
        Assert.AreEqual(Instrument.Piano, piano.Screen.Side);
        Assert.IsTrue(piano.Can is { ShowInstrument: true, ExportTrack: true });
        var drums = Parse(Result(writing: "piano", track: false));
        Assert.AreEqual(Instrument.Piano, ((ResultScreen)drums.Screen).Writing);
        Assert.AreEqual(Instrument.Drums, drums.Screen.Side);
        Assert.IsTrue(drums.Can is { Export: true, ExportTrack: false });
        foreach (var state in new[] { Analysing, SettingUp, SetupFailed, Failed, Consent })
        {
            var screen = Parse(state).Screen;
            Assert.AreEqual(new OpenSong("Tiger", "Survivor", 12), screen.OpenSong, state);
            Assert.AreEqual(Instrument.Piano, screen.Side, state);
        }
        Assert.AreEqual(EmptyReason.NoPiano, ((ResultScreen)Parse(Result("piano", empty: "no_piano")).Screen).Empty!.Reason);
    }

    [TestMethod]
    public void AnUnknownInstrumentIsUnreadable()
    {
        Assert.ThrowsExactly<UnreadableLineException>(() => Parse(Result("violin")));
        Assert.ThrowsExactly<UnreadableLineException>(() => Parse(Result(writing: "violin")));
    }

    [TestMethod]
    public void ANoticeNamesTheSideToShow()
    {
        var ready = (NoticeEvent)Incoming.Parse("{\"event\": \"notice\", \"seq\": 1, \"text\": \"The piano part is ready\", \"opens\": null, \"shows\": \"piano\"}");
        Assert.AreEqual(Instrument.Piano, ready.Notice.Shows);
        var saved = (NoticeEvent)Incoming.Parse("{\"event\": \"notice\", \"seq\": 1, \"text\": \"Saved\", \"opens\": \"/f\", \"shows\": null}");
        Assert.IsNull(saved.Notice.Shows);
    }

    // the window

    [TestMethod]
    public void TheSwitchStandsOverBothSidesAndThePianosPages()
    {
        var model = Launched();
        Show("{\"kind\": \"empty\", \"can_open\": true}");
        Assert.IsFalse(WindowView.ShowsSwitch(model));
        Assert.IsFalse(WindowView.ShowsPlaybar(model));
        var cases = new (string State, Page Page, SetupDialog Dialog, Instrument Side, bool Writing)[]
        {
            (Result(), Page.Result, SetupDialog.None, Instrument.Drums, false),
            (Consent, Page.Result, SetupDialog.Consent, Instrument.Drums, false), // W15 lies over the drums
            (SettingUp, Page.Steps, SetupDialog.None, Instrument.Piano, true), // no dialog: the drums stay in reach
            (SetupFailed, Page.Result, SetupDialog.Failed, Instrument.Drums, false),
            (Analysing, Page.Steps, SetupDialog.None, Instrument.Piano, true),
            (Failed, Page.Failed, SetupDialog.None, Instrument.Piano, false),
            (Result(writing: "piano"), Page.Result, SetupDialog.None, Instrument.Drums, true),
            (Result("piano"), Page.Result, SetupDialog.None, Instrument.Piano, false),
        };
        foreach (var (state, page, dialog, side, writing) in cases)
        {
            Show(state);
            Assert.AreEqual(page, WindowView.Page(model), state);
            Assert.AreEqual(dialog, WindowView.Dialog(model), state);
            Assert.AreEqual(side, WindowView.Side(model), state);
            Assert.AreEqual(writing, WindowView.WritingPiano(model), state);
            Assert.IsTrue(WindowView.ShowsSwitch(model) && WindowView.ShowsPlaybar(model) && WindowView.ShowsHeader(model), state);
            Assert.AreEqual("Tiger", model.Title, state);
        }
        core.Stop(new CoreEnd(CoreEndReason.Exited, 1, "", []));
        Assert.IsFalse(WindowView.ShowsSwitch(model) || WindowView.ShowsPlaybar(model) || WindowView.WritingPiano(model));
    }

    [TestMethod]
    public void ThePianosPagesKeepTheSongsHeaderAndSayWhatGoesOnMeanwhile()
    {
        var model = Launched();
        Show(Result());
        Show(Analysing);
        Assert.AreEqual("Survivor", model.Subtitle);
        var writing = (AnalysingScreen)model.State.Screen;
        Assert.AreEqual("Writing the Piano Part", writing.Heading);
        Assert.StartsWith("You can go on with the drums.", writing.Text);
        Assert.AreEqual(Instrument.Piano, writing.Side);
        Assert.AreEqual("Tiger", writing.OpenSong!.Title);
        Assert.HasCount(1, writing.Steps);
        Show(SettingUp);
        var loading = (SettingUpScreen)model.State.Screen;
        Assert.AreEqual("Downloading the Models", loading.Heading);
        Assert.StartsWith("You can go on with the drums.", loading.Text);
        Show("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"Writing the Drum Part\", \"text\": \"Takes about 15 seconds\", \"steps\": []}");
        var drums = (AnalysingScreen)model.State.Screen;
        Assert.AreEqual("Writing the Drum Part", drums.Heading);
        Assert.AreEqual("Takes about 15 seconds", drums.Text);
    }

    [TestMethod]
    public void ThePianosConsentCarriesTheCoresWordsAndTheDrumsHaveTheirOwn()
    {
        var both = (ConsentScreen)Parse(Consent).Screen;
        Assert.AreEqual("The Piano Needs Two More Models", both.Heading);
        Assert.Contains("two more trained models", both.Intro);
        Assert.StartsWith("Writing the piano takes longer", both.Note);
        Assert.HasCount(2, both.Models);
        Assert.AreEqual(Instrument.Piano, both.Side);
        var first = (ConsentScreen)Parse(Consent.Replace("\"instrument\": \"piano\"", "\"instrument\": \"drums\"", StringComparison.Ordinal).Replace("\"note\": \"Writing the piano takes longer than the drums.\"", "\"note\": null", StringComparison.Ordinal)).Screen;
        Assert.AreEqual(Instrument.Drums, first.Side);
        Assert.IsNull(first.Note);
    }

    [TestMethod]
    public void ASongWithoutDrumsOffersItsPianoUntilItIsWritten()
    {
        var model = Launched();
        Show(Result(empty: "no_drums"));
        Assert.IsTrue(WindowView.OffersPiano(model));
        Show(Consent);
        Assert.IsTrue(WindowView.OffersPiano(model)); // the page under the dialog stays as it was
        Assert.IsNotNull(WindowView.WhyEmpty(model));
        Show(Result(empty: "no_drums", writing: "piano"));
        Assert.IsFalse(WindowView.OffersPiano(model));
        Show(Result(empty: "no_drums", other: true)); // ready behind the drums, not shown yet
        Assert.IsFalse(WindowView.OffersPiano(model));
        Show(Result("piano", empty: "no_piano", other: true));
        Assert.IsFalse(WindowView.OffersPiano(model));
        Show("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"H\", \"text\": \"T\", \"steps\": []}"); // another song, cancelled
        Show(Result(empty: "no_drums", other: true));
        Assert.IsFalse(WindowView.OffersPiano(model)); // written: the switch shows it
        Show(Result(empty: "no_drums", song: "/m/other.flac"));
        Assert.IsTrue(WindowView.OffersPiano(model));
        Show(Result(empty: "no_beat", song: "/m/third.flac"));
        Assert.IsFalse(WindowView.OffersPiano(model));
    }

    [TestMethod]
    public void TheCorrectionsStayUnderTheDialogAndTheNotationRowIsTheDrums()
    {
        var model = Launched();
        Show(Result());
        Assert.IsTrue(CorrectionsPane.ShowsNotation(model));
        Show(Consent);
        Assert.IsTrue(CorrectionsPane.Enabled(model)); // the sheet beside it keeps its width
        Show(Analysing);
        Assert.IsFalse(CorrectionsPane.Enabled(model));
        Show(Result("piano"));
        Assert.IsTrue(CorrectionsPane.Enabled(model));
        Assert.IsFalse(CorrectionsPane.ShowsNotation(model));
    }

    // what the reader does

    [TestMethod]
    public void TheNoticeThatThePianoIsReadyGoesWithItsSong()
    {
        var model = Launched();
        Show(Result(writing: "piano"));
        Show(Result(other: true));
        core.Emit($"{{\"event\": \"notice\", \"seq\": {++seq}, \"text\": \"Ready\", \"opens\": null, \"shows\": \"piano\"}}");
        Show(Result(other: true, sheet: 2)); // a correction: still this song
        Assert.AreEqual("Ready", model.Notice?.Text);
        Show("{\"kind\": \"analysing\", \"song\": \"/b\", \"name\": \"b\", \"heading\": \"H\", \"text\": \"T\", \"steps\": []}");
        Assert.IsNull(model.Notice);
        model.Tell(new Notice("Saved", "/f"));
        Show(Result(song: "/b"));
        Show("{\"kind\": \"empty\", \"can_open\": true}");
        Assert.AreEqual("Saved", model.Notice?.Text); // a saved file stays worth showing
    }

    [TestMethod]
    public async Task TheSwitchIsOneCommand()
    {
        var model = Launched();
        Show(Result());
        model.ShowInstrument(Instrument.Piano);
        model.ShowInstrument(Instrument.Drums);
        Assert.IsTrue(await Recorder.Eventually(() => core.Sent.Count == 3, 10));
        Assert.AreEqual("{\"id\":0,\"cmd\":\"show_instrument\",\"instrument\":\"piano\"}", core.Sent[1]);
        Assert.AreEqual("{\"id\":0,\"cmd\":\"show_instrument\",\"instrument\":\"drums\"}", core.Sent[2]);
    }

    [TestMethod]
    public async Task ThePianosExportsHaveItsNameAndItsTrackAsksOnlyWhenItCosts()
    {
        var model = Launched();
        var ask = new FakeAsk();
        var flows = new Flows(model, ask, Strings.English);
        core.Answer("file_names", "\"ok\": true, \"musicxml\": \"e (piano).musicxml\", \"pdf\": \"e (piano).pdf\", \"track\": \"e (piano).flac\", \"without\": \"e (without piano).flac\"");
        Show(Result("piano"));
        await flows.ExportMusicXmlAsync();
        Assert.AreEqual("save e (piano).musicxml [musicxml]", ask.Asked[^1]);
        Assert.AreEqual(1, core.Sent.Count(line => line == Command.FileNames.Line(0)));

        core.Answer("track_cost", "\"ok\": true, \"minutes\": 0, \"text\": \"\", \"download\": false, \"question\": \"Save the Piano Track?\", \"action\": \"Choose Where to Save…\"");
        await flows.ExportTrackAsync();
        Assert.HasCount(2, ask.Asked); // nothing to ask: the separated piano is there
        Assert.AreEqual("save e (piano).flac [flac,wav]", ask.Asked[^1]);
        var saved = Command.ExportTrack(@"C:\Out\file", ExportPurpose.Track).Line(0);
        Assert.IsTrue(await Recorder.Eventually(() => core.Sent.Contains(saved), 10));

        core.Answer("track_cost", "\"ok\": true, \"minutes\": 7, \"text\": \"About 7 minutes.\", \"download\": false, \"question\": \"Save the Piano Track?\", \"action\": \"Choose Where to Save…\"");
        ask.Yes = false;
        await flows.ExportTrackAsync();
        Assert.AreEqual("confirm Save the Piano Track? | About 7 minutes. | Choose Where to Save…", ask.Asked[^1]);
        ask.Yes = true;
        ask.Save = null;
        await flows.ExportTrackAsync();
        Assert.AreEqual(1, core.Sent.Count(line => line == saved));
    }

    [TestMethod]
    public async Task NoTrackIsSavedWhileThePianoIsWritten()
    {
        var model = Launched();
        var ask = new FakeAsk();
        Show(Result(writing: "piano", track: false));
        Assert.IsTrue(WindowView.CanExport(model) && WindowView.CanExportSheet(model));
        Assert.IsFalse(WindowView.CanExportTrack(model));
        await new Flows(model, ask, Strings.English).ExportTrackAsync();
        Assert.IsEmpty(ask.Asked);
        Show(Result());
        Assert.IsTrue(WindowView.CanExportTrack(model));
    }

    // the sheet

    [TestMethod]
    public async Task BackAtTheDrumsTheirPagesAreStillThere()
    {
        int Asked() => core.All.Count(line => line.Contains("\"cmd\":\"pages\"", StringComparison.Ordinal));
        var model = Launched();
        core.Answer("pages", "\"ok\": true, \"zoom\": 1.0, \"pages\": [{\"svg\": \"<svg/>\", \"width\": 800.0, \"height\": 300.0, \"bars\": []}]");
        model.Sheet.Resize(800);
        Show(Result());
        Assert.IsTrue(await Recorder.Eventually(() => model.Sheet.Pages.Count == 1, 10));
        foreach (var page in new[] { Consent, SettingUp, Analysing, Failed })
        {
            Show(page);
            Assert.HasCount(1, model.Sheet.Pages, page);
            Assert.IsFalse(model.Sheet.CanZoom, page);
        }
        Show(Result(writing: "piano"));
        Assert.IsTrue(model.Sheet.CanZoom);
        Assert.AreEqual(1, Asked());
        Show(Result("piano", sheet: 2));
        Assert.IsTrue(await Recorder.Eventually(() => Asked() == 2, 10)); // the other side's own
    }

    // the playback

    private static async Task<PlaybackHarness> Playing(FakePlayer player)
    {
        var harness = PlaybackHarness.Playing(player);
        harness.Core.Emit(Event(1, Result()));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        player.Position = 5;
        return harness;
    }

    [TestMethod]
    public async Task AFailedAnalysisOfThePianoStopsThePlaybackAsAnExportDoes()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        harness.Core.Emit(Event(2, Failed)); // no piano to hear or to leave out
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanPlay));
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
        Assert.IsFalse(player.IsPlaying);
        Assert.AreEqual(Instrument.Drums, harness.Read(() => harness.Playback.Side));
        harness.Core.Emit(Event(3, Result())); // back at the drums: the song is still loaded
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
    }

    [TestMethod]
    public async Task TheMusicGoesOnWhenTheSideChanges()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        var playback = harness.Playback;
        harness.Core.Emit(Event(2, Result("piano", sheet: 2)));
        Assert.IsTrue(await harness.Settled(() => playback.Side == Instrument.Piano));
        Assert.AreEqual(("/m/e.flac", "/c/e.piano.wav"), player.Loads[^1]);
        Assert.AreEqual(5, player.Seeks[^1]);
        Assert.IsTrue(player.IsPlaying && harness.Read(() => playback.Playing));
        Assert.AreEqual(Hear.Both, harness.Read(() => playback.Hear));
        Assert.AreEqual("Song|Notes|Both", string.Join('|', harness.Read(() => PlaybackMenu.Hearing(playback, Strings.English)).Select(c => c.Title)));
        Assert.AreEqual("Detected notes", harness.Read(() => PlaybackMenu.HitsVolumeTitle(playback, Strings.English)));

        harness.Core.Emit(Event(3, Result(sheet: 1)));
        Assert.IsTrue(await harness.Settled(() => playback.Side == Instrument.Drums));
        Assert.AreEqual("/c/e.wav", player.Loads[^1].Clicks);
        Assert.AreEqual("Detected hits", harness.Read(() => PlaybackMenu.HitsVolumeTitle(playback, Strings.English)));
        harness.Core.Emit(Event(4, Result(sheet: 3))); // a correction: the same notes, nothing is loaded
        await harness.Quiet();
        Assert.HasCount(3, player.Loads);
    }

    [TestMethod]
    public async Task OnThePianosPagesTheSongPlaysAlone()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        var playback = harness.Playback;
        harness.Ui(() => playback.SetHear(Hear.Hits));
        await harness.Quiet();

        harness.Core.Emit(Event(2, Consent)); // the dialog lies over the drums: nothing changes
        harness.Flush();
        Assert.HasCount(1, player.Loads);
        Assert.IsTrue(harness.Read(() => playback.Playing && playback.CanStep));

        harness.Core.Emit(Event(3, SettingUp));
        Assert.IsTrue(await harness.Settled(() => !playback.HasNotes));
        await harness.Quiet();
        Assert.AreEqual(("/m/e.flac", null), player.Loads[^1]);
        Assert.AreEqual(Hear.Song, harness.Read(() => playback.Hear));
        Assert.AreEqual(Command.Volumes(Hear.Song).Line(0), harness.VolumesAsked()[^1]);
        Assert.IsTrue(harness.Read(() => playback.Playing && playback.CanPlay && !playback.CanStep && playback.Length == 12));
        Assert.AreEqual("True|False|False", string.Join('|', harness.Read(() => PlaybackMenu.Hearing(playback, Strings.English)).Select(c => c.IsEnabled)));
        harness.Ui(() => playback.SetHear(Hear.Both)); // off
        Assert.AreEqual(Hear.Song, harness.Read(() => playback.Hear));

        harness.Core.Emit(Event(4, Analysing));
        harness.Flush();
        Assert.HasCount(2, player.Loads); // still the song alone
        harness.Core.Emit(Event(6, Result("piano", empty: "no_piano")));
        harness.Flush();
        Assert.IsFalse(harness.Read(() => playback.HasNotes));

        harness.Core.Emit(Event(7, Result()));
        Assert.IsTrue(await harness.Settled(() => playback.HasNotes));
        await harness.Quiet();
        Assert.AreEqual(Hear.Hits, harness.Read(() => playback.Hear)); // what the reader had chosen
        Assert.AreEqual(Command.Volumes(Hear.Hits).Line(0), harness.VolumesAsked()[^1]);
        Assert.IsTrue(harness.Read(() => playback.Playing));
    }

    [TestMethod]
    public async Task ABarStepOvertakenByThePianosPageSaysNothing()
    {
        var harness = await Playing(new FakePlayer());
        var playback = harness.Playback;
        var held = new Gate();
        harness.Core.Queue("step", PlaybackHarness.Refusal("Not now."), held.Opened);
        harness.Ui(playback.NextBar);
        harness.Ui(playback.NextBar); // waits for the first
        Assert.IsTrue(await harness.Settled(() => harness.Count("step") == 1));
        harness.Core.Emit(Event(2, Analysing));
        Assert.IsTrue(await harness.Settled(() => !playback.CanStep));
        held.Release();
        await harness.Quiet();
        Assert.IsNull(harness.Read(() => harness.Model.Notice));
        Assert.AreEqual(1, harness.Count("step"));
    }

    [TestMethod]
    public async Task UnderThePianosDialogsTheDrumsAreHeardAgain()
    {
        var player = new FakePlayer();
        var harness = await Playing(player);
        var playback = harness.Playback;
        var number = 1;
        // the core sends a page of the piano first, then finds that its models are missing
        foreach (var (page, dialog) in new[] { (Analysing, Consent), (SettingUp, SetupFailed) })
        {
            harness.Core.Emit(Event(++number, page));
            Assert.IsTrue(await harness.Settled(() => !playback.HasNotes), page);
            harness.Core.Emit(Event(++number, dialog));
            Assert.IsTrue(await harness.Settled(() => playback.HasNotes), dialog);
            Assert.AreEqual(("/m/e.flac", "/c/e.wav"), player.Loads[^1]);
            Assert.IsTrue(harness.Read(() => playback.Playing && playback.CanStep && playback.Side == Instrument.Drums), dialog);
            Assert.AreEqual("Bar 1 of 1", harness.Read(() => playback.Label));
        }
    }

    [TestMethod]
    public async Task TheCoresCopyOfASongIsLoadedAgainAndAFailureStops()
    {
        var player = new FakePlayer();
        player.Unreadable("/m/e.flac");
        var harness = PlaybackHarness.Playing(player);
        harness.Core.Answer("playable", "\"ok\": true, \"path\": \"/p/e.flac\"");
        harness.Core.Emit(Event(1, Result()));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        harness.Core.Emit(Event(2, Result("piano", sheet: 2)));
        harness.Flush();
        Assert.AreEqual(("/p/e.flac", "/c/e.piano.wav"), player.Loads[^1]);

        player.Position = 4;
        player.FailToLoad(new PlayerFailedException("No sound."));
        harness.Core.Emit(Event(3, Result()));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Playing));
        Assert.AreEqual(4, harness.Read(() => harness.Playback.Position));
        Assert.AreEqual("No sound.", harness.Read(() => harness.Model.Notice!.Text));
        player.FailToLoad(null);
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing)); // loaded again, where it was
        Assert.AreEqual(("/p/e.flac", "/c/e.wav"), player.Loads[^1]);
        Assert.AreEqual(4, player.Seeks[^1]);
    }
    [TestMethod]
    public void AResultOrANoticeWithoutOneOfItsFieldsIsUnreadableWithTheFieldNamed()
    {
        var result = BridgeLines.Complete(Event(1, Result("piano")));
        var notice = BridgeLines.Complete("{\"event\": \"notice\"}");
        Assert.Contains("instrument", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(result, "state.instrument"))).Message);
        Assert.Contains("writing", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(result, "state.writing"))).Message);
        Assert.Contains("other_written", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(result, "state.other_written"))).Message);
        Assert.Contains("shows", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(notice, "shows"))).Message);
    }
}
