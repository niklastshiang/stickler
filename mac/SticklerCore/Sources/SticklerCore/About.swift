/// What the About window links to and thanks (SPEC.md, module `about-links`): the same places
/// as `src/stickler_app/about.py`, kept equal by `tests/app/test_about.py`.
public enum About {
    /// The links by the names they show: addresses and proper names, not translated.
    public static let links: [(name: String, address: String)] = [
        ("stickler.tshia.ng", "https://stickler.tshia.ng/"),
        ("tshia.ng", "https://tshia.ng/"),
        ("Telegram", "https://t.me/tshia_ng"),
        ("GitHub", "https://github.com/niklastshiang/stickler"),
    ]

    /// The link to the bug reports; its name is a key of the String Catalog.
    public static let report = "Report a Problem"
    public static let issues = "https://github.com/niklastshiang/stickler/issues"

    /// The heading over the models, a key of the String Catalog.
    public static let thanks = "Thanks to These Models"
    public static let models: [(name: String, address: String)] = [
        ("ADTOF", "https://github.com/xavriley/ADTOF-pytorch"),
        ("Beat This!", "https://github.com/CPJKU/beat_this"),
        ("Demucs", "https://github.com/adefossez/demucs"),
        ("BS-RoFormer", "https://github.com/nomadkaraoke/python-audio-separator"),
        ("Transkun", "https://github.com/Yujia-Yan/Transkun"),
    ]
}
