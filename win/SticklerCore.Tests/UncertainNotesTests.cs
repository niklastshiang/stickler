namespace Stickler.Core.Tests;

/// <summary>The row "Uncertain Notes" in the corrections pane (SPEC.md release 18, decision 13): a
/// setting for every song, on at first, that the sheet's model keeps beside the note size and
/// whose change asks for the pages again.</summary>
[TestClass]
public sealed class UncertainNotesTests
{
    private const string Settings = "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"uncertain_notes\": false";
    private const string Pages = "\"ok\": true, \"zoom\": 1.0, \"pages\": [{\"svg\": \"<svg/>\", \"width\": 800.0, \"height\": 300.0, \"bars\": []}]";
    private readonly Lock gate = new();
    private readonly List<BridgeError> refusals = [];

    private static Task<bool> Settled(Func<bool> condition) => Recorder.Eventually(condition, 10);

    private SheetModel Model() =>
        new(work =>
        {
            lock (gate)
            {
                work();
            }
        }, TimeSpan.FromMilliseconds(50), error =>
        {
            lock (gate)
            {
                refusals.Add(error);
            }
        });

    private static Screen Result() =>
        ((StateEvent)Incoming.Parse(BridgeLines.Complete(
            "{\"event\": \"state\", \"seq\": 1, \"state\": {\"kind\": \"result\", \"song\": \"/m/e.flac\", \"title\": \"E\", \"subtitle\": \"\", "
            + "\"artist\": \"\", \"seconds\": 10.0, \"tempo\": 90, \"meter\": [4, 4], \"musicxml\": \"/c/e.musicxml\", \"sheet\": 1, "
            + "\"has_uncertain\": true, \"can_open\": true, \"can_export\": true}}"))).State.Screen;

    [TestMethod]
    public async Task ItIsOnAtFirstAndComesFromTheSettingsAtStart()
    {
        var sheet = Model();
        Assert.IsTrue(sheet.UncertainNotes);
        var core = new ScriptedCore();
        sheet.Attach(core);
        core.Answer("settings", 0, Settings);
        Assert.IsTrue(await Settled(() => !sheet.UncertainNotes));
    }

    [TestMethod]
    public async Task AChoiceShowsAtOnceThenWhatTheCoreStoredAndTheShownPagesAreAskedForAgain()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.Show(Result());
        sheet.Resize(800);
        Assert.IsTrue(await Settled(() => core.Count("pages") == 1));
        core.Answer("pages", 0, Pages);
        Assert.IsTrue(await Settled(() => sheet.Pages.Count == 1));

        sheet.SetUncertainNotes(false);
        Assert.IsFalse(sheet.UncertainNotes); // at once
        Assert.AreEqual("{\"id\":0,\"cmd\":\"set_uncertain_notes\",\"on\":false}", core.Sent.Last(line => line.Contains("set_uncertain_notes", StringComparison.Ordinal)));
        core.Answer("set_uncertain_notes", 0, "\"ok\": true, \"uncertain_notes\": false");
        Assert.IsTrue(await Settled(() => core.Count("pages") == 2)); // engraved the other way
        core.Answer("pages", 1, Pages);
        Assert.IsTrue(await Settled(() => sheet.Pages.Count == 1));
        Assert.IsFalse(sheet.UncertainNotes);
    }

    [TestMethod]
    public async Task ASettingTheCoreCouldNotSaveComesBackAsTheStoredOne()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetUncertainNotes(false);
        core.Answer("set_uncertain_notes", 0, "\"ok\": true, \"uncertain_notes\": true");
        Assert.IsTrue(await Settled(() => sheet.UncertainNotes));
    }

    [TestMethod]
    public async Task ARefusedChoiceKeepsTheValueBeforeAndSaysWhy()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetUncertainNotes(false);
        core.Answer("set_uncertain_notes", 0, "\"ok\": false, \"error\": {\"code\": \"bad_argument\", \"message\": \"No.\"}");
        Assert.IsTrue(await Settled(() => sheet.UncertainNotes));
        lock (gate)
        {
            Assert.AreEqual("No.", refusals.Single().Message);
        }
    }

    [TestMethod]
    public void WithoutACoreNothingChanges()
    {
        var sheet = Model();
        sheet.SetUncertainNotes(false);
        Assert.IsTrue(sheet.UncertainNotes);
    }
}
