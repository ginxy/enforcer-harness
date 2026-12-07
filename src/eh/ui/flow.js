"use strict";

// Parents are the actual inputs to each stage. The same renderer lays out sealed rule graphs.
function drawFlow(host, nodes, title) {
    const signature=JSON.stringify(nodes);
    if(host.dataset.flow===signature)return;
    host.dataset.flow=signature;
    if(!nodes.length){host.replaceChildren(el("p","Rule dependencies appear when a verification proposal is prepared or an authority is attached."));return;}
    const byId=new Map(nodes.map(n=>[n.id,n])), levels=new Map();
    function depth(n){
        if(!levels.has(n.id))levels.set(n.id,1+Math.max(-1,...n.parents.filter(p=>byId.has(p)).map(p=>depth(byId.get(p)))));
        return levels.get(n.id);
    }
    const rows=[];
    for(const n of nodes)(rows[depth(n)] ||= []).push(n);
    const width=Math.max(300,Math.max(...rows.map(r=>r.length))*175);
    const height=rows.length*84, points=new Map();
    rows.forEach((r,i)=>r.forEach((n,k)=>points.set(n.id,{x:width*(k+.5)/r.length,y:8+i*84})));
    const ns="http://www.w3.org/2000/svg";
    function svgEl(tag,attrs){
        const item=document.createElementNS(ns,tag);
        for(const [key,val] of Object.entries(attrs))item.setAttribute(key,val);
        return item;
    }
    const svg=svgEl("svg",{viewBox:"0 0 "+width+" "+height,role:"group","aria-label":title});
    svg.style.maxWidth=width+"px";
    svg.style.minWidth=Math.min(width,260)+"px";
    const links=[], buttons=new Map(), inspector=el("div",null,"flow-inspector");
    for(const n of nodes){
        const end=points.get(n.id);
        for(const parent of n.parents){
            const start=points.get(parent);
            if(!start)continue;
            const y=start.y+52,mid=(y+end.y)/2;
            const path=svgEl("path",{d:"M "+start.x+" "+y+" C "+start.x+" "+mid+" "+end.x+" "+mid+" "+end.x+" "+(end.y-3),"class":"flow-edge"});
            const arrow=svgEl("path",{d:"M "+(end.x-3)+" "+(end.y-6)+" l 3 4 3 -4","class":"flow-edge"});
            svg.append(path,arrow);links.push({target:n.id,source:parent,path,arrow});
        }
    }
    function inspect(n){
        host.dataset.node=n.id;
        for(const [id,b] of buttons)b.setAttribute("aria-pressed",String(id===n.id));
        for(const edge of links)for(const item of [edge.path,edge.arrow])item.classList.toggle("selected",edge.target===n.id || edge.source===n.id);
        inspector.replaceChildren(el("strong",n.title+" · "+n.status),el("p",n.detail));
        if(n.parents.length)inspector.append(el("small","Requires "+n.parents.map(id=>byId.get(id)?.title || id).join(" + ")));
    }
    for(const n of nodes){
        const point=points.get(n.id), box=svgEl("foreignObject",{x:point.x-81,y:point.y,width:162,height:52});
        const button=el("button",null,"flow-node "+n.tone);
        button.type="button";button.title=n.title+" · "+n.detail;
        button.append(el("strong",n.title),el("span",n.status));
        button.onclick=()=>inspect(n);
        box.append(button);svg.append(box);buttons.set(n.id,button);
    }
    host.replaceChildren(add(el("div",null,"flow-viewport"),svg),inspector);
    inspect(byId.get(host.dataset.node) || nodes.find(n=>n.tone==="blocked") || nodes.find(n=>n.tone==="active") || nodes[0]);
}

function workflowNodes(j) {
    const nodes=[];
    function node(id,title,status,detail,parents=[],tone="pending"){nodes.push({id,title,status,detail,parents,tone});}
    node("task","1 · Your request",j?"Received":"Waiting for you",j?.task || "Describe what you want in the message box.",[],j?"done":"active");
    node("plan","2 · Plan",j?.phase==="Plan needs input"?"Needs your answer":j?.phase==="Planning"?"Being written":j?.spec?"Written":"Not yet",
        (j?.phase==="Plan needs input" && j.blocker) || j?.spec?.files?.join(", ") || "The planner proposes the steps and the files that may change.",["task"],j?.phase==="Plan needs input"?"blocked":j?.phase==="Planning"?"active":j?.spec?"done":"pending");
    if(j?.phase==="Discussing")node("discussion","Planner is answering","Running",projectProgress(j).next,[j.spec?"plan":"task"],"active");
    if(["Failed","Interrupted","Stopped"].includes(j?.phase))node("turn","Last step did not finish",j.phase,plainError(j.error) || "Look at the conversation, then say what should happen next.",[j.approval?"worker":j.spec?"plan":"task"],"blocked");
    const pinned=!!(j?.authority || j?.gate_required || j?.spec?.requires_gate);
    if(pinned)node("pin","Sealed rules",j.authority?"Attached":j.gate_draft?"Waiting for your review":"Missing",
        j.authority || (j.gate_draft?"Review the prepared rules and attach them.":"The checks the result must pass. Let the planner prepare them."),["plan"],j.authority?"done":"blocked");
    node("approval",j?.mode?"3 · Approval":"3 · Your approval",j?.approval?(j.approval.approved_by?"Given by the harness":"Given"):j?.mode?"Automatic":j?.phase==="Plan ready" && j.spec && !gateMissing(j)?"Waiting for you":"Not yet",j?.mode?"In this mode the harness approves the plan itself. The approval is recorded like yours.":"Nothing is changed before you approve the plan.",pinned?["plan","pin"]:["plan"],j?.approval?"done":j?.phase==="Plan ready" && !gateMissing(j)?"active":"pending");
    const blocked=j?.blocker && ["Worker blocked","Check failed"].includes(j.phase);
    node("worker","4 · Build",blocked?"Stopped":j?.phase==="Executing"?"Running":j?.answer?"Finished":"Not yet",
        blocked?j.blocker:j?.worker?"Builder · "+j.worker:"The builder changes only the files of the approved plan.",["approval"],blocked?"blocked":j?.phase==="Executing"?"active":j?.answer?"done":"pending");
    let previous="worker";
    if(j?.check_cmd){
        const passed=j.phase==="Check passed" || j.phase==="Reviewing" || j.gate;
        node("check","5 · Check",j.phase==="Worker blocked"?"Skipped":j.phase==="Checking"?"Running":j.phase==="Check failed"?"Failed":passed?"Passed":"Not yet",
            j.check_cmd,["worker"],j.phase==="Checking"?"active":j.phase==="Check failed"?"blocked":passed?"done":"pending");
        previous="check";
    }
    if(pinned){
        node("gate","6 · Rule verification",j.gate?(j.gate.phase==="DONE"?"Passed":"Failed"):(j.phase==="Reviewing"?"Running":"Not yet"),
            "The result is verified against the sealed rules.",[previous,"pin"],j.phase==="Reviewing"?"active":j.gate?j.gate.phase==="DONE"?"done":"blocked":"pending");
        node("receipt","Done",j.gate?.receipt?"Receipt issued":"Not yet","A receipt records that this exact result passed.",["gate"],j.gate?.receipt?"done":"pending");
    }
    return nodes;
}
