import {strict as assert} from 'node:assert';
import {nextAttemptMs,startLocalScheduler,INTERVAL_MS,OFFSET_MS} from './start-scheduler.mjs';
const epoch=Date.UTC(2026,10,30,15,20,0);
assert.equal(INTERVAL_MS,120000);
assert.equal(OFFSET_MS,12000);
assert.equal(nextAttemptMs(epoch),epoch+12000);
assert.equal(nextAttemptMs(epoch+12000),epoch+132000);
assert.equal(nextAttemptMs(epoch+130000),epoch+132000);
assert.throws(()=>startLocalScheduler({}),/GITHUB_WORKFLOW_TOKEN/);
const calls=[],messages=[];
const schedule=startLocalScheduler({GITHUB_WORKFLOW_TOKEN:'test-token-private'},{
  clock:()=>epoch+12000,
  dispatch:async(env,now)=>{calls.push({token:env.GITHUB_WORKFLOW_TOKEN,now});return {result:'dispatched',reason:'mock only'};},
  log:(...args)=>messages.push(args),error:()=>{throw Error('Unexpected error')}
});
await schedule.attempt();
assert.equal(calls.length,1);
assert.equal(calls[0].now,epoch+12000);
assert.equal(messages[0][1],'dispatched');
let sleeping=false,stopped=false;
const engine=startLocalScheduler({GITHUB_WORKFLOW_TOKEN:'test-token-private'},{
  clock:()=>epoch,
  dispatch:async()=>({result:'skipped',reason:'test'}),
  delay:async ms=>{sleeping=true;assert.equal(ms,12000);stopped=true;},
  shouldStop:()=>stopped,
  log:()=>{}
});
await engine.loop();
assert.equal(sleeping,true);
console.log('Local Node.js 2-minute scheduler tests passed');
