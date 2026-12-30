namespace Stickler.Core.Tests;

/// <summary>SPEC.md "What's New after an update" (module `whats-new`), in the Windows app: the
/// event and the two commands, the window's moment, the notice, and the race of `start` and
/// `open` (a song handed over at launch), against a scripted core.</summary>
[TestClass]
public sealed class NewsTests
{
    private const string Shown =
        "\"release\": 20, \"title\": \"What’s New in Stickler 20\", \"headline\": \"Stickler went on a diet.\", "
        + "\"items\": [\"The models are smaller.\", \"A bar shows how far it is.\"], \"checkbox\": \"Show what’s new after an update\", "
        + "\"on\": true, \"button\": \"Continue\", \"notice\": \"What’s New in Stickler 20\", \"notice_button\": \"Show\"";

    private static readonly string[] Items = ["The models are smaller.", "A bar shows how far it is."];

    private const string Empty = "{\"kind\": \"empty\", \"can_open\": true}";

    private const string Analysing =
        "{\"kind\": \"analysing\", \"song\": \"/m/a.flac\", \"name\": \"a\", \"heading\": \"H\", \"text\": \"T\", \"steps\": [], \"can_open\": true, \"can_cancel\": true, \"can_close\": true}";

    private const string Failed =
        "{\"kind\": \"failed\", \"song\": \"/m/a.flac\", \"name\": \"a\", \"reason\": \"unreadable\", \"title\": \"t\", \"description\": \"d\", \"details\": \"\", \"can_open\": true, \"can_retry\": true}";

    private const string Result =
        "{\"kind\": \"result\", \"song\": \"/m/a.flac\", \"title\": \"Song A\", \"subtitle\": \"Band · ♩ = 90 · 4/4\", \"artist\": \"Band\", "
        + "\"seconds\": 10.0, \"tempo\": 90, \"meter\": [4, 4], \"musicxml\": \"/c/a.musicxml\", \"can_open\": true, \"can_export\": true";

    private readonly FakeCore core = new();
    private readonly List<NewsContent> windows = [];
    private AppModel model = null!;
    private int seq;

    [TestInitialize]
    public void Launch()
    {
        model = new AppModel(["en"], _ => core, work => work());
        model.NewsWindow += windows.Add;
    }

    private void State(string state) => core.Emit($"{{\"event\": \"state\", \"seq\": {++seq}, \"state\": {state}}}");

    private void News(string form) =>
        core.Emit($"{{\"event\": \"news\", \"seq\": {++seq}, \"form\": \"{form}\", \"news\": {{{Shown}}}}}");

    private static async Task<bool> Settled(Func<bool> condition) => await Recorder.Eventually(condition, 10);

    [TestMethod]
    public void TheCommandsAreWrittenAsTheBridgeDocumentsThem()
    {
        Assert.AreEqual("{\"id\":40,\"cmd\":\"whats_new\"}", Command.WhatsNew.Line(40));
        Assert.AreEqual("{\"id\":41,\"cmd\":\"set_whats_new\",\"on\":false}", Command.SetWhatsNew(false).Line(41));
    }

    [TestMethod]
    public void TheHelloSaysWhetherThereIsNews()
    {
        Assert.AreEqual(
            new HelloLine(new Hello(1, "20", "de", true)),
            Incoming.Parse("{\"event\": \"hello\", \"protocol\": 1, \"version\": \"20\", \"language\": \"de\", \"has_news\": true, \"graphics\": null}"));
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse("{\"event\": \"hello\", \"protocol\": 1, \"version\": \"20\", \"language\": \"de\"}"));
        model.Launch();
        core.Emit("{\"event\": \"hello\", \"protocol\": 1, \"has_news\": true}");
        Assert.IsTrue(model.HasNews);
    }

    [TestMethod]
    public void TheNewsEventIsReadInBothFormsAndNoNewsIsUnreadable()
    {
        var window = (NewsEvent)Incoming.Parse($"{{\"event\": \"news\", \"seq\": 14, \"form\": \"window\", \"news\": {{{Shown}}}}}");
        Assert.AreEqual(14, window.Seq);
        Assert.AreEqual(NewsForm.Window, window.Form);
        Assert.AreEqual("Stickler went on a diet.", window.News.Headline);
        CollectionAssert.AreEqual(Items, window.News.Items.ToArray());
        Assert.IsTrue(window.News.On);
        Assert.AreEqual("Continue", window.News.Button);
        Assert.AreEqual("Show", window.News.NoticeButton);
        Assert.AreEqual(NewsForm.Notice, ((NewsEvent)Incoming.Parse($"{{\"event\": \"news\", \"seq\": 1, \"form\": \"notice\", \"news\": {{{Shown}}}}}")).Form);
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse("{\"event\": \"news\", \"seq\": 2, \"form\": \"window\", \"news\": null}"));
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse($"{{\"event\": \"news\", \"seq\": 3, \"form\": \"banner\", \"news\": {{{Shown}}}}}"));
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(
            $"{{\"event\": \"news\", \"seq\": 3, \"form\": \"window\", \"news\": {{{Shown.Replace("[\"The models are smaller.\"", "[4", StringComparison.Ordinal)}}}}}"));
    }

    [TestMethod]
    public void TheWindowFormOpensTheWindowOverTheEmptyPageAndKeepsTheNews()
    {
        model.Launch();
        State(Empty);
        News("window");
        Assert.AreEqual("What’s New in Stickler 20", windows.Single().Title);
        Assert.AreSame(windows[0], model.News);
        Assert.IsNull(model.Notice);
    }

    [TestMethod]
    public void TheNoticeFormIsAQuietNoticeWhoseShowHasTheNews()
    {
        model.Launch();
        State(Result + "}");
        News("notice");
        Assert.AreEqual("What’s New in Stickler 20", model.Notice!.Text);
        Assert.AreEqual("Show", model.Notice.News!.NoticeButton);
        Assert.IsNull(model.Notice.Opens);
        Assert.IsEmpty(windows);
    }

    [TestMethod]
    public async Task ASongHandedOverAtLaunchHoldsTheWindowBackUntilItsResultIsShown()
    {
        model.Launch("/m/a.flac");
        Assert.IsTrue(await Settled(() => core.Sent.Count == 2));
        Assert.AreEqual(Command.Start.Line(0), core.Sent[0]);
        Assert.AreEqual(Command.Open("/m/a.flac").Line(0), core.Sent[1]);
        State(Empty); // the core answered `start` before it read the `open`
        News("window");
        Assert.IsEmpty(windows);
        Assert.IsNull(model.Notice);
        State(Analysing);
        Assert.IsNull(model.Notice); // never over an analysis
        State(Result + ", \"writing\": \"piano\"}");
        Assert.IsNull(model.Notice); // nor while a side is being written behind it
        State(Result + "}");
        Assert.AreEqual("What’s New in Stickler 20", model.Notice!.Text);
        Assert.AreEqual("Show", model.Notice.News!.NoticeButton);
        Assert.IsEmpty(windows);
        model.DismissNotice();
        State(Result + "}");
        Assert.IsNull(model.Notice); // once
    }

    [TestMethod]
    public void ASongTheReaderOpensBeforeTheEventIsTheSameRace()
    {
        model.Launch();
        State(Empty);
        model.Open("/m/a.flac");
        News("window");
        Assert.IsEmpty(windows);
        State(Result + "}");
        Assert.IsNotNull(model.Notice!.News);
    }

    [TestMethod]
    public void AFailedSongAndTheEmptyPageAfterItKeepTheNewsForALaterResult()
    {
        model.Launch("/m/a.flac");
        State(Empty);
        News("window");
        State(Failed);
        State(Empty);
        Assert.IsNull(model.Notice);
        Assert.IsEmpty(windows);
        State(Result + "}");
        Assert.IsNotNull(model.Notice!.News);
    }

    [TestMethod]
    public async Task ARefusedOpenBringsNoStateSoTheWindowIsNotHeldBackForIt()
    {
        core.Answer("open", "\"ok\": false, \"error\": {\"code\": \"not_now\", \"message\": \"No.\"}");
        model.Launch("/m/a.flac");
        Assert.IsTrue(await Settled(() => model.Notice?.Text == "No."));
        State(Empty);
        News("window");
        Assert.HasCount(1, windows);
    }

    [TestMethod]
    public void AnOpenDialogTurnsTheWindowIntoTheNoticeSoNoSecondDialogOpens()
    {
        model.Launch();
        model.DialogOpen = () => true;
        State(Empty);
        News("window");
        Assert.IsEmpty(windows);
        Assert.AreEqual("Show", model.Notice!.News!.NoticeButton);
    }

    [TestMethod]
    public void AClosedDialogLeavesTheWindowAlone()
    {
        model.Launch();
        model.DialogOpen = () => false;
        State(Empty);
        News("window");
        Assert.HasCount(1, windows);
    }

    [TestMethod]
    public void StartingTheCoreAgainForgetsWhatWasHeldAndTheNews()
    {
        model.Launch("/m/a.flac");
        core.Emit("{\"event\": \"hello\", \"protocol\": 1, \"has_news\": true}");
        State(Empty);
        News("window");
        model.StartAgain();
        Assert.IsFalse(model.HasNews);
        Assert.IsNull(model.News);
        State(Result + "}");
        Assert.IsNull(model.Notice);
    }

    [TestMethod]
    public async Task TheMenuEntryAsksForTheNewsAndKeepsThem()
    {
        model.Launch();
        core.Answer("whats_new", $"\"ok\": true, \"news\": {{{Shown}}}");
        var asked = await model.WhatsNewAsync();
        Assert.AreEqual("Stickler went on a diet.", asked!.Headline);
        Assert.AreSame(asked, model.News);
        Assert.AreEqual(Command.WhatsNew.Line(0), core.Sent[^1]);
        core.Answer("whats_new", "\"ok\": true, \"news\": null");
        Assert.IsNull(await model.WhatsNewAsync());
        Assert.AreSame(asked, model.News); // what it had stays
        core.Answer("whats_new", "not running");
        Assert.IsNull(await model.WhatsNewAsync());
    }

    [TestMethod]
    public async Task TheBoxIsSentAtOnceAndTheStoredValueIsKept()
    {
        model.Launch();
        core.Answer("whats_new", $"\"ok\": true, \"news\": {{{Shown}}}");
        await model.WhatsNewAsync();
        core.Answer("set_whats_new", "\"ok\": true, \"whats_new\": false");
        Assert.IsFalse(await model.SetWhatsNewAsync(false));
        Assert.AreEqual(Command.SetWhatsNew(false).Line(0), core.Sent[^1]);
        Assert.IsFalse(model.News!.On); // "Show" from the kept news has the box as it is now
        core.Answer("set_whats_new", "\"ok\": true, \"whats_new\": false");
        Assert.IsFalse(await model.SetWhatsNewAsync(true)); // not saved: the old value
        core.Answer("set_whats_new", "not running");
        Assert.IsFalse(await model.SetWhatsNewAsync(true));
    }

    [TestMethod]
    public async Task TheBoxWithoutKeptNewsOrACoreSaysWhatWasAsked()
    {
        core.Answer("set_whats_new", "\"ok\": true, \"whats_new\": true");
        model.Launch();
        Assert.IsTrue(await model.SetWhatsNewAsync(true));
        Assert.IsNull(model.News);
        var idle = new AppModel(["en"], _ => core, work => work());
        Assert.IsFalse(await idle.SetWhatsNewAsync(false));
        Assert.IsNull(await idle.WhatsNewAsync());
    }
    [TestMethod]
    public void AHelloOrANewsEventWithoutAFieldIsUnreadableWithTheFieldNamed()
    {
        var hello = BridgeLines.Complete("{\"event\": \"hello\"}");
        var news = BridgeLines.Complete("{\"event\": \"news\"}");
        Assert.Contains("has_news", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(hello, "has_news"))).Message);
        Assert.Contains("version", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(hello, "version"))).Message);
        Assert.Contains("news", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(news, "news"))).Message);
        Assert.Contains("form", Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(BridgeLines.Without(news, "form"))).Message);
    }
}
