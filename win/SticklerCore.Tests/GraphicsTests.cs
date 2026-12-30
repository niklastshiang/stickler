namespace Stickler.Core.Tests;

/// <summary>The choice of the graphics card (SPEC.md, module <c>graphics-card</c>): offered only
/// when the core found one, remembered at once, and shown as the core stored it.</summary>
[TestClass]
public sealed class GraphicsTests
{
    private const string Hello = "{\"event\": \"hello\", \"protocol\": 1, \"graphics\": ";
    private const string Off = "{\"label\": \"Card\", \"detail\": \"More.\", \"on\": false}";
    private const string On = "{\"label\": \"Card\", \"detail\": \"More.\", \"on\": true}";

    private readonly FakeCore core = new();
    private readonly AppModel model;

    public GraphicsTests() => model = new AppModel(["en"], _ => core, work => work());

    [TestMethod]
    public void WithoutACardNothingIsOffered()
    {
        model.Launch();
        Assert.IsNull(model.Graphics);
        core.Emit(Hello + "null}");
        Assert.IsNull(model.Graphics);
    }

    [TestMethod]
    public async Task TheChoiceIsStoredByTheCoreAndShownAsStored()
    {
        model.Launch();
        core.Emit(Hello + Off + "}");
        Assert.AreEqual(new GraphicsChoice("Card", "More.", false), model.Graphics);
        core.Answer("set_graphics", $"\"ok\": true, \"graphics\": {On}");
        Assert.IsTrue(await model.SetGraphicsAsync(true));
        Assert.AreEqual(new GraphicsChoice("Card", "More.", true), model.Graphics);
        core.Answer("set_graphics", $"\"ok\": true, \"graphics\": {On}"); // could not be saved
        Assert.IsTrue(await model.SetGraphicsAsync(false));
        Assert.IsTrue(model.Graphics!.On);
    }

    [TestMethod]
    public async Task WithoutACoreTheChoiceIsOff() => Assert.IsFalse(await model.SetGraphicsAsync(true));

    [TestMethod]
    public void AHelloWithoutTheFieldIsUnreadable()
    {
        var hello = BridgeLines.Complete("{\"event\": \"hello\"}");
        Assert.Contains("graphics", Assert.ThrowsExactly<UnreadableLineException>(
            () => Incoming.Parse(BridgeLines.Without(hello, "graphics"))).Message);
    }
}
