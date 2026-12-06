"""`stickler doctor`: parsing of GPU tool output and the shape of every check, no real tools."""

import subprocess
import sys
import types
from pathlib import Path

import pytest

from stickler import adapters, doctor, musescore

NVIDIA_SMI_TWO_GPUS = (
    "GPU 0: NVIDIA GeForce RTX 4090 (UUID: GPU-11111111-2222-3333-4444-555555555555)\n"
    "GPU 1: NVIDIA GeForce RTX 3060 (UUID: GPU-66666666-7777-8888-9999-000000000000)\n"
)


class FakeRun:
    """Stands in for subprocess.run: records the call and answers with a fixed result."""

    def __init__(self, stdout="", returncode=0, raises=None):
        self.stdout, self.returncode, self.raises = stdout, returncode, raises
        self.args: list = []
        self.kwargs: dict = {}

    def __call__(self, cmd, **kwargs):
        self.args, self.kwargs = cmd, kwargs
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.returncode, stdout=self.stdout, stderr="")


def patch_run(monkeypatch, **kw) -> FakeRun:
    fake = FakeRun(**kw)
    monkeypatch.setattr(doctor.subprocess, "run", fake)
    return fake


def assert_reads_utf8_text(kwargs: dict) -> None:
    assert kwargs["capture_output"] is True and kwargs["text"] is True
    assert kwargs["encoding"].lower() == "utf-8" and kwargs["errors"] == "replace"
    assert kwargs["timeout"] > 0


# --- nvidia-smi ------------------------------------------------------------------------


def test_nvidia_name_is_the_first_line_of_nvidia_smi_l(monkeypatch):
    fake = patch_run(monkeypatch, stdout=NVIDIA_SMI_TWO_GPUS)
    assert doctor._nvidia_name() == NVIDIA_SMI_TWO_GPUS.splitlines()[0]
    assert fake.args == ["nvidia-smi", "-L"]
    assert_reads_utf8_text(fake.kwargs)


def test_nvidia_name_ignores_blank_lines_around_the_output(monkeypatch):
    patch_run(monkeypatch, stdout="\n\n  GPU 0: NVIDIA A100 (UUID: GPU-1)\n\n")
    assert doctor._nvidia_name() == "GPU 0: NVIDIA A100 (UUID: GPU-1)"


def test_nvidia_name_works_with_a_single_gpu(monkeypatch):
    patch_run(monkeypatch, stdout="GPU 0: NVIDIA A100 (UUID: GPU-1)\n")
    assert doctor._nvidia_name() == "GPU 0: NVIDIA A100 (UUID: GPU-1)"


@pytest.mark.parametrize("code", [1, 9])
def test_nvidia_name_is_none_when_nvidia_smi_fails(monkeypatch, code):
    """A failing nvidia-smi ("couldn't communicate with the NVIDIA driver") names no GPU."""
    patch_run(monkeypatch, stdout="NVIDIA-SMI has failed\n", returncode=code)
    assert doctor._nvidia_name() is None


def test_nvidia_name_is_none_for_empty_output(monkeypatch):
    patch_run(monkeypatch, stdout="\n")
    assert doctor._nvidia_name() is None


@pytest.mark.parametrize(
    "error", [FileNotFoundError("nvidia-smi"), subprocess.TimeoutExpired("nvidia-smi", 30)]
)
def test_nvidia_name_is_none_without_the_tool_or_when_it_hangs(monkeypatch, error):
    patch_run(monkeypatch, raises=error)
    assert doctor._nvidia_name() is None


# --- ROCm probe ------------------------------------------------------------------------


def rocm_spec(tmp_path: Path) -> adapters.AdapterSpec:
    return adapters.AdapterSpec(id="t", stage="transcribers", path=tmp_path / "t")


def test_rocm_probe_runs_the_python_of_the_rocm_environment(monkeypatch, tmp_path):
    spec = rocm_spec(tmp_path)
    fake = patch_run(monkeypatch, stdout="AMD Radeon RX 7900 XTX\n")
    assert doctor._rocm_device_name(spec) == "AMD Radeon RX 7900 XTX"
    python, flag, code = fake.args
    assert python == str(spec.path / adapters.ROCM_ENV / "bin" / "python")
    assert flag == "-c" and isinstance(code, str)
    assert_reads_utf8_text(fake.kwargs)


def run_probe_code(monkeypatch, capsys, available: bool) -> str:
    """Runs the probe's code against a stand-in torch and returns what it prints."""
    fake = patch_run(monkeypatch)
    doctor._rocm_device_name(rocm_spec(Path("unused")))
    code = fake.args[2]
    cuda = types.SimpleNamespace(
        is_available=lambda: available, get_device_name=lambda index: f"Radeon #{index}"
    )
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=cuda))
    exec(code, {})
    return capsys.readouterr().out.strip()


def test_rocm_probe_code_prints_the_name_of_device_zero(monkeypatch, capsys):
    assert run_probe_code(monkeypatch, capsys, available=True) == "Radeon #0"


def test_rocm_probe_code_prints_nothing_without_a_usable_gpu(monkeypatch, capsys):
    assert run_probe_code(monkeypatch, capsys, available=False) == ""


def test_rocm_probe_takes_the_last_line_so_warnings_before_it_do_not_matter(monkeypatch, tmp_path):
    patch_run(monkeypatch, stdout="UserWarning: something\nAMD Radeon PRO W7900\n")
    assert doctor._rocm_device_name(rocm_spec(tmp_path)) == "AMD Radeon PRO W7900"


@pytest.mark.parametrize("stdout", ["", "\n"])
def test_rocm_probe_is_none_when_torch_sees_no_gpu(monkeypatch, tmp_path, stdout):
    patch_run(monkeypatch, stdout=stdout)
    assert doctor._rocm_device_name(rocm_spec(tmp_path)) is None


def test_rocm_probe_is_none_when_the_probe_fails(monkeypatch, tmp_path):
    patch_run(monkeypatch, stdout="Traceback\nImportError: no torch\n", returncode=1)
    assert doctor._rocm_device_name(rocm_spec(tmp_path)) is None


@pytest.mark.parametrize(
    "error", [FileNotFoundError("python"), subprocess.TimeoutExpired("python", 60)]
)
def test_rocm_probe_is_none_without_python_or_when_it_hangs(monkeypatch, tmp_path, error):
    patch_run(monkeypatch, raises=error)
    assert doctor._rocm_device_name(rocm_spec(tmp_path)) is None


# --- check_gpu -------------------------------------------------------------------------


def amd_drm(tmp_path: Path) -> Path:
    card = tmp_path / "drm" / "card1" / "device"
    card.mkdir(parents=True)
    (card / "vendor").write_text("0x1002\n", encoding="utf-8")
    return tmp_path / "drm"


def test_gpu_check_with_nvidia_names_the_gpu_and_cuda(tmp_path):
    check = doctor.check_gpu(
        kfd=tmp_path / "none", drm=tmp_path / "none", nvidia=lambda: "GPU 0: NVIDIA A100"
    )
    assert (check.name, check.ok) == ("gpu", True)
    assert check.detail == "GPU 0: NVIDIA A100 (CUDA)"


def test_gpu_check_with_amd_names_the_drm_card(tmp_path):
    (tmp_path / "kfd").write_text("", encoding="utf-8")
    check = doctor.check_gpu(kfd=tmp_path / "kfd", drm=amd_drm(tmp_path), nvidia=lambda: None)
    assert (check.name, check.ok) == ("gpu", True)
    assert "card1" in check.detail


def test_gpu_check_needs_kfd_even_when_an_amd_card_exists(tmp_path):
    check = doctor.check_gpu(kfd=tmp_path / "no-kfd", drm=amd_drm(tmp_path), nvidia=lambda: None)
    assert (check.name, check.ok) == ("gpu", False)


def test_gpu_check_needs_an_amd_card_even_when_kfd_exists(tmp_path):
    (tmp_path / "kfd").write_text("", encoding="utf-8")
    other = tmp_path / "drm" / "card0" / "device"
    other.mkdir(parents=True)
    (other / "vendor").write_text("0x8086\n", encoding="utf-8")  # Intel
    check = doctor.check_gpu(kfd=tmp_path / "kfd", drm=tmp_path / "drm", nvidia=lambda: None)
    assert (check.name, check.ok) == ("gpu", False)
    assert check.detail


def test_gpu_check_reads_the_vendor_file_as_utf8(tmp_path, monkeypatch):
    (tmp_path / "kfd").write_text("", encoding="utf-8")
    seen = []
    real = Path.read_text

    def spy(self, *args, **kwargs):
        seen.append(kwargs.get("encoding", args[0] if args else None))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    doctor.check_gpu(kfd=tmp_path / "kfd", drm=amd_drm(tmp_path), nvidia=lambda: None)
    assert seen and all(str(e).lower() == "utf-8" for e in seen)


# --- check_adapters --------------------------------------------------------------------


def make_adapter(root: Path, name: str, rocm: str | None = None, env: bool = False, cuda=False):
    """An adapter folder that `discover` finds; `rocm` is the extra [tool.stickler.rocm] text."""
    d = root / "transcribers" / name
    d.mkdir(parents=True)
    (d / "run.py").write_text("", encoding="utf-8")
    if rocm is not None:
        text = f'[project]\nname = "{name}"\nversion = "0"\n[tool.stickler.rocm]\n{rocm}'
        (d / "pyproject.toml").write_text(text, encoding="utf-8")
    if env:
        (d / adapters.ROCM_ENV).mkdir()
    if cuda:
        (d / adapters.CUDA_ENV).mkdir()
    return d


ROCM = 'index = "i"\nreplace = []\npackages = []\n'


@pytest.fixture
def missing(monkeypatch):
    """Replaces adapters.missing_setup (it would run uv); `answer` is what it returns."""
    state = types.SimpleNamespace(answer=[], devices=[])

    def fake(spec, device="auto"):
        state.devices.append(device)
        return list(state.answer)

    monkeypatch.setattr(adapters, "missing_setup", fake)
    return state


def details(tmp_path, **kw):
    return {c.name: c for c in doctor.check_adapters(tmp_path, **kw)}


def test_adapters_are_checked_for_the_cpu_environment(tmp_path, missing):
    make_adapter(tmp_path, "a")
    doctor.check_adapters(tmp_path)
    assert missing.devices == ["cpu"]


def test_adapter_checks_are_named_and_sorted_by_adapter_id(tmp_path, missing):
    for name in ("zeta", "alpha", "mid"):
        make_adapter(tmp_path, name)
    assert [c.name for c in doctor.check_adapters(tmp_path)] == [
        "adapter alpha",
        "adapter mid",
        "adapter zeta",
    ]


def test_ready_adapter_without_rocm_support(tmp_path, missing):
    make_adapter(tmp_path, "a")  # no pyproject.toml at all
    check = details(tmp_path)["adapter a"]
    assert check.ok and check.detail.split("; ") == ["ready", "ROCm: –"]


def test_ready_adapter_with_rocm_config_but_no_rocm_environment(tmp_path, missing):
    make_adapter(tmp_path, "a", rocm=ROCM)
    check = details(tmp_path)["adapter a"]
    assert check.ok and check.detail.split("; ") == ["ready", "ROCm: not built"]


def test_built_rocm_environment_is_not_probed_unless_asked(tmp_path, missing, monkeypatch):
    make_adapter(tmp_path, "a", rocm=ROCM, env=True)
    calls = []
    monkeypatch.setattr(doctor, "_rocm_device_name", lambda spec: calls.append(spec) or "AMD X")
    assert details(tmp_path)["adapter a"].detail.split("; ") == ["ready", "ROCm: built"]
    assert calls == []


def test_probe_adds_the_device_name_of_the_adapters_rocm_environment(
    tmp_path, missing, monkeypatch
):
    d = make_adapter(tmp_path, "a", rocm=ROCM, env=True)
    calls = []
    monkeypatch.setattr(doctor, "_rocm_device_name", lambda spec: calls.append(spec) or "AMD X")
    check = details(tmp_path, probe_gpu=True)["adapter a"]
    assert check.detail.split("; ") == ["ready", "ROCm: AMD X"]
    assert [s.path for s in calls] == [d]


def test_probe_without_a_visible_gpu_still_reports_built(tmp_path, missing, monkeypatch):
    make_adapter(tmp_path, "a", rocm=ROCM, env=True)
    monkeypatch.setattr(doctor, "_rocm_device_name", lambda spec: None)
    check = details(tmp_path, probe_gpu=True)["adapter a"]
    assert check.detail.split("; ") == ["ready", "ROCm: built"]


def test_adapter_that_does_not_prefer_the_gpu_says_auto_uses_cpu(tmp_path, missing):
    make_adapter(tmp_path, "a", rocm=ROCM + "prefer_gpu = false\n", env=True)
    make_adapter(tmp_path, "b", rocm=ROCM + "prefer_gpu = true\n", env=True)
    found = details(tmp_path)
    assert found["adapter a"].detail.split("; ") == ["ready", "ROCm: built (auto uses CPU)"]
    assert found["adapter b"].detail.split("; ") == ["ready", "ROCm: built"]


def test_cuda_environment_is_appended_as_its_own_segment(tmp_path, missing):
    make_adapter(tmp_path, "a", rocm=ROCM, env=True, cuda=True)
    make_adapter(tmp_path, "b", cuda=True)
    found = details(tmp_path)
    assert found["adapter a"].detail.split("; ") == ["ready", "ROCm: built", "CUDA: built"]
    assert found["adapter b"].detail.split("; ") == ["ready", "ROCm: –", "CUDA: built"]


def test_missing_parts_make_the_check_fail_and_name_the_setup_command(tmp_path, missing):
    make_adapter(tmp_path, "a")
    missing.answer = ["environment", "weights"]
    check = details(tmp_path)["adapter a"]
    assert not check.ok
    parts = check.detail.split("; ")
    assert len(parts) == 3 and parts[2] == "ROCm: –"
    assert parts[0].split(" → ")[0].strip() and "→" not in parts[0]
    assert parts[1].endswith(" → stickler setup --adapter a")
    assert "ready" not in check.detail


def test_one_missing_part_names_the_setup_command_behind_it(tmp_path, missing):
    make_adapter(tmp_path, "a")
    missing.answer = ["weights"]
    check = details(tmp_path)["adapter a"]
    assert not check.ok
    problem, rocm = check.detail.split("; ")
    assert problem.split(" → ")[0].strip() and problem.endswith("stickler setup --adapter a")
    assert rocm == "ROCm: –"


# --- Hugging Face, MuseScore, datasets, run_all ----------------------------------------


def test_hf_login_check_name_and_details(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    out = doctor.check_hf_login(token_file=tmp_path / "token")
    assert (out.name, out.ok) == ("hugging face", False)
    assert "hf auth login" in out.detail
    (tmp_path / "token").write_text("fake", encoding="utf-8")
    inn = doctor.check_hf_login(token_file=tmp_path / "token")
    assert (inn.name, inn.ok) == ("hugging face", True) and inn.detail


def test_hf_login_via_environment_variable_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "fake")
    check = doctor.check_hf_login(token_file=tmp_path / "missing")
    assert (check.name, check.ok) == ("hugging face", True) and check.detail


def test_musescore_check_names_the_binary_on_path(monkeypatch):
    monkeypatch.setattr(
        musescore.shutil, "which", lambda name: "/opt/ms/mscore" if name == "mscore" else None
    )
    check = doctor.check_musescore(flatpak_ids=lambda: set())
    assert (check.name, check.ok, check.detail) == ("musescore", True, "/opt/ms/mscore")


def test_musescore_check_names_the_flatpak_app(monkeypatch):
    monkeypatch.setattr(musescore.shutil, "which", lambda name: None)
    check = doctor.check_musescore(flatpak_ids=lambda: {musescore.FLATPAK_ID})
    assert (check.name, check.ok) == ("musescore", True)
    assert check.detail == f"Flatpak {musescore.FLATPAK_ID}"


def test_musescore_missing_points_to_flathub(monkeypatch):
    monkeypatch.setattr(musescore.shutil, "which", lambda name: None)
    check = doctor.check_musescore(flatpak_ids=lambda: set())
    assert (check.name, check.ok) == ("musescore", False)
    assert musescore.FLATPAK_ID in check.detail


def fake_tracks(monkeypatch, mdb: int, enst: int) -> list:
    seen = []
    monkeypatch.setattr(doctor.mdb, "tracks", lambda p: seen.append(("mdb", p)) or [0] * mdb)
    monkeypatch.setattr(doctor.enst, "tracks", lambda p: seen.append(("enst", p)) or [0] * enst)
    return seen


def test_datasets_missing_mdb_fails_and_hides_enst(tmp_path, monkeypatch):
    seen = fake_tracks(monkeypatch, 0, 0)
    (check,) = doctor.check_datasets(tmp_path)
    assert (check.name, check.ok) == ("dataset mdb", False)
    assert "stickler fetch mdb" in check.detail
    assert ("mdb", tmp_path / "mdb") in seen


def test_one_mdb_track_is_enough(tmp_path, monkeypatch):
    fake_tracks(monkeypatch, 1, 0)
    (check,) = doctor.check_datasets(tmp_path)
    assert (check.name, check.ok) == ("dataset mdb", True)
    assert "1" in check.detail


def test_enst_is_listed_once_it_has_tracks(tmp_path, monkeypatch):
    seen = fake_tracks(monkeypatch, 23, 7)
    mdb_check, enst_check = doctor.check_datasets(tmp_path)
    assert (mdb_check.name, mdb_check.ok) == ("dataset mdb", True) and "23" in mdb_check.detail
    assert (enst_check.name, enst_check.ok) == ("dataset enst", True)
    assert "7" in enst_check.detail
    assert ("enst", tmp_path / "enst") in seen


def test_run_all_runs_every_check_in_order_and_probes_the_gpu(tmp_path, monkeypatch):
    c = doctor.Check
    calls = {}

    def fake_adapters(root, probe_gpu=False):
        calls["adapters"] = (root, probe_gpu)
        return [c("adapter x", True, "")]

    def fake_datasets(data_dir):
        calls["datasets"] = data_dir
        return [c("dataset mdb", True, "")]

    monkeypatch.setattr(doctor, "check_gpu", lambda: c("gpu", True, ""))
    monkeypatch.setattr(doctor, "check_adapters", fake_adapters)
    monkeypatch.setattr(doctor, "check_hf_login", lambda: c("hugging face", True, ""))
    monkeypatch.setattr(doctor, "check_musescore", lambda: c("musescore", True, ""))
    monkeypatch.setattr(doctor, "check_datasets", fake_datasets)
    out = doctor.run_all(tmp_path / "ad", tmp_path / "data")
    assert [x.name for x in out] == [
        "gpu",
        "adapter x",
        "hugging face",
        "musescore",
        "dataset mdb",
    ]
    assert calls == {"adapters": (tmp_path / "ad", True), "datasets": tmp_path / "data"}
