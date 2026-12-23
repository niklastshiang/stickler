"""Beat This!'s checkpoint: JKU first, Stickler's copy when JKU fails, the SHA-256 checked
(SPEC.md, module `setup-assistant`, assumption 3). Imported directly, without torch."""

import hashlib
import http.server
import importlib.util
import io
import ssl
import sys
import threading
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

_FILE = Path(__file__).parents[1] / "adapters" / "beats" / "beat_this" / "download.py"
_spec = importlib.util.spec_from_file_location("beat_this_download", _FILE)
download = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(download)

CONTENT = b"a checkpoint" * 1000


@pytest.fixture
def server():
    """A local server: /good serves CONTENT, /other another file, everything else HTTP 500."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def get(self):
            body = {"/good": CONTENT, "/other": b"something else"}.get(self.path)
            if body is None:
                self.send_error(500)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

        do_GET = get  # the name http.server calls

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def _sources(base, *paths):
    return [(f"server {p}", f"{base}{p}") for p in paths]


SHA = hashlib.sha256(CONTENT).hexdigest()


def test_the_first_server_that_answers_with_the_right_file_wins(server, tmp_path):
    dest = tmp_path / "hub" / "checkpoints" / "beat_this-final0.ckpt"
    used = download.fetch(dest, SHA, _sources(server, "/good", "/other"))
    assert used == "server /good" and dest.read_bytes() == CONTENT


def test_when_jku_fails_the_copy_is_used(server, tmp_path):
    dest = tmp_path / "ckpt"
    assert download.fetch(dest, SHA, _sources(server, "/down", "/good")) == "server /good"
    assert dest.read_bytes() == CONTENT and not dest.with_name("ckpt.partial").exists()


def test_a_file_with_another_checksum_is_rejected(server, tmp_path):
    dest = tmp_path / "ckpt"
    with pytest.raises(download.DownloadFailed) as caught:
        download.fetch(dest, SHA, _sources(server, "/other", "/down"))
    assert not dest.exists() and not dest.with_name("ckpt.partial").exists()
    message = str(caught.value)
    assert "server /other" in message and "checksum" in message
    assert "server /down" in message and "500" in message


def test_a_present_file_with_the_right_checksum_is_kept(tmp_path):
    dest = tmp_path / "ckpt"
    dest.write_bytes(CONTENT)
    assert download.fetch(dest, SHA, []) == "already here"


def test_the_sources_are_jku_then_sticklers_copy():
    names = [name for name, _url in download.SOURCES]
    assert names == ["JKU Linz (cloud.cp.jku.at)", "Stickler's copy (github.com)"]
    assert download.SOURCES[0][1].startswith("https://cloud.cp.jku.at/")
    assert download.SOURCES[1][1] == (
        "https://github.com/niklastshiang/stickler/releases/download/beat-this-final0/final0.ckpt"
    )
    assert len(download.SHA256) == 64


# Which certificates the download trusts (SPEC.md, module `setup-assistant`, 2026-12-23): on
# Windows the context is truststore's, so Windows checks the chain and fetches a missing root.


class _WindowsContext:
    """Stands in for truststore.SSLContext."""

    def __init__(self, protocol):
        self.protocol = protocol


def _calls(monkeypatch, platform, truststore, answer=None):
    """Fakes the platform, the truststore module and urlopen; returns urlopen's keywords."""
    seen = []

    def urlopen(url, **kwargs):
        seen.append(kwargs)
        if answer is not None:
            raise answer
        return io.BytesIO(CONTENT)

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setitem(sys.modules, "truststore", truststore)  # None: importing it fails
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return seen


def test_on_windows_the_download_lets_windows_check_the_certificates(monkeypatch, tmp_path):
    stand_in = types.SimpleNamespace(SSLContext=_WindowsContext)
    seen = _calls(monkeypatch, "win32", stand_in)
    download.fetch(tmp_path / "ckpt", SHA, [("a server", "https://example.invalid/x")])
    ((timeout, context),) = [(call["timeout"], call["context"]) for call in seen]
    assert timeout == download.TIMEOUT
    assert isinstance(context, _WindowsContext) and context.protocol == ssl.PROTOCOL_TLS_CLIENT


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_elsewhere_the_download_is_as_before_without_truststore(monkeypatch, tmp_path, platform):
    seen = _calls(monkeypatch, platform, None)
    download.fetch(tmp_path / "ckpt", SHA, [("a server", "https://example.invalid/x")])
    assert seen == [{"timeout": download.TIMEOUT}]


def test_on_windows_a_certificate_failure_is_reported_as_before(monkeypatch, tmp_path):
    error = urllib.error.URLError(ssl.SSLCertVerificationError("untrusted root"))
    _calls(monkeypatch, "win32", types.SimpleNamespace(SSLContext=_WindowsContext), error)
    with pytest.raises(download.DownloadFailed, match="a server: .*untrusted root"):
        download.fetch(tmp_path / "ckpt", SHA, [("a server", "https://example.invalid/x")])
