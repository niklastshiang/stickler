"""What the About windows of the three apps link to and thank (SPEC.md, module `about-links`).
The Mac and Windows apps hold the same addresses in `About.swift` and `About.cs`; a test
(tests/app/test_about.py) keeps the three equal."""

from stickler_app.i18n import N_

WEBSITE = "https://stickler.tshia.ng/"
SOURCE = "https://github.com/niklastshiang/stickler"
ISSUES = "https://github.com/niklastshiang/stickler/issues"
AUTHOR = "https://tshia.ng/"
TELEGRAM = "https://t.me/tshia_ng"

# The links by the names they show: addresses and proper names, not translated
LINKS = (
    ("stickler.tshia.ng", WEBSITE),
    ("tshia.ng", AUTHOR),
    ("Telegram", TELEGRAM),
    ("GitHub", SOURCE),
)

# Translators: the About window, a link to the page where people report bugs (Mac and Windows)
REPORT = N_("Report a Problem")
# Translators: the About window, the heading over the names of the open models Stickler uses
# (ADTOF, Beat This!, Demucs, BS-RoFormer, Transkun), as thanks to the people who made them
THANKS = N_("Thanks to These Models")

MODELS = (
    ("ADTOF", "https://github.com/xavriley/ADTOF-pytorch"),
    ("Beat This!", "https://github.com/CPJKU/beat_this"),
    ("Demucs", "https://github.com/adefossez/demucs"),
    ("BS-RoFormer", "https://github.com/nomadkaraoke/python-audio-separator"),
    ("Transkun", "https://github.com/Yujia-Yan/Transkun"),
)
