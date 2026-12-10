"""The sheet's page is drawn in horizontal tiles: cairo's image surfaces end at 32767 px a side,
and a song's page (the piano's two staves, a narrow window, a pixel density of 2) is longer."""

from stickler_app import pagetiles
from stickler_app.pagetiles import Tile


def test_a_short_page_is_one_tile_of_its_own_height():
    assert pagetiles.needed(300, 1, 0, 300, tile=1024) == [Tile(0, 0, 300)]


def test_a_clip_asks_for_the_tiles_it_touches_only():
    got = pagetiles.needed(2500, 1, 1100, 2100, tile=1000)
    assert got == [Tile(1, 1000, 1000), Tile(2, 2000, 500)]


def test_the_last_tile_ends_with_the_page_and_a_fraction_rounds_up():
    assert pagetiles.needed(2500.2, 1, 2400, 2500.2, tile=1000) == [Tile(2, 2000, 501)]


def test_a_tile_has_at_most_tile_device_pixels_so_at_density_2_half_the_layout_height():
    got = pagetiles.needed(5000, 2, 0, 5000, tile=1000)
    assert [t.height for t in got] == [500] * 10
    assert all(t.height * 2 <= 1000 for t in got)
    assert [t.top for t in got] == [500 * k for k in range(10)]


def test_a_clip_on_a_boundary_does_not_ask_for_the_tile_beyond_it():
    assert pagetiles.needed(2000, 1, 0, 1000, tile=1000) == [Tile(0, 0, 1000)]


def test_a_clip_outside_the_page_or_empty_needs_nothing():
    assert pagetiles.needed(1000, 1, 2000, 3000, tile=1000) == []
    assert pagetiles.needed(1000, 1, -50, -1, tile=1000) == []
    assert pagetiles.needed(1000, 1, 500, 500, tile=1000) == []


def test_the_default_tile_stays_far_below_cairos_limit_at_any_density():
    for density in (1, 2, 3, 4):
        (first, *_rest) = pagetiles.needed(100_000, density, 0, 10, tile=pagetiles.TILE)
        assert first.height * density <= pagetiles.TILE <= 4096


def test_every_row_of_a_tall_page_belongs_to_exactly_one_tile():
    got = pagetiles.needed(70_001, 2, 0, 70_001)
    assert sum(t.height for t in got) == 70_001
    assert all(a.top + a.height == b.top for a, b in zip(got, got[1:], strict=False))
