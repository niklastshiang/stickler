"""The mutation check of the core's new code, run when the owner asks (CONSTRAINTS.md, "Mutation").

New code is every function of `src/stickler` that changed since the newest release tag; the
command line (`cli.py`) and whatever else `[tool.mutmut] do_not_mutate` names do not count. The
check runs mutmut on the mutants of those functions only, then fails when the tests catch fewer
than the minimum. A mutant counts as caught when a test fails on it, the tests run into the
time or memory limit, or the type check rejects it.

    uv run python scripts/mutation_gate.py run     # mutmut on the new code (memory limit on Linux)
    uv run python scripts/mutation_gate.py gate    # exit 0: at or above 85 %, 1: below, 2: not run
    uv run python scripts/mutation_gate.py list    # the mutmut patterns of the new code
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MINIMUM = 85.0
ROOT = Path(__file__).resolve().parents[1]
CORE = "src/stickler/"
WORKERS = 4
MEMORY_PER_WORKER = 6 * 1024**3  # one runaway mutant of `align` grows a list without end

CAUGHT = {1, 3, 36, 37, -24, 24, 152, 255, -9}  # killed, timeout, type check, memory limit
SKIPPED = {34}
NOT_RUN = {None, 2}  # not checked yet, or the run was interrupted


class Incomplete(Exception):
    """The new code's mutants have not all been run."""


def _do_not_mutate() -> list[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return list(config["tool"]["mutmut"]["do_not_mutate"])


DO_NOT_MUTATE = _do_not_mutate()


def counts(path: str) -> bool:
    """Whether a changed file is part of the core that mutmut mutates."""
    return (
        path.startswith(CORE)
        and path.endswith(".py")
        and not any(fnmatch.fnmatch(path, p) for p in DO_NOT_MUTATE)
    )


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_lines(diff: str) -> dict[str, set[int]]:
    """The lines of each file that a `git diff -U0` adds or changes, counted on the new side; a
    pure deletion marks the line it follows. Deleted files are left out."""
    lines: dict[str, set[int]] = {}
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[4:]
            path = name[2:] if name.startswith("b/") else None
        elif path and (hunk := _HUNK.match(line)):
            start, length = int(hunk[1]), int(hunk[2] or 1)
            lines.setdefault(path, set()).update(range(start, start + max(length, 1)))
    return lines


def _span(node: ast.FunctionDef | ast.AsyncFunctionDef) -> range:
    first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    return range(first, (node.end_lineno or node.lineno) + 1)


def touched_functions(source: str, lines: set[int]) -> list[str]:
    """The functions and methods that hold one of the lines, named as mutmut names them:
    `x_<function>` and `xǁ<class>ǁ<method>`; a nested function belongs to its outer one."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    names = []
    for node in ast.parse(source).body:
        if isinstance(node, functions):
            if lines.intersection(_span(node)):
                names.append(f"x_{node.name}")
        elif isinstance(node, ast.ClassDef):
            names += [
                f"xǁ{node.name}ǁ{item.name}"
                for item in node.body
                if isinstance(item, functions) and lines.intersection(_span(item))
            ]
    return names


def module_name(path: str) -> str:
    """`src/stickler/datasets/enst.py` -> `stickler.datasets.enst`; a package's `__init__` is
    the package, as mutmut names it."""
    parts = Path(path).with_suffix("").parts[1:]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def patterns(module: str, functions: list[str]) -> list[str]:
    return [f"{module}.{name}__mutmut_*" for name in functions]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def latest_release(root: Path) -> str:
    return _git(root, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*").strip()


def new_code(root: Path, since: str) -> dict[str, list[str]]:
    """Each core file changed since `since` and its touched functions (files with none left out)."""
    diff = _git(root, "diff", "-U0", "--no-renames", "--no-color", since, "--", CORE)
    found = {}
    for path, lines in sorted(changed_lines(diff).items()):
        if counts(path):
            source = (root / path).read_text(encoding="utf-8")
            if functions := touched_functions(source, lines):
                found[path] = functions
    return found


def read_codes(mutants: Path, paths: list[str]) -> dict[str, int | None]:
    """mutmut's exit code of every mutant of these files."""
    codes = {}
    for path in paths:
        meta = mutants / f"{path}.meta"
        if not meta.is_file():
            raise Incomplete(f"{path} has no mutmut results")
        codes.update(json.loads(meta.read_text(encoding="utf-8"))["exit_code_by_key"])
    return codes


@dataclass
class Tally:
    caught: int = 0
    total: int = 0
    missed: list[str] = field(default_factory=list)

    @property
    def percent(self) -> float:
        return 100 * self.caught / self.total if self.total else 100.0


def tally(codes: dict[str, int | None], functions: dict[str, list[str]]) -> Tally:
    """Count the mutants of the given functions, by module."""
    result = Tally()
    for key, code in sorted(codes.items()):
        module, _, mutant = key.rpartition(".")
        if mutant.rpartition("__mutmut_")[0] not in functions.get(module, []):
            continue
        if code in NOT_RUN:
            raise Incomplete(f"{key} has not been run")
        if code in SKIPPED:
            continue
        result.total += 1
        if code in CAUGHT:
            result.caught += 1
        else:
            result.missed.append(key)
    return result


def _limit_memory() -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_PER_WORKER, MEMORY_PER_WORKER))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository")
    parser.add_argument("--since", help="the release to compare with (default: the newest tag)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="print the mutmut patterns of the new code")
    commands.add_parser("run", help="run mutmut on the new code")
    check = commands.add_parser("gate", help="fail below the minimum")
    check.add_argument("--min", type=float, default=MINIMUM, help="the minimum in percent")
    args = parser.parse_args(argv)

    since = args.since or latest_release(args.root)
    found = new_code(args.root, since)
    by_module = {module_name(path): functions for path, functions in found.items()}
    selected = [p for module, names in by_module.items() for p in patterns(module, names)]

    if args.command == "list":
        print("\n".join(selected))
        return 0
    if args.command == "run":
        if not selected:
            print(f"mutation-gate: no function of the core changed since {since}")
            return 0
        command = ["uv", "run", "--group", "mutation", "mutmut", "run", "--max-children"]
        return subprocess.run(
            [*command, str(WORKERS), *selected],
            cwd=args.root,
            check=False,
            preexec_fn=_limit_memory
            if sys.platform == "linux"
            else None,  # macOS refuses RLIMIT_AS
        ).returncode
    try:
        result = tally(read_codes(args.root / "mutants", list(found)), by_module)
    except Incomplete as error:
        print(
            f"mutation-gate: {error}; run `uv run python scripts/mutation_gate.py run` first "
            "(mutmut run on the new code)",
            file=sys.stderr,
        )
        return 2
    summary = f"{result.caught} of {result.total} mutants of the code new since {since}"
    if result.percent < args.min:
        missed = "\n".join(f"  {key}" for key in result.missed)
        print(
            f"mutation-gate: the tests catch {result.percent:.1f} % ({summary}), "
            f"the minimum is {args.min:g} %. Not caught (`mutmut show <name>`):\n{missed}",
            file=sys.stderr,
        )
        return 1
    print(f"mutation-gate: the tests catch {result.percent:.1f} % ({summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
