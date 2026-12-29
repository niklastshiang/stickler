namespace Stickler.Core;

/// <summary>What the About dialog links to and thanks (SPEC.md, module <c>about-links</c>): the
/// same places as <c>src/stickler_app/about.py</c>, kept equal by <c>tests/app/test_about.py</c>.</summary>
public static class About
{
    /// <summary>The link to the bug reports; its name is a key of the string tables.</summary>
    public const string Report = "Report a Problem";

    /// <summary>The page with the bug reports.</summary>
    public const string Issues = "https://github.com/niklastshiang/stickler/issues";

    /// <summary>The heading over the models, a key of the string tables.</summary>
    public const string Thanks = "Thanks to These Models";

    /// <summary>The links by the names they show: addresses and proper names, not translated.</summary>
    public static IReadOnlyList<(string Name, string Address)> Links { get; } =
    [
        ("stickler.tshia.ng", "https://stickler.tshia.ng/"),
        ("tshia.ng", "https://tshia.ng/"),
        ("Telegram", "https://t.me/tshia_ng"),
        ("GitHub", "https://github.com/niklastshiang/stickler"),
    ];

    /// <summary>The open models Stickler uses, with their projects' pages.</summary>
    public static IReadOnlyList<(string Name, string Address)> Models { get; } =
    [
        ("ADTOF", "https://github.com/xavriley/ADTOF-pytorch"),
        ("Beat This!", "https://github.com/CPJKU/beat_this"),
        ("Demucs", "https://github.com/adefossez/demucs"),
        ("BS-RoFormer", "https://github.com/nomadkaraoke/python-audio-separator"),
        ("Transkun", "https://github.com/Yujia-Yan/Transkun"),
    ];
}
