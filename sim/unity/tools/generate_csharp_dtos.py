#!/usr/bin/env python3
"""Generate C# DTOs from the JSON Schemas that sp_schemas emits.

    python sim/unity/tools/generate_csharp_dtos.py

Doc 05 section 4 is explicit about why this exists:

    "Generate the C# DTOs from the JSON Schema that sp_schemas emits. If the
     simulator and the hardware can drift apart, the simulator stops being a
     test and becomes a demo."

So the Unity side never hand-writes a payload class. Change a field in
sp_schemas, regenerate, and the simulator either compiles against the new shape
or fails to compile - which is the point.

The generator deliberately handles only the shapes Pydantic v2 actually
produces for these models, and raises on anything else. A generator that
guesses at an unfamiliar construct emits plausible C# that is quietly wrong,
which is worse than a crash.
"""

import argparse
import json
import pathlib
import sys
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[3]
SCHEMA_DIR = REPO / "platform" / "shared" / "schemas"
OUTPUT = (
    REPO / "sim" / "unity" / "Assets" / "SmartParkingSim" / "Runtime" / "Generated"
    / "SplSchemas.generated.cs"
)

NAMESPACE = "SmartParkingSim.Bridge"

#: Reserved C# words that could appear as a field name. None do today; the guard
#: is here so that adding one to sp_schemas produces valid C# rather than a
#: baffling compile error in a generated file nobody reads.
CSHARP_KEYWORDS = {
    "abstract", "as", "base", "bool", "break", "byte", "case", "catch", "char",
    "checked", "class", "const", "continue", "decimal", "default", "delegate",
    "do", "double", "else", "enum", "event", "explicit", "extern", "false",
    "finally", "fixed", "float", "for", "foreach", "goto", "if", "implicit",
    "in", "int", "interface", "internal", "is", "lock", "long", "namespace",
    "new", "null", "object", "operator", "out", "override", "params", "private",
    "protected", "public", "readonly", "ref", "return", "sbyte", "sealed",
    "short", "sizeof", "stackalloc", "static", "string", "struct", "switch",
    "this", "throw", "true", "try", "typeof", "uint", "ulong", "unchecked",
    "unsafe", "ushort", "using", "virtual", "void", "volatile", "while",
}


class UnsupportedSchema(Exception):
    """The schema contains a construct this generator will not guess at."""


def pascal(name: str) -> str:
    return "".join(part.capitalize() or "_" for part in name.split("_"))


def safe_field(name: str) -> str:
    return f"@{name}" if name in CSHARP_KEYWORDS else name


def unwrap_optional(node: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Turn Pydantic's `anyOf: [T, null]` into (T, nullable)."""
    if "anyOf" not in node:
        return node, False
    branches = [b for b in node["anyOf"] if b.get("type") != "null"]
    nullable = len(branches) != len(node["anyOf"])
    if len(branches) != 1:
        raise UnsupportedSchema(
            f"anyOf with {len(branches)} non-null branches is not supported: {node}"
        )
    return branches[0], nullable


def csharp_type(node: dict[str, Any], defs: dict[str, Any], nullable: bool) -> str:
    """Map one JSON Schema node to a C# type.

    Value types get `?` when nullable; strings and reference types are already
    nullable in C# without it, and adding `?` there would demand a nullable
    context Unity projects do not enable by default.
    """
    node, inner_nullable = unwrap_optional(node)
    nullable = nullable or inner_nullable

    if "$ref" in node:
        ref = node["$ref"].rsplit("/", 1)[-1]
        target = defs.get(ref)
        if target is None:
            raise UnsupportedSchema(f"dangling $ref: {node['$ref']}")
        # Enums are emitted as plain strings with a constants class, so that an
        # unrecognised value from a future platform version deserialises rather
        # than throwing inside a Unity coroutine.
        if "enum" in target:
            return "string"
        return ref

    kind = node.get("type")
    if kind == "string":
        return "string"
    if kind == "integer":
        return "int?" if nullable else "int"
    if kind == "number":
        return "double?" if nullable else "double"
    if kind == "boolean":
        return "bool?" if nullable else "bool"
    if kind == "array":
        # Pydantic emits a fixed-length tuple - polygon points as
        # tuple[float, float], n_of_m as tuple[int, int] - using prefixItems
        # rather than items. C# has no fixed-length list type worth the
        # ceremony here, so a homogeneous tuple becomes List<T>; the schema
        # still carries minItems/maxItems for anyone validating strictly.
        if "prefixItems" in node:
            element_types = {csharp_type(e, defs, False) for e in node["prefixItems"]}
            if len(element_types) != 1:
                raise UnsupportedSchema(
                    f"heterogeneous tuple {sorted(element_types)} has no C# list type: {node}"
                )
            return f"List<{element_types.pop()}>"
        items = node.get("items")
        if items is None:
            raise UnsupportedSchema(f"array without items or prefixItems: {node}")
        if isinstance(items, list):
            raise UnsupportedSchema(f"heterogeneous array items: {node}")
        return f"List<{csharp_type(items, defs, False)}>"
    if kind == "object":
        return "Dictionary<string, object>"
    raise UnsupportedSchema(f"unhandled node: {node}")


def is_datetime(node: dict[str, Any]) -> bool:
    node, _ = unwrap_optional(node)
    return node.get("format") == "date-time"


def emit_class(name: str, schema: dict[str, Any], defs: dict[str, Any]) -> list[str]:
    required = set(schema.get("required", []))
    lines = []
    description = (schema.get("description") or "").strip().splitlines()
    if description:
        lines.append("    /// <summary>")
        for line in description:
            lines.append(f"    /// {line}".rstrip())
        lines.append("    /// </summary>")
    lines.append(f"    public class {name}")
    lines.append("    {")

    for field, node in sorted(schema.get("properties", {}).items()):
        nullable = field not in required
        if is_datetime(node):
            kind = "DateTime?" if nullable else "DateTime"
        else:
            kind = csharp_type(node, defs, nullable)
        lines.append(f'        [JsonProperty("{field}")]')
        lines.append(f"        public {kind} {safe_field(field)};")
        lines.append("")

    if lines[-1] == "":
        lines.pop()
    lines.append("    }")
    lines.append("")
    return lines


def emit_enum_constants(name: str, schema: dict[str, Any]) -> list[str]:
    """Enums become string constants, not C# enums.

    A C# enum would throw on a value added to sp_schemas but not yet known here.
    Constants keep the compile-time help for the values we do know while letting
    an unknown one round-trip as a plain string.
    """
    lines = [f"    public static class {name}", "    {"]
    for value in schema["enum"]:
        member = pascal(str(value))
        lines.append(f'        public const string {member} = "{value}";')
    lines.append("    }")
    lines.append("")
    return lines


def generate(schema_dir: pathlib.Path) -> str:
    files = sorted(schema_dir.glob("*.json"))
    if not files:
        raise SystemExit(f"no schemas in {schema_dir}; run sp_schemas.export_jsonschema first")

    classes: dict[str, list[str]] = {}
    enums: dict[str, list[str]] = {}

    for path in files:
        document = json.loads(path.read_text(encoding="utf-8"))
        defs = document.get("$defs", {})

        for def_name, def_schema in sorted(defs.items()):
            if "enum" in def_schema:
                enums.setdefault(def_name, emit_enum_constants(def_name, def_schema))
            elif def_schema.get("type") == "object":
                classes.setdefault(def_name, emit_class(def_name, def_schema, defs))

        title = document.get("title") or pascal(path.stem)
        classes.setdefault(title, emit_class(title, document, defs))

    header = [
        "// <auto-generated>",
        "//     Generated from platform/shared/schemas/*.json by",
        "//     sim/unity/tools/generate_csharp_dtos.py",
        "//",
        "//     DO NOT EDIT. A payload shape is defined exactly once, in",
        "//     platform/shared/sp_schemas, and propagates here. Editing this file",
        "//     is how the simulator stops being a test and becomes a demo",
        "//     (doc 05 section 4).",
        "//",
        "//     Regenerate:  python sim/unity/tools/generate_csharp_dtos.py",
        "// </auto-generated>",
        "",
        "using System;",
        "using System.Collections.Generic;",
        "using Newtonsoft.Json;",
        "",
        f"namespace {NAMESPACE}",
        "{",
    ]

    body: list[str] = []
    for name in sorted(enums):
        body.extend(enums[name])
    for name in sorted(classes):
        body.extend(classes[name])

    return "\n".join(header + body + ["}", ""])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=pathlib.Path, default=SCHEMA_DIR)
    parser.add_argument("--out", type=pathlib.Path, default=OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the output would differ. Used by the contract CI job.",
    )
    args = parser.parse_args()

    try:
        rendered = generate(args.schemas)
    except UnsupportedSchema as exc:
        print(f"error: {exc}", file=sys.stderr)
        print(
            "The generator refuses to guess. Teach it the construct explicitly.",
            file=sys.stderr,
        )
        return 2

    if args.check:
        existing = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if existing != rendered:
            print(f"error: {args.out} is out of date; regenerate it.", file=sys.stderr)
            return 1
        print(f"{args.out.name} is up to date")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8")
    types = rendered.count("public class ") + rendered.count("public static class ")
    print(f"wrote {args.out} ({types} types, {len(rendered.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
