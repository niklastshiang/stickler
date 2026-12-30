"""The graphics card the models can run on (`stickler.gpu`), found with a stand-in for the
driver's library, and what `device` then means for each model."""

import ctypes

import pytest

from stickler import adapters, api, gpu, runner

RTX = {"name": b"NVIDIA GeForce RTX 4060", "driver": 13020, "card": (8, 9), "memory": 8 * 10**9}


class FakeCuda:
    """The calls of the driver's library `gpu` makes; `fails` names one that returns an error."""

    def __init__(self, fails=None, **found):
        self.found, self.fails = {**RTX, **found}, fails

    def __getattr__(self, call):
        def run(*args):
            if call == self.fails:
                return 100  # CUDA_ERROR_NO_DEVICE
            getattr(self, f"_{call}")(*args)
            return 0

        return run

    def _cuInit(self, flags):
        assert flags == 0

    def _cuDriverGetVersion(self, out):
        out._obj.value = self.found["driver"]

    def _cuDeviceGet(self, out, index):
        assert index == 0
        out._obj.value = 0

    def _cuDeviceGetName(self, out, size, _device):
        assert len(self.found["name"]) < size
        out.value = self.found["name"]

    def _cuDeviceComputeCapability(self, major, minor, _device):
        major._obj.value, minor._obj.value = self.found["card"]

    def _cuDeviceTotalMem_v2(self, out, _device):
        out._obj.value = self.found["memory"]


def find(cuda, system="linux", machine="x86_64"):
    return gpu.find(system, machine, lambda _system: cuda)


@pytest.mark.parametrize(("system", "machine"), [("linux", "x86_64"), ("win32", "AMD64")])
def test_an_nvidia_card_of_today_is_found_with_its_name(system, machine):
    assert find(FakeCuda(), system, machine) == gpu.Card("NVIDIA GeForce RTX 4060", "nvidia")


@pytest.mark.parametrize(
    "short",
    [{"driver": 12080}, {"card": (6, 1)}, {"card": (7, 0)}, {"memory": 2 * 10**9}],
    ids=["old driver", "Pascal", "Volta", "too little memory"],
)
def test_a_card_todays_pytorch_does_not_run_on_is_not_offered(short):
    assert find(FakeCuda(**short)) is None


@pytest.mark.parametrize("just", [{"driver": 13000}, {"card": (7, 5)}, {"memory": 3_500_000_000}])
def test_the_oldest_and_smallest_that_suffice_are_offered(just):
    assert find(FakeCuda(**just)) is not None


def test_no_driver_no_card_and_no_such_call_are_no_card():
    def missing(_system):
        raise OSError("libcuda.so.1: cannot open shared object file")

    assert gpu.find("linux", "x86_64", missing) is None
    assert find(FakeCuda(fails="cuInit")) is None
    assert find(object()) is None


def test_the_driver_library_has_each_systems_name(monkeypatch):
    names = []
    monkeypatch.setattr(ctypes, "CDLL", lambda name: names.append(name) or FakeCuda())
    assert gpu.find("linux", "x86_64") and gpu.find("win32", "AMD64")
    assert names == ["libcuda.so.1", "nvcuda.dll"]


def test_a_mac_with_apple_silicon_has_its_chip_and_other_arm_computers_none():
    assert find(None, "darwin", "arm64") == gpu.Card("Apple", "apple")
    assert find(None, "darwin", "x86_64") is None
    assert find(FakeCuda(), "linux", "aarch64") is None


def test_only_the_separators_go_to_the_card():
    assert api.model_device("demucs", api.GRAPHICS) == "gpu"
    assert api.model_device("roformer_piano", api.GRAPHICS) == "gpu"
    assert api.model_device("adtof", api.GRAPHICS) == "cpu"
    assert api.model_device("demucs", "auto") == "auto"


@pytest.mark.parametrize(
    ("card", "device"),
    [(None, "auto"), (gpu.Card("Apple", "apple"), "graphics"), (gpu.Card("X", "nvidia"), "auto")],
)
def test_the_command_line_uses_a_macs_chip_by_itself(monkeypatch, card, device):
    monkeypatch.setattr(gpu, "card", lambda: card)
    assert api.default_device() == device


def _runs(monkeypatch, tmp_path, works_on):
    ran = []

    def cached_or_run(spec, source, cache, device, execute, **kw):
        ran.append(device)
        return adapters.AdapterResult(device in works_on, tmp_path, None, "out of memory")

    monkeypatch.setattr(runner, "cached_or_run", cached_or_run)
    return ran


@pytest.mark.parametrize(
    ("adapter", "device", "works_on", "ran"),
    [
        ("demucs", "graphics", ("gpu", "cpu"), ["gpu"]),
        ("demucs", "graphics", ("cpu",), ["gpu", "cpu"]),
        ("adtof", "graphics", ("cpu",), ["cpu"]),
    ],
    ids=["on the card", "card fails", "not a separator"],
)
def test_what_fails_on_the_card_runs_again_on_the_processor(
    monkeypatch, tmp_path, adapter, device, works_on, ran
):
    seen = _runs(monkeypatch, tmp_path, works_on)
    steps = api._Steps([("separate", adapter)], None, None)
    run = api._step_runner({adapter: None}, steps, device, tmp_path)
    assert run(adapter, tmp_path / "a.wav") == tmp_path
    assert seen == ran


def test_a_failure_on_an_asked_for_gpu_is_the_answer(monkeypatch, tmp_path):
    seen = _runs(monkeypatch, tmp_path, ("cpu",))
    steps = api._Steps([("separate", "demucs")], None, None)
    run = api._step_runner({"demucs": None}, steps, "gpu", tmp_path)
    with pytest.raises(RuntimeError, match="out of memory"):
        run("demucs", tmp_path / "a.wav")
    assert seen == ["gpu"]
