"""Offline progress board: one self-contained HTML file built from the workspace state.

The board explains history; it is not evidence. Acceptance lives in runs/*/decision.json.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from lih.logic.workspace import Workspace, now


def _lines(path: Path, limit: int | None = None) -> list[dict]:
    if not path.is_file():
        return []
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return rows[-limit:] if limit else rows


def _runs(ws: Workspace) -> list[dict]:
    runs = []
    for directory in sorted((ws.state_dir / "runs").glob("*")):
        decision_path = directory / "decision.json"
        if not decision_path.is_file():
            continue
        decision = json.loads(decision_path.read_text())
        runs.append(
            {
                "name": directory.name,
                "kind": directory.name.rsplit("-", 1)[-1],
                "feature": decision.get("feature"),
                "allow": decision.get("allow"),
                "counts": decision.get("counts", {}),
                "seconds": decision.get("timings", {}).get("total"),
            }
        )
    return runs


def feature_law_matrix(obligations: list[dict]) -> dict:
    matrix = {}
    for item in obligations:
        cell = matrix.setdefault(item["feature"] or "-", {}).setdefault(item["law"], {})
        verdict = item.get("verdict", "Unverified")
        cell[verdict] = cell.get(verdict, 0) + 1
    return matrix


def board_data(ws: Workspace) -> dict:
    state = ws.state()
    features = []
    for spec in ws.bundle.features:
        record = state["features"][spec["id"]]
        features.append(
            {
                "id": spec["id"],
                "title": spec.get("title", spec["id"]),
                "status": record["status"],
                "attempts": record.get("attempts", 0),
                "sessions": record.get("sessions", 0),
                "depends_on": spec.get("depends_on", []),
                "extends": spec.get("extends", []),
            }
        )
    last = ws.last_run()
    obligations: list[dict] = []

    if last and (last / "decision.json").is_file():
        decision = json.loads((last / "decision.json").read_text())
        for item in decision["obligations"]:
            obligations.append({k: item[k] for k in ("id", "law", "feature", "verdict", "reasons")})

    actions = _lines(ws.state_dir / "actions.jsonl")
    denied = [a for a in actions if not a.get("allow")]
    return {
        "generated": now(),
        "map": ws.bundle.map["name"],
        "pin": ws.config["pin"],
        "state": {"active": state["active"], "baseline": state["baseline"]},
        "features": features,
        "laws": [{"id": law["id"], "title": law["title"]} for law in ws.bundle.laws],
        "last_run": last.name if last else None,
        "matrix": feature_law_matrix(obligations),
        "obligations": obligations,
        "runs": _runs(ws),
        "events": _lines(ws.state_dir / "events.jsonl", 300),
        "actions": {
            "total": len(actions),
            "denied": len(denied),
            "recent_denials": [
                {
                    "at": a.get("at"),
                    "tool": a.get("tool"),
                    "reasons": a.get("reasons", []),
                    "args": json.dumps(a.get("args"))[:240],
                }
                for a in denied[-60:]
            ],
        },
    }


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>LiH board: __TITLE__</title>
<style>
body{font:14px/1.45 -apple-system,Segoe UI,sans-serif;margin:24px;color:#1d2330;background:#f6f7f9}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:28px 0 8px}
.muted{color:#6b7280}.card{background:#fff;border:1px solid #e3e6eb;border-radius:8px;padding:14px}
table{border-collapse:collapse;background:#fff;font-size:12px}
td,th{border:1px solid #e3e6eb;padding:4px 7px;text-align:left;vertical-align:top}
th{background:#eef0f4;position:sticky;top:0}
.chip{display:inline-block;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600}
.accepted,.PASS{background:#d8f3dc;color:#1b5e20}.active{background:#dbeafe;color:#1e40af}
.pending{background:#eef0f4;color:#4b5563}.escalated,.FAIL,.ERROR{background:#fde2e2;color:#9b1c1c}
.BLOCKED,.UNKNOWN{background:#fef3c7;color:#92400e}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px}
.bar{height:10px;background:#e5e7eb;border-radius:5px;overflow:hidden;margin:8px 0}
.bar div{height:100%;background:#22a06b}
code{font-size:12px}
</style></head><body>
<h1>LiH board: __TITLE__</h1>
<div class="muted" id="meta"></div>
<div class="bar"><div id="progress"></div></div>
<h2>Features</h2><div class="grid" id="features"></div>
<h2>Last run: law × feature verdicts</h2><div class="muted" id="lastrun"></div>
<div style="overflow:auto"><table id="matrix"></table></div>
<h2>Failing obligations in the last run</h2><table id="failing"></table>
<h2>Runs</h2><table id="runs"></table>
<h2>Denied agent actions</h2><div class="muted" id="actionsum"></div><table id="denied"></table>
<h2>Engine events</h2><table id="events"></table>
<script id="data" type="application/json">__DATA__</script>
<script>
const d = JSON.parse(document.getElementById('data').textContent);
const entities = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => entities[c]);
const chip = (cls, text) => `<span class="chip ${esc(cls)}">${esc(text ?? cls)}</span>`;
const rows = (el, head, body) => {
  document.getElementById(el).innerHTML =
    '<tr>' + head.map(h => `<th>${esc(h)}</th>`).join('') + '</tr>' +
    body.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('');
};
const done = d.features.filter(f => f.status === 'accepted').length;
document.getElementById('meta').textContent =
  `${done}/${d.features.length} features accepted · active ${d.state.active || '-'} · baseline ` +
  `${d.state.baseline} · pin ${d.pin.slice(0, 12)} · generated ${d.generated}`;
document.getElementById('progress').style.width = (100 * done / d.features.length) + '%';
document.getElementById('features').innerHTML = d.features.map(f => `<div class="card">
  <b>${esc(f.title)}</b> ${chip(f.status)}<br><code>${esc(f.id)}</code><br>
  <span class="muted">attempts ${f.attempts} · sessions ${f.sessions}` +
  (f.depends_on.length ? `<br>needs ${esc(f.depends_on.join(', '))}` : '') +
  (f.extends.length ? `<br>extends ${esc(f.extends.join(', '))}` : '') + '</span></div>').join('');
document.getElementById('lastrun').textContent = d.last_run ? `run ${d.last_run}` : 'no run yet';
const laws = d.laws.map(l => l.id).filter(l => Object.values(d.matrix).some(m => m[l]));
const order = ['FAIL', 'ERROR', 'BLOCKED', 'UNKNOWN', 'PASS'];
rows('matrix', ['feature', ...laws], Object.keys(d.matrix).map(f => [esc(f), ...laws.map(l => {
  const cell = d.matrix[f][l]; if (!cell) return '';
  const worst = order.find(v => cell[v]);
  return chip(worst, Object.entries(cell).map(([k, v]) => `${v} ${k}`).join(' · '));
})]));
const failing = d.obligations.filter(o => o.verdict !== 'PASS');
rows('failing', ['obligation', 'verdict', 'reasons'], failing.slice(0, 200).map(o =>
  [`<code>${esc(o.id)}</code>`, chip(o.verdict), esc((o.reasons || []).slice(0, 3).join(' | '))]));
rows('runs', ['run', 'feature', 'verdict', 'counts', 'seconds'], d.runs.slice().reverse().map(r =>
  [esc(r.name), esc(r.feature), chip(r.allow ? 'PASS' : 'FAIL', r.allow ? 'allow' : 'reject'),
   esc(Object.entries(r.counts).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(', ')),
   esc(r.seconds)]));
document.getElementById('actionsum').textContent =
  `${d.actions.total} tool calls checked, ${d.actions.denied} denied`;
const denials = d.actions.recent_denials.slice().reverse();
rows('denied', ['at', 'tool', 'reason', 'arguments'], denials.map(a =>
  [esc(a.at), esc(a.tool), esc(a.reasons.join('; ')), `<code>${esc(a.args)}</code>`]));
rows('events', ['at', 'event', 'feature', 'details'], d.events.slice().reverse().map(e => {
  const {at, event, feature, ...rest} = e;
  return [esc(at), esc(event), esc(feature), `<code>${esc(JSON.stringify(rest))}</code>`];
}));
</script></body></html>
"""


def write_board(ws: Workspace, output: Path | None = None) -> Path:
    data = board_data(ws)
    target = output or ws.state_dir / "board.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    (target.with_suffix(".json")).write_text(json.dumps(data, indent=1, sort_keys=True))
    payload = json.dumps(data, sort_keys=True).replace("</", "<\\/")
    page = PAGE.replace("__TITLE__", html.escape(data["map"])).replace("__DATA__", payload)
    target.write_text(page)
    return target
