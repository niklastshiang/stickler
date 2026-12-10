# Uncertain notes: is a hit with a low activation wrong more often?

Measured on 2026-12-10 for SPEC.md "Play without your instrument, and uncertain notes"
(assumption 3), with `scripts/uncertain_hits.py`. It reads the benchmark's cache and runs no
model.

**Answer: yes, in every class and on every set.** The lower ADTOF's activation at a hit's peak,
the more often the hit has no reference onset of its class within ±50 ms.

## What was measured

ADTOF on the original mix (Fast), every hit outside the excluded passages: 7,136 hits on MDB
Drums, 20,563 on ENST-Drums, 36,050 on the 25 own songs. For each hit, the highest activation of
its class within two frames (20 ms) of its time, from the `activations.npz` the adapter saves,
and whether the hit is right by the benchmark's rule. ADTOF's own thresholds sit between 0.2 and
0.4, so no hit lies below.

## Share of hits that are right, by activation (hits in brackets)

| Songs | Class | 0.2–0.3 | 0.3–0.4 | 0.4–0.5 | 0.5–0.6 | 0.6–0.7 | 0.7–0.8 | 0.8–0.9 | 0.9–1 |
|---|---|---|---|---|---|---|---|---|---|
| MDB Drums (23) | all | 36 % (64) | 54 % (476) | 60 % (722) | 74 % (829) | 84 % (1,155) | 94 % (1,876) | 97 % (1,873) | 97 % (141) |
| MDB Drums (23) | kick | 48 % (21) | 42 % (156) | 63 % (201) | 77 % (182) | 89 % (260) | 96 % (404) | 97 % (362) | 96 % (23) |
| MDB Drums (23) | snare | – | 60 % (139) | 71 % (191) | 84 % (241) | 84 % (304) | 93 % (347) | 96 % (551) | 99 % (88) |
| MDB Drums (23) | toms | – | 0 % (1) | 1 % (67) | 8 % (60) | 22 % (41) | 38 % (42) | 96 % (27) | – |
| MDB Drums (23) | hi-hat | 30 % (43) | 65 % (164) | 78 % (176) | 89 % (209) | 92 % (398) | 98 % (743) | 97 % (567) | 93 % (27) |
| MDB Drums (23) | cymbals | – | 6 % (16) | 40 % (87) | 55 % (137) | 72 % (152) | 89 % (340) | 96 % (366) | 100 % (3) |
| ENST-Drums (64) | all | 63 % (194) | 65 % (1,305) | 67 % (1,909) | 79 % (2,468) | 89 % (3,417) | 97 % (4,904) | 99 % (5,852) | 100 % (514) |
| ENST-Drums (64) | kick | 73 % (83) | 78 % (345) | 89 % (340) | 95 % (455) | 98 % (648) | 100 % (1,145) | 100 % (1,818) | 100 % (109) |
| ENST-Drums (64) | snare | 60 % (10) | 69 % (313) | 85 % (316) | 95 % (427) | 97 % (658) | 99 % (705) | 100 % (1,461) | 100 % (324) |
| ENST-Drums (64) | toms | – | 0 % (4) | 13 % (209) | 18 % (249) | 30 % (168) | 84 % (129) | 98 % (54) | – |
| ENST-Drums (64) | hi-hat | 55 % (101) | 58 % (601) | 73 % (780) | 86 % (1,014) | 93 % (1,592) | 98 % (2,263) | 100 % (1,629) | 100 % (43) |
| ENST-Drums (64) | cymbals | – | 14 % (42) | 42 % (264) | 57 % (323) | 70 % (351) | 89 % (662) | 97 % (890) | 97 % (38) |
| Own songs (25) | all | 31 % (305) | 38 % (1,562) | 41 % (2,295) | 56 % (2,872) | 73 % (4,558) | 84 % (9,099) | 90 % (12,955) | 96 % (2,404) |
| Own songs (25) | kick | 37 % (76) | 41 % (297) | 56 % (380) | 66 % (579) | 82 % (1,245) | 87 % (2,821) | 93 % (4,475) | 97 % (1,005) |
| Own songs (25) | snare | 0 % (11) | 19 % (198) | 29 % (183) | 52 % (234) | 73 % (471) | 88 % (1,416) | 93 % (3,429) | 96 % (1,219) |
| Own songs (25) | toms | – | 31 % (13) | 22 % (247) | 29 % (271) | 51 % (362) | 79 % (710) | 86 % (703) | 100 % (5) |
| Own songs (25) | hi-hat | 30 % (218) | 44 % (946) | 52 % (1,040) | 67 % (1,350) | 78 % (1,952) | 87 % (2,907) | 92 % (2,384) | 90 % (96) |
| Own songs (25) | cymbals | – | 11 % (108) | 19 % (445) | 31 % (438) | 49 % (528) | 68 % (1,245) | 76 % (1,964) | 76 % (79) |

## What a limit would mark

A note counts as uncertain below the limit.

| Limit | Songs | Notes marked | Right among the marked | Right among the rest | Wrong hits that are marked |
|---|---|---|---|---|---|
| 0.5 | MDB Drums | 17.7 % | 56 % | 90 % | 48 % |
| 0.5 | ENST-Drums | 16.6 % | 66 % | 94 % | 52 % |
| 0.5 | Own songs | 11.5 % | 39 % | 83 % | 32 % |
| **0.6** | MDB Drums | 29.3 % | 63 % | 93 % | 67 % |
| **0.6** | ENST-Drums | 28.6 % | 71 % | 96 % | 76 % |
| **0.6** | Own songs | 19.5 % | 46 % | 86 % | 48 % |
| 0.7 | MDB Drums | 45.5 % | 71 % | 95 % | 84 % |
| 0.7 | ENST-Drums | 45.2 % | 78 % | 98 % | 92 % |
| 0.7 | Own songs | 32.2 % | 57 % | 88 % | 64 % |

At 0.6 on the own songs, by class: kick 12 % marked (56 % of them right, 91 % of the rest), snare
9 % (34 %, 91 %), toms 23 % (26 %, 76 %), hi-hat 33 % (54 %, 86 %), cymbals 21 % (23 %, 70 %).

## One limit per class (owner, 2026-12-10)

The classes are not equally reliable at the same activation. Share right on the own songs:

| Activation | Kick | Snare | Hi-hat | Toms | Cymbals |
|---|---|---|---|---|---|
| 0.5–0.6 | 66 % | 52 % | 67 % | 29 % | 31 % |
| 0.6–0.7 | 82 % | 73 % | 78 % | 51 % | 49 % |
| 0.7–0.8 | 87 % | 88 % | 87 % | 79 % | 68 % |
| 0.8–0.9 | 93 % | 93 % | 92 % | 86 % | 76 % |

With the rule "uncertain as long as fewer than 70 % of the hits in the band are right" the
limits are 0.6 for kick, snare and hi-hat, 0.7 for the toms and 0.8 for the cymbals. These are
the limits the owner chose.

| Limits | Songs | Notes marked | Right among the marked | Right among the rest | Wrong hits that are marked |
|---|---|---|---|---|---|
| per class | Own songs | 25.4 % | 49 % | 88 % | 59 % |
| per class | MDB Drums | 36.8 % | 66 % | 94 % | 77 % |
| per class | ENST-Drums | 34.3 % | 72 % | 98 % | 89 % |

The rest is as reliable as with 0.7 for every class, with a quarter of the notes marked instead
of a third. Of the cymbals' notes on the own songs 57 % are marked (32 % with 0.7 there), of
the toms' 39 %. The limits are read off the own songs and checked on the same songs.

## What it does not say

- "Right" on the own songs is against transcriptions from musescore.com, and about half of the
  disagreements judged by ear were the reference's errors (the report, section on the listening
  sample). The marked notes are right more often than these figures say; the order of the bands
  does not depend on it.
- A limit is read off these same songs. MDB Drums and ENST-Drums show the same order of the
  bands, but no set was held back to check a chosen limit on.
- Toms and cymbals stay the weak classes above the limit too (76 % and 70 % right on the own
  songs): an unmarked note is likelier right, not sure.
- It says nothing about missed hits; a pale note is one Stickler wrote.
