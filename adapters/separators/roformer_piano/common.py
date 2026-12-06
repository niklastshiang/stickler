"""Shared settings for setup.py and run.py."""

from pathlib import Path

MODEL = "BS-Roformer-SW.ckpt"  # 6 stems: bass, drums, guitar, other, piano, vocals (ADR 0004)
SHA256 = "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e"
WEIGHTS = Path(__file__).parent / "weights"
DRUMS_WEIGHTS = Path(__file__).parent.parent / "roformer" / "weights"  # the drums' RoFormer
WINDOWS = 1  # windows over each sample (the config's num_overlap is 2); piano-measure's addendum
