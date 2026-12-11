"""SPEC "FlatPark", scope 5: a workflow of its own tells FlatPark about a release."""

import re
from pathlib import Path

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "flatpark.yml"


def test_the_workflow_is_pinned_by_commit_and_names_the_app():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"uses: flatpark/publish-action@[0-9a-f]{40} # v\d+\.\d+\.\d+", text)
    assert "app-id: ng.tshia.Stickler" in text
    assert "types: [published]" in text


def test_a_flatpark_hiccup_does_not_fail_the_release_and_the_token_is_not_needed():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "continue-on-error: true" in text
    assert "permissions: {}" in text


def test_only_the_apps_own_releases_are_announced():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "if: startsWith(github.event.release.tag_name, 'v')" in text
