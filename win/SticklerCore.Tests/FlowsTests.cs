namespace Stickler.Core.Tests;

/// <summary>Answers the questions as told and records what was asked.</summary>
internal sealed class FakeAsk : IAsk
{
    public List<string> Asked { get; } = [];

    public string? Save { get; set; } = @"C:\Out\file";

    public string? Open { get; set; } = @"C:\In\song.flac";

    public bool Yes { get; set; } = true;

    public bool? Box { get; set; } = false;

    /// <summary>Runs when a question is asked, before it is answered (the window changes meanwhile).</summary>
    public Action? OnConfirm { get; set; }

    /// <summary>Runs when the save dialog is up, before it is answered (the window changes meanwhile).</summary>
    public Action? OnSave { get; set; }

    public Task<string?> SaveFileAsync(string name, IReadOnlyList<string> endings)
    {
        Asked.Add($"save {name} [{string.Join(",", endings)}]");
        OnSave?.Invoke();
        return Task.FromResult(Save);
    }

    public Task<string?> OpenFileAsync(IReadOnlyList<string> endings)
    {
        Asked.Add($"open [{string.Join(",", endings)}]");
        return Task.FromResult(Open);
    }

    public Task<bool> ConfirmAsync(string title, string text, string action)
    {
        Asked.Add($"confirm {title} | {text} | {action}");
        OnConfirm?.Invoke();
        return Task.FromResult(Yes);
    }

    public Task<bool?> ConfirmWithBoxAsync(string title, string text, string action, string box)
    {
        Asked.Add($"confirm {title} | {text} | {action} | {box}");
        return Task.FromResult(Box);
    }

    public Task OpenWithAsync(string file)
    {
        Asked.Add($"open with {file}");
        return Task.CompletedTask;
    }
}

[TestClass]
public sealed class FlowsTests
{
    private const string Result =
        "{\"kind\": \"result\", \"song\": \"C:\\\\Music\\\\Eye of the Tiger.flac\", \"title\": \"Eye of the Tiger\", \"subtitle\": \"\", \"artist\": \"\", "
        + "\"seconds\": 10.0, \"tempo\": 90, \"meter\": [4, 4], \"musicxml\": \"C:\\\\Cache\\\\a.musicxml\", \"can_open\": true, \"can_export\": true}";

    private const string Names =
        "\"ok\": true, \"musicxml\": \"Eye of the Tiger.musicxml\", \"pdf\": \"Eye of the Tiger.pdf\", "
        + "\"track\": \"Eye of the Tiger (drums).flac\", \"without\": \"Eye of the Tiger (without drums).flac\"";

    private readonly FakeCore core = new();
    private readonly FakeAsk ask = new();
    private AppModel model = null!;
    private Flows flows = null!;

    [TestInitialize]
    public void Launch()
    {
        model = new AppModel(["en"], _ => core, work => work());
        model.Launch();
        flows = new Flows(model, ask, Strings.English);
    }

    private void ShowResult()
    {
        core.Answer("file_names", Names);
        core.Emit($"{{\"event\": \"state\", \"seq\": 1, \"state\": {Result}}}");
    }

    private async Task<IReadOnlyList<string>> SentAfterStart(int count)
    {
        Assert.IsTrue(await Recorder.Eventually(() => core.Sent.Count >= count + 1, 10));
        return [.. core.Sent.Skip(1)];
    }

    [TestMethod]
    public async Task ASongIsOpenedFromTheOpenDialogOrNotAtAll()
    {
        await flows.OpenSongAsync();
        ask.Open = null;
        await flows.OpenSongAsync();
        Assert.AreEqual(Command.Open(@"C:\In\song.flac").Line(0), (await SentAfterStart(1)).Single());
        StringAssert.StartsWith(ask.Asked[0], "open [mp3,flac,wav");
    }

    [TestMethod]
    public async Task NothingIsExportedWithoutAResult()
    {
        await flows.ExportMusicXmlAsync();
        await flows.ExportTrackAsync();
        await flows.OpenWithAsync();
        Assert.IsEmpty(ask.Asked);
        Assert.IsNull(flows.Result);
    }

    [TestMethod]
    public async Task TheMusicXmlIsSavedUnderTheSongsName()
    {
        ShowResult();
        await flows.ExportMusicXmlAsync();
        CollectionAssert.AreEqual(new List<string> { "save Eye of the Tiger.musicxml [musicxml]" }, ask.Asked);
        var sent = await SentAfterStart(2);
        Assert.AreEqual(Command.FileNames.Line(0), sent[0]);
        Assert.AreEqual(Command.ExportMusicXml(@"C:\Out\file").Line(0), sent[1]);
        ask.Save = null;
        await flows.ExportMusicXmlAsync();
        Assert.HasCount(4, core.Sent); // the names asked again, nothing exported
    }

    [TestMethod]
    public async Task TheDrumTrackSaysItsCostFirstAndCanBeLeft()
    {
        ShowResult();
        core.Answer("track_cost", "\"ok\": true, \"minutes\": 8, \"text\": \"About 8 minutes.\", \"download\": true, \"question\": \"Save the Drum Track?\", \"action\": \"Choose Where to Save…\"");
        await flows.ExportTrackAsync();
        Assert.AreEqual("confirm Save the Drum Track? | About 8 minutes. | Choose Where to Save…", ask.Asked[0]);
        Assert.AreEqual("save Eye of the Tiger (drums).flac [flac,wav]", ask.Asked[1]);
        var sent = await SentAfterStart(3);
        Assert.AreEqual(Command.TrackCost(ExportPurpose.Track).Line(0), sent[0]);
        Assert.AreEqual(Command.ExportTrack(@"C:\Out\file", ExportPurpose.Track).Line(0), sent[2]);
        ask.Yes = false;
        await flows.ExportTrackAsync();
        Assert.HasCount(3, ask.Asked); // no save dialog after Cancel
        core.Answer("track_cost", "\"ok\": false, \"error\": {\"code\": \"not_now\", \"message\": \"No.\"}");
        await flows.ExportTrackAsync();
        Assert.HasCount(3, ask.Asked); // the refusal is the notice, no question
    }

    [TestMethod]
    public async Task OpenWithShowsWindowsChooserForTheMusicXml()
    {
        ShowResult();
        await flows.OpenWithAsync();
        Assert.AreEqual(@"open with C:\Cache\a.musicxml", ask.Asked.Single());
    }

    [TestMethod]
    public async Task ABackupGetsTheDaysNameAndARestoreAsksWithWhatItHolds()
    {
        core.Answer("backup_name", "\"ok\": true, \"name\": \"Stickler Backup 2026-11-25.zip\"");
        await flows.BackUpAsync();
        Assert.AreEqual("save Stickler Backup 2026-11-25.zip [zip]", ask.Asked[0]);
        await SentAfterStart(2); // back_up goes through the model's sender, the summary not
        core.Answer("backup_summary", "\"ok\": true, \"created\": \"2026-11-22\", \"songs\": 12, \"size\": 4, \"text\": \"Made on 2026-11-22.\"");
        ask.Open = @"C:\B\backup.zip";
        await flows.RestoreAsync();
        Assert.AreEqual("confirm Restore Backup? | Made on 2026-11-22. | Restore", ask.Asked[2]);
        var sent = await SentAfterStart(4);
        Assert.AreEqual(Command.BackupName.Line(0), sent[0]);
        Assert.AreEqual(Command.BackUp(@"C:\Out\file").Line(0), sent[1]);
        Assert.AreEqual(Command.Restore(@"C:\B\backup.zip").Line(0), sent[3]);
        ask.Yes = false;
        await flows.RestoreAsync();
        ask.Open = null;
        await flows.RestoreAsync();
        ask.Save = null;
        await flows.BackUpAsync();
        Assert.HasCount(7, core.Sent); // start, backup_name, back_up, backup_summary, restore, backup_summary, backup_name
    }

    [TestMethod]
    public async Task RemovingAsksWithTheSizesAndTheBoxDecidesEverything()
    {
        core.Answer("removal_sizes", "\"ok\": true, \"models\": 1, \"everything\": 2, \"models_text\": \"This frees 2.2 GB.\", \"everything_text\": \"E\"");
        ask.Box = true;
        await flows.RemoveModelsAsync();
        Assert.AreEqual(
            "confirm Remove Downloaded Models? | This frees 2.2 GB. | Remove | Also remove settings, recent songs and corrections",
            ask.Asked.Single());
        var sent = await SentAfterStart(2);
        Assert.AreEqual(Command.RemoveModels(true).Line(0), sent[1]);
        ask.Box = null;
        await flows.RemoveModelsAsync();
        core.Answer("removal_sizes", "not running");
        await flows.RemoveModelsAsync();
        Assert.HasCount(2, ask.Asked);
    }

    private const string A4 = "\"ok\": true, \"title\": \"Eye of the Tiger\", \"pages\": [{\"svg\": \"<svg/>\", \"width\": 1050.0, \"height\": 1485.0, \"bars\": []}]";

    /// <summary>A folder of its own with an older <c>out.pdf</c> the save dialog points at.</summary>
    private string OldPdf()
    {
        var folder = Path.Combine(Path.GetTempPath(), $"stickler-pdf-{Guid.NewGuid():N}");
        Directory.CreateDirectory(folder);
        var dest = Path.Combine(folder, "out.pdf");
        File.WriteAllText(dest, "old");
        ask.Save = dest;
        return dest;
    }

    [TestMethod]
    public async Task ThePdfIsPrintedToAFileOfItsOwnThatThenTakesTheChosenPlace()
    {
        ShowResult();
        core.Answer("a4_pages", A4);
        var dest = OldPdf();
        string? part = null;
        A4Pages? printed = null;
        await flows.ExportPdfAsync(async (pages, path) =>
        {
            printed = pages;
            part = path;
            Assert.AreEqual("old", await File.ReadAllTextAsync(dest)); // untouched while printing
            await File.WriteAllTextAsync(path, "new");
            return true;
        });
        Assert.AreEqual("save Eye of the Tiger.pdf [pdf]", ask.Asked.Single());
        Assert.AreEqual("Eye of the Tiger", printed!.Title);
        Assert.AreNotEqual(dest, part);
        Assert.AreEqual(Path.GetDirectoryName(dest), Path.GetDirectoryName(part)); // beside it: a rename
        Assert.StartsWith(".out.pdf.", Path.GetFileName(part));
        Assert.IsFalse(File.Exists(part));
        Assert.AreEqual("new", await File.ReadAllTextAsync(dest));
        Assert.AreEqual(new Notice("Saved “out.pdf”", dest), model.Notice);
    }

    [TestMethod]
    public async Task AFailedPrintLeavesNoHalfFileKeepsTheOldOneAndSaysWhy()
    {
        ShowResult();
        core.Answer("a4_pages", A4);
        var dest = OldPdf();
        string? part = null;
        await flows.ExportPdfAsync(async (_, path) =>
        {
            part = path;
            await File.WriteAllTextAsync(path, "half");
            return false;
        });
        Assert.AreEqual("old", await File.ReadAllTextAsync(dest));
        Assert.IsFalse(File.Exists(part));
        Assert.StartsWith("Could not save: ", model.Notice!.Text);
        Assert.IsNull(model.Notice.Opens);
        // a print that throws is told the same way, with its own reason
        await flows.ExportPdfAsync((_, _) => throw new IOException("The disk is full."));
        Assert.AreEqual(new Notice("Could not save: The disk is full.", null), model.Notice);
        Assert.AreEqual("old", await File.ReadAllTextAsync(dest));
    }

    [TestMethod]
    public async Task APrintThatStillHoldsItsFileOrAnUnreadableReplyIsToldNotFatal()
    {
        ShowResult();
        core.Answer("a4_pages", A4);
        var dest = OldPdf();
        FileStream? held = null;
        try
        {
            // a print that ran out of time still writes: its file cannot be deleted yet
            await flows.ExportPdfAsync((_, path) =>
            {
                held = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
                return Task.FromResult(false);
            });
            Assert.StartsWith("Could not save: ", model.Notice!.Text);
            Assert.AreEqual("old", await File.ReadAllTextAsync(dest));
        }
        finally
        {
            held?.Dispose();
        }
        // a reply without the pages this release reads
        core.Answer("a4_pages", "\"ok\": true");
        var printed = false;
        await flows.ExportPdfAsync((_, _) =>
        {
            printed = true;
            return Task.FromResult(true);
        });
        Assert.IsFalse(printed);
        Assert.StartsWith("Could not save: ", model.Notice!.Text);
    }

    [TestMethod]
    public async Task NoPdfWithoutAResultAPlaceOrThePages()
    {
        var calls = 0;
        Task<bool> Print(A4Pages pages, string path)
        {
            calls++;
            return Task.FromResult(true);
        }
        await flows.ExportPdfAsync(Print); // no result
        Assert.IsEmpty(ask.Asked);
        ShowResult();
        ask.Save = null; // the save dialog cancelled
        await flows.ExportPdfAsync(Print);
        Assert.IsFalse(core.Sent.Any(line => line.Contains("a4_pages", StringComparison.Ordinal)));
        ask.Save = @"C:\Out\file.pdf";
        core.Answer("a4_pages", "\"ok\": false, \"error\": {\"code\": \"not_now\", \"message\": \"This is not possible right now.\"}");
        await flows.ExportPdfAsync(Print); // the core refuses: its reason is the notice
        Assert.AreEqual(0, calls);
        Assert.AreEqual("This is not possible right now.", model.Notice!.Text);
        await Assert.ThrowsExactlyAsync<ArgumentNullException>(() => flows.ExportPdfAsync(null!));
    }
}

[TestClass]
public sealed class WindowViewTests
{
    private readonly FakeCore core = new();

    private AppModel Shown(string state)
    {
        var model = new AppModel(["en"], _ => core, work => work());
        model.Launch();
        core.Emit($"{{\"event\": \"state\", \"seq\": 1, \"state\": {state}}}");
        return model;
    }

    [TestMethod]
    public void EachStateHasItsPageDialogAndHeader()
    {
        var cases = new (string State, Page Page, SetupDialog Dialog, bool Header)[]
        {
            ("{\"kind\": \"empty\"}", Page.Empty, SetupDialog.None, false),
            ("{\"kind\": \"consent\", \"song\": null, \"heading\": \"H\", \"intro\": \"I\", \"note\": null, \"models\": [], \"total_size\": \"2 GB\"}", Page.Empty, SetupDialog.Consent, false),
            ("{\"kind\": \"setting_up\", \"song\": null, \"heading\": \"H\", \"text\": \"T\", \"steps\": []}", Page.Empty, SetupDialog.Download, false),
            ("{\"kind\": \"setup_failed\", \"song\": null, \"steps\": [], \"step\": \"a\", \"server\": \"s\", \"details\": \"d\"}", Page.Empty, SetupDialog.Failed, false),
            ("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"H\", \"text\": \"T\", \"steps\": []}", Page.Steps, SetupDialog.None, true),
            ("{\"kind\": \"exporting\", \"song\": \"/a\", \"title\": \"a\", \"subtitle\": \"\", \"dest\": \"/d\", \"heading\": \"H\", \"steps\": []}", Page.Steps, SetupDialog.None, true),
            ("{\"kind\": \"failed\", \"song\": \"/a\", \"name\": \"a\", \"reason\": \"analysis\", \"title\": \"\", \"description\": \"\", \"details\": \"\"}", Page.Failed, SetupDialog.None, true),
            ("{\"kind\": \"result\", \"song\": \"/a\", \"title\": \"a\", \"subtitle\": \"\", \"artist\": \"\", \"seconds\": 1, \"tempo\": 90, \"meter\": [4, 4], \"musicxml\": \"/m\"}", Page.Result, SetupDialog.None, true),
            (BridgeLines.Lines("States", "empty")[0].Replace("\"kind\": \"empty\"", "\"kind\": \"tuning\", \"instrument\": \"drums\"", StringComparison.Ordinal), Page.Empty, SetupDialog.None, false),
        };
        foreach (var (state, page, dialog, header) in cases)
        {
            var model = Shown(state);
            Assert.AreEqual(page, WindowView.Page(model), state);
            Assert.AreEqual(dialog, WindowView.Dialog(model), state);
            Assert.AreEqual(header, WindowView.ShowsHeader(model), state);
        }
    }

    [TestMethod]
    public void AStoppedCoreShowsItsPageAndNoSetupDialogOverIt()
    {
        var model = Shown("{\"kind\": \"setting_up\", \"song\": null, \"heading\": \"H\", \"text\": \"T\", \"steps\": []}");
        Assert.AreEqual(SetupDialog.Download, WindowView.Dialog(model));
        core.Stop(new CoreEnd(CoreEndReason.Exited, 1, "", []));
        Assert.AreEqual(Page.Stopped, WindowView.Page(model));
        Assert.AreEqual(SetupDialog.None, WindowView.Dialog(model));
        Assert.IsFalse(WindowView.ShowsHeader(model));
    }

    [TestMethod]
    public void StepStatesAreWordedAsTheOtherAppsWordThem()
    {
        var english = Strings.English;
        Assert.AreEqual("Done Running Waiting", string.Join(" ", new[] { StepProgress.Done, StepProgress.Running, StepProgress.Waiting }.Select(s => WindowView.StepState(s, english))));
    }

    [TestMethod]
    public void TheCoresWordsOverTheConsentAndTheStepsAreKept()
    {
        var consent = (ConsentScreen)Shown(
            "{\"kind\": \"consent\", \"song\": null, \"heading\": \"Welcome to Stickler\", \"intro\": \"To hear the drums, Stickler needs 2 trained models.\", "
            + "\"note\": \"By downloading, you accept the licence.\", \"models\": [], \"total_size\": \"2 GB\"}").State.Screen;
        Assert.AreEqual("Welcome to Stickler", consent.Heading);
        Assert.AreEqual("To hear the drums, Stickler needs 2 trained models.", consent.Intro);
        Assert.AreEqual("By downloading, you accept the licence.", consent.Note);
        var plain = (ConsentScreen)Shown("{\"kind\": \"consent\", \"song\": null, \"heading\": \"H\", \"intro\": \"I\", \"note\": null, \"models\": [], \"total_size\": \"1 GB\"}").State.Screen;
        Assert.IsNull(plain.Note);
        var setting = (SettingUpScreen)Shown("{\"kind\": \"setting_up\", \"song\": null, \"heading\": \"Downloading the Models\", \"text\": \"Wait.\", \"steps\": []}").State.Screen;
        Assert.AreEqual("Downloading the Models", setting.Heading);
        Assert.AreEqual("Wait.", setting.Text);
        var analysing = (AnalysingScreen)Shown("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"Writing the Drum Part\", \"text\": \"Takes about 15 seconds\", \"steps\": []}").State.Screen;
        Assert.AreEqual("Writing the Drum Part", analysing.Heading);
        Assert.AreEqual("Takes about 15 seconds", analysing.Text);
        var exporting = (ExportingScreen)Shown("{\"kind\": \"exporting\", \"song\": \"/a\", \"title\": \"a\", \"subtitle\": \"\", \"dest\": \"/d\", \"heading\": \"Saving the Drum Track\", \"steps\": []}").State.Screen;
        Assert.AreEqual("Saving the Drum Track", exporting.Heading);
    }

    [TestMethod]
    public void TheHeadingAndTheSentenceStandOverTheStepsOfTheAnalysisTheExportsAndThePianosDownload()
    {
        var analysing = WindowView.StepsIntro(Shown("{\"kind\": \"analysing\", \"song\": \"/a\", \"name\": \"a\", \"heading\": \"Writing the Drum Part\", \"text\": \"Takes about 15 seconds\", \"steps\": []}"));
        Assert.AreEqual(new WindowView.StepsWords("Writing the Drum Part", "Takes about 15 seconds"), analysing);
        Assert.IsTrue(analysing!.HasText);
        var exporting = WindowView.StepsIntro(Shown("{\"kind\": \"exporting\", \"song\": \"/a\", \"title\": \"a\", \"subtitle\": \"\", \"dest\": \"/d\", \"heading\": \"Saving the Drum Track\", \"steps\": []}"));
        Assert.AreEqual("Saving the Drum Track", exporting!.Heading);
        Assert.IsFalse(exporting.HasText); // no sentence: no line, no gap
        var piano = WindowView.StepsIntro(Shown("{\"kind\": \"setting_up\", \"song\": \"/a\", \"open_song\": {\"title\": \"a\", \"subtitle\": \"\", \"seconds\": 1.0}, \"heading\": \"Downloading the Models\", \"text\": \"You can go on.\", \"steps\": []}"));
        Assert.AreEqual(new WindowView.StepsWords("Downloading the Models", "You can go on."), piano);
        Assert.IsNull(WindowView.StepsIntro(Shown("{\"kind\": \"setting_up\", \"song\": null, \"heading\": \"H\", \"text\": \"T\", \"steps\": []}")));
        Assert.IsNull(WindowView.StepsIntro(Shown("{\"kind\": \"empty\"}")));
        Assert.IsNull(WindowView.StepsIntro(Shown("{\"kind\": \"result\", \"song\": \"/a\", \"title\": \"a\", \"subtitle\": \"\", \"artist\": \"\", \"seconds\": 1, \"tempo\": 90, \"meter\": [4, 4], \"musicxml\": \"/m\"}")));
    }
}
