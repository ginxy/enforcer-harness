/* Build the pinned upstream Hermes terminal, replacing its project submission path. */
import fs from "node:fs";
import path from "node:path";
import {createRequire} from "node:module";
import {fileURLToPath} from "node:url";
import {execFileSync} from "node:child_process";
const here=path.dirname(fileURLToPath(import.meta.url));
const upstream=path.resolve(process.argv[2] || path.join(process.env.LOCALAPPDATA,"hermes/hermes-agent"));
const root=path.join(upstream,"ui-tui");
const require=createRequire(path.join(root,"package.json"));
const pin="8fc0374447313e276f6b9a2764bfc750190c966a";
if(execFileSync("git",["-C",upstream,"rev-parse","HEAD"],{encoding:"utf8"}).trim()!==pin)throw Error("Expected Hermes revision "+pin);
function replace(s,old,next) {
  if(s.split(old).length!==2) throw Error("Hermes integration point changed: "+old);
  return s.replace(old,()=>next);
}
const plugin={name:"enforcer-session",setup(b) {
  b.onResolve({filter:/^ehar-project$/},()=>({path:path.join(here,"project.tsx")}));
  b.onResolve({filter:/^ehar-progress$/},()=>({path:path.resolve(here,"../../../src/eh/ui/project.js")}));
  b.onLoad({filter:/project\.tsx$/},args=>args.path===path.join(here,"project.tsx")?{contents:fs.readFileSync(args.path,"utf8"),loader:"tsx",resolveDir:root}:undefined);
  b.onResolve({filter:/^react-devtools-core$/},()=>({path:"devtools",namespace:"stub"}));
  b.onLoad({filter:/.*/,namespace:"stub"},()=>({contents:"export default {initialize(){},connectToDevTools(){}}"}));
  // The label left of the input names the project folder, not the internal Hermes profile.
  b.onLoad({filter:/[\\/]lib[\\/]prompt\.ts$/},args=>({contents:replace(fs.readFileSync(args.path,"utf8"),"  if (shellMode) {",
    "  if (process.env.EHAR_PROMPT_NAME) profileName = process.env.EHAR_PROMPT_NAME\n  if (shellMode) {"),loader:"ts"}));
  b.onLoad({filter:/[\\/]useCompletion\.ts$/},args=>{
    const source=replace(fs.readFileSync(args.path,"utf8"),"    const request = completionRequestForInput(input)",
      `    if (input.startsWith('/')) {
        const commands=['/help','/status','/ask','/setup','/gate','/steer','/execute','/worker','/orchestrator','/plan','/revise','/resolve','/test','/check','/stop','/history','/open','/new','/agents','/stream','/activity','/conversation','/allow','/memory','/remember','/forget','/laws','/mcp','/enforcer','/decision','/auto','/goal','/manual','/rounds','/gui','/accounts','/login','/quit']
        const usage={'/goal':'/goal [N] [REQUEST]','/auto':'/auto [REQUEST]','/steer':'/steer TEXT','/memory':'/memory [QUERY]','/remember':'/remember TEXT','/forget':'/forget ID','/revise':'/revise TEXT','/ask':'/ask TEXT','/test':'/test COMMAND','/check':'/check [COMMAND]','/open':'/open NUMBER','/login':'/login NAME','/worker':'/worker ID','/orchestrator':'/orchestrator ID'}
        const prefix=input.toLowerCase()
        setCompletions(commands.filter(cmd=>cmd.startsWith(prefix) && cmd!==prefix).map(text=>({text,display:usage[text]||text})))
        setCompIdx(0)
        setCompReplace(0)
        return
      }
      const request = completionRequestForInput(input)`);
    return {contents:source,loader:"ts"};
  });
  b.onLoad({filter:/[\\/]useSubmission\.ts$/},args=>{
    let s=fs.readFileSync(args.path,"utf8");
    s=replace(s,"  const lastEmptyAt =","  useEffect(() => connectProject(appendMessage), [appendMessage])\n  const lastEmptyAt =");
    s=replace(s,"      if (composerState.completions.length) {",`      if (value.trim()) {
        if (!composerState.inputBuf.length && value.startsWith('/')) {
          const prefix = value.toLowerCase()
          const focused = composerState.completions[composerState.compIdx]?.text
          if (composerState.compReplace === 0 && focused?.startsWith(prefix)) value = focused
          const command = value.trim().toLowerCase()
          if (['/ask', '/steer', '/revise'].includes(command)) {
            return composerActions.setInput(command + ' ')
          }
          if (command === '/quit' || command === '/exit') return dispatchSubmission(command)
        }
        const submitted = prepareSubmission([...composerState.inputBuf, value].join('\\n'), composerRefs.tokensRef.current)
        composerActions.pushHistory(submitted.text)
        composerActions.clearIn()
        void projectInput(submitted.text)
        return
      }
      if (composerState.completions.length) {`);
    return {contents:"import {connectProject,projectInput} from 'ehar-project';\n"+s,loader:"ts"};
  });
  b.onLoad({filter:/[\\/]appLayout\.tsx$/},args=>{
    let s=fs.readFileSync(args.path,"utf8");
    s=replace(s,"<Shell {...shellProps}>","<Shell {...shellProps}><ProjectBar />");
    s=replace(s,"nativeMode ? null : (\n              <Box flexDirection=\"column\" paddingTop={1}>","true ? null : (\n              <Box flexDirection=\"column\" paddingTop={1}>");
    s=replace(s,"if (ui.statusBar === 'off'","if (process.env.EHAR_URL || ui.statusBar === 'off'");
    return {contents:"import {ProjectBar} from 'ehar-project';\n"+s,loader:"tsx"};
  });
}};
const out=path.join(here,"dist");
fs.mkdirSync(out,{recursive:true});
await require("esbuild").build({absWorkingDir:root,entryPoints:["src/entry.tsx"],outfile:path.join(out,"entry.js"),
  platform:"node",format:"esm",target:"node20",bundle:true,jsx:"automatic",minify:true,legalComments:"eof",
  alias:{"@hermes/ink":path.join(root,"packages/hermes-ink/src/entry-exports.ts")},plugins:[plugin],
  banner:{js:"import {createRequire as __cr} from 'node:module';const require=__cr(import.meta.url);"}});
fs.cpSync(path.join(root,"dist/scripts"),path.join(out,"scripts"),{recursive:true});
fs.copyFileSync(path.join(upstream,"LICENSE"),path.join(here,"LICENSE-Hermes"));
fs.writeFileSync(path.join(here,"package.json"),'{"type":"module"}\n');
