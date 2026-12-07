"""The datasets' download: checked, taken up after a broken connection, refused for good."""

import hashlib
import threading
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from stickler.datasets import download as dl

BODY = bytes(range(256)) * 40
DIGEST = hashlib.sha256(BODY).hexdigest()


@pytest.fixture
def server(monkeypatch):
    """Serves BODY; `plan` holds what the next requests get: a status to refuse with, or the
    number of bytes after which the connection breaks. `asked`: the Range headers."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers.get("Range"))
            step = plan.pop(0) if plan else None
            if step in (403, 416, 429, 503):
                self.send_error(step)
                return
            start = int(asked[-1].removeprefix("bytes=").rstrip("-")) if asked[-1] else 0
            if not ranges:
                start = 0
            body = BODY[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[:step] if step else body)

        def log_message(self, *args):
            """Quiet."""

    monkeypatch.setattr(dl, "PAUSE", 0.0)
    plan, asked, ranges = [], [], [True]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/song.zip", plan, asked, ranges
    httpd.shutdown()
    httpd.server_close()


def test_a_broken_connection_is_taken_up_where_it_broke(server, tmp_path):
    url, plan, asked, _ = server
    plan += [1000, 503, 2000]
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert (tmp_path / "song.zip").read_bytes() == BODY
    assert asked == [None, "bytes=1000-", "bytes=1000-", "bytes=3000-"]
    assert [p.name for p in tmp_path.iterdir()] == ["song.zip"]


def test_a_server_without_ranges_starts_again(server, tmp_path):
    url, plan, _, ranges = server
    ranges.clear()
    plan += [1000]
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert (tmp_path / "song.zip").read_bytes() == BODY


def test_after_the_last_attempt_the_next_call_goes_on(server, tmp_path):
    url, plan, asked, _ = server
    plan += [1000] + [429] * (dl.ATTEMPTS - 1)
    with pytest.raises(RuntimeError, match="song.zip: download failed: HTTP Error 429"):
        dl.download(url, tmp_path / "song.zip", DIGEST)
    assert not (tmp_path / "song.zip").exists()
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert asked[-1] == "bytes=1000-"
    assert (tmp_path / "song.zip").read_bytes() == BODY


def test_a_refusal_is_not_tried_again_and_keeps_what_is_there(server, tmp_path):
    url, plan, asked, _ = server
    plan += [1000, 403]
    with pytest.raises(RuntimeError, match="HTTP Error 403"):
        dl.download(url, tmp_path / "song.zip", DIGEST)
    assert len(asked) == 2 and not (tmp_path / "song.zip").exists()
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert asked[-1] == "bytes=1000-"


def test_a_file_that_was_complete_but_never_named_is_used(server, tmp_path):
    """Stopped during the checksum, or a virus scanner held the file."""
    url, plan, asked, _ = server
    (tmp_path / "song.zip.part").write_bytes(BODY)
    plan += [416]
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert (tmp_path / "song.zip").read_bytes() == BODY and len(asked) == 1


def test_a_response_that_breaks_within_a_chunk_is_tried_again(server, tmp_path, monkeypatch):
    url, _, asked, _ = server
    take_up, broken = dl._take_up, [IncompleteRead(b"")]

    def once_broken(*args):
        if broken:
            raise broken.pop()
        take_up(*args)

    monkeypatch.setattr(dl, "_take_up", once_broken)
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert (tmp_path / "song.zip").read_bytes() == BODY and len(asked) == 1


def test_the_pauses_between_the_attempts_grow(server, tmp_path, monkeypatch):
    url, plan, _, _ = server
    pauses = []
    monkeypatch.setattr(dl, "PAUSE", 2.0)
    monkeypatch.setattr(dl, "sleep", pauses.append)
    plan += [503] * dl.ATTEMPTS
    with pytest.raises(RuntimeError, match="HTTP Error 503"):
        dl.download(url, tmp_path / "song.zip", DIGEST)
    assert pauses == [2.0, 4.0, 8.0, 16.0]


def test_another_checksum_is_refused(server, tmp_path):
    url, *_ = server
    with pytest.raises(RuntimeError, match="song.zip: download damaged: checksum .*, expected 00"):
        dl.download(url, tmp_path / "song.zip", "00", "md5")
    assert not list(tmp_path.iterdir())


def test_a_file_that_is_there_is_not_asked_for(server, tmp_path):
    url, _, asked, _ = server
    (tmp_path / "song.zip").write_bytes(b"mine")
    dl.download(url, tmp_path / "song.zip", DIGEST)
    assert asked == [] and (tmp_path / "song.zip").read_bytes() == b"mine"


def test_the_log_names_every_gigabyte(server, tmp_path, monkeypatch, caplog):
    url, *_ = server
    monkeypatch.setattr(dl, "CHUNK", 1024)
    monkeypatch.setattr(dl, "STEP", 4096)
    with caplog.at_level("INFO"):
        dl.download(url, tmp_path / "song.zip", DIGEST)
    assert [r.getMessage() for r in caplog.records] == ["song.zip: 1 GB", "song.zip: 2 GB"]
