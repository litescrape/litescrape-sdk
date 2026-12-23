"""Regenerate everything that follows the API's OpenAPI contract.

    uv run python scripts/update_endpoints.py https://api.litescrape.com/api/openapi.json

A saved copy of the document works too. Writes:

- ``tests/endpoint_contract.json``: the contract trimmed to what the SDK checks, one endpoint per line;
- ``src/litescrape_sdk/_generated.py``: a request class for every live endpoint that ``models.py`` does not
  define itself;
- the endpoint table and count in ``README.md``.

``models.py`` keeps the classes with cross-field rules written by hand. ``tests/test_contract.py`` fails when
one of those no longer accepts what the contract does, naming the parameter to edit.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import textwrap
import unicodedata
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).parent.parent
MODELS = ROOT / "src/litescrape_sdk/models.py"
GENERATED = ROOT / "src/litescrape_sdk/_generated.py"
CONTRACT = ROOT / "tests/endpoint_contract.json"
README = ROOT / "README.md"

# Slugs and names that do not follow from the route.
SLUGS = {
    "/api/google/maps/popular-times": "google_maps_live_foot_traffic",
    "/api/google/maps/photo-meta": "google_maps_photo",
}
BRANDS = {"1688": "Alibaba1688", "arxiv": "Arxiv", "ebay": "Ebay", "eprice": "Eprice"}
# Routes sent differently from the rule in read_contract.
METHODS = {
    # Boolean options are only read from a JSON body.
    "/api/aliexpress/product": "POST",
    # Arrays are also read as JSON text in the query string.
    "/api/realtor/search": "GET",
    "/api/zillow/search": "GET",
}
# Nested objects of generated endpoints and the hand-written class for each.
OBJECTS = {"Message": "ChatMessage"}
# Parameters whose names the request classes already use for something else.
RESERVED = {"endpoint", "method", "path", "body", "query_params"}
CONSTRAINTS = {
    "minimum": "ge",
    "maximum": "le",
    "exclusiveMinimum": "gt",
    "exclusiveMaximum": "lt",
    "minLength": "min_length",
    "maxLength": "max_length",
    "minItems": "min_length",
    "maxItems": "max_length",
}
TYPES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool"}


def trim(schema: dict[str, Any], schemas: dict[str, Any]) -> dict[str, Any]:
    """A parameter's types, choices, and bounds. Nested objects keep only their name.

    Patterns are left out: the API normalizes case, whitespace, and links before it matches them, and widens
    them over time, so checking them here would reject requests the API accepts.
    """
    if "$ref" in schema:
        return {"object": schema["$ref"].rsplit("_", 1)[-1]}
    if "anyOf" in schema:
        options = [trim(option, schemas) for option in schema["anyOf"] if option.get("type") != "null"]
        return options[0] if len(options) == 1 else {"anyOf": options}
    if "const" in schema or "enum" in schema:
        return {"enum": schema.get("enum", [schema.get("const")])}
    if schema.get("type") not in (*TYPES, "array"):
        raise SystemExit(f"Unsupported parameter schema: {json.dumps(schema)[:300]}")
    result = {key: schema[key] for key in ("type", *CONSTRAINTS) if key in schema}
    if "prefixItems" in schema:
        result["prefixItems"] = [trim(item, schemas) for item in schema["prefixItems"]]
    elif "items" in schema:
        result["items"] = trim(schema["items"], schemas)
    return result


def class_name(path: str, slug: str, provider: str) -> str:
    """``/api/tiktok-shop/product`` from ``TikTok Shop`` is ``TikTokShopProduct``."""
    brand = path.split("/")[2]
    ascii_name = unicodedata.normalize("NFKD", provider).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", ascii_name.removesuffix(".com"))
    name = "".join(word[0].upper() + (word[1:].lower() if word.isupper() else word[1:]) for word in words)
    if name.lower() != brand.replace("-", ""):
        name = "".join(part.capitalize() for part in brand.split("-"))
    return BRANDS.get(brand, name) + "".join(part.capitalize() for part in slug[len(brand) + 1 :].split("_"))


def read_contract(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    schemas = spec["components"]["schemas"]
    contract = {}
    for path, operations in spec["paths"].items():
        operation = operations.get("post", {})
        about = operation.get("x-litescrape")
        if not about or not path.startswith("/api/") or path.endswith("/async"):
            continue
        schema = operation["requestBody"]["content"]["application/json"]["schema"]
        schema = schemas[schema["$ref"].rsplit("/", 1)[-1]] if "$ref" in schema else schema
        query = {parameter["name"] for parameter in operations.get("get", {}).get("parameters", [])}
        slug = SLUGS.get(path) or re.sub("[/-]", "_", path.removeprefix("/api/"))
        if slug in contract:
            raise SystemExit(f"Two routes share the slug {slug}")
        # Arrays and objects need a JSON body; everything else fits a query string.
        body_only = about.get("postOnly") or set(schema["properties"]) - query
        contract[slug] = {
            "path": path,
            "class": class_name(path, slug, about["provider"]),
            "description": about["description"].split("\n")[0],
            "method": METHODS.get(path, "POST" if body_only else "GET"),
            "retired": bool(operation.get("deprecated")),
            "required": schema.get("required", []),
            "parameters": {name: trim(value, schemas) for name, value in schema["properties"].items()},
            "example": schema["examples"][0],
        }
    return dict(sorted(contract.items()))


def annotation(schema: dict[str, Any]) -> str:
    if "anyOf" in schema:
        return " | ".join(annotation(option) for option in schema["anyOf"])
    if "object" in schema:
        return OBJECTS[schema["object"]]
    if "enum" in schema:
        literal = f"Literal[{', '.join(map(repr, schema['enum']))}]"
        if all(type(value) is int for value in schema["enum"]):
            return f"Annotated[{literal}, BeforeValidator(_as_int)]"
        if all(str(value).isdigit() for value in schema["enum"]):
            return f"Annotated[{literal}, BeforeValidator(_stringify)]"
        return literal
    kind = f"list[{annotation(schema['items'])}]" if schema["type"] == "array" else TYPES[schema["type"]]
    bounds = ", ".join(f"{name}={schema[key]!r}" for key, name in CONSTRAINTS.items() if key in schema)
    return f"Annotated[{kind}, Field({bounds})]" if bounds else kind


def field(name: str, schema: dict[str, Any], required: bool) -> str:
    attribute = name.lstrip("_") + ("_" if name in RESERVED else "")
    kind = annotation(schema) if required else f"{annotation(schema)} | None"
    if attribute != name:
        return f"{attribute}: {kind} = Field({'' if required else 'default=None, '}alias={name!r})"
    return f"{attribute}: {kind}" + ("" if required else " = None")


def generate(contract: dict[str, dict[str, Any]]) -> str:
    """The generated module's source, before formatting."""
    written = set(re.findall(r'endpoint: Literal\["(\w+)"\]', MODELS.read_text(encoding="utf-8")))
    entries = {
        slug: entry for slug, entry in contract.items() if slug not in written and not entry["retired"]
    }
    names = [entry["class"] for entry in entries.values()]
    if len(set(names)) != len(names):
        raise SystemExit("Two generated classes share a name; add one to BRANDS")
    blocks = [
        '"""Generated by scripts/update_endpoints.py from the API contract. Do not edit."""\n\n'
        "from __future__ import annotations\n\n"
        "from typing import Annotated, ClassVar, Literal\n\n"
        "from pydantic import BeforeValidator, Field\n\n"
        "from ._base import ChatMessage, ScrapeRequest, _as_int, _stringify\n\n"
        f"__all__ = {json.dumps(names)}\n"
    ]
    for slug, entry in entries.items():
        summary = f"{entry['method']} {entry['path']}\n\n{textwrap.fill(entry['description'], 100)}"
        lines = [
            f"class {entry['class']}(ScrapeRequest):",
            textwrap.indent(f'"""{summary}\n"""', "    "),
            "",
            f"    path: ClassVar[str] = {json.dumps(entry['path'])}",
            f"    endpoint: Literal[{json.dumps(slug)}] = {json.dumps(slug)}",
        ]
        if entry["method"] == "POST":
            lines.append('    method: ClassVar[str] = "POST"')
        for name, schema in entry["parameters"].items():
            lines.append("    " + field(name, schema, name in entry["required"]))
        blocks.append("\n".join(lines) + "\n")
    blocks.append("GeneratedRequest = (\n    " + "\n    | ".join(names) + "\n)\n")
    return "\n\n".join(blocks)


def formatted(source: str) -> str:
    ruff = [sys.executable, "-m", "ruff", "format", "--stdin-filename", str(GENERATED), "-"]
    result = subprocess.run(ruff, input=source.encode(), capture_output=True, check=True, cwd=ROOT)
    return result.stdout.decode().replace("\r\n", "\n")


def readme(text: str, contract: dict[str, dict[str, Any]]) -> str:
    live = {slug: entry for slug, entry in contract.items() if not entry["retired"]}
    rows = [
        f"| `{entry['class']}` | `{slug}` | `{entry['method']} {entry['path']}` |"
        for slug, entry in live.items()
    ]
    table = "\n".join(["| Request class | Endpoint slug | Route |", "| --- | --- | --- |", *rows])
    text = re.sub(r"(<!-- endpoints -->\n).*?(\n<!-- /endpoints -->)", rf"\1{table}\2", text, flags=re.S)
    return re.sub(r"\b\d+ endpoints\b", f"{len(live)} endpoints", text)


def write(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    source = sys.argv[1]
    if re.match("https?://", source):
        with urllib.request.urlopen(source) as response:
            spec = json.load(response)
    else:
        spec = json.loads(pathlib.Path(source).read_text(encoding="utf-8"))
    contract = read_contract(spec)
    lines = ",\n".join(
        f"{json.dumps(slug)}: {json.dumps(entry, ensure_ascii=False)}" for slug, entry in contract.items()
    )
    write(CONTRACT, "{\n" + lines + "\n}\n")
    write(GENERATED, formatted(generate(contract)))
    write(README, readme(README.read_text(encoding="utf-8"), contract))
    retired = [slug for slug, entry in contract.items() if entry["retired"]]
    print(f"{len(contract) - len(retired)} live endpoints; retired: {', '.join(retired) or 'none'}")


if __name__ == "__main__":
    main()
