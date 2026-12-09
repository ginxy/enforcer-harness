"""Bound run reader and local operator operations used by HTTP and CLI."""
import json
import math
import time
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from lih import enforcer
from lih.logic.board import feature_law_matrix
from lih.project import Project, digest, load_authority, read_json, safe_path
from lih.render import dashboard

from eh import consultant, memory, memdb, ticker, model_pass
from eh.drafts import Drafts, derive, fingerprint, items, recorded_input
from eh.mcp_entry import Entry, bound_readers, load_sealed
from eh.teeth import load_teeth, judge


@lru_cache(maxsize=17)
def feature_work(store, feature):
    work = derive(store.bundle(), feature)
    return {**work, "matrix": feature_law_matrix(work["obligations"])}


class Operator:
    def __init__(self, workspace, demo):
        self.runs = {}
        self.assets = {}
        self.authority = demo / "authority"
        for path in sorted(demo.glob("*/state/evidence/run-*/decision.json")):
            name = path.parents[3].name
            if name in self.runs:
                raise ValueError("Multiple decisions for " + name)
            self.runs[name] = path.parent
        if not self.runs:
            raise ValueError("No recorded decisions in " + str(demo))
        self.store = Drafts(workspace, demo / "authority")
        # Its own file: the keeper writes while an operator transaction may hold the draft store.
        self.keeper = memory.Keeper(workspace / "memory.sqlite3")

    def _startup(self):
        try:
            return self.keeper.startup(budget=2800)
        except memory.InjectError as exc:
            return {"lines": [], "omitted": 0, "error": str(exc)}

    def mirror(self):
        """Copy the standing notes into the memory node, so notes beyond the first five are still recalled."""
        try:
            return memdb.sync_notes(self.keeper.items())
        except Exception:  # The notes stay in their own store when the node is down.
            return {"synced": 0}

    def project_memory(self, project, args):
        """The Memory page and the terminal: look at, search, add to and remove from a project's memory."""
        action = args.get("action") or "view"
        if action == "add":
            kind, text = str(args.get("kind") or "lesson"), str(args.get("text") or "").strip()
            if kind not in ("instruction", "decision", "lesson", "state"):
                raise ValueError("Choose instruction, decision, lesson or state.")
            if not 3 <= len(text) <= 400 or "\n" in text:
                raise ValueError("A memory is one line of up to 400 characters.")
            return memdb.put(project, kind, text, who="operator", confidence=1.0, operator_confirmed=True)
        if action == "forget":
            return memdb.forget(project, str(args.get("id") or ""))
        if action == "start":
            import threading
            threading.Thread(target=lambda: memdb.boot(self.keeper.items()), daemon=True).start()
            return {"starting": True}
        state = memdb.status(project)
        query = str(args.get("q") or "").strip()
        show = lambda h: {k: h.get(k) for k in ("id", "kind", "title", "body", "who", "task", "result", "updated",
                                                 "created", "access_count", "operator_confirmed", "score", "index")}
        if not state["up"]:
            return {**state, "hits": [], "query": query}
        if query:
            hits, mode = memdb.search(project, query, 12)
            return {**state, "hits": [show(h) for h in hits], "query": query, "searched": mode}
        return {**state, "hits": [show(h) for h in memdb.recent(project, 40)], "query": ""}

    def remember(self, action, args):
        """Memory store operations. Only the operator surfaces reach them. The agent connector drafts."""
        if action == "memory-forget":
            removed = self.keeper.forget(str(args.get("id", "")))
            self.mirror()
            return removed
        if action == "memory-lifetime":
            return {"lifetimes": self.keeper.set_lifetime(args.get("speed"), args.get("seconds"))}
        text, chosen = args.get("text"), args.get("class")
        if chosen is not None:
            # The operator names the class. That is a human decision, not a model readout.
            if chosen not in memory.DECAY:
                raise ValueError("Choose instruction, decision, lesson or state.")
            decision, by = {"option": chosen, "acted": True}, "operator"
        else:
            options = [o["id"] for o in consultant.CATALOGS["memory"]]
            readout = model_pass.distribution(
                "A note is offered to the harness memory. instruction: a standing rule from the operator. "
                "decision: a choice already made. lesson: something learned from a failure. state: a fact true "
                "only for the next hours. drop: not worth keeping.\nNote: " + str(text)[:400], options)
            config = {k: float(args.get(k, d)) for k, d in (("prior", 0.0), ("margin", 0.0), ("threshold", 0.5))}
            if not all(math.isfinite(v) for v in config.values()) or not 0 <= config["threshold"] <= 1:
                raise ValueError("Enter finite settings and a confidence threshold between 0 and 1.")
            scoring = {**config, "threshold": math.log(config["threshold"]) if config["threshold"] else -math.inf}
            decision = consultant.consult({"catalog": "memory"},
                                          {k: math.log(p) for k, p in readout["probabilities"].items()}, scoring)
            decision.update(**readout)
            by = "decision model"
        admitted = self.keeper.admit(text, decision, admitted_by=by)
        self.mirror()
        return {**admitted, "decision": decision}

    def asset(self, path):
        sha = digest(path)
        key = fingerprint([str(path),sha])
        self.assets[key] = (path,sha)
        return "/evidence/" + key

    def read(self, name):
        root = self.runs[name]
        record, controller, inp = recorded_input(root)
        identity = {"run_id":controller["run_id"], **{k:record["context"][k] for k in ("authority_digest","candidate_digest")},
                    "evidence_time":record["created_at"]}
        for obs in record["observations"].values():
            for item in obs["artifacts"]:
                path = safe_path(root,item["path"])
                if digest(path) != item["sha256"]:
                    raise ValueError("Changed evidence: " + item["path"])
                item["href"] = self.asset(path)
        project, _ = load_authority(self.authority, identity["authority_digest"])
        if (inp["context"] != record["context"] or inp["contract"] != project.contract
                or inp["bindings"] != project.bindings):
            raise ValueError("Historical gate input does not match bound authority")
        controller["decision_href"] = self.asset(root / "decision.json")
        if controller["receipt"]:
            controller["receipt_href"] = self.asset(Path(controller["receipt"]))
        if controller["life"]:
            life = controller["life"]
            target = ticker.LIFE_NEXT.get(life["life_phase"])
            life["next_job"] = target
            life["guard"] = ("Existing evidence file required" if target == "READING" else
                             "Uncoupled · main is red" if life["main"] == "red" and target in ("MERGED","CLOSED")
                             else "Await advance" if target else "Terminal")
        return identity, controller, record, inp

    def report(self, name):
        identity, _, record, inp = self.read(name)
        root = self.runs[name]
        project = Project(root, root/"input.json", {"name":record["name"]}, inp["contract"], inp["bindings"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"report.html"
            dashboard(project, [record], path, self.asset)
            return path.read_bytes()

    def execute(self, name, action, args):
        if action in ("memory-admit", "memory-forget", "memory-lifetime"):
            return self.remember(action, args)
        identity, controller, record, inp = self.read(name)
        scope = fingerprint(identity)
        with self.store.transaction() as db:
            project, pin = self.store.snapshot(db)
            automatic = bool(db.execute("SELECT enabled FROM policy").fetchone()[0])
            if action == "policy":
                if type(args.get("enabled")) is not bool or args.get("base") != pin:
                    raise ValueError("Expected current pin and boolean policy")
                db.execute("UPDATE policy SET enabled=?", (args["enabled"],))
                return {"auto_seal": args["enabled"]}
            if action == "memory-draft":
                # An agent may offer a line. Nothing is stored until the operator admits it.
                text = args.get("text")
                if not isinstance(text, str) or not text.strip() or len(text.splitlines()) != 1 or len(text) > 400:
                    raise ValueError("A memory item is one line of up to 400 characters.")
                result = {"text": text.strip(), "stored": False, "proposed_by": args.get("proposed_by", "agent")}
                db.execute("INSERT INTO activity VALUES (?,?,?)", (scope, action, json.dumps(result)))
                return result
            if action in ("save", "propose"):
                draft = self.store.save(db, identity, args, proposed_by_agent=action == "propose")
                if action == "save" and automatic and consultant.auto_seal(draft)["sealed"]:
                    try:
                        self.store.review(db, draft["id"], pin, self.runs, approve=True)
                    except ValueError as exc:
                        return {**draft, "error": str(exc)}
                return draft
            drafts = [d for d in self.store.list(db) if d["identity"] == identity]
            if action in ("preview","approve","reopen"):
                saved = next((d for d in drafts if d["id"] == args["id"]), None)
                if saved is None:
                    raise ValueError("Draft unavailable for selected run")
                if action == "reopen":
                    return saved
                return self.store.review(db,args["id"],args["base"],self.runs, action=="approve",
                                         override=action=="approve" and args.get("override") is True)
            if action == "feature":
                return feature_work(self.store, args["key"])
            history = {}
            for kind, body in db.execute("SELECT kind,body FROM activity WHERE identity=? ORDER BY rowid",(scope,)):
                history.setdefault(kind,[]).append(json.loads(body))
            routes,pipelines = load_sealed()
            if action == "inspect":
                return dict(identity=identity, source="Historical report · LiH demo", controller=controller,
                            auto_seal=automatic, authority_path=str(project.root), names=list(self.runs), rules=record["rules"], observations=record["observations"],
                            bindings=inp["bindings"], allow=record["allow"], base=pin, map_pin=self.store.map_pin,
                            items=items(project, self.store.bundle()),
                            steps=[dict(phase=s,event=e,next=t,job=j) for (s,e),(t,j) in enforcer.TRANSITIONS.items()],
                            contract=inp["contract"]["name"],
                            programs={k:self.asset(self.authority / path) for k,path in {
                                "observer":"src/lih/observers.py","subject":"src/lih/engine.py",
                                "predicate":"policies/checks.rego"}.items()},
                            life=ticker.LIFE, teeth=[judge(r) for r in load_teeth()], routes=routes,pipelines=pipelines,
                            decay=memory.DECAY, handoff_fields=memory.HANDOFF_FIELDS, catalogs=consultant.CATALOGS,
                            memory_items=self.keeper.items(), memory_lifetimes=self.keeper.lifetimes(),
                            memory_startup=self._startup(),
                            activity=history, drafts=drafts, decisions=[row for row in db.execute("SELECT * FROM decisions") if any(d["id"] == row[0] for d in drafts)])
            if action == "memory":
                lines = args["lines"]
                packet = args["packet"]
                budget = int(args["budget"])
                if not isinstance(packet,dict) or not isinstance(lines,list) or not all(isinstance(x,str) for x in lines) or budget < 0:
                    raise ValueError("Expected text entries and a nonnegative character budget")
                try:
                    memory.inject(lines, budget=budget)
                    accepted, error = True, None
                except memory.InjectError as exc:
                    accepted,error = False,str(exc)
                result = dict(lines=lines, accepted=accepted,error=error,budget=budget,packet=packet,
                              handoff=memory.accept_handoff(packet, controller["life"]["life_phase"] if controller["life"] else "Unavailable"))
            elif action == "decision":
                catalog = args["catalog"]
                config = {k:float(args[k]) for k in ("prior","margin","threshold")}
                if not all(math.isfinite(v) for v in config.values()) or not 0 <= config["threshold"] <= 1:
                    raise ValueError("Enter finite settings and a confidence threshold between 0 and 1.")
                start = time.perf_counter()
                if args.get("cpu"):
                    situation = {"catalog": catalog}
                    question = args.get("situation") or f"The recorded run is {controller['phase']}. Select a {catalog} option."
                    if not isinstance(question, str) or len(question) > 1600:
                        raise ValueError("Describe the situation in up to 1600 characters.")
                    options = [o["id"] for o in consultant.CATALOGS[catalog]]
                    if not options:
                        raise ValueError("This catalog has no configured choices for this run.")
                    readout = model_pass.distribution(question, options)
                    scores = {k: math.log(p) for k,p in readout["probabilities"].items()}
                    scoring = {**config, "threshold": math.log(config["threshold"]) if config["threshold"] else -math.inf}
                    decision = consultant.consult(situation, scores, scoring)
                    decision.update(**readout, situation=question)
                else:
                    decision = consultant.consult({"catalog":catalog}, {}, config)
                result = dict(catalog=catalog, **config, result=decision,latency_s=time.perf_counter()-start)
            elif action == "mcp":
                entry = Entry(routes,pipelines,readers=bound_readers(project,self.runs[name].parents[2] / "candidate"))
                steps = args.get("steps",[])
                if args["tool"]=="request_chain":
                    entry.counts[tuple(steps)] = sum(x["request"].get("steps")==steps and x["request"]["tool"]=="request_chain" for x in history.get("mcp",[]))
                result = dict(request=args,response=entry.handle(args))
            else:
                raise ValueError("Unknown operator action")
            db.execute("INSERT INTO activity VALUES (?,?,?)",(scope,action,json.dumps(result,allow_nan=False)))
            return result
