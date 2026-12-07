from pathlib import Path

from eh.cockpit_data import render_local, view

UI = Path(__file__).resolve().parents[1] / "vendor" / "lih" / "src" / "lih" / "ui"
AREAS = ("page-laws", "page-enforcer", "page-mcp", "page-memory", "page-decision")
CDN = ("cdn.", "unpkg.com", "jsdelivr", "fonts.googleapis", "cdnjs.cloudflare")


def test_cockpit_source_has_five_areas_and_no_cdn():
    text = "\n".join((UI / name).read_text(encoding="utf-8") for name in ("index.html", "app.js", "style.css"))
    for area in AREAS:
        assert f'id="{area}"' in text
    lowered = text.lower()
    assert all(host not in lowered for host in CDN)


def test_view_uses_shipped_seal_and_teeth():
    payload = view()
    gaps = [row for row in payload["teeth"] if row["program"] == ""]
    assert gaps
    assert all(row["gap"] is True and row["passed"] is False for row in gaps)
    assert payload["weaken"]["sealed"] is False
    assert payload["tighten"]["sealed"] is True
    assert payload["gate"] is True
    assert "fixture_child" not in payload["tools"]
    assert payload["handoff"]["started"] is False
    assert len(payload["inject"]) == 5


def test_rendered_page_shows_the_gap_and_the_refused_seal(tmp_path: Path):
    output = tmp_path / "index.html"
    render_local(output)
    text = output.read_text(encoding="utf-8")
    for area in AREAS:
        assert f'id="{area}"' in text
    assert "refused weakening seal" in text
    assert '"gap": true' in text
    assert "fixture_child" not in text
    lowered = text.lower()
    assert all(host not in lowered for host in CDN)
