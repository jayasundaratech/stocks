/**
 * Cloudflare Cron -> GitHub Actions workflow_dispatch fallback.
 * No model keys or live brokerage permissions live in this Worker.
 * Set GITHUB_WORKFLOW_TOKEN as a Cloudflare Worker secret, NEVER commit it.
 * GitHub Actions alone is not a guaranteed minute-accurate scheduler.
 */
const OWNER="jayasundaratech";
const REPO="stocks";
const WORKFLOW="xaut-paper-agents.yml";
const BASE="https://api.github.com/repos/"+OWNER+"/"+REPO;
// A two-minute closed candle is due every 120 seconds. Avoid duplicate starts
// in a single minute, but let the next candle trigger its own analysis.
const MIN_GAP_MS=90*1000;

function headers(token){
  return {Authorization:"Bearer "+token,Accept:"application/vnd.github+json",
    "X-GitHub-Api-Version":"2022-11-28","User-Agent":"XAUT-Paper-Cron/1.0"};
}

export async function runScheduler(env, now=Date.now(), fetchImpl=fetch){
  const token=env.GITHUB_WORKFLOW_TOKEN;
  if(!token||token.length<12)throw new Error("Missing GITHUB_WORKFLOW_TOKEN secret");
  const resp=await fetchImpl(BASE+"/actions/workflows/"+WORKFLOW+"/runs?per_page=10",
    {headers:headers(token)});
  if(!resp.ok)throw new Error("Cannot verify GitHub workflow status: HTTP "+resp.status);
  const data=await resp.json();
  const runs=Array.isArray(data.workflow_runs)?data.workflow_runs:[];
  const active=runs.some(x=>x.status==="queued"||x.status==="in_progress"||x.status==="waiting"||x.status==="pending");
  if(active)return {result:"skipped",reason:"an active/queued workflow already exists"};
  const started=Math.max(...runs.map(x=>Date.parse(x.created_at||"")).filter(Number.isFinite),-Infinity);
  if(Number.isFinite(started) && now-started<MIN_GAP_MS)
    return {result:"skipped",reason:"recent workflow start (<90 seconds)"};
  const dispatch=await fetchImpl(BASE+"/actions/workflows/"+WORKFLOW+"/dispatches",{
    method:"POST",headers:{...headers(token),"Content-Type":"application/json"},
    body:JSON.stringify({ref:"main"})
  });
  if(dispatch.status!==204)
    throw new Error("Workflow dispatch failed: HTTP "+dispatch.status);
  return {result:"dispatched",reason:"new 2m slot with no active workflow"};
}

export default {
  async scheduled(event,env,ctx){
    ctx.waitUntil(runScheduler(env).then(x=>console.log(x.result+": "+x.reason))
      .catch(e=>console.error("scheduler: "+e.message)));
  },
  async fetch(){
    // Do not allow anonymous requests to dispatch paid AI jobs.
    return new Response("GitHub workflow scheduler: Cron only",{status:200});
  }
};
