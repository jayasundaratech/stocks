import {strict as assert} from "node:assert";
import {runScheduler} from "./worker.mjs";

const token="test-token-no-credentials-ever";
const now=Date.parse("2026-11-30T15:20:00Z");
function fake(runs, expectedDispatch){
  let dispatchCalls=0;
  async function mockFetch(url, opts){
    assert.equal(opts.headers.Authorization, "Bearer "+token);
    if(url.endsWith("/dispatches")){
      dispatchCalls++;
      return {status:204};
    }
    return {ok:true,status:200,async json(){return {workflow_runs:runs};}};
  }
  return {fetcher:mockFetch,dispatched:()=>dispatchCalls,expectedDispatch};
}

const cases=[
  {runs:[{status:"in_progress",created_at:"2026-11-30T15:00:00Z"}],expectedDispatch:0},
  {runs:[{status:"queued",created_at:"2026-11-30T15:00:00Z"}],expectedDispatch:0},
  {runs:[{status:"completed",created_at:"2026-11-30T15:19:30Z"}],expectedDispatch:0},
  {runs:[{status:"completed",created_at:"2026-11-30T15:19:00Z"}],expectedDispatch:0},
  {runs:[{status:"completed",created_at:"2026-11-30T15:18:00Z"}],expectedDispatch:1},
  {runs:[{status:"completed",created_at:"2026-11-30T15:12:00Z"}],expectedDispatch:1},
  {runs:[],expectedDispatch:1},
  // GitHub returns starts newest first normally, but defensively sort by timestamp.
  {runs:[{status:"completed",created_at:"2026-11-30T15:12:00Z"},
         {status:"completed",created_at:"2026-11-30T15:19:30Z"}],expectedDispatch:0}
];
for(const row of cases){
  const test=fake(row.runs,row.expectedDispatch);
  const result=await runScheduler({GITHUB_WORKFLOW_TOKEN:token},now,test.fetcher);
  assert.equal(test.dispatched(),test.expectedDispatch);
  assert.equal(result.result,test.expectedDispatch?"dispatched":"skipped");
}
await assert.rejects(()=>runScheduler({},now,()=>{}),/Missing GITHUB_WORKFLOW_TOKEN/);
let dispatched=false;
await assert.rejects(()=>runScheduler({GITHUB_WORKFLOW_TOKEN:token},now,async url=>{
  if(url.endsWith("/dispatches")){dispatched=true;return {status:403};}
  return {ok:true,status:200,json:async()=>({workflow_runs:[]})};
}),/HTTP 403/);
assert.equal(dispatched,true);
console.log("Cloudflare independent scheduler safety tests passed");
