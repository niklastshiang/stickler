# ADR 0009: Mutation testing of the core's new code before a release

- Status: accepted; no longer a step before a release since 2026-12-08 (update below)
- Date: 2026-12-06
- Decided by: owner

## Context

The owner asked on 2026-12-04 for mutation testing and property-based testing in every project.
infra checks its scripts with mutmut on every full check (infra ADR 0012); tiggidy-taggidy
measures its Rust core with cargo-mutants by hand. For Stickler the owner named the core
(`src/stickler`, 2026-12-05: "vor allem auf den Core").

A first run with mutmut 3.10.0 on 2026-12-05 made 12,449 mutants of the core (`cli.py` left
out). The tests of that day, which covered 98 % of the lines, caught about 79 % of them:
2,547 survived, 1,828 of them changing logic that the tests ran without checking it.

Tests were written from the survivors, module by module, and Hypothesis properties where the
code has a real invariant (the alignment's cheapest path, beats normalised to quarters, a
quantised hit on the grid, a bar's voices filling the bar, a corrected grid rising). One of them
found a bug: `notation.corrected_grid` with half tempo put the beat it adds before a song of
three beats or fewer after the song's second beat, so the grid no longer rose. The second run,
on 2026-12-05/06, left 475 survivors: the tests catch 95.9 % (11,935 of 12,449; 38 mutants of
the download in `datasets/enst.py` reach no test, whose tests replace the network). 330 of the
survivors change logic; read one by one they behave like the original (`zip(strict=…)`, a
dtype, `'UTF-8'` for `'utf-8'`), shift a limit no rule fixes (a timeout of 31 s), or change the
result only on a tie of equal costs.

A full run takes about 90 minutes with 4 workers, `notation.py` about 25 s per mutant: too slow
for `scripts/check.sh task` (< 90 s) and for CI on every push.

## Options

Put to the owner on 2026-12-06:

- **Where:** a weekly CI run that reports and does not block (the recommendation), or a run
  before each release.
- **Minimum:** 95 % blocking, as infra (the recommendation); "must not fall", as tiggidy; or
  85 %, the number of line coverage.

## Decision

"lauf nur vor Releases und nur von neuem Code", and 85 %, the same number as coverage.

## Consequences

- `scripts/mutation_gate.py` finds the functions and methods of `src/stickler` that changed
  since the newest release tag (`git diff` against `vN`, `[tool.mutmut] do_not_mutate` left
  out). `run` hands only their mutants to mutmut, with 4 workers and, on Linux, 6 GB of address
  space per worker (macOS refuses the limit); `gate` fails below 85 % and names the mutants not
  caught. A mutant counts as caught when a test fails on it, the tests run into the time or
  memory limit, or the type check rejects it. Measured against `v13` on 2026-12-06: 2,502 of
  2,631 mutants (95.1 %).
- The memory limit is needed: a mutant of `align._normalize_beats` (`- gap` for `+ gap`) grows a
  list without end. Without a limit the first run's worker took 16 GB and the kernel ended the
  whole terminal session.
- Before a release: `uv run python scripts/mutation_gate.py run`, then `... gate`; both are a
  step of the release section in `tasks/todo.md`. Not in `check.sh` and not in CI.
- hypothesis 6.170.28 is a development dependency; mutmut 3.10.0 sits in its own dependency
  group `mutation`, so the normal environment and CI do not install it.
- mutmut tests a copy of the repository in `mutants/` (ignored). Seven tests that ask git are
  deselected there, because the copy is no repository; they still run in the suite.
- No minimum for the whole core: older code keeps the survivors listed above. The number of a
  full run is recorded here and in CONSTRAINTS.md as a measurement.

## Update 2026-12-08: not before a release

The owner took the check out of the release steps, from release 16 on: "Keine Mutationtest vor Releases". Mutation
testing runs only when the owner asks for it. `scripts/mutation_gate.py`, its 85 % and the tests
written from the survivors stay. What this gives up: the core's code new since `v15` (the piano,
the beat level) is released with line coverage and reviews, but without a check that its tests
notice a changed line.

## Sources

- The mutation runs of 2026-12-05 and 2026-12-06 on the owner's computer (branch
  `claude/quality-mutation`, based on `86cf311`).
- mutmut 3.10.0 and hypothesis 6.170.28 on PyPI, as resolved by uv on 2026-12-05.
- infra ADR 0012 and tiggidy-taggidy ADR 0010 for the other projects' choices.
