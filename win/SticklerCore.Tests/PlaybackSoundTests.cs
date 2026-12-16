namespace Stickler.Core.Tests;

/// <summary>The file the player gets (SPEC.md, module <c>same-audio</c>, decision 5): the core says it,
/// with <c>playable</c> as is, as soon as the song is shown. An MP3 plays from the core's decoded copy
/// and never from the MP3 itself, any other format from its own file.</summary>
[TestClass]
public sealed class PlaybackSoundTests
{
    private const string Copy = "\"ok\": true, \"path\": \"/c/e.flac\"";
    private const string AsIs = "playable as_is";
    private static readonly string[] CopyThenMadeThenCopy = ["/c/e.flac", "/w/e.wav", "/c/e.flac"];
    private static readonly Gains[] SavedGains = [new(0.7, 1.0)];

    private static async Task<PlaybackHarness> Ready(FakePlayer player, string song, Action<PlaybackHarness>? before = null)
    {
        var harness = PlaybackHarness.Playing(player);
        before?.Invoke(harness);
        harness.Core.Emit(PlaybackHarness.PlayingResult(1, song));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.CanPlay));
        return harness;
    }

    private static string Without(int seq, string song) =>
        $"{{\"event\": \"without\", \"seq\": {seq}, \"song\": \"{song}\", \"instrument\": \"drums\", \"path\": \"/w/e.wav\"}}";

    [TestMethod]
    public async Task AnMp3PlaysFromTheCoresCopyAndTheMp3ItselfIsNeverLoaded()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Answer(AsIs, Copy));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/c/e.flac", player.Loads.Single().Song);
        Assert.DoesNotContain(l => l.Song == "/m/e.mp3", player.Loads);
        Assert.IsEmpty(harness.Core.Asked("playable"));
        Assert.AreEqual(Command.Playable(asIs: true).Line(0), harness.Core.Asked(AsIs)[0]);
    }

    [TestMethod]
    public async Task AnotherFormatPlaysFromItsOwnFile()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.ogg"); // the core answers its own path
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/m/e.ogg", player.Loads.Single().Song);
        Assert.AreEqual(1, harness.Core.Asked(AsIs).Count);
    }

    [TestMethod]
    public async Task TheFileIsAskedForWhenTheSongIsShownNotOnlyAtThePlay()
    {
        var harness = await Ready(new FakePlayer(), "/m/e.flac");
        Assert.IsTrue(await harness.Settled(() => harness.Count(AsIs) == 1));
    }

    [TestMethod]
    public async Task APlayBeforeTheReplyWaitsAndThenStartsOnce()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Starting));
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
        Assert.IsEmpty(player.Loads); // still waiting
        making.Release();
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/c/e.flac", player.Loads.Single().Song);
        Assert.IsTrue(player.IsPlaying);
        Assert.AreEqual(1, harness.Count(AsIs)); // the wait is that one question
    }

    [TestMethod]
    public async Task ASecondPressWhileItWaitsCallsTheStartOff()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(harness.Playback.Toggle);
        harness.Ui(harness.Playback.Toggle);
        making.Release();
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
        Assert.IsFalse(player.IsPlaying); // no late start
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/c/e.flac", player.Loads.Single().Song);
    }

    /// <summary>Each press while the play waits says the other: Play, Pause, Play wants it to play.</summary>
    [TestMethod]
    [DataRow(2, false)]
    [DataRow(3, true)]
    [DataRow(4, false)]
    [DataRow(5, true)]
    public async Task EachPressWhileItWaitsSaysTheOtherWish(int presses, bool plays)
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        for (var press = 0; press < presses; press++)
        {
            harness.Ui(harness.Playback.Toggle);
        }
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing)); // the reply is held
        making.Release();
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        Assert.AreEqual(plays, harness.Read(() => harness.Playback.Playing));
        Assert.AreEqual(plays, player.IsPlaying);
        if (!plays)
        {
            harness.Ui(harness.Playback.Toggle); // the wait is over: one press starts it
            Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        }
    }

    [TestMethod]
    public async Task ANewSongWhileItWaitsPlaysNothingOfTheOldOne()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(harness.Playback.Toggle);
        harness.Core.Emit(PlaybackHarness.PlayingResult(2, "/m/other.flac", bars: TimelineTests.SongBars.Take(3).ToList()));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Bars.Count == 3));
        making.Release();
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        Assert.IsEmpty(player.Loads);
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/m/other.flac", player.Loads.Single().Song);
    }

    [TestMethod]
    public async Task AClosedSongWhileItWaitsLeavesNothingPlaying()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(harness.Playback.Toggle);
        harness.Core.Emit(PlaybackHarness.EmptyEvent(2));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanPlay));
        making.Release();
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        Assert.IsEmpty(player.Loads);
        Assert.IsFalse(player.IsPlaying || harness.Read(() => harness.Playback.Playing));
    }

    [TestMethod]
    public async Task AStoppedCoreWhileItWaitsLeavesNothingPlaying()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(harness.Playback.Toggle);
        harness.Core.Stop(new CoreEnd(CoreEndReason.Exited, 9, "", []));
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.CanPlay));
        making.Release();
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        Assert.IsEmpty(player.Loads);
        Assert.IsFalse(player.IsPlaying || harness.Read(() => harness.Playback.Playing));
    }

    [TestMethod]
    public async Task ARefusalIsTheNoticeAndTheNextPlayAsksAgain()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Answer(AsIs, PlaybackHarness.Refusal("“e.mp3” cannot be played.")));
        Assert.IsTrue(await harness.Settled(() => harness.Count(AsIs) == 1)); // quietly, at the show
        Assert.IsNull(harness.Read(() => harness.Model.Notice));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Model.Notice?.Text == "“e.mp3” cannot be played."));
        Assert.IsFalse(harness.Read(() => harness.Playback.Playing));
        Assert.IsEmpty(player.Loads); // never the MP3
        Assert.AreEqual(2, harness.Count(AsIs));
        harness.Core.Answer(AsIs, Copy); // there is room again
        Assert.IsTrue(await harness.Settled(() => !harness.Playback.Starting));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual(3, harness.Count(AsIs));
        Assert.AreEqual("/c/e.flac", player.Loads.Single().Song);
    }

    [TestMethod]
    public async Task TheSameSongCorrectedKeepsPlayingAndIsNotAskedAgain()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Answer(AsIs, Copy));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        harness.Core.Emit(PlaybackHarness.PlayingResult(2, "/m/e.mp3", bars: TimelineTests.SongBars.Take(5).ToList()));
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Bars.Count == 5));
        Assert.IsTrue(harness.Read(() => harness.Playback.Playing));
        harness.Ui(harness.Playback.Toggle); // pause
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual(1, harness.Count(AsIs));
        Assert.HasCount(1, player.Loads);
    }

    [TestMethod]
    public async Task TheSavedVolumesAndThePositionApplyAfterTheWait()
    {
        var player = new FakePlayer();
        var making = new Gate();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Queue(AsIs, Copy, making.Opened));
        harness.Ui(() => harness.Playback.Seek(5));
        harness.Ui(harness.Playback.Toggle);
        making.Release();
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        CollectionAssert.AreEqual(SavedGains, player.GainsSet.ToArray());
        Assert.AreEqual(5, player.Seeks[^1]);
        Assert.IsGreaterThanOrEqualTo(5, harness.Read(() => harness.Playback.Position));
    }

    [TestMethod]
    public async Task WithoutTheInstrumentThatFallsBackToTheCopyNotTheMp3()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Answer(AsIs, Copy));
        player.Unreadable("/w/e.wav");
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(Without(2, "/m/e.mp3"));
        Assert.IsTrue(await harness.Settled(() => harness.Core.Asked("play_without").Count == 1));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        Assert.AreEqual("/c/e.flac", player.Loads.Single().Song); // the song as it was: its copy
        Assert.IsFalse(harness.Read(() => harness.Playback.Without));
    }

    [TestMethod]
    public async Task WithoutTheInstrumentPlaysTheMadeFileAndBackToTheCopy()
    {
        var player = new FakePlayer();
        var harness = await Ready(player, "/m/e.mp3", h => h.Core.Answer(AsIs, Copy));
        harness.Ui(harness.Playback.Toggle);
        Assert.IsTrue(await harness.Settled(() => harness.Playback.Playing));
        harness.Ui(harness.Playback.PlayWithout);
        harness.Core.Emit(Without(2, "/m/e.mp3"));
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 2));
        harness.Ui(harness.Playback.StopWithout);
        Assert.IsTrue(await harness.Settled(() => player.Loads.Count == 3));
        CollectionAssert.AreEqual(CopyThenMadeThenCopy, player.Loads.Select(l => l.Song).ToArray());
    }

    [TestMethod]
    public void TheCommandIsWrittenWithAndWithoutAsIs()
    {
        Assert.AreEqual("{\"id\":7,\"cmd\":\"playable\",\"as_is\":true}", Command.Playable(asIs: true).Line(7));
        Assert.AreEqual("{\"id\":7,\"cmd\":\"playable\"}", Command.Playable(asIs: false).Line(7));
    }
}
