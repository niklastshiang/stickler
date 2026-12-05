namespace Stickler.Core.Tests;

/// <summary>The row "Notation" in the corrections pane (SPEC.md "Notation after Gould"): a
/// setting for every song that the sheet's model keeps beside the note size.</summary>
[TestClass]
public sealed class NotationTests
{
    private const string Settings = "\"ok\": true, \"appearance\": \"system\", \"zoom\": 1.0, \"song_volume\": 0.7, \"hits_volume\": 1.0, \"setup_agreed\": true, \"notation_style\": \"gould\", \"percent\": \"100%\"";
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
    public async Task TheStyleComesFromTheSettingsAtStart()
    {
        var sheet = Model();
        Assert.AreEqual("compact", sheet.NotationStyle);
        var core = new ScriptedCore();
        sheet.Attach(core);
        core.Answer("settings", 0, Settings);
        Assert.IsTrue(await Settled(() => sheet.NotationStyle == "gould"));
    }

    [TestMethod]
    public async Task AChoiceShowsAtOnceAndThenWhatTheCoreStored()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetNotationStyle("gould");
        Assert.AreEqual("gould", sheet.NotationStyle); // at once
        Assert.AreEqual("{\"id\":0,\"cmd\":\"set_notation_style\",\"style\":\"gould\"}", core.Sent[^1]);
        // the core could not save it: the stored style comes back
        core.Answer("set_notation_style", 0, "\"ok\": true, \"notation_style\": \"compact\"");
        Assert.IsTrue(await Settled(() => sheet.NotationStyle == "compact"));
    }

    [TestMethod]
    public async Task ARefusedChoiceKeepsTheStyleBeforeAndSaysWhy()
    {
        var sheet = Model();
        var core = new ScriptedCore();
        sheet.Attach(core);
        sheet.SetNotationStyle("gould");
        core.Answer("set_notation_style", 0, "\"ok\": false, \"error\": {\"code\": \"bad_argument\", \"message\": \"No.\"}");
        Assert.IsTrue(await Settled(() => sheet.NotationStyle == "compact"));
        lock (gate)
        {
            Assert.AreEqual("No.", refusals.Single().Message);
        }
    }

    [TestMethod]
    public void WithoutACoreNothingChanges()
    {
        var sheet = Model();
        sheet.SetNotationStyle("gould");
        Assert.AreEqual("compact", sheet.NotationStyle);
    }
}
