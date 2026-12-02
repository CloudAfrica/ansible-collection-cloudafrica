# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the API calls the collection makes against the pinned openapi.json.

Reads the API_USES table in plugins/module_utils/client.py and fails when an
operation, a query parameter or a response field it names is not in the spec.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_table(client_py):
    tree = ast.parse(Path(client_py).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "API_USES" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("drift_check: no API_USES table in %s" % client_py)


def schema_properties(schemas, name, seen=()):
    schema = schemas.get(name)
    if schema is None:
        return None
    props = dict(schema.get("properties") or {})
    for part in schema.get("allOf") or []:
        ref = part.get("$ref", "")
        if ref.startswith("#/components/schemas/") and ref not in seen:
            props.update(schema_properties(schemas, ref.rsplit("/", 1)[-1], seen + (ref,)) or {})
        props.update(part.get("properties") or {})
    return props


def check(table, spec):
    problems = []
    schemas = (spec.get("components") or {}).get("schemas") or {}
    for use, entry in sorted(table.items()):
        path = spec.get("paths", {}).get(entry["path"])
        if path is None:
            problems.append("%s: path %s is not in the spec" % (use, entry["path"]))
            continue
        operation = path.get(entry["method"].lower())
        if operation is None:
            problems.append("%s: %s %s is not in the spec" % (use, entry["method"], entry["path"]))
            continue
        declared = {p["name"] for p in (path.get("parameters") or []) + (operation.get("parameters") or []) if p.get("in") == "query"}
        for name in entry.get("query", []):
            if name not in declared:
                problems.append("%s: query parameter %s is not declared by %s %s" % (use, name, entry["method"], entry["path"]))
        for schema_name, fields in entry.get("reads", {}).items():
            props = schema_properties(schemas, schema_name)
            if props is None:
                problems.append("%s: schema %s is not in the spec" % (use, schema_name))
                continue
            for field in fields:
                if field not in props:
                    problems.append("%s: field %s is not in schema %s" % (use, field, schema_name))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", default=str(ROOT / "plugins" / "module_utils" / "client.py"))
    parser.add_argument("--spec", default=str(ROOT / "openapi.json"))
    parser.add_argument("--source", default=str(ROOT / "openapi.source"))
    args = parser.parse_args(argv)

    source = Path(args.source)
    if not source.is_file() or not source.read_text(encoding="utf-8").strip():
        print("drift_check: %s is missing or empty; it records where openapi.json came from" % source, file=sys.stderr)
        return 1
    table = load_table(args.client)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    problems = check(table, spec)
    for line in problems:
        print("drift: " + line, file=sys.stderr)
    if problems:
        return 1
    print("drift_check: %d API uses match %s" % (len(table), source.read_text(encoding="utf-8").strip()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
