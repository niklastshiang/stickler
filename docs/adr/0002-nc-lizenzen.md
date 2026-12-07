# ADR 0002: Model weights under non-commercial licenses are allowed

- Status: accepted
- Date: 2026-11-11; extended 2026-12-07 (an unknown license, see the end)

## Context
Some of the strongest open drum and multi-instrument transcribers have open code, but their weights are under non-commercial licenses:
- ADTOF: CC BY-NC-SA 4.0
- MuScriptor: code MIT, weights CC BY-NC 4.0, download on Hugging Face only after accepting the license

Stickler is used exclusively privately.

## Decision
NC-licensed weights may be included in the benchmark if code and weights are publicly accessible. Closed-source services and proprietary APIs remain excluded.

## Consequences
- Every adapter README names the license of the code **and** of the weights.
- The report marks NC models, so that if Stickler is later used commercially (e.g. a published GTK app), it is clear which pipelines would drop out.
- Weights are never checked into the repository (CONSTRAINTS.md).

## Extension 2026-12-07: an unknown license does not exclude a model
- **Decision (owner, "Eine unbekannte Lizenz ist kein Ausschlussgrund"):** weights whose license is unknown or unclear may be used like NC-licensed ones, in the benchmark and in the apps, if code and weights are publicly accessible.
- **Where it came up:** BS-Roformer-SW for the piano (ADR 0004); Transkun's weights had been decided the same way on 2026-12-06 (SPEC.md, module `piano-adapter`, decision 2).
- **What stays:** the adapter's README names the open point, Stickler never ships the weights, closed-source services remain excluded.
