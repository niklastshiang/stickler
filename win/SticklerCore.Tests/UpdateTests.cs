namespace Stickler.Core.Tests;

/// <summary>SPEC.md "Check for updates", scopes 3 to 5, in the Windows app: the dialog's states,
/// the notice at start and the commands, against a scripted core.</summary>
[TestClass]
public sealed class UpdateTests
{
    private const string Newer =
        "\"status\": \"newer\", \"current\": 11, \"latest\": 12, \"url\": \"https://example.test/v12\", "
        + "\"heading\": \"Stickler 12 Is Available\", \"body\": \"You have Stickler 11.\", \"notice\": \"Stickler 12 is available\"";

    private const string Current =
        "\"status\": \"current\", \"current\": 11, \"latest\": 11, \"url\": \"https://example.test/\", "
        + "\"heading\": \"Stickler Is Up to Date\", \"body\": \"Stickler 11 is the newest release.\", \"notice\": \"\"";

    private const string Failed =
        "\"status\": \"failed\", \"current\": 11, \"latest\": null, \"url\": \"https://example.test/releases\", "
        + "\"heading\": \"Could Not Check for Updates\", \"body\": \"No connection.\", \"notice\": \"\"";

    private readonly FakeCore core = new();
    private AppModel model = null!;
    private int seq;

    [TestInitialize]
    public void Launch()
    {
        model = new AppModel(["en"], _ => core, work => work());
        model.Launch();
        core.Answer("check_update", "\"ok\": true, \"checking\": true");
        core.Answer("settings", "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"song_volume\": 0.7, \"hits_volume\": 1.0, \"check_updates\": false");
    }

    private void Emit(string result, bool atStart, bool show = true) =>
        core.Emit($"{{\"event\": \"update\", \"seq\": {++seq}, \"at_start\": {(atStart ? "true" : "false")}, \"result\": {{{result}, \"show\": {(show ? "true" : "false")}}}}}");

    private static async Task<bool> Settled(Func<bool> condition) => await Recorder.Eventually(condition, 10);

    [TestMethod]
    public void TheCommandsAreWrittenAsTheBridgeDocumentsThem()
    {
        Assert.AreEqual("{\"id\":4,\"cmd\":\"check_update\",\"at_start\":true}", Command.CheckUpdate(atStart: true).Line(4));
        Assert.AreEqual("{\"id\":5,\"cmd\":\"check_update\",\"at_start\":false}", Command.CheckUpdate().Line(5));
        Assert.AreEqual("{\"id\":6,\"cmd\":\"set_check_updates\",\"on\":true}", Command.SetCheckUpdates(true).Line(6));
    }

    [TestMethod]
    public void AnUpdateEventIsRead()
    {
        var update = (UpdateEvent)Incoming.Parse(
            $"{{\"event\": \"update\", \"seq\": 3, \"at_start\": true, \"result\": {{{Newer}, \"show\": true}}}}");
        Assert.AreEqual(3, update.Seq);
        Assert.IsTrue(update.AtStart);
        Assert.AreEqual(
            new UpdateResult(UpdateStatus.Newer, "11", "https://example.test/v12", "Stickler 12 Is Available", "You have Stickler 11.", "Stickler 12 is available", true),
            update.Result);
        var failed = (UpdateEvent)Incoming.Parse($"{{\"event\": \"update\", \"seq\": 4, \"at_start\": false, \"result\": {{{Failed}, \"show\": true}}}}");
        Assert.IsFalse(failed.AtStart);
        Assert.AreEqual("11", failed.Result.Current);
        Assert.AreEqual(UpdateStatus.Failed, failed.Result.Status);
        Assert.AreEqual(UpdateStatus.Current, ((UpdateEvent)Incoming.Parse($"{{\"event\": \"update\", \"seq\": 5, \"at_start\": false, \"result\": {{{Current}, \"show\": true}}}}")).Result.Status);
    }

    [TestMethod]
    public void AReleaseNumberWithAMinorPartArrivesAsText()
    {
        var dotted = Newer.Replace("\"current\": 11", "\"current\": \"22.10\"", StringComparison.Ordinal);
        var update = (UpdateEvent)Incoming.Parse($"{{\"event\": \"update\", \"seq\": 6, \"at_start\": false, \"result\": {{{dotted}, \"show\": true}}}}");
        Assert.AreEqual("22.10", update.Result.Current);
        // a number with a point is no release number: 22.10 would be 22.1
        var number = Newer.Replace("\"current\": 11", "\"current\": 22.1", StringComparison.Ordinal);
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(
            $"{{\"event\": \"update\", \"seq\": 7, \"at_start\": false, \"result\": {{{number}, \"show\": true}}}}"));
    }

    [TestMethod]
    public void AnUpdateWithAnUnknownStatusOrNoResultIsUnreadable()
    {
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(
            $"{{\"event\": \"update\", \"seq\": 3, \"at_start\": false, \"result\": {{{Newer.Replace("newer", "later", StringComparison.Ordinal)}, \"show\": true}}}}"));
        Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse("{\"event\": \"update\", \"seq\": 3}"));
    }

    [TestMethod]
    public async Task AtStartOneCheckIsSentAndNothingElse()
    {
        model.CheckUpdateAtStart();
        Assert.IsTrue(await Settled(() => core.Sent.Count == 2));
        Assert.AreEqual(Command.CheckUpdate(atStart: true).Line(0), core.Sent[1]);
    }

    [TestMethod]
    public void ANewerReleaseAtStartIsAQuietNoticeWithDetails()
    {
        Emit(Newer, atStart: true);
        var notice = model.Notice!;
        Assert.AreEqual("Stickler 12 is available", notice.Text);
        Assert.IsNull(notice.Opens);
        Assert.AreEqual("Stickler 12 Is Available", notice.Update!.Heading);
    }

    [TestMethod]
    public void AtStartNothingIsShownForAReleaseShownBeforeForCurrentOrForAFailure()
    {
        Emit(Newer, atStart: true, show: false);
        Emit(Current, atStart: true, show: false);
        Emit(Failed, atStart: true, show: false);
        Assert.IsNull(model.Notice);
        Emit(Newer.Replace("\"notice\": \"Stickler 12 is available\"", "\"notice\": \"\"", StringComparison.Ordinal), atStart: true);
        Assert.IsNull(model.Notice); // no words, no notice
    }

    [TestMethod]
    public void TheMenusResultIsNoNotice()
    {
        var arrived = new List<UpdateEvent>();
        model.UpdateArrived += arrived.Add;
        Emit(Newer, atStart: false);
        Assert.IsNull(model.Notice);
        Assert.AreEqual("11", arrived.Single().Result.Current);
    }

    [TestMethod]
    public async Task TheDialogChecksThenShowsANewerReleaseWithItsDownloadButton()
    {
        using var dialog = new UpdateDialogModel(model, Strings.English);
        var drawn = 0;
        dialog.Changed += () => drawn++;
        Assert.AreEqual(UpdateStage.Checking, dialog.Stage);
        Assert.AreEqual("Checking for Updates…", dialog.Title);
        Assert.AreEqual("Cancel", dialog.CloseText);
        Assert.IsNull(dialog.PrimaryText);
        await dialog.StartAsync();
        Assert.AreEqual(UpdateStage.Checking, dialog.Stage);
        CollectionAssert.Contains(core.Sent.ToList(), Command.CheckUpdate().Line(0));
        Emit(Newer, atStart: false);
        Assert.AreEqual(UpdateStage.Newer, dialog.Stage);
        Assert.AreEqual("Stickler 12 Is Available", dialog.Title);
        Assert.AreEqual("You have Stickler 11.", dialog.Body);
        Assert.AreEqual("https://example.test/v12", dialog.Url);
        Assert.AreEqual("Open Download Page", dialog.PrimaryText);
        Assert.AreEqual("Close", dialog.CloseText);
        Assert.IsGreaterThan(0, drawn);
    }

    [TestMethod]
    public async Task AFailureOffersTryAgainWhichAsksAnew()
    {
        using var dialog = new UpdateDialogModel(model, Strings.English);
        await dialog.StartAsync();
        Emit(Failed, atStart: false);
        Assert.AreEqual(UpdateStage.Failed, dialog.Stage);
        Assert.AreEqual("No connection.", dialog.Body);
        Assert.AreEqual("Try Again", dialog.PrimaryText);
        await dialog.TryAgainAsync();
        Assert.AreEqual(UpdateStage.Checking, dialog.Stage);
        Assert.AreEqual(2, core.Sent.Count(line => line == Command.CheckUpdate().Line(0)));
        Emit(Current, atStart: false);
        Assert.AreEqual(UpdateStage.Current, dialog.Stage);
    }

    [TestMethod]
    [DataRow("not running")]
    [DataRow("\"ok\": true, \"checking\": false")]
    public async Task ACoreThatCannotAnswerIsAFailureWithAReasonOfItsOwn(string answer)
    {
        core.Answer("check_update", answer);
        using var dialog = new UpdateDialogModel(model, Strings.English);
        await dialog.StartAsync();
        Assert.AreEqual(UpdateStage.Failed, dialog.Stage);
        Assert.AreEqual("Could Not Check for Updates", dialog.Title);
        Assert.AreEqual("Something went wrong inside Stickler.", dialog.Body);
        Assert.AreEqual("Try Again", dialog.PrimaryText);
    }

    [TestMethod]
    public async Task ADialogClosedBeforeTheResultIgnoresIt()
    {
        var dialog = new UpdateDialogModel(model, Strings.English);
        await dialog.StartAsync();
        dialog.Dispose(); // Cancel
        Emit(Newer, atStart: false);
        Assert.AreEqual(UpdateStage.Checking, dialog.Stage);
    }

    [TestMethod]
    public async Task TheStartNoticeIsNotTheDialogsAnswer()
    {
        using var dialog = new UpdateDialogModel(model, Strings.English);
        await dialog.StartAsync();
        Emit(Newer, atStart: true);
        Assert.AreEqual(UpdateStage.Checking, dialog.Stage);
        Emit(Current, atStart: false);
        Emit(Newer, atStart: false); // a second answer does not replace the first
        Assert.AreEqual(UpdateStage.Current, dialog.Stage);
    }

    [TestMethod]
    public async Task DetailsShowTheGivenResultWithoutAskingAgain()
    {
        var found = ((UpdateEvent)Incoming.Parse($"{{\"event\": \"update\", \"seq\": 1, \"at_start\": true, \"result\": {{{Newer}, \"show\": true}}}}")).Result;
        using var dialog = new UpdateDialogModel(model, Strings.English, found);
        Assert.AreEqual(UpdateStage.Newer, dialog.Stage);
        await dialog.StartAsync();
        CollectionAssert.DoesNotContain(core.Sent.ToList(), Command.CheckUpdate().Line(0));
        Assert.AreEqual("Open Download Page", dialog.PrimaryText);
    }

    [TestMethod]
    public async Task TheBoxStartsFromTheSettingsAndTogglingSendsTheChoice()
    {
        core.Answer("settings", "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"song_volume\": 0.7, \"hits_volume\": 1.0, \"check_updates\": true");
        using var dialog = new UpdateDialogModel(model, Strings.English);
        Assert.IsFalse(dialog.AtEveryStart);
        await dialog.StartAsync();
        Assert.IsTrue(dialog.AtEveryStart);
        dialog.SetAtEveryStart(false);
        Assert.IsFalse(dialog.AtEveryStart);
        Assert.IsTrue(await Settled(() => core.Sent.Contains(Command.SetCheckUpdates(false).Line(0))));
    }

    [TestMethod]
    public async Task ABoxToggledBeforeTheSettingsArrivedKeepsTheReadersChoice()
    {
        core.Answer("settings", "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"song_volume\": 0.7, \"hits_volume\": 1.0, \"check_updates\": true");
        using var dialog = new UpdateDialogModel(model, Strings.English);
        dialog.SetAtEveryStart(false);
        await dialog.StartAsync();
        Assert.IsFalse(dialog.AtEveryStart);
    }

    [TestMethod]
    public async Task AModelWithoutACoreChecksNothingAndSaysSo()
    {
        var idle = new AppModel(["en"], _ => core, work => work());
        Assert.IsFalse(await idle.CheckUpdateAsync());
        Assert.IsFalse(await idle.CheckUpdatesOnAsync());
        idle.CheckUpdateAtStart();
        idle.SetCheckUpdates(true);
    }
}
