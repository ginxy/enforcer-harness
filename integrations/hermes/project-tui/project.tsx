import React, {useEffect, useState} from "react";
import {Box, Text} from "@hermes/ink";
import {projectProgress, projectGate, projectSetup, projectStages, projectStreams, projectLabel, projectAuto, projectRounds, MODE_NAMES, projectBusy as busy} from "ehar-progress";

const origin = process.env.EHAR_URL.replace(/\/$/, "");
const evidence = process.env.EHAR_EVIDENCE_RUN || "intact";
let state, selected = process.env.EHAR_OPEN_TASK || "", planner = "", worker = "", test = "", picking = true, fresh = false;
let runMode = "", runAttempts = 8, goalCheck = "";
let error = "", revision = 0, messageCount = 0, eventSeq = 0, displayed = "", submitting = false, observedPlan="", requireGate=false;
const listeners = new Set();
let append = () => {};
let pollNumber = 0, appliedPoll = 0, follow = "";
const followed = new Set();
function changed() { for (const listener of listeners) listener(); }
function say(text, role="system") {
  const body=String(text);
  append(role==="system" && body.includes("\n") ? {role,kind:"slash",text:body} : {role,text:body});
}
function job() { return fresh ? null : state?.job; }
function model(key) { return [...(state?.lanes||[]),...(state?.workers||[])].find(x=>x.id===key)?.model || key; }
async function api(route, body) {
  const response = await fetch(origin+route,body ? {method:"POST",headers:{"Content-Type":"application/json",Origin:origin},body:JSON.stringify(body)} : {});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || response.statusText);
  return result;
}
async function poll() {
  const version = revision, number = ++pollNumber;
  const next = await api("/project"+(selected ? "?id="+encodeURIComponent(selected) : ""));
  if(version!==revision || number < appliedPoll) return;
  appliedPoll=number;
  const appeared=next.job && (!state || !state.history.some(item=>item.id===next.job.id));
  state=next; error="";
  // A task started from the browser or another client is followed once, while the open task is idle.
  const running=next.history.find(item=>busy(item.phase));
  if(running && running.id!==selected && !busy(next.job?.phase) && !followed.has(running.id)) {
    followed.add(running.id); selected=running.id; follow=running.id; fresh=false; revision++;
    return poll();
  }
  if(next.job && ((picking && selected===next.job.id) || follow===next.job.id || (!selected && (busy(next.job.phase) || appeared)))) {
    follow=""; followed.add(next.job.id);
    selected=next.job.id; fresh=false; usePlanner(next.job.lane);
    worker=next.job.worker || worker;
    say("Following project task · "+next.job.task.slice(0,100));
  }
  const current=job();
  if(!picking && current) {
    planner=current.lane;
    if(current.plan && observedPlan!==current.plan) {observedPlan=current.plan;test=current.check_cmd || "";}
    if(displayed!==current.id) {
      displayed=current.id; messageCount=current.messages.at(-4)?.seq || 0;
      eventSeq=current.events.at(-7)?.seq || 0;
      if(!current.messages.length) {say(current.task,"user"); if(current.plan) say(current.plan,"assistant");}
    }
    // Messages are followed by their number: a long run only carries its newest rounds.
    for(const m of current.messages.filter(m=>m.seq>messageCount)) {
      say(m.role==="You"?m.text:m.role+(m.round?" · round "+m.round:"")+"\n"+m.text,m.role==="You"?"user":"assistant");
      messageCount=m.seq;
    }
    for(const e of current.events.filter(e=>e.seq>eventSeq)) {
      if(!e.message.startsWith("Assistant · {")) say(new Date(e.stamp*1000).toLocaleTimeString()+"  "+e.message);
      eventSeq=e.seq;
    }
  }
  changed();
}
export function connectProject(writer) {
  append=writer;
  let mounted=true;
  async function loop() {
    try {await poll();} catch(e){error=e.message;changed();}
    if(mounted) timer=setTimeout(loop,busy(job()?.phase) || job()?.reply_pending ? 300 : 1000);
  }
  let timer;
  loop();
  return ()=>{mounted=false;clearTimeout(timer);append=()=>{};};
}
async function send(action,extra={}) {
  const current=job();
  changed();
  const result=await api("/project",{action,id:current?.id,revision:current?.revision,lane:planner,...extra});
  selected=result.id; fresh=false; revision++;
  await poll();
}
function usePlanner(key) {
  planner=key; worker=key==="neon"?"neon-worker":key; picking=false;
  changed();
}
const help=[
  "Type what you want done. The planner reads the project and proposes a plan. Nothing changes until you approve.",
  "",
  "When a plan is ready",
  "  yes            Approve the plan and start the builder (same as /approve).",
  "  any other text Ask a question or say what to change. /revise TEXT asks for a new plan.",
  "  /plan          Read the plan again. /builder ID chooses who builds. /test COMMAND sets the check command.",
  "",
  "While work runs",
  "  any text       Ask about progress. The work continues.",
  "  /steer TEXT    Interrupt and replan. /stop stops the turn.",
  "  /status        What is happening now and what is needed from you.",
  "",
  "Afterwards",
  "  /check COMMAND Run or repeat the check. /resolve asks the planner to investigate a problem.",
  "  /allow         Permit the program the builder asked to start and continue the build.",
  "  /activity      What the agent did, including refused and undone actions. /conversation shows the messages.",
  "",
  "Running without you",
  "  /auto [REQUEST]    One pass without approvals: plan, sealed rules if required, build, check.",
  "  /goal [N] [REQUEST]  Repeat with the failure evidence until the check passes, at most N build attempts (default 8).",
  "                 With REQUEST a new task starts at once. Example: /goal 10 add a second scene in the same style",
  "                 Without REQUEST the mode applies to the open task or to the next thing you type.",
  "                 The planner names the check. Your own check: /goal 5 --check python -m pytest -q",
  "  /manual        Return to approving each step.",
  "  /rounds        One line per round: what started it and what it reached.",
  "",
  "Tasks and accounts",
  "  /history, /open NUMBER, /new      Earlier tasks in this folder.",
  "  /planner ID                       Hand the task to another planner.",
  "  /accounts                         Which model programs are installed and signed in. /login NAME signs in.",
  "  /gui                              Open the browser view of this same task. /quit leaves.",
  "",
  "Sealed rules (optional)  /gate require · /gate prepare · /gate review · /gate attach",
  "Project memory           /memory [QUERY] · /remember TEXT · /forget ID",
  "Under the hood           /setup · /mcp · /laws · /enforcer · /decision"
].join("\n");
export async function projectInput(raw) {
  if(submitting) return say("Submitting the previous action. Please retry in a moment.");
  submitting=true;
  try {
    if(!state) await poll();
    const text=raw.trim(); if(!text) return;
    const [first,...words]=text.split(/\s+/);
    const arg=text.slice(first.length).trim(), cmd=first.toLowerCase();
    const current=job(), available=state.lanes.filter(x=>x.installed);
    if(cmd==="/conversation") return say(current?.messages.map(m=>m.role+"\n"+m.text).join("\n\n") || "No messages yet.");
    if(cmd==="/activity") return say(current?.events.map(e=>new Date(e.stamp*1000).toLocaleTimeString()+"  "+e.message).join("\n") || "No recorded activity.");
    if(cmd==="/setup") return say([state.project,state.workspace,current?.task_file,...projectSetup(current,state).map(([name,value])=>name+" · "+value)].filter(Boolean).join("\n"));
    if(cmd==="/gate") {
      if(!arg) return say(projectGate(current)+"\n/gate prepare to generate verification, /gate review to inspect, /gate attach to bind, or /gate DIGEST FOLDER to use an existing authority.");
      if(arg==="prepare") return await send("prepare_gate");
      if(arg==="review") return say(current?.gate_draft ? JSON.stringify(current.gate_draft,null,2) : "No prepared gate. Use /gate prepare after planning.");
      if(arg==="attach" && current?.gate_draft) return await send("bind_gate",{pin:current.gate_draft.pin,authority:current.gate_draft.authority});
      if(arg==="require" && !current) {requireGate=true;return say("A sealed gate is required before this task can start a worker.");}
      if(arg==="require" && current) return await send("require_gate");
      const binding=arg.match(/^([0-9a-f]{64})\s+(.+)$/i);
      if(!binding || !current) throw Error("Use /gate DIGEST FOLDER on a saved task. Use the independently approved manifest digest.");
      return await send("bind_gate",{pin:binding[1],authority:binding[2].replace(/^"|"$/g,"")});
    }
    if(cmd==="/status") {
      const p=projectProgress(current);
      return say([state.project,current?.phase,p.live,p.operation,projectGate(current),current?.blocker,current?.error,p.next].filter(Boolean).join("\n"));
    }
    if(cmd==="/stream") return say(projectStreams(current).map(([label,value])=>label+" · live\n"+value).join("\n\n") || "Waiting for public reply text.");
    if(cmd==="/agents") return say(["Orchestrator · "+(model(planner)||"Choose a model"),"Worker · "+(model(current?.worker || worker)||"Unassigned"),
      ...(current?.agents || []).map(a=>"Agent "+a.agent.slice(0,6)+" · "+a.status+" · "+a.lane+" · "+a.task+" · "+(a.files.join(", ") || "read-only")+(a.pid?" · PID "+a.pid:"")),
      ...(current?.worker_starts || []).map((e,i)=> "Worker start "+(i+1)+" · "+new Date(e.stamp*1000).toLocaleString()+" · "+e.message),
      ...(current?.events || []).filter(e=>/PID |exited with code|Hermes agent turn/.test(e.message)).map(e=>e.message)].join("\n"));
    if(cmd==="/help") return say(help);
    if(cmd==="/auto" || cmd==="/goal" || cmd==="/manual") {
      const parts=arg.match(/^(\d+)?\s*([\s\S]*)$/);
      const mode=cmd==="/manual" || arg==="off"?"":cmd.slice(1);
      const rest=mode && arg!=="off"?(parts?.[2] || "").trim():"";
      // Text after the number is the request. A check command of your own goes after --check.
      const own=rest.match(/^--check\s+([\s\S]+)$/);
      const request=own?"":rest;
      runMode=mode; runAttempts=Number(parts?.[1]) || runAttempts; goalCheck=own?own[1].trim():"";
      if(request) {
        // A request starts a new task in this mode. An earlier task stays in /history.
        say((mode==="goal"?"Goal mode · at most "+runAttempts+" build attempts":"Automatic mode · one pass")+" · starting a new task with your request");
        return await send("plan",{task:request,require_gate:requireGate,mode,max_rounds:runAttempts,worker,goal_check:""});
      }
      if(current) await send("mode",{mode,max_rounds:runAttempts,worker,goal_check:goalCheck});
      changed();
      if(mode && current && ["Check passed","Gate DONE"].includes(current.phase))
        return say("This task is already finished, so nothing starts now. Type "+cmd+(mode==="goal"?" "+runAttempts:"")+" followed by your request to start a new run, for example: "+cmd+(mode==="goal"?" "+runAttempts:"")+" add a second scene in the same style");
      return say((mode==="goal"?"Goal mode · the harness repeats plan, build and check until the check passes · at most "+runAttempts+" build attempts"+(goalCheck?" · measured by: "+goalCheck:""):
        mode==="auto"?"Automatic mode · one pass, the harness approves the plan and runs the check":"Step by step · you approve each step")+(current?"":" · applies to your next task"));
    }
    if(cmd==="/rounds") return say(projectRounds(current).map(r=>"Round "+r.round+" · "+r.label+" · "+r.took+(r.cause?" · started by: "+r.cause:"")+(r.detail?"\n    "+r.detail:"")).join("\n") || "No rounds recorded yet.");
    if(cmd==="/accounts") {
      const result=await api("/accounts?fresh=1");
      return say(result.providers.map(p=>p.id+" · "+p.name+" · "+(!p.installed?"not installed":p.signed_in===true?"signed in":p.signed_in===false?"NOT signed in · /login "+p.id:"installed")+(p.detail?" · "+p.detail:"")).join("\n"));
    }
    if(cmd==="/login") {
      if(!arg) return say("Use /login agy, /login grok, /login codex or /login claude.");
      const started=await api("/login",{provider:arg});
      return say("A window opened running “"+started.started+"”. Finish the sign-in in your browser, then type /accounts.");
    }
    const canApprove=current?.spec && (current.phase==="Plan ready" || (current.phase==="Check failed" && current.approval)) && !((current.gate_required || current.spec.requires_gate) && !current.authority);
    if(cmd==="/approve" || (canApprove && /^(y|yes|approve|go)$/i.test(text))) {
      if(!canApprove) throw Error("There is no plan waiting for approval. /status shows what is needed.");
      return await send("execute",{worker,check:test});
    }
    if(cmd==="/allow") {
      if(current?.phase!=="Worker blocked" || !current?.auto?.asked_programs?.length) throw Error("No program is waiting for your permission.");
      return await send("execute",{worker:current.worker || worker,check:current.check_cmd,allow:true});
    }
    if(cmd==="/history") return say(state.history.map((r,i)=>(i+1)+". "+r.phase+" · "+r.task.replace(/\s+/g," ").slice(0,90)).join("\n") || "No saved tasks in this directory.");
    if(cmd==="/open" || (picking && cmd==="resume")) {
      const item=state.history[Number(arg || 1)-1];
      if(!item) throw Error("Choose a task number from /history.");
      // A task the operator leaves on purpose is not followed back.
      for(const other of state.history) if(busy(other.phase)) followed.add(other.id);
      selected=item.id;fresh=false;revision++; await poll();
      usePlanner(job().lane);worker=job().worker || worker;test=job().check_cmd;await poll();return;
    }
    if(cmd==="/new") {for(const other of state.history) if(busy(other.phase)) followed.add(other.id);fresh=true;selected="";picking=true;test="";requireGate=false;revision++;displayed="";changed();return;}
    if(picking) {
      const lane=available.find(x=>x.id===cmd) || available[Number(cmd)-1];
      if(!lane) throw Error("Type the number of a planner, or resume to reopen your last task.");
      fresh=true;usePlanner(lane.id);say(lane.name+" is your planner. Describe what you want done.");return;
    }
    if(cmd==="/steer" || (busy(current?.phase) && cmd==="/revise"))
      return await send(busy(current?.phase)?"steer":"revise",{note:arg});
    if(cmd==="/ask" || (busy(current?.phase) && !first.startsWith("/")))
      return await send("ask",{note:cmd==="/ask"?arg:text});
    if(cmd==="/resolve") return await send("resolve");
    if(!first.startsWith("/")) return await send(current?(current.phase==="Plan needs input" || (!current.spec && ["Stopped","Failed","Interrupted"].includes(current.phase))?"revise":"discuss"):"plan",current?{note:text}:{task:text,require_gate:requireGate,mode:runMode,max_rounds:runAttempts,worker,goal_check:goalCheck});
    if(cmd==="/execute" || cmd==="/run") return await send("execute",{worker,check:test});
    if(cmd==="/stop") return await send("stop");
    if(cmd==="/revise") return await send("revise",{note:arg});
    if(cmd==="/plan") return say(current?.plan ? [
      projectGate(current), current.approval?"Worker approval recorded · "+current.approval.worker:"Worker approval pending",
      "Plan as proposed",current.plan,"Current check · "+(test || "None")].join("\n") : "No plan yet. Enter a task.");
    if(cmd==="/planner" || cmd==="/orchestrator" || cmd==="/model") {
      if(!arg) return say(available.map(x=>x.id+" · "+x.model).join("\n")+"\nUse /orchestrator ID to switch.");
      if(!available.some(x=>x.id===arg)) throw Error("Choose an installed orchestrator from /orchestrator.");
      if(current) await send("switch",{lane:arg});
      else usePlanner(arg);
      changed();return say("Project orchestrator · "+model(arg));
    }
    if(cmd==="/test") {test=arg;changed();return say(test?"After the build the harness runs: "+test:"Check command cleared.");}
    if(cmd==="/check") {if(arg)test=arg;return await send("check",{check:test});}
    if(cmd==="/builder" || cmd==="/worker") {
      if(!arg) return say(state.workers.filter(x=>x.installed).map(x=>x.id+" · "+x.model).join("\n"));
      if(!state.workers.some(x=>x.installed && x.id===arg)) throw Error("Use /worker to list installed worker IDs.");
      worker=arg;changed();return say("Implementation worker · "+model(worker));
    }
    if(cmd==="/gui" || cmd==="/cockpit" || cmd==="/browser") {
      let opened=false;
      try {opened=(await api("/browser",{})).opened;} catch(e) {}
      return say((opened?"Opened the browser view · ":"Open this address in your browser · ")+origin+"/");
    }
    if(cmd==="/enforcer") return say([projectGate(current),current?.authority,
      current?.gate && JSON.stringify(current.gate,null,2),
      current && !current.authority && "Use /gate prepare, /gate review and /gate attach, or attach an existing authority with /gate DIGEST FOLDER.",
      projectProgress(current).next].filter(Boolean).join("\n"));
    if(cmd==="/remember") {
      if(!arg) return say("Use /remember TEXT, one line. It is stored as a lesson for this project and recalled when it matches a task.");
      const stored=await api("/memory",{action:"add",kind:"lesson",text:arg});
      return say(stored.stored?"Remembered for this project.":"The memory node does not answer. The line waits and is stored when the node is up.");
    }
    if(cmd==="/forget") {
      if(!arg) return say("Use /forget ID. /memory lists the ids.");
      return say((await api("/memory",{action:"forget",id:arg})).removed?"Forgotten.":"No memory has this id.");
    }
    if(cmd==="/memory") {
      const m=await api("/memory?q="+encodeURIComponent(arg));
      const head="Project memory · "+(m.up?(m.mode==="hybrid-rrf"?"on · keyword and meaning search (RRF)":"on · keyword search only"):m.installed?"node is starting or down · turns run without recalled lines":"OpenSearch is not installed")+
        (m.up?" · "+Object.values(m.counts).reduce((a,b)=>a+b,0)+" stored":"")+(m.waiting?" · "+m.waiting+" waiting to be stored":"");
      const rows=m.hits.map(h=>"  "+h.id+" · ["+h.kind+(h.result?" "+h.result:"")+"] "+String(h.title).replace(/\s+/g," ").slice(0,150));
      const notes=current?.spec?.memory?.length?"\nNotes in the current plan:\n"+current.spec.memory.map(x=>"  - "+x).join("\n"):"";
      return say(head+"\n"+(rows.length?(arg?"Best matches for “"+arg+"”:":"Newest first:")+"\n"+rows.join("\n"):arg?"Nothing matches.":"Nothing is stored yet. The harness stores a record of every task, and /remember TEXT adds a line of yours.")+notes+"\n/memory QUERY searches · /remember TEXT adds · /forget ID removes");
    }
    if(current && ["/laws","/enforcer","/decision"].includes(cmd)) {
      const value={"/memory":current.spec?.memory,"/laws":current.spec?.obligations,
        "/enforcer":current.gate || {phase:current.phase, authority:current.authority || "Project checks only", check:current.check_cmd},
        "/decision":current.recovery}[cmd];
      return say("Current project · "+cmd.slice(1)+"\n"+(value?JSON.stringify(value,null,2):"No result recorded yet."));
    }
    if(["/memory","/mcp","/laws","/enforcer","/decision"].includes(cmd)) {
      const d=await api("/api?run="+encodeURIComponent(evidence));
      const info={"/memory":d.activity.memory?.at(-1) || "No startup text saved for this evidence run.",
        "/mcp":Object.keys(d.routes),"/laws":d.rules.map(r=>r.id+" · "+r.statement),
        "/enforcer":{phase:d.controller.phase, jobs:d.controller.jobs},
        "/decision":d.activity.decision?.at(-1) || "No consultant measurement recorded."};
      return say("Evidence workspace · "+evidence+"\n"+JSON.stringify(info[cmd],null,2));
    }
    throw Error("Unknown command. Type /help.");
  } catch(e) {say(e.message);}
  finally {submitting=false;changed();}
}
export function ProjectBar() {
  const [,render]=useState(0);
  useEffect(()=>{const listener=()=>render(x=>x+1);listeners.add(listener);return ()=>listeners.delete(listener);},[]);
  const j=job(), progress=projectProgress(j), active=progress.active, auto=projectAuto(j);
  return <Box flexDirection="column" paddingX={1} flexShrink={0} borderStyle="round" borderColor="cyan">
    <Text bold color="cyan">Enforcer Harness</Text>
    <Text>Project  {state?.project || "Connecting to the project controller…"}</Text>
    <Text>Browser  {origin}/ · type /gui to open it</Text>
    {error && <Text color="red">{error}</Text>}
    {picking ? <>
      <Text bold>Choose your planner, the model that plans and answers you</Text>
      {state?.lanes.filter(x=>x.installed).map((x,i)=><Text key={x.id}>{i+1}  {x.name} · {x.model}</Text>)}
      {state && !state.lanes.some(x=>x.installed) && <Text color="red">Install and sign in to agy, grok, claude or codex, then restart ehar.</Text>}
      <Text color="yellow">Type a number and press Enter.{state?.history.length ? " Type resume for your last task, or /history." : ""}</Text>
    </> : <>
      {j && <Text>{projectStages(j).map(([label,s])=><Text key={label} bold={s==="active"} color={s==="active"?"cyan":s==="blocked"?"red":s==="done"?"green":"gray"}>{s==="done"?"✓":s==="active"?"▶":s==="blocked"?"×":"○"} {label}  </Text>)}</Text>}
      <Text>Planner  {model(planner)}   Builder  {model(j?.phase==="Executing"?j.worker:worker)}</Text>
      {auto.on ? <Text bold color={auto.halted?"red":auto.reached?"green":"magenta"}>{auto.label}{auto.halted?" · stopped · needs you":auto.reached?" · finished":" · runs by itself"}{j.round>1?" · round "+j.round:""}</Text>
        : <Text color="gray">{j ? "Step by step · you approve each step" : MODE_NAMES[runMode]+" mode for your next task"} · /goal N REQUEST or /auto REQUEST to run without you</Text>}
      {auto.halted && <Text color="red" wrap="truncate-end">{auto.halted}</Text>}
      <Text bold color={progress.stale?"red":active?"cyan":"yellow"}>{submitting?"Submitting… · ":""}{j ? projectLabel(j.phase) : "What do you want done?"}{active?" · "+progress.live:""}</Text>
      {active && <Text>{progress.operation || j.events.at(-1)?.message}</Text>}
      {projectStreams(j).map(([label,value])=><Box key={label} flexDirection="column" borderStyle="single" borderColor="gray" paddingX={1}>
        <Text bold color="cyan">{label}</Text>
        <Text>{value.split("\n").slice(-14).join("\n").slice(-1800)}</Text>
      </Box>)}
      {j?.agents?.some(a=>a.status==="Running") && <Text>{j.agents.filter(a=>a.status==="Running").length} delegated agents running · /agents for assignments</Text>}
      {j?.reply_pending && <Text color="cyan">The planner is answering your message</Text>}
      {j && <Text>{projectGate(j)}</Text>}
      {progress.failure && <Text color="red">{progress.failure}</Text>}
      {j?.blocker && <Text color="yellow" wrap="truncate-end">{j.blocker}</Text>}
      <Text>{progress.next}</Text>
      <Text color="yellow">{auto.on && !auto.halted && !auto.reached && !active?"The harness takes the next step by itself · /manual to approve each step yourself":active?"Type to ask while it works · /steer to interrupt · /stop":j?.phase==="Plan needs input"?"Type your answer":j?.auto?.asked_programs?.length && j?.phase==="Worker blocked"?"/allow to permit "+j.auto.asked_programs.join(", ")+" and continue · or say what to change":j?.blocker?"/resolve to investigate · /status for details":j?.phase==="Check failed" && j.approval?"yes to let the builder retry · /check to rerun the check · or say what to change":j?.phase==="Plan ready" && j.spec?((j.gate_required || j.spec.requires_gate) && !j.authority?"/gate to set up the sealed rules":"yes to approve and start the builder · or say what to change"):j?"Type a message · /new for another task · /help":"/help"}</Text>
    </>}
  </Box>;
}
