/** Deterministic live browser scanner for public XAUT chart (NO model/API secrets).
 * Reads the same 1m exchange candles as the price chart, evaluates fully closed
 * 2m candles, and NEVER opens brokerage or paper trades.
 */
export const TIMEFRAMES=[2,3,5,15,30];

export function aggregateClosed(minutes,frame,nowMs){
  const span=frame*60000, cut=Math.floor(nowMs/60000)*60000;
  const grouped=new Map();
  for(const row of minutes){
    if(!row || !Number.isFinite(row.time) || row.time%60000!==0
       || row.time+60000>cut)continue;
    const t=Math.floor(row.time/span)*span;
    if(t+span>cut)continue;
    if(!grouped.has(t))grouped.set(t,new Map());
    grouped.get(t).set(row.time,row);
  }
  const out=[];
  for(const [t,map] of [...grouped].sort((a,b)=>a[0]-b[0])){
    if(map.size!==frame)continue;
    const bars=Array.from({length:frame},(_,i)=>map.get(t+i*60000));
    if(bars.some(x=>!x))continue;
    if(bars.some(x=>![x.open,x.high,x.low,x.close,x.volume].every(Number.isFinite)))continue;
    out.push({time:t,open:bars[0].open,high:Math.max(...bars.map(x=>x.high)),
      low:Math.min(...bars.map(x=>x.low)),close:bars.at(-1).close,
      volume:bars.reduce((a,b)=>a+b.volume,0)});
  }
  return out;
}
export function wilderRsi(closes,period=14){
  const result=Array(closes.length).fill(null);
  if(closes.length<=period)return result;
  let gain=0,loss=0;
  for(let i=1;i<=period;i++){
    const move=closes[i]-closes[i-1];
    gain+=Math.max(0,move);loss+=Math.max(0,-move);
  }
  gain/=period;loss/=period;
  const rsi=(g,l)=>g===0&&l===0?50:l===0?100:100-100/(1+g/l);
  result[period]=rsi(gain,loss);
  for(let i=period+1;i<closes.length;i++){
    const move=closes[i]-closes[i-1];
    gain=(gain*(period-1)+Math.max(0,move))/period;
    loss=(loss*(period-1)+Math.max(0,-move))/period;
    result[i]=rsi(gain,loss);
  }
  return result;
}
export function stochRsi(rs,period=14,smooth=3){
  const raw=Array(rs.length).fill(null),k=[...raw],d=[...raw];
  for(let i=0;i<rs.length;i++){
    const window=rs.slice(i-period+1,i+1);
    if(window.length!==period||window.some(v=>v===null))continue;
    const lo=Math.min(...window),hi=Math.max(...window);
    if(hi>lo)raw[i]=100*(rs[i]-lo)/(hi-lo);
    const kw=raw.slice(i-smooth+1,i+1);
    if(kw.length===smooth&&kw.every(Number.isFinite))k[i]=kw.reduce((a,b)=>a+b,0)/smooth;
    const dw=d.length? k.slice(i-smooth+1,i+1):[];
    if(dw.length===smooth&&dw.every(Number.isFinite))d[i]=dw.reduce((a,b)=>a+b,0)/smooth;
  }
  return {k,d};
}
function ema(closes,period){
  if(closes.length<period)return null;
  let v=closes.slice(0,period).reduce((a,b)=>a+b,0)/period;
  for(const x of closes.slice(period))v+=(x-v)*2/(period+1);
  return v;
}
function indicator(bars){
  if(bars.length<35)return {status:'insufficient_history',count:bars.length};
  const closes=bars.map(x=>x.close);
  const rs=wilderRsi(closes),{k,d}=stochRsi(rs);
  if(!Number.isFinite(rs.at(-1))||!Number.isFinite(k.at(-1))||!Number.isFinite(d.at(-1)))
    return {status:'indicator_warmup',count:bars.length};
  const priorK=k.at(-2),priorD=d.at(-2);
  const crosses=[];
  if(Number.isFinite(priorK)&&Number.isFinite(priorD)){
    if(priorK<=priorD&&k.at(-1)>d.at(-1))crosses.push('bullish K/D cross');
    if(priorK>=priorD&&k.at(-1)<d.at(-1))crosses.push('bearish K/D cross');
  }
  if(k.at(-1)<=20&&d.at(-1)<=20)crosses.push('Stoch RSI oversold');
  if(k.at(-1)>=80&&d.at(-1)>=80)crosses.push('Stoch RSI overbought');
  return {status:'ok',count:bars.length,rsi:+rs.at(-1).toFixed(1),
    rsiPrev:+rs.at(-2).toFixed(1),k:+k.at(-1).toFixed(1),
    d:+d.at(-1).toFixed(1),crosses};
}
function checkPattern(name,side,bars,level,invalidation,why){
  const last=bars.at(-1);
  return {name,side,time:last.time,level:+level.toFixed(3),
    invalidation:+invalidation.toFixed(3),why,source:'deterministic browser scanner',
    executed:false};
}
export function analyzeClosedMinutes(minutes,nowMs,source='gate'){
  const barsByFrame=Object.fromEntries(TIMEFRAMES.map(tf=>[tf,aggregateClosed(minutes,tf,nowMs)]));
  const two=barsByFrame[2];
  const frames=Object.fromEntries(TIMEFRAMES.map(tf=>[tf+'m',indicator(barsByFrame[tf])]));
  if(two.length<35)return {status:'insufficient_history',source,frames,signals:[],closedCandle:null};
  const last=two.at(-1),prior=two.at(-2);
  // Do not treat historical prices as active signals when the browser loses its feed.
  const age=nowMs-(last.time+120000);
  if(age>180000)return {status:'stale',source,frames,signals:[],closedCandle:last.time,ageMs:age};
  if(two.slice(-25).some((x,i,a)=>i>0&&x.time-a[i-1].time!==120000))
    return {status:'candle_gaps',source,frames,signals:[],closedCandle:last.time};
  const priorBars=two.slice(-11,-1),recent=two.slice(-7,-1);
  const volumeBase=priorBars.reduce((sum,x)=>sum+x.volume,0)/priorBars.length;
  const relativeVolume=volumeBase>0?last.volume/volumeBase:0;
  const width=Math.max(last.high-last.low,1e-10);
  const body=Math.abs(last.close-last.open)/width;
  const e9=ema(two.map(x=>x.close),9),e21=ema(two.map(x=>x.close),21);
  const high=Math.max(...recent.map(x=>x.high)),low=Math.min(...recent.map(x=>x.low));
  const green=last.close>last.open,red=last.close<last.open;
  const twoGreen=green&&prior.close>prior.open,twoRed=red&&prior.close<prior.open;
  const signals=[];
  if(twoGreen&&last.close>high&&body>=.55&&relativeVolume>=1.2)
    signals.push(checkPattern('Volume-confirmed bullish breakout','BUY',two,high,low,'Two rising 2m bodies closed above the prior six-bar high'));
  if(twoRed&&last.close<low&&body>=.55&&relativeVolume>=1.2)
    signals.push(checkPattern('Volume-confirmed bearish breakdown','SELL',two,low,high,'Two falling 2m bodies closed below the prior six-bar low'));
  const low20=Math.min(...two.slice(-21,-1).map(x=>x.low));
  const high20=Math.max(...two.slice(-21,-1).map(x=>x.high));
  const recentLow=Math.min(...two.slice(-4,-1).map(x=>x.low));
  const recentHigh=Math.max(...two.slice(-4,-1).map(x=>x.high));
  if(twoGreen&&recentLow<=low20*1.001&&last.close>prior.high&&body>=.5&&relativeVolume>=1.2)
    signals.push(checkPattern('Bullish capitulation rebound','BUY',two,prior.high,recentLow,'Two-candle volume rebound from a recent 20-bar low'));
  if(twoRed&&recentHigh>=high20*.999&&last.close<prior.low&&body>=.5&&relativeVolume>=1.2)
    signals.push(checkPattern('Bearish exhaustion reversal','SELL',two,prior.low,recentHigh,'Two-candle volume rejection from a recent 20-bar high'));
  if(e9!==null&&e21!==null){
    const u=(last.high-Math.max(last.open,last.close))/width;
    const l=(Math.min(last.open,last.close)-last.low)/width;
    if(red&&last.close<e9&&last.close<e21&&last.high>=Math.min(e9,e21)*.9988&&u>=.2)
      signals.push(checkPattern('Bearish EMA pullback rejection','SELL',two,Math.min(e9,e21),last.high,'Closed bearish wick rejected EMA9/21 area'));
    if(green&&last.close>e9&&last.close>e21&&last.low<=Math.max(e9,e21)*1.0012&&l>=.2)
      signals.push(checkPattern('Bullish EMA pullback rebound','BUY',two,Math.max(e9,e21),last.low,'Closed bullish wick held EMA9/21 area'));
  }
  return {status:'ok',source,closedCandle:last.time,closedAt:last.time+120000,
    frames,signals,latestPrice:last.close,relativeVolume:+relativeVolume.toFixed(2),
    ema9:e9,ema21:e21,kind:'screening_only_no_ai_or_orders'};
}
