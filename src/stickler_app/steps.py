"""The rows of a step list (design screens 2 and 5): what each step of `stickler.api` is called
for a drummer, and what it does in a line."""

from __future__ import annotations

from dataclasses import dataclass, replace

from stickler import api
from stickler_app.i18n import N_, _, ngettext

# step id → (label, what it does); the ids are api.Step.id
LABELS = {
    "separate": (N_("Separate the drums"), N_("Only the drum track, without the band")),
    "transcribe": (N_("Detect the hits"), N_("Kick, snare, toms, hi-hat, cymbals")),
    "beats": (N_("Find the beat and the bars"), N_("Tempo, time signature, the first “one”")),
    "engrave": (N_("Write the notes"), N_("Bars, repeats, beams")),
    "pdf": (N_("Make the PDF"), N_("To print or to read on a tablet")),
}
FAST = ("transcribe", "beats", "engrave")  # what Fast runs with pdf=False
# the piano's (SPEC.md, module `piano-app`, scope 3); the separation's line says how long it takes
PIANO_LABELS = {
    "separate": (N_("Separate the piano"), ""),
    "transcribe": (N_("Detect the notes"), N_("Pitch, length and pedal")),
    "beats": (N_("Find the beat and the bars"), N_("Already known from the drums")),
    "engrave": (N_("Write the notes"), N_("Two staves, key, bars, repeats")),
}
PIANO = ("separate", "transcribe", "beats", "engrave")

# adapter id → the model's own name, as its authors write it
MODEL_NAMES = {
    "adtof": "ADTOF",
    "beat_this": "Beat This!",
    "demucs": "Demucs",
    "roformer": "BS-RoFormer",
    "muscriptor_m": "MuScriptor",
    "muscriptor_s": "MuScriptor",
    "adt_str": "ADT_STR",
    "roformer_piano": "BS-RoFormer",
    "transkun": "Transkun",
}


def model_name(adapter: str) -> str:
    return MODEL_NAMES.get(adapter, adapter)


@dataclass(frozen=True)
class StepRow:
    id: str
    label: str
    detail: str
    state: str = "waiting"  # "waiting", "running" or "done"
    progress: float | None = None  # 0 to 1 for a running step that knows how far it is


def row(step_id: str, state: str = "waiting", instrument: str = "drums") -> StepRow:
    kind, _sep, adapter = step_id.partition(":")
    if kind == "environment" and adapter:  # setup steps: environment:<adapter>
        label = _("Download the programs for {model}").format(model=model_name(adapter))
        return StepRow(step_id, label, _("Once; later songs use them too"), state)
    if kind == "weights" and adapter:
        label = _("Download the {model} model").format(model=model_name(adapter))
        return StepRow(step_id, label, _("Once; later songs use it too"), state)
    labels = PIANO_LABELS if instrument == "piano" else LABELS
    label, detail = labels.get(step_id, (step_id, ""))
    return StepRow(step_id, _(label) if label else "", _(detail) if detail else "", state)


def planned(ids: tuple[str, ...], instrument: str = "drums") -> tuple[StepRow, ...]:
    return tuple(row(step_id, instrument=instrument) for step_id in ids)


def _minutes(seconds: float) -> int:
    return max(1, round(seconds / 60))


def estimate(song_seconds: float, pace: float | None) -> str:
    """How long writing the piano will take: from `pace`, the seconds it takes per second of song
    on this computer (api.piano_pace), or without one from the development laptop's figure."""
    minutes = _minutes(song_seconds * (pace or api.PIANO_ANALYSIS))
    if pace:
        # Translators: under the step "Separate the piano", from this computer's earlier songs
        text = ngettext(
            "About {minutes} minute on this computer",
            "About {minutes} minutes on this computer",
            minutes,
        )
    else:
        # Translators: under the step "Separate the piano", before this computer wrote a piano
        text = ngettext(
            "About {minutes} minute, longer on a slower computer",
            "About {minutes} minutes, longer on a slower computer",
            minutes,
        )
    return text.format(minutes=minutes)


def about(minutes: int) -> str:
    """Under a separation that runs alone, for the piano's track."""
    return ngettext("About {minutes} minute", "About {minutes} minutes", minutes).format(
        minutes=minutes
    )


def took(seconds: float) -> str:
    """Under the finished separation, in place of the estimate."""
    minutes = _minutes(seconds)
    return ngettext("Took {minutes} minute", "Took {minutes} minutes", minutes).format(
        minutes=minutes
    )


def analysing_words(instrument: str) -> tuple[str, str]:
    """The heading and the sentence over the steps of an analysis (design screens 5 and 16): the
    drums' says how long it takes, the piano's that the drums stay in reach."""
    if instrument == "piano":
        return _("Writing the Piano Part"), _(
            "You can go on with the drums. Stickler tells you when the piano is ready."
        )
    heading = _("Writing the Drum Part")
    # Translators: under "Writing the Drum Part"
    return heading, _("Takes about 15 seconds")


def setting_up_words(instrument: str) -> tuple[str, str]:
    """The heading and the sentence over the steps of a download: the piano's page keeps the
    drums in reach."""
    if instrument == "piano":
        return _("Downloading the Models"), _(
            "You can go on with the drums. If this is interrupted, Stickler picks up where it "
            "stopped the next time you switch to the piano."
        )
    return _("Downloading the Models"), _(
        "If this is interrupted, Stickler picks up where it stopped the next time you open it."
    )


def with_detail(rows: tuple[StepRow, ...], step_id: str, detail: str) -> tuple[StepRow, ...]:
    return tuple(replace(r, detail=detail) if r.id == step_id else r for r in rows)


def _share(step: api.Step) -> float | None:
    """How far a running step says it is; a finished one has no share."""
    return step.share if step.state == "started" else None


def report(rows: tuple[StepRow, ...], step: api.Step) -> tuple[StepRow, ...]:
    """The rows after a progress report; a step the plan did not expect is added."""
    state = "running" if step.state == "started" else "done"
    current = list(rows)
    while len(current) < step.index:
        current.append(row(step.id))
    if current[step.index - 1].id != step.id:
        current[step.index - 1] = row(step.id)
    current[step.index - 1] = replace(current[step.index - 1], state=state, progress=_share(step))
    return tuple(current)


def report_by_id(rows: tuple[StepRow, ...], step: api.Step) -> tuple[StepRow, ...]:
    """Like report, for a list that mixes calls (setup, then analysis): each call numbers its
    own steps, so rows follow the step id; steps not listed (cached ones) are left out."""
    state = "running" if step.state == "started" else "done"
    share = _share(step)
    return tuple(replace(r, state=state, progress=share) if r.id == step.id else r for r in rows)
