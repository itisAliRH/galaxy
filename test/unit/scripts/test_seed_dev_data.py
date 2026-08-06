"""Tests for the development data seeder's offline pieces.

Everything here runs without a Galaxy instance: the catalog, the workflow
builder and the local-target guard. The HTTP paths are exercised by running the
script against a development server.
"""

import json
import os
import sys

import pytest

GALAXY_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(GALAXY_ROOT, "scripts", "dev"))

from seed_data.catalog import (  # noqa: E402
    build_workflow,
    dataset_content,
    load_personas,
    recipe_tool_ids,
    RECIPES,
    SAMPLES,
    TOOL_OUTPUT_NAMES,
)
from seed_data.seeder import SeedConfig  # noqa: E402


@pytest.fixture(scope="module")
def personas():
    return load_personas()


def test_personas_are_well_formed(personas):
    assert personas
    usernames = [persona["username"] for persona in personas]
    assert len(usernames) == len(set(usernames)), "persona usernames must be unique"
    for persona in personas:
        assert persona["username"].islower()
        assert persona.get("description")
        assert persona.get("affiliation")


def test_persona_references_resolve(personas):
    for persona in personas:
        for workflow in persona.get("workflows", []):
            assert workflow["recipe"] in RECIPES, f"{persona['username']} references unknown recipe"
        for history in persona.get("histories", []):
            for dataset in history.get("datasets", []):
                assert dataset["sample"] in SAMPLES, f"{persona['username']} references unknown sample"
        for page in persona.get("pages", []):
            assert page["slug"] == page["slug"].lower()


def test_persona_orcids_have_valid_checksums(personas):
    for persona in personas:
        orcid = persona.get("orcid")
        if orcid is None:
            continue
        digits = orcid.replace("-", "")
        assert len(digits) == 16
        total = 0
        for digit in digits[:15]:
            total = (total + int(digit)) * 2
        remainder = (12 - total % 11) % 11
        expected = "X" if remainder == 10 else str(remainder)
        assert digits[15] == expected, f"{orcid} has an invalid check digit"


def test_at_least_one_persona_of_each_kind(personas):
    """The roster has to cover the states the UI needs to render."""
    assert any(persona.get("profile_published") for persona in personas)
    assert any(not persona.get("profile_published") for persona in personas)
    assert any(persona.get("visible_sections") for persona in personas)
    assert any(not persona.get("links") for persona in personas)
    assert any(history.get("published") is False for persona in personas for history in persona.get("histories", []))


@pytest.mark.parametrize("recipe_name", sorted(RECIPES))
def test_recipe_tools_have_known_outputs(recipe_name):
    for tool_id in recipe_tool_ids(recipe_name):
        assert tool_id in TOOL_OUTPUT_NAMES


@pytest.mark.parametrize("recipe_name", sorted(RECIPES))
def test_build_workflow_structure(recipe_name):
    workflow = build_workflow("Test workflow", recipe_name, annotation="note", tags=["a"])
    assert workflow["a_galaxy_workflow"] == "true"
    assert workflow["name"] == "Test workflow"
    assert workflow["annotation"] == "note"
    steps = workflow["steps"]
    assert len(steps) == len(RECIPES[recipe_name])
    for index_str, step in steps.items():
        assert step["id"] == int(index_str)
        json.loads(step["tool_state"])
        for connection in step["input_connections"].values():
            assert connection["id"] < step["id"], "connections must point at earlier steps"
    last = steps[str(len(steps) - 1)]
    assert last["workflow_outputs"], "the terminal step should expose an output"


def test_build_workflow_rejects_unknown_recipe():
    with pytest.raises(KeyError):
        build_workflow("nope", "not-a-recipe")


@pytest.mark.parametrize("sample", sorted(SAMPLES))
def test_dataset_content_is_non_empty(sample):
    content = dataset_content(sample, rows=5)
    assert content.endswith("\n")
    assert len(content.splitlines()) >= 5


def test_dataset_content_rejects_unknown_sample():
    with pytest.raises(KeyError):
        dataset_content("not-a-sample")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://localhost:8080", True),
        ("http://127.0.0.1:8080/", True),
        ("https://usegalaxy.eu", False),
        ("https://galaxy.example.org:443", False),
    ],
)
def test_local_target_detection(url, expected):
    assert SeedConfig(url=url).is_local() is expected
