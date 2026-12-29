using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace Stickler.Core.Tests;

/// <summary>Every address of the About dialog opens in a browser (SPEC.md, <c>about-links</c>).</summary>
[TestClass]
public sealed class AboutTests
{
    [TestMethod]
    public void EveryLinkIsAWebAddress()
    {
        string[] addresses = [.. About.Links.Concat(About.Models).Select(link => link.Address), About.Issues];
        Assert.AreEqual(10, addresses.Length);
        foreach (var address in addresses)
        {
            Assert.AreEqual(Uri.UriSchemeHttps, new Uri(address).Scheme);
        }
    }
}
