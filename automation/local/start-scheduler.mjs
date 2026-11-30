/** Run the real GitHub four-agent paper workflow from an always-on Node.js host.
 * No Cloudflare account. Node 20+; env token must remain private.
 * This process must stay running; Windows Task Scheduler/systemd can supervise.
 * Each attempt is aligned to an even UTC minute, after the candle close.
 */
import {runScheduler} from '../cloudflare/worker.mjs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {execFileSync} from 'node:child_process';

export const INTERVAL_MS=120000;
export const OFFSET_MS=12000; // 12s after two-minute close for exchange candle finality

export function nextAttemptMs(nowMs){
  // avoid a new job just before the 2-minute bar fully closes
  return Math.floor((nowMs-OFFSET_MS)/INTERVAL_MS+1)*INTERVAL_MS+OFFSET_MS;
}

export function resolveSchedulerCredentials(env=process.env,runGh=execFileSync){
  if(env.GITHUB_WORKFLOW_TOKEN?.length>=12)return env;
  // Optional credential-manager backed GitHub CLI auth avoids placing
  // GitHub tokens in source files, shell history or persistent .env files.
  try{
    const token=String(runGh('gh',['auth','token'],{
      encoding:'utf8',stdio:['ignore','pipe','ignore'],timeout:10000
    })).trim();
    if(token.length>=12)return {...env,GITHUB_WORKFLOW_TOKEN:token};
  }catch{
    // Don't print command output, token values or credential errors.
  }
  throw new Error('GitHub credentials unavailable. Sign in with "gh auth login" or securely set GITHUB_WORKFLOW_TOKEN for this process.');
}

export function startLocalScheduler(env=process.env,{
  clock=()=>Date.now(),dispatch=runScheduler,delay=ms=>new Promise(r=>setTimeout(r,ms)),
  log=console.log,error=console.error,shouldStop=()=>false
}={}){
  if(!env.GITHUB_WORKFLOW_TOKEN||env.GITHUB_WORKFLOW_TOKEN.length<12){
    throw new Error('Set GITHUB_WORKFLOW_TOKEN in this process environment first.');
  }
  let running=false;
  async function attempt(){
    if(running)return;
    running=true;
    try{
      const result=await dispatch(env,clock());
      log(new Date(clock()).toISOString(),result.result,result.reason);
    }catch(e){
      error(new Date(clock()).toISOString(),'Scheduler error:',e.message);
    }finally{running=false;}
  }
  async function loop(){
    while(!shouldStop()){
      const next=nextAttemptMs(clock());
      await delay(Math.max(100,next-clock()));
      if(shouldStop())break;
      await attempt();
    }
  }
  return {attempt,loop};
}

if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  try{
    console.log('Starting XAUT paper GitHub workflow scheduler (2m UTC slots, +12s).');
    const scheduler=startLocalScheduler(resolveSchedulerCredentials());
    await scheduler.attempt();
    await scheduler.loop();
  }catch(e){
    console.error(e.message);
    process.exitCode=1;
  }
}
