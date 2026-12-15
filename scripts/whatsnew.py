"""Prints release notes' MetaInfo block from src/stickler_app/news.py (SPEC.md "What's New after
an update"): the <p> and the items' <li>s, to paste at the top of the release's <description>.
Run: uv run python scripts/whatsnew.py"""

from __future__ import annotations

from xml.sax.saxutils import escape

from stickler_app import news


def block() -> str:
    lines = [f"<p>{escape(news.HEADLINE)}</p>"]
    if news.ITEMS:
        lines.append("<ul>")
        lines += [f"  <li>{escape(item)}</li>" for item in news.ITEMS]
        lines.append("</ul>")
    return "\n".join(lines)


if __name__ == "__main__":
    print(block())
