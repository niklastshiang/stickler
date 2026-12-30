"""The reader's choice of the graphics card (SPEC.md, module `graphics-card`): what is offered,
what it costs, and what the setup and the separations then do."""

import pytest

from stickler import api, gpu
from stickler_app import bridge, controller, exports, graphics, settings, setup

RTX = gpu.Card("NVIDIA GeForce RTX 4060", "nvidia")
MAC = gpu.Card("Apple", "apple")


@pytest.fixture
def card(monkeypatch):
    return lambda found: monkeypatch.setattr(gpu, "card", lambda: found)


def choose(on):
    settings.update(settings.store_path(), graphics=on)


def test_without_a_card_nothing_is_offered_and_all_stays_as_it_was(card):
    choose(True)  # the card was taken out since
    assert graphics.choice() is None
    assert (graphics.device(), graphics.ran_on()) == ("auto", "cpu")
    assert graphics.setup_device("demucs") == "cpu"


def test_an_nvidia_card_is_off_until_chosen_and_says_what_it_downloads(card):
    card(RTX)
    offered = graphics.choice()
    assert offered.label == "Use the Graphics Card (NVIDIA GeForce RTX 4060)"
    assert f"about {graphics.NVIDIA_EXTRA / 1e9:.1f} GB more" in offered.detail
    assert not offered.on
    assert (graphics.device(), graphics.setup_device("demucs")) == ("cpu", "cpu")
    choose(True)
    assert graphics.choice().on
    assert (graphics.device(), graphics.ran_on()) == (api.GRAPHICS, "gpu")
    assert [graphics.setup_device(a) for a in ("demucs", "roformer_piano", "adtof")] == [
        "cuda",
        "cuda",
        "cpu",
    ]


def test_a_macs_chip_is_on_until_turned_off_and_downloads_nothing_more(card):
    card(MAC)
    assert graphics.choice().on and graphics.device() == api.GRAPHICS
    assert "Nothing more is downloaded" in graphics.choice().detail
    assert graphics.setup_device("demucs") == "cpu"  # its plain environment runs on the chip
    choose(False)
    assert not graphics.choice().on and graphics.device() == "cpu"


def test_the_sizes_grow_by_what_the_card_needs(card):
    plain = setup.step_size("environment:roformer_piano")
    card(RTX)
    choose(True)
    assert setup.step_size("environment:roformer_piano") == plain + graphics.NVIDIA_EXTRA
    assert setup.step_size("environment:adtof") == setup.SIZES["environment:adtof"]
    assert setup.step_size("weights:beat_this") == setup.SIZES["weights:beat_this"]
    assert setup.share("environment:roformer_piano", plain) < 1
    text = exports.drum_track_cost(240, download=True).text
    assert f"{exports.SEPARATOR_DOWNLOAD_GB + graphics.NVIDIA_EXTRA / 1e9:.1f} GB" in text
    assert text.endswith("On the graphics card it goes faster.")
    size = setup.model_size("roformer_piano", graphics.NVIDIA_EXTRA)
    piano = exports.piano_track_cost(240, pace=None, download=True).text
    assert size != setup.model_size("roformer_piano")
    assert f"BS-RoFormer is downloaded once (about {size})" in piano


def test_a_pace_measured_on_the_card_needs_no_hint(card):
    card(RTX)
    choose(True)
    assert "graphics card" not in exports.piano_track_cost(240, pace=0.2, download=False).text


def test_the_choice_is_remembered_and_says_when_it_could_not_be(card, monkeypatch):
    notices = []
    ctl = controller.Controller(post=notices.append)
    assert not ctl.set_graphics(True)  # no card
    assert settings.load(settings.store_path()).graphics is None
    card(RTX)
    assert ctl.set_graphics(True) and graphics.chosen()

    def full(*_a, **_kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(settings, "update", full)
    assert not ctl.set_graphics(False)
    assert "No space left on device" in notices[-1].text


def test_hello_carries_the_choice(card):
    assert bridge.hello()["graphics"] is None
    card(RTX)
    said = bridge.hello()["graphics"]
    assert set(said) == {"label", "detail", "on"} and said["on"] is False


@pytest.mark.parametrize(("stored", "read"), [("true", True), ("false", False), ('"yes"', None)])
def test_a_damaged_choice_counts_as_not_chosen(tmp_path, stored, read):
    path = tmp_path / "settings.json"
    path.write_text(f'{{"graphics": {stored}}}', encoding="utf-8")
    assert settings.load(path).graphics is read
