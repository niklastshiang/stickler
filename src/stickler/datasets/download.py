"""Files of a dataset, each checked against a checksum before it gets its name."""

from __future__ import annotations

import hashlib
import logging
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path
from time import sleep

log = logging.getLogger(__name__)

CHUNK = 1 << 20
STEP = 1 << 30  # a line in the log per GB
ATTEMPTS = 5  # a connection that breaks now and then must not cost a 4 GB archive
PAUSE = 2.0  # seconds before the second attempt, twice as long before each further one
NOTHING_LEFT = 416  # the answer to a range that starts at the file's end


def _take_up(url: str, part: Path) -> None:
    """Downloads `url` to `part`, from where it ends if the server can do that."""
    start = part.stat().st_size if part.is_file() else 0
    headers = {"Range": f"bytes={start}-"} if start else {}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        resumed = start and response.status == 206
        done = start if resumed else 0
        length = response.headers.get("Content-Length")
        end = done + int(length) if length else None
        with part.open("ab" if resumed else "wb") as f:
            while chunk := response.read(CHUNK):
                f.write(chunk)
                done += len(chunk)
                if done % STEP < len(chunk):
                    log.info("%s: %d GB", part.stem, done // STEP)
    if end is not None and done < end:  # http.client ends a broken response without an error
        raise ConnectionError(f"connection lost after {done} of {end} bytes")


def retrieve(url: str, part: Path) -> None:
    """Downloads `url` to `part`, unchecked. A broken connection is taken up again, a few times
    now and by the next call; after that, or if the server refuses, the error is raised."""
    part.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return _take_up(url, part)
        except (OSError, HTTPException) as exc:
            status = exc.code if isinstance(exc, urllib.error.HTTPError) else None
            if status == NOTHING_LEFT:
                return None  # all there since an earlier call; the checksum decides
            refused = status is not None and status < 500 and status != 429
            if refused or attempt == ATTEMPTS:
                raise
            log.info("%s: %s, trying again", part.stem, exc)
            sleep(PAUSE * 2 ** (attempt - 1))


def download(url: str, target: Path, digest: str, algorithm: str = "sha256") -> None:
    """Downloads `url` to `target` unless it is there. RuntimeError if that fails or the checksum
    is another one; `target` then does not exist."""
    if target.is_file():
        return
    part = target.with_name(target.name + ".part")
    try:
        retrieve(url, part)
    except (OSError, HTTPException) as exc:
        raise RuntimeError(f"{target.name}: download failed: {exc}") from exc
    with part.open("rb") as f:
        found = hashlib.file_digest(f, algorithm).hexdigest()
    if found != digest:
        part.unlink()
        raise RuntimeError(f"{target.name}: download damaged: checksum {found}, expected {digest}")
    part.replace(target)
