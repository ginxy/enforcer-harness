import copy

import pytest

from lih.project import ROOT, load_project

collect_ignore_glob = ["fixtures/*"]


@pytest.fixture
def project():
    return load_project(ROOT / "project.json")


@pytest.fixture
def evidence(project):
    subjects = ["python", "node"]
    cases = [
        {"id": name, "subject": subject, "passed": True}
        for subject in subjects
        for name in [
            "owner-can-read",
            "foreign-owner-hidden",
            "missing-chat-hidden",
            "same-public-error",
            "live-persistence",
        ]
    ]
    required = project.bindings["observers"]["tests"]["required_cases"]

    def observation(facts):
        return {
            "state": "OBSERVED",
            "summary": "Test fixture, not collected evidence.",
            "facts": facts,
            "artifacts": [],
        }

    return copy.deepcopy(
        {
            "version": 1,
            "context": {
                "candidate_digest": "a" * 64,
                "authority_digest": "b" * 64,
                "mode": "local-demonstration",
                "source_files": project.bindings["candidate_files"],
            },
            "contract": project.contract,
            "bindings": project.bindings,
            "observations": {
                "subject": observation({"unchanged": True, "snapshot_matches": True}),
                "tests": observation(
                    {
                        "discovered": required,
                        "executed": required,
                        "passed": required,
                        "skipped": [],
                        "aborted": [],
                        "exit_code": 0,
                    }
                ),
                "api": observation(
                    {
                        "subjects": subjects,
                        "cases": cases,
                        "equivalent": True,
                        "red_proofs": [
                            {
                                "subject": subject,
                                "expected_case": "foreign-owner-hidden",
                                "detected": True,
                                "source_changed": True,
                                "setup_ok": True,
                            }
                            for subject in subjects
                        ],
                    }
                ),
                "workflow": observation(
                    {
                        "subjects": ["review-boundary"],
                        "cases": [
                            {"id": "independent-review", "passed": True},
                            {"id": "revision-bound", "passed": True},
                        ],
                    }
                ),
            },
        }
    )
