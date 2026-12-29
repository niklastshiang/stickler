"""The graphics card the models can run on (SPEC.md, module `graphics-card`): an NVIDIA card that
today's PyTorch supports (Linux and Windows, x86-64) or the graphics chip of a Mac with Apple
silicon. No PyTorch is needed to find it: the NVIDIA driver's own library is asked, which is also
there in the Flatpak, where `nvidia-smi` is not."""

from __future__ import annotations

import ctypes
import functools
import logging
import platform
import sys
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

# The adapters that gain from a graphics card: the two separators the apps wait minutes for. The
# other models take seconds on the CPU.
ADAPTERS = ("demucs", "roformer_piano")
# CUDA 13 (PyTorch 2.15's wheels) runs on every driver for CUDA 13, that is 580 or newer, and on
# cards from Turing on (docs.nvidia.com, CUDA Compatibility; dev-discuss.pytorch.org/t/3432; read
# 2026-12-29).
OLDEST_DRIVER = 13000  # as cuDriverGetVersion counts: 1000 * major + 10 * minor
OLDEST_CARD = (7, 5)  # compute capability
SMALLEST_MEMORY = 3_500_000_000  # bytes; the piano's separator needs up to about 4 GB on the CPU


@dataclass(frozen=True)
class Card:
    name: str
    kind: str  # "nvidia" or "apple"


def _library(system: str) -> ctypes.CDLL:
    return ctypes.CDLL("nvcuda.dll" if system == "win32" else "libcuda.so.1")


def _nvidia(cuda: ctypes.CDLL) -> Card | None:
    """The first card, which is the one PyTorch takes; None when it, its driver or its memory
    does not suffice."""

    def ask(call: str, *args: object) -> None:
        code = getattr(cuda, call)(*args)
        if code != 0:
            raise OSError(f"{call}: error {code}")

    version, device = ctypes.c_int(), ctypes.c_int()
    major, minor = ctypes.c_int(), ctypes.c_int()
    memory, name = ctypes.c_size_t(), ctypes.create_string_buffer(256)
    ask("cuInit", 0)
    ask("cuDriverGetVersion", ctypes.byref(version))
    ask("cuDeviceGet", ctypes.byref(device), 0)
    ask("cuDeviceGetName", name, len(name), device)
    ask("cuDeviceComputeCapability", ctypes.byref(major), ctypes.byref(minor), device)
    ask("cuDeviceTotalMem_v2", ctypes.byref(memory), device)
    found = name.value.decode("utf-8", "replace")
    if (
        version.value < OLDEST_DRIVER
        or (major.value, minor.value) < OLDEST_CARD
        or memory.value < SMALLEST_MEMORY
    ):
        log.info(
            "%s is not used: driver for CUDA %s, compute capability %s.%s, %s bytes",
            found,
            version.value,
            major.value,
            minor.value,
            memory.value,
        )
        return None
    return Card(found, "nvidia")


def find(
    system: str = sys.platform,
    machine: str | None = None,
    library: Callable[[str], ctypes.CDLL] = _library,
) -> Card | None:
    machine = (machine or platform.machine()).lower()
    if system == "darwin":
        return Card("Apple", "apple") if machine == "arm64" else None
    if machine not in ("x86_64", "amd64"):
        return None
    try:
        return _nvidia(library(system))
    except (OSError, AttributeError) as exc:  # no driver, no card, or a driver without the call
        log.info("no NVIDIA card: %s", exc)
        return None


@functools.cache
def card() -> Card | None:
    """The card of this computer, looked for once."""
    return find()
