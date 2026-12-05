import copy
import json

import pytest

from lih.project import (
    ContractError,
    context,
    load_authority,
    load_project,
    read_json,
    safe_path,
    seal,
    source_manifest,
    write_json,
)


def test_unbound_rules_and_cycles_are_refused(project, tmp_path):
    bundle = tmp_path / "authority"
    seal(project, bundle)
    bindings = copy.deepcopy(project.bindings)
    bindings["rules"].pop("CHAT-FOREIGN")
    write_json(bundle / project.config["bindings"], bindings)
    with pytest.raises(ContractError, match="exactly one binding"):
        load_project(bundle / "project.json")
    write_json(bundle / project.config["bindings"], project.bindings)
    contract = copy.deepcopy(project.contract)
    contract["rules"][0]["requires"] = ["TEST-GREEN"]
    write_json(bundle / project.config["contract"], contract)
    with pytest.raises(ContractError, match="Cyclic"):
        load_project(bundle / "project.json")


def test_authority_cannot_be_resealed_under_original_pin(project, tmp_path):
    original = tmp_path / "original"
    pin = seal(project, original)
    assert load_authority(original, pin)[1] == pin
    contract_path = original / project.config["contract"]
    changed = read_json(contract_path)
    changed["rules"].pop()
    write_json(contract_path, changed)
    with pytest.raises(ContractError, match="changed"):
        load_authority(original, pin)
    manifest_path = original / "manifest.json"
    manifest_path.write_text(json.dumps({"version": 1, "files": {}}))
    with pytest.raises(ContractError, match="pin mismatch"):
        load_authority(original, pin)


def test_duplicate_json_and_escaping_or_symlink_sources_are_refused(tmp_path):
    source = tmp_path / "duplicate.json"
    source.write_text('{"rules": [], "rules": ["waived"]}')
    with pytest.raises(ContractError, match="Duplicate"):
        read_json(source)
    with pytest.raises(ContractError, match="relative"):
        safe_path(tmp_path, "../elsewhere")
    link = tmp_path / "link"
    link.symlink_to(source)
    with pytest.raises(ContractError, match="Symlinks"):
        source_manifest(tmp_path, ["link"])


def test_context_keeps_dependency_closure_and_refuses_silent_truncation(project):
    text = context(project, "CHAT-NO-DISCLOSURE", 1000)
    assert "CHAT-FOREIGN <- EVIDENCE-SUBJECT" in text
    assert "CHAT-MISSING <- EVIDENCE-SUBJECT" in text
    assert "EVIDENCE-SUBJECT <- -" in text
    with pytest.raises(ContractError, match="nothing was cut"):
        context(project, None, 100)
