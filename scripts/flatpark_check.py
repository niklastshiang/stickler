#!/usr/bin/env python3
"""Tests FlatPark's package of Stickler against a freshly built archive before a release is
published (SPEC.md, module `flatpark`, Task 335).

  fetch     download FlatPark's check script and what it reads, and optionally FlatPark's own
            copy of the package, all at one commit of github.com/flatpark/flatpark
  prepare   copy packaging/flatpark/ng.tshia.Stickler/ into <work>/registry/<id>/ with the
            manifest's extra-data pointing at the archive served on the runner
            (a local http URL, the archive's real sha256 and size)
  launcher  start the installed app's launcher without a display: it must get through every
            import and fail at GTK, not before
  bridge    start the bridge in the sandbox, wait for `hello`, then have A4 pages engraved from a
            fixture MusicXML, with no model anywhere

Stdlib only: it runs on the runner's system Python.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP_ID = "ng.tshia.Stickler"
LIB = "/app/extra/stickler/lib/stickler"
BEGIN, END = "# BEGIN MANAGED EXTRA-DATA", "# END MANAGED EXTRA-DATA"
BAD_OUTPUT = re.compile(r"ModuleNotFoundError|ImportError")
# what GTK says without a display: its own traceback is the expected end
GTK_END = re.compile(r"Gtk couldn't be initialized|GDK_IS_DISPLAY|cannot open display")
MIN_PAGES = 1
NO_DISPLAY = ("DISPLAY", "WAYLAND_DISPLAY")
# flatpak hands the app the display sockets whatever the environment says (the Wayland one by
# default on a desktop): taken away, GTK ends at "cannot open display" on every machine
NO_SOCKETS = ("--nosocket=wayland", "--nosocket=fallback-x11", "--nosocket=x11")
FLATPARK = "flatpark/flatpark"
# what FlatPark's apply_extra check sources and reads (laid out so since their 8fd6d8c, 2026-12-24;
# release.yml pins a commit after it)
CHECK_FILES = (
    "scripts/check-apply-extra.sh",
    "scripts/lib/common.sh",
    "scripts/registry/read-extra-data.mjs",
    "scripts/registry/download-extra-data.mjs",
    "scripts/lib/public-http.mjs",
    "scripts/read-descriptor.mjs",
    "config/flatpark.conf",
)
TRIES = 3


def rewrite_manifest(text: str, archive: Path, base_url: str) -> str:
    """The manifest with its managed extra-data block pointing at `archive`, served at `base_url`
    (flatpak-builder takes only http and https: a local server on the runner, not file://)."""
    start, stop = text.find(BEGIN), text.find(END)
    if start < 0 or stop < start:
        raise ValueError("the manifest has no managed extra-data block")
    block_start = text.rfind("\n", 0, start) + 1
    indent = text[block_start:start]
    arch = "aarch64" if "-aarch64-" in archive.name else "x86_64"
    data = archive.read_bytes()
    entry = [
        "- type: extra-data",
        "  filename: stickler.tar.gz",
        "  only-arches:",
        f"    - {arch}",
        f"  url: {base_url.rstrip('/')}/{archive.name}",
        f"  sha256: {hashlib.sha256(data).hexdigest()}",
        f"  size: {len(data)}",
    ]
    lines = [indent + BEGIN, *(indent + line for line in entry), indent + END]
    return text[:block_start] + "\n".join(lines) + text[stop + len(END) :]


def make_getter(opener=urllib.request.urlopen, token=None, sleep=time.sleep):
    """A function url -> bytes with `TRIES` tries; sends `token` as a bearer token when given."""
    headers = {"User-Agent": "stickler-flatpark-check"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    def get(url: str) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        for attempt in range(TRIES - 1):
            try:
                with opener(request, timeout=60) as response:
                    return response.read()
            except OSError:  # URLError and HTTPError both
                sleep(2**attempt)
        with opener(request, timeout=60) as response:
            return response.read()

    return get


def fetch(dest: Path, ref: str, package_dest: Path | None, get) -> str:
    """Downloads the check files into `dest` (FlatPark's layout) and, with `package_dest`, every
    file of registry/<id>/, all at the commit `ref` (a branch, HEAD or a sha) names now: it is
    resolved once, to the sha that is printed and used for every file. Returns the sha."""
    api = f"https://api.github.com/repos/{FLATPARK}"
    sha = json.loads(get(f"{api}/commits/{ref}")).get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError(f"{ref} did not resolve to a commit")
    print(f"flatpark/flatpark at {sha} ({ref})")
    raw = f"https://raw.githubusercontent.com/{FLATPARK}/{sha}"
    for path in CHECK_FILES:
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(get(f"{raw}/{path}"))
    if package_dest is None:
        return sha
    folder = f"registry/{APP_ID}"
    listing = json.loads(get(f"{api}/git/trees/{sha}:{folder}"))
    entries = listing["tree"]
    if listing.get("truncated") or not entries or any(e["type"] != "blob" for e in entries):
        raise ValueError(f"the listing of {folder} is cut or holds more than files")
    package_dest.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        target = package_dest / entry["path"]
        target.write_bytes(get(f"{raw}/{folder}/{entry['path']}"))
        if entry["mode"] == "100755":
            target.chmod(0o755)
    print(f"{len(entries)} files of {folder}")
    return sha


def prepare(package: Path, archive: Path, work: Path, base_url: str) -> Path:
    """Copies the package to <work>/registry/<id>/ with the local manifest; returns that folder."""
    target = work / "registry" / APP_ID
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(package, target)
    manifest = target / f"{APP_ID}.yml"
    manifest.write_text(
        rewrite_manifest(manifest.read_text(encoding="utf-8"), archive, base_url), encoding="utf-8"
    )
    return target


def launcher_verdict(output: str) -> str | None:
    """None when the launcher got through its imports and ended at GTK, else what is wrong."""
    if BAD_OUTPUT.search(output):
        return "the launcher failed before GTK:\n" + output
    if not GTK_END.search(output):
        return "the launcher did not reach GTK:\n" + output
    return None


def sandbox(*command: str, stdin: str | None = None, timeout: int = 300):
    """Runs `command` in the installed app's sandbox without a display."""
    return subprocess.run(
        ["flatpak", "run", "--user", *NO_SOCKETS, *command],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        env={k: v for k, v in os.environ.items() if k not in NO_DISPLAY},
    )


def check_launcher() -> int:
    done = sandbox(APP_ID)
    output = done.stdout + done.stderr
    print(output)
    problem = launcher_verdict(output)
    if problem:
        return fail(problem)
    print("the launcher reached GTK")
    return 0


def sandbox_python(code: str, stdin: str | None = None, timeout: int = 300):
    boot = f"import sys; sys.dont_write_bytecode = True; sys.path[:0] = [{LIB!r}]\n" + code
    return sandbox("--command=python3", APP_ID, "-I", "-c", boot, stdin=stdin, timeout=timeout)


# The archive carries no .dist-info of Stickler itself, which the bridge's `hello` reads its
# version from (only the Mac and Windows apps run the bridge); a stand-in on sys.path gives it.
BOOT = (
    "import os, runpy, sys; sys.dont_write_bytecode = True;"
    f"sys.path[:0] = [{LIB!r}, os.environ['STICKLER_SHIM']];"
    "runpy.run_module('stickler_app.bridge', run_name='__main__')"
)
BRIDGE = (
    "import json, os, subprocess, sys, tempfile\n"
    "shim = tempfile.mkdtemp()\n"
    "os.mkdir(shim + '/stickler-0.dist-info')\n"
    "meta = 'Metadata-Version: 2.1\\nName: stickler\\nVersion: 0\\n'\n"
    "open(shim + '/stickler-0.dist-info/METADATA', 'w').write(meta)\n"
    f"p = subprocess.Popen([sys.executable, '-I', '-c', {BOOT!r}], stdin=subprocess.PIPE,\n"
    "                     stdout=subprocess.PIPE, text=True, encoding='utf-8',\n"
    "                     env=dict(os.environ, STICKLER_SHIM=shim))\n"
    "hello = json.loads(p.stdout.readline())\n"
    "p.stdin.write(json.dumps({'id': 1, 'cmd': 'quit'}) + '\\n'); p.stdin.flush()\n"
    "p.wait(30)\n"
    "print(json.dumps(hello))\n"
)
ENGRAVE = (
    "import json, sys\n"
    "from stickler_app.engraving import a4_pages\n"
    "pages = a4_pages(sys.stdin.read())\n"
    "print(json.dumps({'pages': len(pages), 'svg': min(len(p.svg) for p in pages)}))\n"
)


def last_json(output: str) -> dict:
    for line in reversed(output.strip().splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    raise ValueError("no JSON line in:\n" + output)


def bridge_verdict(hello_out: str, engrave_out: str) -> str | None:
    """None when the bridge said hello and pages came back, else what is wrong."""
    try:
        if last_json(hello_out).get("event") != "hello":
            return "the bridge's first line is not `hello`:\n" + hello_out
        result = last_json(engrave_out)
    except ValueError as error:
        return str(error)
    if result["pages"] < MIN_PAGES or result["svg"] < 1000:
        return f"no A4 pages came back: {result}"
    return None


def check_bridge(fixture: Path) -> int:
    hello = sandbox_python(BRIDGE)
    engraved = sandbox_python(ENGRAVE, stdin=fixture.read_text(encoding="utf-8"))
    print(hello.stdout, hello.stderr, engraved.stdout, engraved.stderr, sep="\n")
    problem = bridge_verdict(hello.stdout, engraved.stdout)
    if problem:
        return fail(problem)
    print("hello, then A4 pages from", fixture.name, "-", last_json(engraved.stdout))
    return 0


def fail(message: str) -> int:
    print(f"::error::{message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--package", type=Path, required=True)
    prep.add_argument("--archive", type=Path, required=True)
    prep.add_argument("--work", type=Path, required=True)
    prep.add_argument("--base-url", required=True)
    fetch_cmd = sub.add_parser("fetch")
    fetch_cmd.add_argument("--dest", type=Path, required=True)
    fetch_cmd.add_argument("--ref", default="HEAD")
    fetch_cmd.add_argument("--package-dest", type=Path)
    sub.add_parser("launcher")
    bridge = sub.add_parser("bridge")
    bridge.add_argument("--fixture", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        print(prepare(args.package, args.archive, args.work, args.base_url))
        return 0
    if args.command == "fetch":
        get = make_getter(token=os.environ.get("GITHUB_TOKEN"))
        fetch(args.dest, args.ref, args.package_dest, get)
        return 0
    if args.command == "launcher":
        return check_launcher()
    return check_bridge(args.fixture)


if __name__ == "__main__":
    sys.exit(main())
