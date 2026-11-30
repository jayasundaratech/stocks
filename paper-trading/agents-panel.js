// Read-only public UI. All LLM calls and paper execution happen in GitHub Actions.
// Prefer GitHub's branch-aware Contents API; raw.githubusercontent.com may serve a stale CDN snapshot.
const API_SOURCE='https://api.github.com/repos/jayasundaratech/stocks/contents/paper-trading/state.json?ref=paper-state';
const RAW_SOURCE='https://raw.githubusercontent.com/jayasundaratech/stocks/paper-state/paper-trading/state.json';
const POLL_MS=180000; // 20 GitHub API reads per hour per open dashboard, beneath unauthenticated 60/hour limit.
let latestRun=0;
let lastFetchedAt=null;
let isRefreshing=false;
const root=document.getElementById('agents-dashboard');
const fmt=(x,n=2)=>Number.isFinite(Number(x))?Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}):'—';
const money=x=>'$'+fmt(x);
function element(tag, cls, text){
  const n=document.createElement(tag);
  if(cls)n.className=cls;
  if(text!==undefined)n.textContent=String(text);
  return n;
}
function line(parent,title,value){
  const node=element('div','agent-stat');
  node.append(element('small','',title),element('strong','',value));
  parent.append(node);
}
function render(s, sourceLabel='GitHub API'){
  root.replaceChildren();
  const head=element('div','agent-heading');
  head.append(element('h2','', 'Four-AI-Agent Paper Trading Room'));
  const controls=element('div','agent-controls');
  controls.append(element('span','agent-status','State: '+(s.status||'unknown')));
  const refreshButton=element('button','agent-refresh','Refresh state');
  refreshButton.type='button';
  refreshButton.addEventListener('click',()=>refresh(true));
  controls.append(refreshButton);
  head.append(controls);
  root.append(head);
  const equity=Number(s.cash||0)+(s.position && Number.isFinite(Number(s.last_price))?
     (s.position.side==='LONG'?1:-1)*(Number(s.last_price)-Number(s.position.entry))*Number(s.position.quantity):0);
  const stats=element('div','agent-stats');
  line(stats,'Account equity',money(equity));
  line(stats,'Net P&L',money(equity-Number(s.initial_capital||1000)));
  line(stats,'Weekly target',money(1100));
  line(stats,'Daily loss cap','3%');
  line(stats,'Exposure cap','5×');
  line(stats,'Trade risk budget','1%');
  root.append(stats);
  const src=s.market_source;
  if(src){
    const box=element('section','agent-panel');
    box.append(element('h3','','Verified Market Data Source'));
    const provider=src.provider||'unknown';
    const marketType=src.market_type||'unknown';
    box.append(element('p','','Source: '+provider+' · Instrument: '+marketType+' · Pair: XAUTUSDT · Price: '+fmt(src.price)+' USDT'));
    box.append(element('p','agent-meta','Feed last candle: '+(Number.isFinite(src.timestamp)?new Date(src.timestamp).toISOString():'unknown')+' · Corroborated by another feed: '+(src.price_cross_checked?'Yes':'No')+'.'));
    if(marketType==='spot_proxy')box.append(element('p','agent-error','Spot data is research-only; leveraged paper entries are disabled until an exact XAUTUSDT perpetual feed is available.'));
    root.append(box);
  }
  const usage=s.token_usage||{};
  const rag=s.rag||{};
  const budget=element('section','agent-panel');
  budget.append(element('h3','','RAG Memory & Token Usage'));
  const meter=element('div','agent-stats');
  line(meter,'Memory chunks',String(rag.stored_chunks??0)+' / '+String(rag.max_chunks??80));
  line(meter,'Embeddings today',String(rag.embed_batches_today??0)+' / '+String(rag.max_embed_batches_per_day??8));
  line(meter,'Model input tokens',fmt(usage.input_tokens||0,0));
  line(meter,'Model output tokens',fmt(usage.output_tokens||0,0));
  line(meter,'Cached input tokens',fmt(usage.cached_input_tokens||0,0));
  line(meter,'Embedding tokens',fmt(rag.embedding_tokens||0,0));
  budget.append(meter);
  budget.append(element('p','agent-meta','Token totals are cumulative. Embeddings and model inference incur API costs; RAG reduces repeated context but does not guarantee a fixed saving.'));
  root.append(budget);
  const lastRunMs=Date.parse(s.last_run||'');
  const ageMinutes=Number.isFinite(lastRunMs)?Math.max(0,Math.floor((Date.now()-lastRunMs)/60000)):null;
  const stale=ageMinutes===null||ageMinutes>15;
  const notes=element('p','agent-meta','AI models run in GitHub Actions; chart remains a live 2-minute view. No real exchange orders. Last backend run: '+(s.last_run||'never')+'. Age: '+(ageMinutes===null?'unknown':ageMinutes+' min')+'. State source: '+sourceLabel+'. Last checked: '+(lastFetchedAt||'—')+'. Daily AI cycles: '+(s.cycles_today||0)+'.');
  if(stale)root.append(element('p','agent-error','Trading state is '+(ageMinutes===null?'not initialized':ageMinutes+' minutes old')+'. This is historical information, not a live trading status. Scheduled GitHub Actions may be delayed; check the workflow history.'));
  if(sourceLabel==='GitHub raw fallback')root.append(element('p','agent-meta','GitHub API temporarily unavailable. Showing raw CDN state, which can lag behind the latest workflow.'));

  root.append(notes);
  if(s.error)root.append(element('p','agent-error',(stale?'Historical engine error':'Engine error (no new trade)')+': '+s.error));
  const position=element('section','agent-panel');
  position.append(element('h3','','Open paper position'));
  if(s.position){
    const p=s.position;
    const review=p.profit_review_price??p.target;
    const trail=p.trailing_active?'Active ('+fmt(p.trailing_distance_pct??0,3)+'% distance)':'Not activated';
    position.append(element('p','',p.side+' · Qty '+fmt(p.quantity,5)+' · Entry '+fmt(p.entry)+' · Protective stop '+fmt(p.stop)));
    position.append(element('p','agent-meta','Profit review at +0.60%: '+fmt(review)+' · Trailing stop: '+trail+' · No fixed take-profit exit.'));
    if(p.trailing_active)position.append(element('p','agent-meta','Position may continue beyond +0.60% while the AI monitors momentum and a rising/falling protective stop limits giveback.'));
  }else position.append(element('p','','No active paper position'));
  root.append(position);
  const chat=element('section','agent-panel');
  chat.append(element('h3','','Latest collaborative agent conversation'));
  const last=(s.conversations||[]).at(-1);
  if(last){
    chat.append(element('p','agent-meta','Decision: '+last.decision+' · Result: '+last.result+' · '+last.time));
    for(const a of (last.agents||[])){
      const card=element('article','agent-message');
      const label=element('div','agent-message-title');
      label.append(element('strong','',a.agent),element('span','',''+a.stance+' · '+Math.round(100*Number(a.confidence||0))+'% confidence'));
      card.append(label,element('p','',a.reason||'No reason provided'));
      if(a.question_to_team)card.append(element('small','','To the team: '+a.question_to_team));
      chat.append(card);
    }
  }else chat.append(element('p','','No AI conversation recorded yet. Check the paper trading workflow using the configured API environment secret.'));
  root.append(chat);
  const ledger=element('section','agent-panel');
  ledger.append(element('h3','','Recent closed paper trades'));
  const trades=(s.trades||[]).slice(-8).reverse();
  if(!trades.length)ledger.append(element('p','','No simulated trades have closed yet.'));
  else{
    const table=element('table','agent-table');
    const tr=element('tr');
    ['Closed (UTC)','Side','Entry','Exit','Net exit P&L','Reason'].forEach(v=>tr.append(element('th','',v)));
    table.append(tr);
    trades.forEach(t=>{
      const row=element('tr');
      [new Date(t.closed_at).toISOString?.()||String(t.closed_at),t.side,fmt(t.entry),fmt(t.exit),money(t.net_after_exit_fee),t.reason].forEach(v=>row.append(element('td','',v)));
      table.append(row);
    });
    const scroller=element('div','agent-table-wrap');scroller.append(table);ledger.append(scroller);
  }
  root.append(ledger);
  const info=element('p','agent-meta','Estimated 0.04% taker fee per side and 0.02% adverse execution slippage per side are modeled. Stops and targets are evaluated on completed 1-minute bars, conservatively checking stops first. Results are hypothetical and not verified exchange fills.');
  root.append(info);
  if(window.__xautScalpCandles && typeof window.__xautScalpCandles.setMarkers==='function'){
    const marks=[];
    for(const trade of (s.trades||[]).slice(-30)){
      if(trade.opened_at)marks.push({time:Math.floor(Number(trade.opened_at)/1000),position:trade.side==='LONG'?'belowBar':'aboveBar',color:'#eebc65',shape:trade.side==='LONG'?'arrowUp':'arrowDown',text:'OPEN '+trade.side});
      if(trade.closed_at)marks.push({time:Math.floor(Number(trade.closed_at)/1000),position:'aboveBar',color:'#c994f5',shape:'circle',text:'CLOSE'});
    }
    // 2-minute chart needs exact aligned time; omit markers on unavailable/odd minute bars.
    const available=new Set((window.__xautScalpTimes||[]));
    window.__xautScalpCandles.setMarkers(marks.filter(x=>available.has(x.time)).sort((a,b)=>a.time-b.time));
  }
}
async function fetchState(){
  const nonce=Date.now().toString();
  // Use the GitHub Contents API to read the branch tip, avoiding raw CDN caching.
  // Unauthenticated public GitHub API has rate limits; gracefully fall back to raw.
  try{
    const res=await fetch(API_SOURCE+'&_='+nonce,{
      cache:'no-store',
      headers:{Accept:'application/vnd.github+json'}
    });
    if(!res.ok)throw new Error('GitHub API HTTP '+res.status);
    const blob=await res.json();
    if(blob.encoding!=='base64'||typeof blob.content!=='string')throw new Error('Unexpected GitHub API payload');
    const decoded=atob(blob.content.replace(/\s/g,''));
    const bytes=Uint8Array.from(decoded,char=>char.charCodeAt(0));
    return {state:JSON.parse(new TextDecoder().decode(bytes)),source:'GitHub API'};
  }catch(primaryError){
    const res=await fetch(RAW_SOURCE+'?_='+nonce,{cache:'no-store'});
    if(!res.ok)throw new Error('GitHub API and raw fallback unavailable: '+res.status);
    return {state:await res.json(),source:'GitHub raw fallback'};
  }
}
async function refresh(manual=false){
  if(isRefreshing)return;
  isRefreshing=true;
  try{
    const result=await fetchState();
    const s=result.state;
    if(s.schema!==1||s.mode!=='paper')throw new Error('Invalid paper account data');
    const seen=Date.parse(s.last_run||'')||0;
    // A delayed GitHub CDN response must never overwrite a newer visible state.
    if(seen<latestRun && latestRun!==0)return;
    latestRun=Math.max(latestRun,seen);
    lastFetchedAt=new Date().toLocaleTimeString();
    render(s,result.source);
  }catch(error){
    if(!latestRun)root.replaceChildren(element('p','agent-error','Paper account temporarily unavailable: '+error.message));
    else{
      const warning=element('p','agent-error','Could not verify the latest paper state: '+error.message);
      root.prepend(warning);
    }
  }finally{
    isRefreshing=false;
  }
}
refresh();
setInterval(()=>refresh(),POLL_MS);
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden)refresh();
});
