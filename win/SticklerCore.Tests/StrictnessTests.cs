using System.Text.Json.Nodes;

namespace Stickler.Core.Tests;

/// <summary>The one contract (SPEC.md, module <c>core-bridge</c>, task 332): every field the bridge
/// document names is always sent, a line that lacks one is unreadable (logged, the app goes on),
/// and nothing else than <see cref="UnreadableLineException"/> comes out of reading a line.</summary>
[TestClass]
public sealed class StrictnessTests
{
    private static IEnumerable<string> Without(string line)
    {
        var root = JsonNode.Parse(line)!.AsObject();
        foreach (var name in root.Select(pair => pair.Key).ToList())
        {
            var copy = JsonNode.Parse(line)!.AsObject();
            copy.Remove(name);
            yield return copy.ToJsonString();
        }
        if (root["state"] is JsonObject state)
        {
            foreach (var name in state.Select(pair => pair.Key).ToList())
            {
                var copy = JsonNode.Parse(line)!.AsObject();
                copy["state"]!.AsObject().Remove(name);
                yield return copy.ToJsonString();
            }
        }
    }

    [TestMethod]
    public void EveryDocumentedLineWithAFieldLessReadsOrIsUnreadableAndNeverFailsOtherwise()
    {
        var cut = 0;
        var states = BridgeLines.Blocks().Where(b => b.Section == "States").SelectMany(b => b.Lines)
            .Select(state => $"{{\"event\": \"state\", \"seq\": 1, \"state\": {state}}}");
        foreach (var line in BridgeLines.EventLines().Concat(states))
        {
            foreach (var shorter in Without(line))
            {
                cut++;
                try
                {
                    Incoming.Parse(shorter);
                }
                catch (UnreadableLineException)
                {
                    // the one way a line ends unread
                }
            }
        }
        Assert.IsGreaterThan(100, cut);
    }

    [TestMethod]
    public void AStateWithoutItsAbilitiesOrItsSideIsUnreadable()
    {
        var states = BridgeLines.Lines("Events", "state");
        Assert.IsNotEmpty(states);
        var result = JsonNode.Parse(BridgeLines.Complete("{\"event\": \"state\", \"state\": {\"kind\": \"result\"}}"))!;
        foreach (var name in new[] { "can_open", "can_export", "can_export_sheet", "can_export_track", "can_show_instrument", "instrument", "bars", "sheet", "correcting" })
        {
            var copy = JsonNode.Parse(result.ToJsonString())!;
            copy["state"]!.AsObject().Remove(name);
            Assert.ThrowsExactly<UnreadableLineException>(() => Incoming.Parse(copy.ToJsonString()), name);
        }
        var empty = JsonNode.Parse(BridgeLines.Complete("{\"event\": \"state\", \"state\": {\"kind\": \"empty\"}}"))!;
        Assert.IsNull(empty["state"]!["instrument"]); // the empty page has no side
        Assert.IsInstanceOfType<StateEvent>(Incoming.Parse(empty.ToJsonString()));
    }

    [TestMethod]
    public async Task AReplyTheAppCannotReadAnswersNothingAndDoesNotCrash()
    {
        var core = new FakeCore();
        var model = new AppModel(["en"], _ => core, work => work(), TimeSpan.FromMilliseconds(20));
        model.Launch();
        core.Answer("whats_new", "\"ok\": true"); // no `news`: unreadable
        Assert.IsNull(await model.WhatsNewAsync());
        core.Answer("check_update", "\"ok\": true");
        Assert.IsFalse(await model.CheckUpdateAsync());
    }
}
