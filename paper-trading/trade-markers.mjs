// Pure, read-only markers for real ledger events. Uses no assumed or scanner-only fills.
// Input timestamps are epoch MILLISECONDS; Lightweight Charts times are UTC seconds.
// Same-minute strategy variants are grouped so 100 parallel lab trials remain legible.
const BAR_MS=120000;

function barTime(ms){
  const n=Number(ms);
  return Number.isFinite(n)&&n>0?Math.floor(n/BAR_MS)*(BAR_MS/1000):null;
}
function sideOf(value){
  if(value==="BUY"||value==="LONG")return "LONG";
  if(value==="SELL"||value==="SHORT")return "SHORT";
  return null;
}
function addEvent(events,category,kind,side,time,extra={}){
  const direction=sideOf(side);
  const candle=barTime(time);
  if(!direction||candle===null)return;
  events.push({category,kind,side:direction,time:candle,...extra});
}

export function buildTradeMarkers(state, availableTimes){
  const s=state||{};
  const times=new Set(Array.isArray(availableTimes)?availableTimes.map(Number):[]);
  const events=[];
  // Actual main-account paper ledger.
  for(const t of (s.trades||[]).slice(-120)){
    addEvent(events,"MAIN","OPEN",t.side,t.opened_at);
    addEvent(events,"MAIN","CLOSE",t.side,t.closed_at,{
      net: Number.isFinite(Number(t.net_after_all_fees))?Number(t.net_after_all_fees):null
    });
  }
  for(const p of [s.position,s.hedge_position]){
    if(p)addEvent(events,"MAIN","OPEN",p.side,p.opened_at);
  }
  // Independent 100-strategy virtual paper-trial ledger. The open positions
  // and recently closed trials are disjoint, avoiding double counts.
  const lab=s.strategy_lab||{};
  for(const p of Object.values(lab.open||{})){
    addEvent(events,"LAB","OPEN",p.side,p.opened_at_ms,{
      strategy_id:p.strategy_id,price:p.entry
    });
  }
  for(const t of (lab.recent_closed||[]).slice(-140)){
    addEvent(events,"LAB","OPEN",t.side,t.opened_at_ms,{
      strategy_id:t.strategy_id,price:t.entry
    });
    addEvent(events,"LAB","CLOSE",t.side,t.closed_at_ms,{
      strategy_id:t.strategy_id,price:t.exit,
      net:Number.isFinite(Number(t.net_usdt))?Number(t.net_usdt):null
    });
  }
  // One marker for each bar+ledger+event+side (multiple strategies may share
  // exactly the same 2m candle). Underlying individual trades remain in state.
  const groups=new Map();
  let visibleEvents=0,offChartEvents=0;
  for(const e of events){
    if(!times.has(e.time)){offChartEvents++;continue;}
    visibleEvents++;
    const key=[e.time,e.category,e.kind,e.side].join(":");
    let group=groups.get(key);
    if(!group){
      group={time:e.time,category:e.category,kind:e.kind,side:e.side,
             count:0,net:0,netCount:0,ids:[]};
      groups.set(key,group);
    }
    group.count++;
    if(Number.isFinite(e.net)){group.net+=e.net;group.netCount++;}
    if(e.strategy_id)group.ids.push(e.strategy_id);
  }
  const grouped=[...groups.values()].sort((a,b)=>
    a.time-b.time||Number(a.category==="LAB")-Number(b.category==="LAB")||
    Number(a.kind==="CLOSE")-Number(b.kind==="CLOSE")||
    a.side.localeCompare(b.side));
  const markers=grouped.map(g=>{
    const long=g.side==="LONG",open=g.kind==="OPEN",lab=g.category==="LAB";
    const color=lab?(open?(long?"#53d9ad":"#ffa76f"):"#b494f2"):
      open?(long?"#48c7ff":"#ffc969"):"#f0d180";
    let text=lab?"LAB ":"PAPER ";
    text+=open?g.side:"CLOSE "+g.side;
    if(g.count>1)text+=" x"+g.count;
    else if(lab&&g.ids.length)text+=" "+g.ids[0];
    return {
      time:g.time,
      position:open?(long?"belowBar":"aboveBar"):(long?"aboveBar":"belowBar"),
      shape:open?(long?"arrowUp":"arrowDown"):"circle",
      color,
      text
    };
  });
  const labVisible=grouped.filter(g=>g.category==="LAB");
  const summary={
    visibleMarkers:markers.length,
    visibleEvents,offChartEvents,
    labEntriesOnChart:labVisible.filter(g=>g.kind==="OPEN").reduce((v,g)=>v+g.count,0),
    labExitsOnChart:labVisible.filter(g=>g.kind==="CLOSE").reduce((v,g)=>v+g.count,0),
    mainEntriesOnChart:grouped.filter(g=>g.category==="MAIN"&&g.kind==="OPEN")
      .reduce((v,g)=>v+g.count,0),
    mainExitsOnChart:grouped.filter(g=>g.category==="MAIN"&&g.kind==="CLOSE")
      .reduce((v,g)=>v+g.count,0),
    activeLab:Object.keys(lab.open||{}).length,
    totalLabEntries:Number(lab.total_opened||0),
    totalLabExits:Number(lab.total_closed||0),
    chartCandles:times.size
  };
  return {markers,summary};
}


// Turn one REAL, currently-open experimental trial into the existing live
// stop/entry/target overlay shape. Keep the main account untouched.
// Never create a position from scanner candidates or from already-closed trials.
export function getLabOverlayState(state, requestedId="auto") {
  const s=state||{};
  const trials=Object.values(s.strategy_lab?.open||{}).filter(x=>{
    const valid=n=>typeof n==="number"&&Number.isFinite(n)&&n>0;
    return (x.side==="BUY"||x.side==="SELL")&&
      valid(x.entry)&&valid(x.stop)&&valid(x.target)&&
      valid(x.quantity)&&valid(x.opened_at_ms)&&
      ((x.side==="BUY"&&x.stop<x.entry&&x.target>x.entry)||
       (x.side==="SELL"&&x.stop>x.entry&&x.target<x.entry));
  });
  trials.sort((a,b)=>b.opened_at_ms-a.opened_at_ms||
    String(a.strategy_id).localeCompare(String(b.strategy_id)));
  const selected=requestedId==="none"?null:
    (trials.find(x=>x.strategy_id===requestedId)||trials[0]||null);
  if(!selected)return {...s,position:null,hedge_position:null};
  const side=selected.side==="BUY"?"LONG":"SHORT";
  return {...s,position:{
    side,entry:selected.entry,stop:selected.stop,
    target:selected.target,profit_review_price:selected.target,
    quantity:selected.quantity,opened_at:selected.opened_at_ms,
    entry_fee:Number((selected.entry*selected.quantity*0.0004).toFixed(8)),
    origin:"strategy_lab_paper_trial",
    strategy_id:selected.strategy_id,
    strategy_name:selected.name||selected.strategy_id,
    planned_net_rr:selected.planned_net_rr,
    max_hold_minutes:selected.max_hold_minutes,
    policy_version:selected.policy_version,
    market_source:s.market_source?.provider||"unknown",
    trailing_active:false
  },hedge_position:null};
}
