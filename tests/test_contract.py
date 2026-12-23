"""Every endpoint in the API contract has a request class that accepts what the contract does."""

from __future__ import annotations

import json
import pathlib
import typing

import pydantic
import pytest

import litescrape_sdk
from litescrape_sdk import REQUEST_TYPES, AnyRequest, HuggingFaceFiles
from litescrape_sdk.models import REQUEST_ADAPTER
from scripts.update_endpoints import GENERATED, README, formatted, generate, readme

# The published contract trimmed by scripts/update_endpoints.py, keyed by endpoint slug.
CONTRACT = json.loads((pathlib.Path(__file__).parent / "endpoint_contract.json").read_text(encoding="utf-8"))
# Values the API reads as "not set".
NOT_SET = {("google_shopping", "sort_by", "")}
# The contract lists q as optional, but the API rejects a product lookup without it.
STRICTER = {"google_shopping_product": {"q"}}


def test_registry_matches_the_contract():
    assert {slug: (cls.__name__, cls.path, cls.method) for slug, cls in REQUEST_TYPES.items()} == {
        slug: (entry["class"], entry["path"], entry["method"]) for slug, entry in CONTRACT.items()
    }
    assert set(typing.get_args(typing.get_args(AnyRequest)[0])) == set(REQUEST_TYPES.values())
    for cls in REQUEST_TYPES.values():
        assert getattr(litescrape_sdk, cls.__name__) is cls
        assert cls.__name__ in litescrape_sdk.__all__
    assert len(set(litescrape_sdk.__all__)) == len(litescrape_sdk.__all__)


def test_generated_files_are_current():
    assert GENERATED.read_text(encoding="utf-8") == formatted(generate(CONTRACT))
    text = README.read_text(encoding="utf-8")
    assert readme(text, CONTRACT) == text


def wire_fields(cls):
    return {field.alias or name: field for name, field in cls.model_fields.items() if name != "endpoint"}


@pytest.mark.parametrize("slug", CONTRACT)
def test_parameters_match_the_contract(slug):
    fields = wire_fields(REQUEST_TYPES[slug])
    assert set(fields) == {*CONTRACT[slug]["parameters"], "timeout"}
    assert {name for name, field in fields.items() if field.is_required()} == {
        *CONTRACT[slug]["required"],
        *STRICTER.get(slug, ()),
    }


@pytest.mark.parametrize("slug", CONTRACT)
def test_example_validates_and_serializes(slug):
    cls, example = REQUEST_TYPES[slug], CONTRACT[slug]["example"]
    request = REQUEST_ADAPTER.validate_python({"endpoint": slug, **example})
    assert type(request) is cls
    assert REQUEST_ADAPTER.validate_python(request) is request
    if cls.method == "POST":
        assert request.body() == example
        return
    query = request.query_params()
    for name, value in example.items():
        if isinstance(value, str):
            assert query[name] == value
        else:
            assert json.loads(query[name]) == value
    if not any(isinstance(value, list) for value in example.values()):
        # Query strings validate to the same request, so dicts built from URLs work too.
        assert REQUEST_ADAPTER.validate_python({"endpoint": slug, **query}).query_params() == query


def samples(schema):
    """Values at the edge of what the contract accepts."""
    if "anyOf" in schema:
        return [value for option in schema["anyOf"] for value in samples(option)]
    if "enum" in schema:
        return schema["enum"]
    if schema.get("type") in ("integer", "number"):
        edges = [schema[key] for key in ("minimum", "maximum") if key in schema]
        return edges or [1]
    if schema.get("type") == "boolean":
        return [True, False]
    if schema.get("type") == "array" and "enum" in schema["items"]:
        return [[value] for value in schema["items"]["enum"]]
    return []


@pytest.mark.parametrize("slug", CONTRACT)
def test_choices_and_bounds_are_no_narrower_than_the_contract(slug):
    cls = REQUEST_TYPES[slug]
    fields = wire_fields(cls)
    rejected = []
    for name, schema in CONTRACT[slug]["parameters"].items():
        adapter = pydantic.TypeAdapter(
            typing.Annotated[(fields[name].annotation, pydantic.Field(), *fields[name].metadata)],
            config=pydantic.ConfigDict(coerce_numbers_to_str=True),
        )
        for value in samples(schema):
            forms = [value]
            if cls.method == "GET" and isinstance(value, bool | int | float):
                forms.append(json.dumps(value))
            for form in forms:
                try:
                    adapter.validate_python(form)
                except pydantic.ValidationError:
                    if (slug, name, value) not in NOT_SET:
                        rejected.append((name, form))
    assert not rejected


def test_reserved_parameter_names_get_a_trailing_underscore():
    request = HuggingFaceFiles(repo_id="openai/gpt-oss-20b", path_="metal")
    assert request.path == "/api/huggingface/files"
    assert request.query_params()["path"] == "metal"
    assert (
        REQUEST_ADAPTER.validate_python({"endpoint": "huggingface_files", **request.query_params()})
        == request
    )
