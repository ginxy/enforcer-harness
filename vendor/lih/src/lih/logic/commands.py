"""v2 CLI: lih map | workspace | agent | hook | drive | board."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from lih.project import ROOT

V2 = {"map", "workspace", "agent", "hook", "drive", "board"}
DEFAULT_STATE = ROOT / "build/pilot/taskboard"


def register(commands) -> None:
    mapping = commands.add_parser(
        "map", help="v2: lint, show and derive obligations of a product map."
    )
    mapping.add_argument("action", choices=["check", "obligations", "show"])
    mapping.add_argument("map", type=Path)
    mapping.add_argument("--feature", help="Show the work scope as if this feature were next.")

    workspace = commands.add_parser("workspace", help="v2: create or inspect a governed workspace.")
    workspace.add_argument("action", choices=["init", "status", "reseal"])
    workspace.add_argument("--map", type=Path)
    workspace.add_argument("--candidate", type=Path)
    workspace.add_argument("--state", type=Path, default=DEFAULT_STATE)
    workspace.add_argument("--max-attempts", type=int, default=6)
    workspace.add_argument("--continuous", action="store_true")
    workspace.add_argument("--force", action="store_true")

    agent = commands.add_parser(
        "agent", help="v2: agent commands (used through ./lih in a candidate)."
    )
    agent.add_argument("--workspace", type=Path, required=True)
    agent.add_argument("action")
    agent.add_argument("rest", nargs=argparse.REMAINDER)

    hook = commands.add_parser("hook", help="v2: Copilot CLI hook handler (reads JSON on stdin).")
    hook.add_argument("event", choices=["pre-tool-use", "agent-stop", "session-start"])
    hook.add_argument("--workspace", type=Path, required=True)

    drive = commands.add_parser("drive", help="v2: build the map unattended with Copilot CLI.")
    drive.add_argument("--state", type=Path, default=DEFAULT_STATE)
    drive.add_argument("--copilot", default="copilot")
    drive.add_argument("--model")
    drive.add_argument("--sessions-per-feature", type=int, default=3)
    drive.add_argument("--session-timeout", type=int, default=3600)
    drive.add_argument("--max-features", type=int)

    board = commands.add_parser(
        "board", help="v2: render the workspace board (historical, never approval)."
    )
    board.add_argument("--state", type=Path, default=DEFAULT_STATE)
    board.add_argument("--output", type=Path)


def dispatch(args) -> int:
    if args.command == "hook":
        from lih.logic import hooks

        return hooks.main(args.event, args.workspace)
    if args.command == "agent":
        from lih.logic import agent
        from lih.logic.workspace import Workspace

        return agent.main(Workspace(args.workspace), args.action, args.rest)
    if args.command == "map":
        return map_command(args)
    if args.command == "workspace":
        return workspace_command(args)
    if args.command == "drive":
        from lih.logic.drive import drive
        from lih.logic.workspace import Workspace

        return drive(
            Workspace(args.state),
            copilot=args.copilot,
            model=args.model,
            sessions_per_feature=args.sessions_per_feature,
            session_timeout=args.session_timeout,
            max_features=args.max_features,
        )
    if args.command == "board":
        from lih.logic.board import write_board
        from lih.logic.workspace import Workspace

        ws = Workspace(args.state)
        output = args.output or ws.state_dir / "board.html"
        path = write_board(ws, output)
        print(f"Board (historical evidence, not approval): {path}")
        return 0
    raise AssertionError(args.command)


def map_command(args) -> int:
    from lih.logic import gate, model

    bundle = model.load_bundle(args.map)
    errors = model.lint(bundle)
    if errors:
        print("MAP REFUSED:")
        print("\n".join(f"  - {e}" for e in errors))
        return 1
    ids = [f["id"] for f in bundle.features]
    if args.action == "check":
        elements = model.elements(bundle, ids)
        kinds = Counter(e["kind"] for e in elements)
        print(f"Map {bundle.map['name']} lints: {len(ids)} features, {dict(kinds)}")
        return 0
    if args.action == "show":
        print(model.render_model(model.build_model(bundle, ids)))
        return 0
    if args.feature:
        position = ids.index(args.feature)
        accepted = ids[:position]
        baseline = {e["id"]: e["sig"] for e in model.elements(bundle, accepted)}
        ctx = gate.Context(bundle, ROOT / "logic/rego", accepted, args.feature, baseline)
    else:
        ctx = gate.Context(bundle, ROOT / "logic/rego", ids, None)
    work = gate.derive(ctx)
    laws = Counter(o["law"] for o in work["obligations"])
    print(
        f"{len(work['obligations'])} obligations from {len(laws)} laws"
        f" over {len(ctx.active)} features"
    )
    for law, n in sorted(laws.items()):
        print(f"  {law:<18} {n}")
    print(
        f"required tests: {len(work['required_tests'])},"
        f" isolation tests: {len(work['isolation_tests'])}"
    )
    if args.feature:
        print(f"scope of {args.feature}: {', '.join(work['scope_features'])}")
        print(f"new obligations: {len(work['new_obligations'])}")
    missing = {k: v for k, v in work["missing"].items() if v}
    if missing:
        print("UNSATISFIABLE requirements:", json.dumps(missing, indent=1))
        return 1
    return 0


def workspace_command(args) -> int:
    from lih.logic import agent, authority
    from lih.logic.workspace import Workspace
    from lih.project import write_json

    if args.action == "init":
        if not args.map or not args.candidate:
            print("workspace init needs --map and --candidate")
            return 2
        ws = Workspace.init(
            args.map,
            args.candidate,
            args.state,
            max_attempts=args.max_attempts,
            continuous=args.continuous,
            force=args.force,
        )
        print(
            f"Workspace {ws.state_dir}\nCandidate {ws.candidate}\nAuthority pin {ws.config['pin']}"
        )
        print(f"Start: cd {ws.candidate} && ./lih next   (or: lih drive --state {ws.state_dir})")
        return 0
    if args.action == "reseal":
        config_path = args.state / "workspace.json"
        from lih.project import read_json

        config = read_json(config_path)
        source = args.map or Path(config["map"])
        pin = authority.seal(source, args.state / "authority")
        config["pin"] = pin
        write_json(config_path, config)
        ws = Workspace(args.state)
        active = ws.state()["active"]
        ws.write_kernel([*ws.accepted(), *([active] if active else [])])
        if active is None:
            from lih.logic.workspace import git

            git(ws.candidate, "add", "-A")
            git(ws.candidate, "commit", "-q", "--allow-empty", "-m", f"lih: reseal {pin[:12]}")
        print(f"Resealed authority from {source}: {pin}")
        print("A reseal is a human approval act; it changes what every future gate enforces.")
        return 0
    print(agent.status(Workspace(args.state)))
    return 0
