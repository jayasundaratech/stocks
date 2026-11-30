import {strict as assert} from 'node:assert';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('./browser-scanner.js',import.meta.url),'utf8');
const mod=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const {aggregateClosed,wilderRsi,stochRsi,analyzeClosedMinutes}=mod;
const begin=Date.UTC(2026,10,30,8,0,0);
function fake(n=500){
 const out=[];
 for(let i=0;i<n;i++){
  const price=3600+2*Math.sin(i/6)+0.1*i;
  out.push({time:begin+i*60000,open:price-0.2,high:price+0.7,low:price-0.7,
    close:price,volume:20});
 }
 return out;
}
let bars=fake(),now=begin+bars.length*60000;
assert.equal(aggregateClosed(bars,2,now).length,250);
assert.equal(aggregateClosed(bars,3,now).length,166);
assert.equal(aggregateClosed(bars,30,now).length,16);
assert.equal(analyzeClosedMinutes(bars,now).frames['30m'].status,'insufficient_history');
assert.equal(analyzeClosedMinutes(bars,now).status,'ok');
assert.equal(wilderRsi(Array.from({length:60},(_,i)=>i)).at(-1),100);
let flat=wilderRsi(Array.from({length:60},()=>10));
assert.equal(flat.at(-1),50);
assert.equal(stochRsi(flat).k.at(-1),null);
// A future minute or incomplete 2-minute pair must not modify the last signal.
const before=analyzeClosedMinutes(bars,now);
const future={time:now,open:1,high:100000,low:0.01,close:99999,volume:999999};
assert.deepEqual(analyzeClosedMinutes([...bars,future],now),before);
const next=analyzeClosedMinutes([...bars,future],now+60000);
assert.equal(next.closedCandle,before.closedCandle);
assert.equal(analyzeClosedMinutes(bars,now+5*60000).status,'stale');
// Explicit two-candle breakout on a closed 2m bar with elevated relative volume.
bars=fake(500);
for(let i=496;i<498;i++){
 bars[i].open=3650+i*.02;bars[i].close=3650+i*.02+1.5;
 bars[i].high=bars[i].close+.2;bars[i].low=bars[i].open-.1;
 bars[i].volume=40;
}
for(let i=498;i<500;i++){
 bars[i].open=3670+i*.02;bars[i].close=3670+i*.02+2;
 bars[i].high=bars[i].close+.2;bars[i].low=bars[i].open-.1;
 bars[i].volume=80;
}
const fresh=analyzeClosedMinutes(bars,begin+500*60000);
assert(fresh.signals.some(x=>x.name==='Volume-confirmed bullish breakout'));
assert(fresh.signals.every(x=>x.executed===false));
assert(fresh.signals.every(x=>x.source==='deterministic browser scanner'));
// Missing one minute must never fabricate a fully closed 2m candle.
const broken=bars.filter(x=>x.time!==begin+499*60000);
assert.equal(aggregateClosed(broken,2,begin+500*60000).at(-1).time,begin+496*60000);
console.log('Browser scanner: closed candles, 5-timeframe indicators, signals, stale/gap checks PASS');
