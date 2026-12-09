"""Standalone program embedded in a sealed project's JUnit observer command."""

import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET


def matches(check):
    source = Path(check["file"]).read_bytes()
    if check["kind"] == "sha256":
        return hashlib.sha256(source).hexdigest() == check["value"]
    if check["kind"] == "contains":
        return check["value"] in source.decode("utf-8-sig")
    nodes = [json.loads(source)]
    for key in check["path"]:
        next_nodes = []
        for node in nodes:
            if key == "*" and isinstance(node, list):
                next_nodes.extend(node)
            elif isinstance(node, dict) and key in node:
                next_nodes.append(node[key])
        nodes = next_nodes
    if "value" in check:
        nodes = [
            n for n in nodes if type(n) is type(check["value"]) and n == check["value"]
        ]
    for key, value in check.get("where", {}).items():
        nodes = [
            n
            for n in nodes
            if isinstance(n, dict)
            and key in n
            and type(n[key]) is type(value)
            and n[key] == value
        ]
    return len(nodes) >= check["minimum"] and (
        "maximum" not in check or len(nodes) <= check["maximum"]
    )


if __name__ == "__main__":
    suite = ET.Element("testsuite", name="project")
    failures = 0
    for check in json.loads(sys.argv[1]):
        case = ET.SubElement(suite, "testcase", name=check["name"])
        try:
            if not matches(check):
                raise ValueError("Content did not satisfy the approved condition.")
        except (OSError, ValueError, TypeError) as exc:
            ET.SubElement(case, "failure").text = str(exc)
            failures += 1
    ET.ElementTree(suite).write(sys.argv[2], encoding="utf-8", xml_declaration=True)
    sys.exit(int(bool(failures)))
