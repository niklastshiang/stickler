"""Contracts of the remote benchmark: command lines, scripts, step names, API fields."""

import shlex
import subprocess
import urllib.error

import pytest

from stickler import remote

HOST = remote.Host("root@203.0.113.7", 22077)


class Spy:
    """Fake for subprocess.run: records command, stdin and the keyword arguments."""

    def __init__(self, fail_on: str | None = None, stderr: str | None = "boom"):
        self.calls: list[tuple[list[str], dict]] = []
        self.fail_on = fail_on
        self.stderr = stderr

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.fail_on and any(self.fail_on in part for part in cmd):
            return subprocess.CompletedProcess(cmd, 3, "", self.stderr)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def rsyncs(self):
        return [(c, kw) for c, kw in self.calls if c[0] == "rsync"]


def go(tmp_path, plan, spy, config="config/own.yaml", **kw):
    remote.run_remote(
        HOST,
        config,
        ["demucs"],
        plan,
        project_root=tmp_path,
        hf_token="tok",
        execute=spy,
        **kw,
    )


def full_plan():
    return remote.SyncPlan(
        code=["a.py", "b.py"],
        data_dirs=["data/mdb"],
        data_files=["data/own/x/aligned.json"],
        audio=[("/music/a.flac", "data/own/a")],
        setup_dirs=["adapters/w"],
        fetch=["enst"],
        only=["t1", "t2"],
    )


# --- _ok --------------------------------------------------------------------------------


def test_a_failed_step_reports_the_last_five_lines_of_stderr():
    proc = subprocess.CompletedProcess([], 7, "", "\n".join(f"l{i}" for i in range(1, 9)) + "\n")
    with pytest.raises(RuntimeError) as err:
        remote._ok(proc, "run")
    assert str(err.value) == "remote run failed (exit 7): l4 | l5 | l6 | l7 | l8"


@pytest.mark.parametrize("stderr", [None, ""])
def test_a_failed_step_without_stderr_points_to_the_output_above(stderr):
    """A live step (not captured) has no stderr; the output is already in the terminal."""
    proc = subprocess.CompletedProcess([], 2, None, stderr)
    with pytest.raises(RuntimeError) as err:
        remote._ok(proc, "run")
    assert str(err.value) == "remote run failed (exit 2): see output above"


def test_a_step_that_succeeds_raises_nothing():
    remote._ok(subprocess.CompletedProcess([], 0, "", "warning"), "run")


# --- adapters_for / sync_plan / tracked_files --------------------------------------------


def test_a_config_without_separators_or_transcribers_has_no_adapters(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("datasets: [mdb]\n", encoding="utf-8")
    assert remote.adapters_for(cfg) == []
    cfg.write_text("transcribers: [adtof]\n", encoding="utf-8")
    assert remote.adapters_for(cfg) == ["adtof"]
    cfg.write_text("separators: [demucs]\n", encoding="utf-8")
    assert remote.adapters_for(cfg) == ["demucs"]


def test_a_config_without_datasets_syncs_only_the_code(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(remote, "tracked_files", lambda root: seen.append(root) or ["x.py"])
    cfg = tmp_path / "c.yaml"
    cfg.write_text("transcribers: [adtof]\n", encoding="utf-8")
    plan = remote.sync_plan(
        cfg, project_root=tmp_path, references_dir=tmp_path, data_dir=tmp_path / "data"
    )
    assert plan == remote.SyncPlan(["x.py"])
    assert seen == [tmp_path]  # the file list comes from the project root


def test_tracked_files_asks_git_in_the_project_root(tmp_path, monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return subprocess.CompletedProcess(cmd, 0, "a.py\n\nsrc/b é.py\n", "")

    monkeypatch.setattr(remote.subprocess, "run", fake_run)
    assert remote.tracked_files(tmp_path) == ["a.py", "src/b é.py"]
    assert seen["cmd"] == ["git", "ls-files"]
    assert seen["kw"] == {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": tmp_path,
    }


# --- scripts and command lines ------------------------------------------------------------


def test_every_setup_is_its_own_line_followed_by_its_cache_clean():
    lines = remote.setup_script(["a", "b"]).splitlines()
    assert lines[-4:] == [
        "uv run stickler setup --adapter a --device cuda",
        "uv cache clean || true",
        "uv run stickler setup --adapter b --device cuda",
        "uv cache clean || true",
    ]


def test_every_fetch_is_its_own_line_before_the_run():
    lines = remote.remote_script("c.yaml", fetch=["enst", "mdb"]).splitlines()
    i = lines.index("uv run stickler fetch enst")
    assert lines[i + 1] == "uv run stickler fetch mdb"


def test_without_only_the_run_and_eval_cover_the_whole_config():
    lines = remote.remote_script("c.yaml").splitlines()
    assert "uv run stickler run --config c.yaml --device gpu" in lines
    assert "uv run stickler eval --config c.yaml" in lines


def test_preflight_chains_every_check_with_and():
    cmd = remote.preflight_command()
    assert cmd.count(" && ") == len(remote.PREFLIGHT_URLS)
    assert f"-ge {remote.MIN_FREE_GB}" in cmd


def test_rsync_download_takes_the_remote_source_and_a_local_destination():
    cmd = remote.rsync_command(HOST, ["--update"], ":stickler/cache/", "/p/cache/")
    shell = "ssh -p 22077 -o ServerAliveInterval=30 -o StrictHostKeyChecking=accept-new"
    assert cmd == [
        "rsync",
        "-az",
        "--partial",
        "-e",
        shell,
        "--update",
        "root@203.0.113.7:stickler/cache/",
        "/p/cache/",
    ]


def test_rsync_upload_takes_a_local_source_and_a_remote_destination():
    cmd = remote.rsync_command(HOST, [], "/p/cache/", "stickler/cache/")
    assert cmd[:3] == ["rsync", "-az", "--partial"]
    assert cmd[-2:] == ["/p/cache/", "root@203.0.113.7:stickler/cache/"]


# --- run_remote ----------------------------------------------------------------------------


def test_every_command_runs_as_utf8_text_and_only_the_run_is_live(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    for cmd, kw in spy.calls:
        assert kw["text"] is True and kw["encoding"] == "utf-8" and kw["errors"] == "replace"
        assert "input" in kw
        live = cmd[0] == "ssh" and "stickler run" in cmd[-1]
        assert kw["capture_output"] is not live
    assert any(c[0] == "ssh" and "stickler run" in c[-1] for c, _ in spy.calls)


def test_the_code_and_data_files_go_up_as_one_listing(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    (cmd, kw) = next(x for x in spy.rsyncs() if x[0][-1] == "root@203.0.113.7:stickler/")
    assert "--files-from=-" in cmd
    assert cmd[-2] == f"{tmp_path}/"
    assert kw["input"] == "a.py\nb.py\ndata/own/x/aligned.json\n"


def test_weights_go_up_with_their_parent_folders_before_the_setup(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    expected = remote.rsync_command(
        HOST, ["--mkpath"], f"{tmp_path / 'adapters/w'}/", "stickler/adapters/w/"
    )
    cmds = [c for c, _ in spy.calls]
    assert cmds.index(expected) < next(
        i for i, c in enumerate(cmds) if c[0] == "ssh" and "setsid" in c[-1]
    )


def test_the_setup_start_gets_the_token_on_stdin_and_the_script_as_argument(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    cmd, kw = next(x for x in spy.calls if x[0][0] == "ssh" and "setsid" in x[0][-1])
    assert kw["input"] == "tok\n"
    assert cmd[-1] == f"bash -c {shlex.quote(remote.start_setup_command(['demucs']))}"


def test_audio_and_data_dirs_go_up_into_their_folders(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    cmds = [c for c, _ in spy.rsyncs()]
    assert remote.rsync_command(HOST, ["--mkpath"], "/music/a.flac", "stickler/data/own/a/") in cmds
    data = remote.rsync_command(
        HOST, ["--mkpath"], f"{tmp_path / 'data/mdb'}/", "stickler/data/mdb/"
    )
    assert data in cmds


def test_the_whole_cache_goes_up_when_the_plan_names_no_entries(tmp_path):
    spy = Spy()
    go(tmp_path, remote.SyncPlan(code=["a.py"]), spy)
    up = remote.rsync_command(HOST, [], f"{tmp_path / 'cache'}/", "stickler/cache/")
    assert [c for c, _ in spy.calls].count(up) == 1


def test_named_cache_entries_go_up_from_the_cache_folder_with_their_parents(tmp_path):
    spy = Spy()
    go(tmp_path, remote.SyncPlan(code=["a.py"], cache=["adtof/01", "demucs/23"]), spy)
    expected = remote.rsync_command(
        HOST,
        ["-r", "--mkpath", "--files-from=-"],
        f"{tmp_path / 'cache'}/",
        "stickler/cache/",
    )
    inputs = [kw["input"] for c, kw in spy.calls if c == expected]
    assert inputs == ["adtof/01\ndemucs/23\n"]


def test_the_run_gets_the_config_the_fetches_and_the_track_ids(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    cmd, kw = next(x for x in spy.calls if x[0][0] == "ssh" and "stickler run" in x[0][-1])
    script = remote.remote_script("config/own.yaml", ["enst"], ["t1", "t2"])
    assert cmd[-1] == f"bash -c {shlex.quote(script)}"
    assert kw["input"] == "tok\n" and kw["capture_output"] is False


def test_the_cache_is_downloaded_with_update_into_the_local_cache(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy)
    expected = remote.rsync_command(
        HOST, ["--update"], ":stickler/cache/", f"{tmp_path / 'cache'}/"
    )
    assert [c for c, _ in spy.calls].count(expected) == 1


@pytest.mark.parametrize(
    ("config", "folder"),
    [
        ("config/benchmark.yaml", "results/"),
        ("benchmark.yaml", "results/"),
        ("config/own.yaml", "results/own/"),
        ("config/Benchmark.yaml", "results/Benchmark/"),
    ],
)
def test_the_results_come_back_into_the_folder_of_the_config(tmp_path, config, folder):
    spy = Spy()
    go(tmp_path, remote.SyncPlan(code=["a.py"], cache=[]), spy, config=config)
    expected = remote.rsync_command(HOST, [], f":stickler/{folder}", f"{tmp_path / folder}/")
    assert spy.rsyncs()[-1][0] == expected
    assert (tmp_path / folder).is_dir()


def test_an_existing_results_folder_is_no_error(tmp_path):
    (tmp_path / "results" / "own").mkdir(parents=True)
    go(tmp_path, remote.SyncPlan(code=["a.py"], cache=[]), Spy())


@pytest.mark.parametrize(
    ("matches", "step"),
    [
        (lambda c: c[0] == "ssh" and "apt-get" in c[-1], "bootstrap"),
        (lambda c: c[0] == "ssh" and "df " in c[-1], "preflight"),
        (lambda c: c[-1] == "root@203.0.113.7:stickler/", "code upload"),
        (lambda c: c[-1] == "root@203.0.113.7:stickler/adapters/w/", "weights upload"),
        (lambda c: c[0] == "ssh" and "setsid" in c[-1], "setup start"),
        (lambda c: c[-1] == "root@203.0.113.7:stickler/data/mdb/", "data upload"),
        (lambda c: c[-1] == "root@203.0.113.7:stickler/data/own/a/", "audio upload"),
        (lambda c: c[-1] == "root@203.0.113.7:stickler/cache/", "cache upload"),
        (lambda c: c[0] == "ssh" and "stickler run" in c[-1], "run"),
        (lambda c: c[-2] == "root@203.0.113.7:stickler/cache/", "cache download"),
        (lambda c: c[-2] == "root@203.0.113.7:stickler/results/own/", "results"),
        (lambda c: c[0] == "ssh" and "rm -rf" in c[-1], "wipe"),
    ],
)
def test_a_failing_step_is_named_in_the_error(tmp_path, matches, step):
    class Named(Spy):
        def __call__(self, cmd, **kw):
            self.calls.append((cmd, kw))
            code = 3 if matches(cmd) else 0
            return subprocess.CompletedProcess(cmd, code, "", "boom")

    plan = full_plan()
    with pytest.raises(RuntimeError) as err:
        go(tmp_path, plan, Named(), wipe=True)
    assert str(err.value) == f"remote {step} failed (exit 3): boom"


def test_the_cache_is_downloaded_once_after_a_successful_wiped_run(tmp_path):
    spy = Spy()
    go(tmp_path, full_plan(), spy, wipe=True)
    down = remote.rsync_command(HOST, ["--update"], ":stickler/cache/", f"{tmp_path / 'cache'}/")
    assert [c for c, _ in spy.calls].count(down) == 1


def test_no_second_cache_download_when_only_the_results_step_fails(tmp_path):
    spy = Spy(fail_on="stickler/results/own/")
    with pytest.raises(RuntimeError, match="remote results"):
        go(tmp_path, full_plan(), spy, wipe=True)
    down = remote.rsync_command(HOST, ["--update"], ":stickler/cache/", f"{tmp_path / 'cache'}/")
    assert [c for c, _ in spy.calls].count(down) == 1


def test_the_rescue_download_before_a_wipe_is_captured_text_without_input(tmp_path):
    spy = Spy(fail_on="stickler run --config")
    with pytest.raises(RuntimeError, match="remote run"):
        go(tmp_path, full_plan(), spy, wipe=True)
    down = remote.rsync_command(HOST, ["--update"], ":stickler/cache/", f"{tmp_path / 'cache'}/")
    (kw,) = [kw for c, kw in spy.calls if c == down]
    assert kw == {
        "input": None,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }


def test_without_wipe_nothing_is_deleted_and_the_pod_still_stops(tmp_path):
    spy = Spy()
    stopped = []
    go(tmp_path, full_plan(), spy, stop=lambda: stopped.append(1))
    assert not [c for c, _ in spy.calls if "rm -rf" in c[-1]]
    assert stopped == [1]


# --- stop_pod ------------------------------------------------------------------------------


class _Response:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_stop_pod_sends_json_with_a_sixty_second_timeout():
    seen = {}

    def opener(request, timeout):
        seen["timeout"] = timeout
        seen["type"] = request.get_header("Content-type")
        seen["data"] = request.data
        seen["method"] = request.get_method()
        return _Response(200)

    remote.stop_pod("p", "k", opener=opener)
    assert seen == {
        "timeout": 60,
        "type": "application/json",
        "data": b'{"action": "stop"}',
        "method": "POST",
    }


@pytest.mark.parametrize("status", [200, 202, 204])
def test_stop_pod_accepts_ok_accepted_and_no_content(status):
    remote.stop_pod("p", "k", opener=lambda request, timeout: _Response(status))


@pytest.mark.parametrize("status", [201, 203, 205, 500])
def test_stop_pod_rejects_any_other_status(status):
    with pytest.raises(RuntimeError, match=rf"stopping pod p failed \({status}\)"):
        remote.stop_pod("p", "k", opener=lambda request, timeout: _Response(status))


def test_stop_pod_error_names_the_pod_and_the_code():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "Server Error", {}, None)

    with pytest.raises(RuntimeError, match=r"RunPod: stopping pod abc failed \(500\)"):
        remote.stop_pod("abc", "k", opener=opener)
