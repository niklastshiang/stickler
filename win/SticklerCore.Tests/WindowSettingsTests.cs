namespace Stickler.Core.Tests;

/// <summary>The corrections pane open or closed is the core's setting <c>corrections_shown</c> (task 332,
/// B3; before, the app's own <c>window.json</c>): the sheet's model reads it with the note size at
/// start and sends a change, as it does for the row "Uncertain Notes".</summary>
[TestClass]
public sealed class WindowSettingsTests
{
    private const string Settings = "\"ok\": true, \"zoom\": 1.5, \"percent\": \"150%\", \"corrections_shown\": true";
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

    [TestMethod]
    public void TheSettingsReplyCarriesTheFlag()
    {
        var shown = SheetSettings.From(Reply.Parse(BridgeLines.Reply("settings", "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"corrections_shown\": true")));
        var hidden = SheetSettings.From(Reply.Parse(BridgeLines.Reply("settings", "\"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"corrections_shown\": false")));
        Assert.Contains("corrections_shown", Assert.ThrowsExactly<UnreadableLineException>(() => SheetSettings.From(Reply.Parse(
            "{\"id\": 1, \"ok\": true, \"zoom\": 1.0, \"percent\": \"100%\", \"notation_style\": \"compact\", \"uncertain_notes\": true}"))).Message);
        Assert.IsTrue(shown.CorrectionsShown);
        Assert.IsFalse(hidden.CorrectionsShown);
        Assert.AreEqual(1.0, shown.Zoom);
        Assert.AreEqual("100%", shown.Percent);
    }

    [TestMethod]
    public void TheCommandIsOneLineWithTheFlag()
    {
        Assert.AreEqual("{\"id\":4,\"cmd\":\"set_corrections_shown\",\"on\":true}", Command.SetCorrectionsShown(true).Line(4));
        Assert.AreEqual("{\"id\":5,\"cmd\":\"set_corrections_shown\",\"on\":false}", Command.SetCorrectionsShown(false).Line(5));
        Assert.DoesNotContain("\n", Command.SetCorrectionsShown(true).Line(6));
    }

    [TestMethod]
    public void TheStoredValueIsReadFromTheReply()
    {
        Assert.AreEqual(new CorrectionsShownSetting(true), CorrectionsShownSetting.From(Reply.Parse("{\"id\": 1, \"ok\": true, \"corrections_shown\": true}")));
        Assert.AreEqual(new CorrectionsShownSetting(false), CorrectionsShownSetting.From(Reply.Parse("{\"id\": 1, \"ok\": true, \"corrections_shown\": false}")));
        Assert.Throws<UnreadableLineException>(() => CorrectionsShownSetting.From(Reply.Parse("{\"id\": 1, \"ok\": true}")));
    }

    [TestMethod]
    public async Task ItIsClosedAtFirstAndComesFromTheSettingsAtStart()
    {
        var sheet = Model();
        Assert.IsFalse(sheet.CorrectionsShown);
        var core = new ScriptedCore();
        sheet.Attach(core);
        Assert.IsFalse(sheet.CorrectionsShown); // nothing is shown before the core has answered
        core.Answer("settings", 0, Settings);
        Assert.IsTrue(await Settled(() => sheet.CorrectionsShown));
        Assert.AreEqual(1.5, sheet.Zoom);
        Assert.AreEqual("150%", sheet.Percent);
    }

    [TestMethod]
    public async Task AChoiceShowsAtOnceAndTheCoreRemembersIt()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetCorrectionsShown(true);
        Assert.IsTrue(sheet.CorrectionsShown); // at once
        Assert.AreEqual(1, core.Count("set_corrections_shown"));
        Assert.AreEqual("{\"id\":0,\"cmd\":\"set_corrections_shown\",\"on\":true}", core.Sent.Last(line => line.Contains("set_corrections_shown", StringComparison.Ordinal)));
        core.Answer("set_corrections_shown", 0, "\"ok\": true, \"corrections_shown\": true");
        Assert.IsTrue(await Settled(() => sheet.CorrectionsShown));
        sheet.SetCorrectionsShown(false);
        Assert.IsFalse(sheet.CorrectionsShown);
        Assert.AreEqual(2, core.Count("set_corrections_shown"));
    }

    [TestMethod]
    public async Task AChoiceTheCoreCouldNotSaveComesBackAsTheStoredOne()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetCorrectionsShown(true);
        core.Answer("set_corrections_shown", 0, "\"ok\": true, \"corrections_shown\": false");
        Assert.IsTrue(await Settled(() => !sheet.CorrectionsShown));
        lock (gate)
        {
            Assert.IsEmpty(refusals);
        }
    }

    [TestMethod]
    public async Task ARefusedChoiceKeepsTheValueBeforeAndSaysWhy()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetCorrectionsShown(true);
        core.Answer("set_corrections_shown", 0, "\"ok\": false, \"error\": {\"code\": \"bad_argument\", \"message\": \"No.\"}");
        Assert.IsTrue(await Settled(() => !sheet.CorrectionsShown));
        lock (gate)
        {
            Assert.AreEqual("No.", refusals.Single().Message);
        }
    }

    [TestMethod]
    public void WithoutACoreNothingChanges()
    {
        var sheet = Model();
        sheet.SetCorrectionsShown(true);
        Assert.IsFalse(sheet.CorrectionsShown);
        var core = new ScriptedCore();
        sheet.Attach(core);
        Assert.AreEqual(0, core.Count("set_corrections_shown"));
    }
}
