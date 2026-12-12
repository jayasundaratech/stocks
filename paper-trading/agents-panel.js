// Read-only public UI. Production strategy-lab cycles run deterministic paper-trading rules; AI calls are disabled.
import {computeLabPnl,chooseLabMark} from './lab-pnl.mjs?v=1';
// Prefer GitHub's branch-aware Contents API; raw.githubusercontent.com may serve a stale CDN snapshot.
const API_SOURCE='https://api.github.com/repos/jayasundaratech/stocks/contents/paper-trading/state.json?ref=paper-state';
const RAW_SOURCE='https://raw.githubusercontent.com/jayasundaratech/stocks/paper-state/paper-trading/state.json';
const POLL_MS=75000;
const ROLE_CONTRACT='macro_market_technical_trader_v4_agentic'; // Branch-aware polling: ~48 GitHub API reads/hour per open page.
let latestRun=0;
let latestProgress=0;
let lastFetchedAt=null;
let isRefreshing=false;
let latestLabState=null;
let latestLabQuote=window.__xautLastChartQuote||null;
const root=document.getElementById('agents-dashboard');
const fmt=(x,n=2)=>Number.isFinite(Number(x))?Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}):'—';
const money=x=>'$'+fmt(x);
const labMoney=x=>!Number.isFinite(x)?'—':(x<0?'−':'+')+'$'+fmt(Math.abs(x));
function refreshLabPnl(){
  if(!latestLabState?.strategy_lab)return;
  const mark=chooseLabMark(latestLabState,latestLabQuote);
  const result=computeLabPnl(latestLabState.strategy_lab,mark.price);
  const set=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=value;};
  set('lab-pnl-net',labMoney(result.total));
  set('lab-pnl-realized',labMoney(result.realized));
  set('lab-pnl-open',labMoney(result.unrealized));
  set('lab-pnl-count',String(result.active)+' active | '+String(result.totalOpened)+' entries');
  set('lab-pnl-quote',mark.kind==='live_chart'
    ? 'Updating with verified live same-venue chart prices; open P&L is a hypothetical close after fees and slippage.'
    : mark.kind==='recorded_backend'
    ? 'Using last recorded futures backend quote; refreshing only when new data arrives.'
    : 'No recent matching quote: unrealized and combined P&L unavailable. Realized net remains recorded.');
}
window.__xautUpdateLabPnl=quote=>{
  latestLabQuote=quote;
  refreshLabPnl();
};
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
const flowRoot=document.getElementById('agent-live-flow');
const FLOW=[
 {key:'Analyst',name:'1 · Analyst',sub:'Gold news + context'},
 {key:'Market Finder',name:'2 · Market Finder',sub:'Trend + price action'},
 {key:'Technical Reader',name:'3 · Technical Reader',sub:'EMA · RSI · ATR'},
 {key:'Trader',name:'4 · Trader',sub:'Final decision'}
];
function roleFinding(a){
 const role=String(a.agent||'');
 if(role==='Analyst')return {title:'Macro outlook: '+String(a.macro_bias||'UNKNOWN'),detail:'News, forecasts and economic context — not a trading vote'};
 if(role==='Market Finder'){
   const side=a.opportunity_side||({BUY:'LONG',SELL:'SHORT'}[a.stance]||'NONE');
   return {title:'Market opportunity: '+(side==='NONE'?'NO SETUP':side),detail:'Proposed market structure and entry area — not an order'};
 }
 if(role==='Technical Reader'){
   const validation=a.validation_result||(['BUY','SELL'].includes(a.stance)?'CONFIRMED':'INCONCLUSIVE');
   return {title:'Technical validation: '+validation+(validation==='CONFIRMED'?' '+a.stance:''),detail:'Indicator confirmation, risk and invalidation — not an order'};
 }
 return {title:'Trader decision: '+String(a.stance||'HOLD'),detail:'Only agent empowered to propose a paper execution decision; risk engine enforces limits'};
}
const ACTIVE_STAGES=['analyst_running','market_finder_running','technical_reader_running','trader_running','risk_engine_running'];
const STAGE_INDEX={analyst_running:0,market_finder_running:1,technical_reader_running:2,trader_running:3,risk_engine_running:4};
function renderFlow(s){
 if(!flowRoot)return;
 flowRoot.replaceChildren();
 if(s.execution_mode==='rules_only_lab'){
   const heading=element('div','flow-header');
   const left=element('div','');
   left.append(element('strong','','AI agents OFF · two independent paper strategies'));
   left.append(element('small','flow-subtitle',
     'No Analyst, Market Finder, Technical Reader or AI Trader calls. Trades are simulated by indicator rules on verified completed candles.'));
   heading.append(left);
   flowRoot.append(heading);
   const report=s.strategy_lab?.last_scan||{};
   const coverage=s.strategy_catalog_scan?.coverage||{};
   const summary=element('div','flow-result');
   summary.append(element('strong','flow-summary',
     'Latest deterministic cycle: '+String(report.status||'not yet evaluated')+
     ' · '+Number(coverage.registered||0)+' active strategy'+
     ' · '+Number(report.signals||0)+' candidate signals'+
     ' · '+Number(report.new||0)+' new virtual entries'+
     ' · '+Number(report.closed||0)+' virtual exits'));
   summary.append(element('small','flow-disclaimer',
     'The legacy four-agent model is disabled by configuration. Protective stops, 1:2 target rules, 60-minute exit policy and the separate experiment ledger remain active. No AI votes are claimed.'));
   flowRoot.append(summary);
   return;
 }

 const progress=s.agent_progress||null;
 const last=(s.conversations||[]).at(-1);
 const stage=progress?.stage||'not_available';
 const updated=Date.parse(progress?.updated_at||'');
 const age=Number.isFinite(updated)?Math.max(0,Math.round((Date.now()-updated)/1000)):Infinity;
 const active=ACTIVE_STAGES.includes(stage)&&age<=150&&!s.error;
 const updatedRoles=progress?.role_contract_version===ROLE_CONTRACT;
 const historicalRoles=Boolean(progress)&&!updatedRoles;
 const records=updatedRoles&&Array.isArray(progress?.completed)?progress.completed:[];
 const votes=new Map(records.map(a=>[a.agent,a]));
 // An older workflow version has only a complete conversation, not milestones.
 if(!progress&&last){for(const a of (last.agents||[]))votes.set(a.agent,a);}
 const modelTrend=(s.live_structure?.ema_trend==='down'?'BEARISH':
    s.live_structure?.ema_trend==='up'?'BULLISH':'MIXED / UNKNOWN');
 const title=element('div','flow-header');
 const h=element('div','');
 h.append(element('strong','','AI agent collaboration · synchronized workflow'));
 const subtitle=historicalRoles?'Previous four-agent results are PRE-FIX · waiting for the first updated-role AI cycle':
     active?'Agent cycle in progress · updates from GitHub Actions':
     stage==='completed'?'Last completed workflow · updated roles':
     stage==='failed'?'Last agent workflow failed':
     last?'Last recorded agent discussion':'Waiting for first agent cycle';
 h.append(element('small','flow-subtitle',subtitle));
 h.append(element('small','flow-subtitle',
   'Closed 2m EMA trend: '+modelTrend+
   ' · Trend direction is separate from entry permission, not a profit prediction.'));
 title.append(h);
 const controls=element('div','flow-header-actions');
 const ageText=Number.isFinite(updated)?'Updated '+(age<60?age+'s':Math.floor(age/60)+'m')+' ago':'No progress timestamp yet';
 controls.append(element('span','flow-age',ageText));
 const refreshButton=element('button','agent-refresh','Sync agents');
 refreshButton.type='button';refreshButton.addEventListener('click',()=>refresh(true));
 controls.append(refreshButton);
 title.append(controls);flowRoot.append(title);
 const track=element('div','flow-track');
 for(let i=0;i<FLOW.length;i++){
  const item=FLOW[i],record=votes.get(item.key);
  const running=active&&STAGE_INDEX[stage]===i;
  const finished=Boolean(record);
  const card=element('div','flow-agent'+(running?' is-running':'')+(finished?' is-done':''));
  card.append(element('span','flow-step',item.name));
  card.append(element('span','flow-purpose',item.sub));
  if(finished){
   const finding=roleFinding(record);
   card.append(element('strong','flow-vote',finding.title));
   card.append(element('small','flow-reason',finding.detail+'. '+
      (record.reason||'Response recorded')+ (item.key==='Trader'? 
      ' Self-rated decision confidence '+Math.round(Number(record.confidence||0)*100)+'% (UNCALIBRATED; NOT win probability).':'')));
  }else if(running){
   card.append(element('span','flow-processing','● Analyzing market…'));
  }else{
   card.append(element('small','flow-waiting',historicalRoles?'Awaiting first new-role model response':active?'Waiting for agent…':'No new result'));
  }
  track.append(card);
  if(i<FLOW.length-1)track.append(element('span','flow-link'+(running?' is-running':''),'→'));
 }
 flowRoot.append(track);
 const bottom=element('div','flow-result');
 const dec=progress?.decision||(stage==='not_available'?last?.decision:null);
 const result=historicalRoles?'Previous AI decision is historical (before agent-role correction); no new-role decision recorded yet.':
   stage==='completed'?'Latest AI decision: '+(dec||'—'):
   stage==='risk_engine_running'&&active?'Risk engine evaluating '+(dec||'decision'):
   active?'Collecting real agent responses…':
   stage==='failed'?'Workflow failed — see engine status below':
   'No active agent workflow confirmed';
 bottom.append(element('span','flow-summary',result));
 const paperLegs=[s.position,s.hedge_position].filter(x=>x?.origin==='quantitative_paper_probe');
 if(paperLegs.length){
   bottom.append(element('strong','flow-vote',
     paperLegs.map(x=>x.side).join(' + ')+
     ' · independent paper entries; AI HOLD votes are unchanged'));
 }
 bottom.append(element('small','flow-disclaimer','Updates appear after GitHub Actions publishes each milestone; this is not a simulated live conversation or an exchange order feed.'));
 if(historicalRoles){
   const scanner=s.last_scanner_decision;
   const scanText=scanner?'Latest scanner: '+(scanner.agents_called?'agents called':'agents NOT called')+' · '+String(scanner.reason||'unspecified').replace(/_/g,' '):'No new scanner result';
   bottom.append(element('small','flow-disclaimer',scanText));
 }
 flowRoot.append(bottom);
}
function render(s, sourceLabel='GitHub API'){
  // Ledger is authoritative; live candles only reprice a confirmed paper position.
  window.__xautLatestPaperAccount=s;
  latestLabState=s;
  if(typeof window.__xautApplyPaperState==='function')window.__xautApplyPaperState(s);
  if(typeof window.__xautRenderTradeMarkers==='function')window.__xautRenderTradeMarkers(s);
  renderFlow(s);
  root.replaceChildren();
  const head=element('div','agent-heading');
  head.append(element('h2','', s.execution_mode==='rules_only_lab' ? 'VWAP + Gold Structure Paper Trading Room' : 'Four-AI-Agent Paper Trading Room'));
  const controls=element('div','agent-controls');
  controls.append(element('span','agent-status','State: '+(s.status||'unknown')));
  const refreshButton=element('button','agent-refresh','Refresh state');
  refreshButton.type='button';
  refreshButton.addEventListener('click',()=>refresh(true));
  controls.append(refreshButton);
  head.append(controls);
  root.append(head);
  const openLegs=[s.position,s.hedge_position].filter(Boolean);
  const mark=Number(s.last_price);
  const liveUnrealized=Number.isFinite(mark) ? openLegs.reduce((sum,p)=>
    sum+(p.side==='LONG'?1:-1)*(mark-Number(p.entry))*Number(p.quantity),0) : 0;
  const equity=Number(s.cash||0)+liveUnrealized;
  const stats=element('div','agent-stats');
  line(stats,'Original account equity',money(equity));
  line(stats,'Original account net P&L',money(equity-Number(s.initial_capital||1000)));
  line(stats,'Weekly target',money(1100));
  line(stats,'Daily loss cap','3%');
  line(stats,'Exposure cap','5×');
  line(stats,'Trade risk budget','1%');
  const trialLab=s.strategy_lab;
  const strategyCatalog=s.strategy_catalog_scan;
  if(trialLab||strategyCatalog){
    const pane=element('section','agent-panel');
    pane.append(element('h3','','VWAP + EMA 8/21 · independent PAPER lab'));
    if(strategyCatalog)pane.append(element('p','agent-meta','Active strategies '+strategyCatalog.coverage.registered+
      ' | Context: session VWAP + EMA8/EMA21 + confirmed price level'+
      ' | Last 2m entry signal '+strategyCatalog.signal_count));
    if(trialLab){
      const pnlCards=element('div','agent-stats');
      const appendMetric=(labelText,id)=>{
        const card=element('div','agent-stat');
        const label=element('small','',labelText);
        const value=element('strong','','—');
        value.id=id;
        card.append(label,value);
        pnlCards.append(card);
      };
      appendMetric('LAB net modeled P&L (realized + open)','lab-pnl-net');
      appendMetric('LAB realized P&L (closed trials)','lab-pnl-realized');
      appendMetric('LAB open estimated P&L (after costs)','lab-pnl-open');
      appendMetric('LAB strategy activity','lab-pnl-count');
      pane.append(pnlCards);
      const quoteNote=element('p','agent-meta','');
      quoteNote.id='lab-pnl-quote';
      pane.append(quoteNote);
      pane.append(element('p','agent-meta',
        'Today virtual entries '+trialLab.day_opened+
        ' | Closed '+trialLab.day_closed+
        ' | Active '+Object.keys(trialLab.open||{}).length+
        ' | All-time '+trialLab.total_opened+
        ' | Realized net from saved ledger '+money(trialLab.total_net_usdt)));
    }
    if(trialLab){
      const recent=element('details','');
      recent.append(element('summary','','Individual recent virtual trades (strategy, side and price)'));
      const open=Object.values(trialLab.open||{}).sort((a,b)=>
        Number(b.opened_at_ms||0)-Number(a.opened_at_ms||0)).slice(0,16);
      for(const trade of open)recent.append(element('p','agent-meta',
        'OPEN '+String(trade.strategy_id||'')+' '+String(trade.name||'')+
        ' '+String(trade.side||'')+' at '+fmt(trade.entry,3)+
        ' | STOP '+fmt(trade.stop,3)+' | TARGET '+fmt(trade.target,3)+
        (trade.planned_net_rr===2?' | 50% at 1.5R, 50% at 2.5R · max '+String(trade.max_hold_minutes)+'m safety':' | historical policy')+
        ' | '+new Date(trade.opened_at_ms).toISOString().slice(0,16)+' UTC'));
      const closed=(trialLab.recent_closed||[]).slice(-16).reverse();
      for(const trade of closed)recent.append(element('p','agent-meta',
        'CLOSE '+String(trade.strategy_id||'')+' '+String(trade.side||'')+
        ' at '+fmt(trade.exit,3)+' | Net '+money(trade.net_usdt)+
        ' | '+String(trade.reason||'')+
        ' | '+new Date(trade.closed_at_ms).toISOString().slice(0,16)+' UTC'));
      if(open.length||closed.length)pane.append(recent);
    }
    const audit=trialLab?.last_scan||{};
    pane.append(element('p','agent-meta',
      'VWAP ledger only: Setups: confirmed VWAP pullback/reclaim or first rejection after ≥6 hours away.'+
      ' One position maximum. 1% risk cap, 5× leverage cap, 50% partial at net 1.5R and 50% runner at net 2.5R.'+
      ' Remaining stop moves to modeled fee-neutral breakeven after partial; 4h safety timeout.'+
      ' Virtual fills and performance are not exchange orders.'));
    if(audit.rejections?.length)pane.append(element('p','agent-meta',
      'Latest entry rejected: '+audit.rejections.join(', ').replaceAll('_',' ')));
    const evaluation=(strategyCatalog?.evaluations||[])[0];
    if(evaluation?.reason)pane.append(element('p','agent-meta',
      'Latest checklist result: '+String(evaluation.reason).replaceAll('_',' ')));
    if((s.retired_strategy_labs||[]).length){
      const archived=s.retired_strategy_labs;
      pane.append(element('p','agent-meta',
        'Previous strategy experiment archived ('+archived.length+' snapshot).'+
        ' Former strategies no longer execute. Their losses and audit history are preserved separately and excluded from the VWAP strategy P&L.'));
    }
    root.append(pane);
    refreshLabPnl();
  }
  // Independent strategy P&L comparison table; do not combine virtual accounts.
  const structure=s.structure_scalp_lab;
  if(trialLab||structure){
    const section=element('section','agent-panel');
    section.append(element('h3','','Separate P&L table · strategy comparison (USDT)'));
    const note=element('p','agent-meta','Each strategy has its own virtual $1,000 ledger. Fees and simulated slippage are included. Open values require a fresh, same-venue quote. These results are NOT additive to the main account.');
    section.append(note);
    const table=element('table','agent-table');
    const header=element('tr','');
    for(const title of ['Strategy','Trades','Wins','Losses','Realized net','Open net','Combined net']){
      header.append(element('th','',title));
    }
    table.append(header);
    const markSource=chooseLabMark(s,latestLabQuote);
    for(const [label,ledger] of [['VWAP + 8/21 EMA',trialLab],['Gold structure scalp',structure]]){
      const row=element('tr','');
      const result=computeLabPnl(ledger,markSource.price);
      const closed=ledger?.recent_closed||[];
      const wins=closed.filter(t=>Number(t.net_usdt)>0).length;
      const losses=closed.filter(t=>Number(t.net_usdt)<=0).length;
      const cells=[label,
        String(ledger?.total_closed||0)+' closed / '+String(result.active)+' open',
        String(wins),String(losses),
        labMoney(result.realized),labMoney(result.unrealized),labMoney(result.total)];
      for(const value of cells)row.append(element('td','',value));
      table.append(row);
    }
    const wrap=element('div','agent-table-wrap');
    wrap.append(table);section.append(wrap);
    if(structure){
      const status=structure.last_scan||{};
      section.append(element('p','agent-meta','Gold structure: 1h '+String(status.h1_trend||'unknown')+
        ' / 15m '+String(status.m15_trend||'unknown')+
        ' | '+String(status.status||'waiting')+
        ' | '+String(status.reason||'waiting for verified candles').replaceAll('_',' ')+
        '. Price action only: 15m zone + unswept liquidity + confirmed 2m sweep.'));
      const tradeRows=[...Object.values(structure.open||{}).map(t=>({...t,status:'OPEN'})),
        ...(structure.recent_closed||[]).slice(-12).reverse().map(t=>({...t,status:'CLOSED'}))];
      if(tradeRows.length){
        const details=element('details','');
        details.append(element('summary','','Gold structure scalp · individual paper trades'));
        const tradeTable=element('table','agent-table');
        const tr=element('tr','');
        for(const title of ['Status','Side','Entry','Stop','Target','Exit','Net (USDT)','Close reason'])tr.append(element('th','',title));
        tradeTable.append(tr);
        for(const trade of tradeRows){
          const tr=element('tr','');
          for(const value of [trade.status,trade.side,fmt(trade.entry,3),fmt(trade.initial_stop||trade.stop,3),
              fmt(trade.target,3),trade.exit==null?'—':fmt(trade.exit,3),
              trade.net_usdt==null?'Open':labMoney(trade.net_usdt),trade.reason||'—'])
            tr.append(element('td','',value));
          tradeTable.append(tr);
        }
        const scroller=element('div','agent-table-wrap');
        scroller.append(tradeTable);details.append(scroller);section.append(details);
      }
    }
    root.append(section);
  }
  root.append(element('h3','', 'Original $1,000 paper account (separate from strategy experiments)'));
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
  if(s.execution_mode==='rules_only_lab'){
    const report=element('section','agent-panel');
    report.append(element('h3','','VWAP + EMA8/21 · Entry checklist'));
    const candidate=(s.strategy_catalog_scan?.top_candidates||[])[0];
    const last=(s.strategy_catalog_scan?.evaluations||[])[0];
    const scan=s.strategy_lab?.last_scan||{};
    if(candidate){
      report.append(element('p','',candidate.side+' · '+String(candidate.setup||candidate.pattern||'CONFIRMED')+
        ' · VWAP '+fmt(candidate.vwap)+' · EMA8 '+fmt(candidate.ema8)+' · EMA21 '+fmt(candidate.ema21)+
        ' · independent level '+fmt(candidate.reference_level)));
      const checks=candidate.checklist||{};
      report.append(element('p','agent-meta',
        'Six technical checks: '+Object.entries(checks).filter(([key,value])=>value===true)
          .map(([key])=>key.replaceAll('_',' ')).join(', ')+
        '. Final risk/position-size and net reward checks occur only before a virtual entry.'));
    }else report.append(element('p','',last?.reason?
       'No trade · '+last.reason.replaceAll('_',' '):
       'Waiting for a verified full-session VWAP / 8–21 EMA setup.'));
    report.append(element('p','agent-meta',
       'Cycle status '+String(scan.status||'pending')+
       ' · New entries '+Number(scan.new||0)+
       ' · Exits '+Number(scan.closed||0)+
       ' · Old strategy closures at migration '+Number(scan.retired_legacy_open_trades||0)+
       ' · Last backend '+String(s.last_run||'never')));
    root.append(report);
    const lastRun=Date.parse(s.last_run||'');
    if(!Number.isFinite(lastRun)||Date.now()-lastRun>15*60000)
      root.append(element('p','agent-error','Saved paper-state is stale. Do not interpret positions or P&L as confirmed current fills.'));
    if(s.error)root.append(element('p','agent-error','Trading engine error: '+String(s.error)));
    return;
  }
  const scanner=s.last_scanner_decision;
  if(scanner){
    const p=element('section','agent-panel');
    p.append(element('h3','','Backend 2m Scanner · AI Call Decision'));
    p.append(element('p','agent-meta','Last complete candle: '+
       (Number.isFinite(Number(scanner.candle_time))?new Date(Number(scanner.candle_time)).toISOString():'unknown')+
       ' · AI agents called: '+(scanner.agents_called?'Yes':'No')+
       ' · Reason: '+String(scanner.reason||'unavailable').replace(/_/g,' ')));
    p.append(element('p','agent-meta','Last full four-agent review: '+String(s.last_ai_review_at||'not yet recorded')+
      '. Scan continues every completed 2m candle; AI is reserved for credible setups, active positions and periodic checks.'));
    const patterns=scanner.patterns||[];
    p.append(element('p','agent-meta',patterns.length?
       'Current scanned patterns: '+patterns.map(x=>String(x.pattern||'unknown').replace(/_/g,' ')+' ('+x.side+')').join(' · '):
       'Current scan: no candidate detected'));
    const audits=s.entry_audit_history||[];
    const matured=audits.flatMap(x=>x.entries||[]).filter(x=>x.future_observations?.['15m']);
    const idealized=matured.filter(x=>x.future_observations['15m'].after_estimated_costs_pct>0 &&
                  !x.future_observations['15m'].fixed_protective_stop_touched).length;
    if(matured.length)p.append(element('p','agent-meta',
       'Historical signal-close observations with mature 15m prices: '+matured.length+
       ' · Positive after estimated costs without a recorded stop touch: '+idealized+
       '. Diagnostic comparisons only, not trades or executable P&L.'));
    root.append(p);
  }
  const agentic=s.agentic_entry_screen;
  if(agentic){root.append(element('p','agent-meta','AI setup check: '+String(agentic.result||'unknown')));}
  const agentResearch=s.agentic_research;
  if(agentResearch)root.append(element('p','agent-meta','Agent researched: '+String(agentResearch.focus||'NONE')+'; status '+String(agentResearch.status||'unknown')));
  const agentFeedback=s.agent_learning;
  if(agentFeedback)root.append(element('p','agent-meta','Learning: '+Number(agentFeedback.closed_trade_count||0)+' closed trades; '+Number(agentFeedback.recent_wins||0)+' wins in last eight'));
  const probe=s.last_paper_probe;
  if(probe){
    const panel=element('section','agent-panel');
    panel.append(element('h3','','Quantitative Paper Probe · Independent execution policy'));
    panel.append(element('p','agent-meta',
      'Last paper entry: '+probe.side+' · '+String(probe.pattern||'').replace(/_/g,' ')+
      ' · Entry '+fmt(probe.entry)+' · UTC '+String(probe.at||'unknown')+
      ' · Volume '+fmt(probe.relative_volume)+'× · '+String(probe.mode)));
    panel.append(element('p','agent-meta',
      'Exploratory paper trade only. This is NOT an AI BUY/SELL vote, a guaranteed profitable setup, or an exchange order. No hard daily trade-count limit in the current engine; portfolio risk limits remain active.'));
    const gate=s.paper_probe_screen;
    if(gate)panel.append(element('p','agent-meta',
      'Latest probe screen: '+String(gate.result||'unknown').replace(/_/g,' ')));
    root.append(panel);
  }
  const learning=s.strategy_learning;
  if(learning){
    const panel=element('section','agent-panel');
    panel.append(element('h3','','Agent Research Lab · Published sources and tested hypotheses'));
    panel.append(element('p','agent-meta',
      'Last check: '+String(learning.checked_at||'unknown')+
      ' · Research: '+String(learning.freshness||'unavailable')+
      ' · Source fetch errors: '+(learning.source_errors||[]).length+
      ' · Strategy policy: no unvalidated automatic changes'));
    for(const source of (learning.publisher_items||[]).slice(0,4)){
      const row=element('p','agent-meta',
        String(source.source||'publication')+' · '+
        String(source.published||'undated')+' · '+
        String(source.title||'Untitled'));
      panel.append(row);
      const url=String(source.url||'');
      if(/^https:\/\/(arxiv\.org|www\.arxiv\.org|www\.federalreserve\.gov|federalreserve\.gov)\//.test(url)){
        const link=element('a','agent-meta','View primary source');
        link.href=url;link.target='_blank';link.rel='noopener noreferrer';
        panel.append(link);
      }
    }
    const diagnostics=(learning.pattern_diagnostics||[]).slice(0,4);
    for(const diag of diagnostics){
      panel.append(element('p','agent-meta',
        diag.side+' '+String(diag.pattern||'').replace(/_/g,' ')+
        ' · Train '+(diag.training?.n??0)+
        ' · Held-out '+(diag.held_out?.n??0)+
        ' · '+String(diag.readiness||'unverified').replace(/_/g,' ')));
    }
    const proposals=(s.strategy_experiment_queue||[]).slice(-3);
    for(const idea of proposals){
      panel.append(element('p','agent-meta',
        'Research-only hypothesis ('+String(idea.role)+'): '+
        String(idea.hypothesis||'')+
        ' · '+String(idea.status||'UNTESTED')));
    }
    panel.append(element('p','agent-meta',
      'These records do not prove profitable XAUT trading. Sources are untrusted data; historical marks are not executable backtests. Only separately tested code changes can alter execution.'));
    root.append(panel);
  }
  const entryAudit=s.entry_signal_audit;
  const historyAudit=s.unreviewed_2m_signal_audit;
  if(entryAudit||historyAudit){
    const panel=element('section','agent-panel');
    panel.append(element('h3','','Entry Decision Audit · AI and quantitative paper decisions'));
    if(entryAudit){
      panel.append(element('p','agent-meta','Latest evaluated 2m setup: '+String(entryAudit.review||'pending')+
        ' · '+String(entryAudit.reason||'No decision reason recorded')));
      const cand=entryAudit.candidates||[];
      panel.append(element('p','agent-meta',cand.length?cand.map(x=>x.pattern.replace(/_/g,' ')+' ('+x.side+')').join(', '):'No closed-candle entry candidate identified in the latest cycle.'));
      const votes=entryAudit.agent_votes||[];
      if(votes.length){
        if(s.agent_progress?.role_contract_version===ROLE_CONTRACT){
          const t=votes.find(x=>x.agent==='Trader');
          if(t)panel.append(element('p','agent-meta','Trader decision: '+t.stance+' (AI proposal, subject to execution safeguards)'));
        }else panel.append(element('p','agent-meta','Historical audit: previous shared role stance fields are not four independent trade approvals.'));
      }
    }
    if(historyAudit){
      const historical=historyAudit.candidates||[];
      panel.append(element('p','agent-meta','Historical candles without timely AI analysis: '+(historyAudit.audited_candles||0)+
         ' · Screened historical candidates: '+(historyAudit.count||0)+
         ' · Coverage: '+String(historyAudit.status||'unknown')));
      if(historical.length){
        const table=element('table','agent-table');
        const header=element('tr');
        ['Historical candle UTC','Setup','Potential direction','Historical close'].forEach(x=>header.append(element('th','',x)));
        table.append(header);
        for(const candidate of historical.slice(-6).reverse()){
          const tr=element('tr');
          [new Date(candidate.time).toISOString().slice(0,16).replace('T',' '),
           candidate.pattern.replace(/_/g,' '),candidate.side,fmt(candidate.price)].forEach(x=>tr.append(element('td','',x)));
          table.append(tr);
        }
        const wrap=element('div','agent-table-wrap');wrap.append(table);panel.append(wrap);
      }
      panel.append(element('p','agent-meta','These are retrospective pattern candidates, NOT executed or missed guaranteed-profit trades. No historical orders were created.'));
    }
    root.append(panel);
  }
  const review=s.latest_setup_review;
  if(review){
    const section=element('section','agent-panel');
    section.append(element('h3','','Technical Reader · Reviewed Entry Setups'));
    const details='Closed 2m candle: '+(Number.isFinite(Number(review.last_closed_candle))?new Date(Number(review.last_closed_candle)).toISOString():'—')+
      ' · VWAP: '+fmt(review.utc_day_vwap)+' · EMA9: '+fmt(review.ema9)+' · EMA21: '+fmt(review.ema21)+
      ' · Structure: '+String(review.structure||'unconfirmed');
    section.append(element('p','agent-meta',details));
    const candidates=review.candidates||[];
    if(candidates.length){
      for(const c of candidates){
        const item=element('div','agent-message');
        item.append(element('strong','',String(c.pattern||'').replace(/_/g,' ')+' · '+String(c.side||'—')));
        item.append(element('p','',String(c.evidence||'')+' · Invalidation: '+fmt(c.invalidation_level)));
        item.append(element('small','','Review only · Not an executed trade · Volume ratio: '+fmt(c.relative_volume)));
        section.append(item);
      }
    }else section.append(element('p','agent-meta','No verified rejection or pullback candidate on the latest completed 2-minute candle.'));
    root.append(section);
  }
  const oscillatorFrames=s.latest_oscillators;
  if(oscillatorFrames){
    const section=element('section','agent-panel');
    section.append(element('h3','','Multi-timeframe RSI & Stochastic RSI · Technical Reader'));
    section.append(element('p','agent-meta','Closed candles only · Wilder RSI 14 · Stoch RSI 14/14 with K3/D3 · Reading abnormality and divergence, not automatic trade entries.'));
    const scroller=element('div','agent-table-wrap');
    const table=element('table','agent-table');
    const headings=element('tr');
    ['Timeframe','RSI 14','Stoch K','Stoch D','Signals','Candle status'].forEach(x=>headings.append(element('th','',x)));
    table.append(headings);
    for(const frame of ['2m','3m','5m','15m','30m']){
      const entry=oscillatorFrames[frame]||{};
      const ok=entry.status==='ok';
      const row=element('tr','');
      [frame,ok?fmt(entry.rsi14,1):'—',ok?fmt(entry.stoch_k,1):'—',
       ok?fmt(entry.stoch_d,1):'—',
       ok?(entry.signals||[]).join(', ').replace(/_/g,' ')||'No current abnormalities':'Unavailable',
       ok?'Closed · '+(entry.source||''):(entry.status||'unavailable')].forEach(v=>row.append(element('td','',v)));
      table.append(row);
    }
    scroller.append(table);section.append(scroller);
    section.append(element('p','agent-meta','A cross or overbought/oversold reading is not a trade by itself. Higher timeframes use native XAUT data from the verified exchange when available.'));
    root.append(section);
  }
  const study=s.historical_pattern_study;
  if(study){
    const panel=element('section','agent-panel');
    panel.append(element('h3','','Historical Pattern Study · 5m → 3m → 2m'));
    panel.append(element('p','agent-meta',
      'Verified same-exchange candles. 5m oscillator events are studied first; 3m and 2m responses happen afterward. 15m/30m are used as already-closed context. Results are retrospective, not trading predictions.'));
    const size=study.history_sizes||{};
    panel.append(element('p','agent-meta',
       'History examined: '+['2m','3m','5m','15m','30m'].map(tf=>tf+': '+(size[tf]??0)+' indicator points').join(' · ')));
    const examples=study.events||[];
    if(study.status!=='ok'||!examples.length){
      panel.append(element('p','agent-meta','No complete historical sequence currently available: '+String(study.status||'unknown')));
    }else{
      const sample=study.historical_sample||{};
      panel.append(element('p','agent-meta','Similar matured examples: '+(sample.sample_size||0)+
        ' · Positive 15m directional outcomes: '+(sample.positive_15m_count||0)+
        ' · Average 15m directional move: '+(sample.mean_15m_directional_return_pct==null?'unavailable':fmt(sample.mean_15m_directional_return_pct,3)+'%')+
        '. Small-sample observations, not win rate or strategy backtest.'));
      const wrap=element('div','agent-table-wrap');
      const table=element('table','agent-table');
      const headings=element('tr');
      ['5m event (UTC)','Lead pattern','5m RSI / K / D','3m RSI / K changes','2m RSI / K changes','15m directional move','Follow-up'].forEach(x=>headings.append(element('th','',x)));
      table.append(headings);
      for(const record of examples.slice(-6).reverse()){
        const lead=record.lead||{};
        const follow=record.followers_after_lead||{};
        const getFollower=tf=>{
          const trajectory=record.follower_momentum_change?.[tf];
          const changes=trajectory?.status==='observed'?
            'Δ RSI '+fmt(trajectory.rsi_delta,1)+' · Δ K '+fmt(trajectory.k_delta,1):'Not available';
          const crosses=(follow[tf]||[]).map(x=>x.signal.replace(/_/g,' ')).join(', ');
          return changes+(crosses?' · '+crosses:'');
        };
        const outcome=record.historical_outcome?.horizons?.['15m']?.directional_return_pct;
        const row=element('tr','');
        [new Date(record.time).toISOString().replace('T',' ').slice(0,16),
         String(record.family||'').replace(/_/g,' ')+' / '+String(record.side||''),
         fmt(lead.rsi,1)+' / '+fmt(lead.k,1)+' / '+fmt(lead.d,1),
         getFollower('3m'),getFollower('2m'),
         outcome==null?'Not mature':fmt(outcome,3)+'%',
         record.follow_window_completed?'Completed':'Still developing'].forEach(v=>row.append(element('td','',v)));
        table.append(row);
      }
      wrap.append(table);
      panel.append(wrap);
      panel.append(element('p','agent-meta','Only completed and timestamped candles are used. A matching past pattern is not automatically a profitable trade or a new order.'));
    }
    root.append(panel);
  }
  const historicalArchive=s.historical_pattern_matches;
  if(historicalArchive){
    const panel=element('section','agent-panel');
    panel.append(element('h3','','Historical Analogues · 2m/3m Lead Into 5m'));
    panel.append(element('p','agent-meta','Previously completed five-minute setups, including earlier 2m/3m RSI/StochRSI and mature 15m/30m price changes. Archive is bounded to 300 same-market cases; not a backtest or executed returns.'));
    panel.append(element('p','',String(historicalArchive.historical_samples||0)+' archived setups · '+String(historicalArchive.similar_samples||0)+' similar historical cases'));
    const outcomes=historicalArchive.outcomes||{};
    const lines=['15m','30m'].map(tf=>{
      const x=outcomes[tf];
      return tf+': '+(x?'mean price move '+fmt(x.average_price_change_pct,3)+'% from '+x.examples+' cases ('+x.positive+' positive / '+x.negative+' negative)':'Insufficient similar cases');
    });
    panel.append(element('p','agent-meta',lines.join(' · ')));
    const matches=historicalArchive.analogues||[];
    if(matches.length){
      const table=element('table','agent-table');
      const h=element('tr');
      ['Past setup (UTC)','Similarity','5m candle','2m lead','3m lead','15m change','30m change'].forEach(t=>h.append(element('th','',t)));
      table.append(h);
      for(const x of matches){
        const row=element('tr');
        const values=[new Date(x.at).toISOString().slice(0,16).replace('T',' '),
          String(x.similarity||'—')+'/15',
          String(x.five_minute?.bar||'—'),
          String(x.fast_lead?.['2m']||'none'),
          String(x.fast_lead?.['3m']||'none'),
          fmt(x.forward_price_change_pct?.['15m'],3)+'%',
          fmt(x.forward_price_change_pct?.['30m'],3)+'%'];
        values.forEach(v=>row.append(element('td','',v)));
        table.append(row);
      }
      const scroll=element('div','agent-table-wrap');scroll.append(table);panel.append(scroll);
    } else panel.append(element('p','agent-meta','No sufficiently similar mature historical cases yet. The agent will not invent success statistics.'));
    root.append(panel);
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
  const perAgent=usage.by_agent||{};
  const lastAgent=usage.last_cycle_by_agent||{};
  const agentNames=['Analyst','Market Finder','Technical Reader','Trader'];
  if(agentNames.some(name=>perAgent[name])){
    budget.append(element('h4','agent-tokens-heading','Measured token usage by agent'));
    const table=element('table','agent-table');
    const th=element('tr');
    ['Agent','Calls','Total input','Total output','Last-call input','Last-call output'].forEach(x=>th.append(element('th','',x)));
    table.append(th);
    for(const name of agentNames){
      const usageFor=perAgent[name]||{};
      const last=lastAgent[name]||{};
      const row=element('tr');
      [name,fmt(usageFor.calls||0,0),fmt(usageFor.input_tokens||0,0),
       fmt(usageFor.output_tokens||0,0),fmt(last.input_tokens||0,0),
       fmt(last.output_tokens||0,0)].forEach(x=>row.append(element('td','',x)));
      table.append(row);
    }
    const wrapper=element('div','agent-table-wrap');
    wrapper.append(table);
    budget.append(wrapper);
    budget.append(element('p','agent-meta','Per-agent accounting starts after the optimization deployment. Earlier API requests are included in the overall totals but cannot be attributed retroactively.'));
  }else{
    budget.append(element('p','agent-meta','Per-agent token measurements will appear after the next successful analysis. Historical totals cannot identify an individual agent.'));
  }
  budget.append(element('p','agent-meta','Token totals are cumulative. Embeddings and model inference incur API costs; RAG reduces repeated context but does not guarantee a fixed saving.'));
  root.append(budget);
  const lastRunMs=Date.parse(s.last_run||'');
  const ageMinutes=Number.isFinite(lastRunMs)?Math.max(0,Math.floor((Date.now()-lastRunMs)/60000)):null;
  const stale=ageMinutes===null||ageMinutes>15;
  const notes=element('p','agent-meta','AI models run in GitHub Actions; chart remains a live 2-minute view. No real exchange orders. Last backend run: '+(s.last_run||'never')+'. Age: '+(ageMinutes===null?'unknown':ageMinutes+' min')+'. State source: '+sourceLabel+'. Last checked: '+(lastFetchedAt||'—')+'. Last trigger: '+(s.last_trigger_event||'unrecorded')+'. Daily AI cycles: '+(s.cycles_today||0)+'.');
  if(stale)root.append(element('p','agent-error','Trading state is '+(ageMinutes===null?'not initialized':ageMinutes+' minutes old')+'. This is historical information, not a live trading status. Scheduled GitHub Actions may be delayed; check the workflow history.'));
  if(sourceLabel==='GitHub raw fallback')root.append(element('p','agent-meta','GitHub API temporarily unavailable. Showing raw CDN state, which can lag behind the latest workflow.'));

  root.append(notes);
  if(s.error)root.append(element('p','agent-error',(stale?'Historical engine error':'Engine error (no new trade)')+': '+s.error));
  const position=element('section','agent-panel');
  position.append(element('h3','','Independent open paper positions · LONG / SHORT'));
  if(openLegs.length){
    for(const p of openLegs){
      const review=p.profit_review_price??p.target;
      const trail=p.trailing_active?'Active ('+fmt(p.trailing_distance_pct??0,3)+'% distance)':'Not activated';
      position.append(element('p','',p.side+' · Qty '+fmt(p.quantity,5)+
        ' · Entry '+fmt(p.entry)+' · Protective stop '+fmt(p.stop)));
      position.append(element('p','agent-meta','Side-specific trailing: '+trail+
        ' · Profit-review only: '+fmt(review)+' · No fixed take-profit.'));
    }
    position.append(element('p','agent-meta','Shared portfolio risk cap 1% and gross exposure cap 5×. Each leg has independent exits.'));
  }else position.append(element('p','','No active paper position'));
  root.append(position);
  const lastReversal=s.last_exit_reversal_review;
  if(lastReversal){
    const reversalPanel=element('section','agent-panel');
    reversalPanel.append(element('h3','','Confirmed RSI / Stochastic RSI reversal exit monitor'));
    reversalPanel.append(element('p','agent-meta',
      'Last position check: '+String(lastReversal.at||'unknown')+
      ' · '+String(lastReversal.result||'unknown').replace(/_/g,' ')));
    const confirmed=lastReversal.signal?.confirmed_divergences||[];
    if(confirmed.length)reversalPanel.append(element('p','agent-meta',
      'Confirmed divergence: '+confirmed.map(d=>d.timeframe+' '+d.type.replace(/_/g,' ')).join(' · ')+
      ' · Price and momentum confirmations also required.'));
    root.append(reversalPanel);
  }
  if(s.execution_mode!=='rules_only_lab'){
  const chat=element('section','agent-panel');
  chat.append(element('h3','',s.agent_progress?.role_contract_version===ROLE_CONTRACT?'Latest collaborative agent conversation':'Historical agent conversation · recorded before role correction'));
  const last=(s.conversations||[]).at(-1);
  if(last){
    chat.append(element('p','agent-meta','Decision: '+last.decision+' · Result: '+last.result+' · '+last.time));
    for(const a of (last.agents||[])){
      const card=element('article','agent-message');
      const label=element('div','agent-message-title');
      const finding=roleFinding(a);
      label.append(element('strong','',a.agent),element('span','',finding.title));
      card.append(label,element('p','',a.reason||'No reason provided'));
      if(a.question_to_team)card.append(element('small','','To the team: '+a.question_to_team));
      chat.append(card);
    }
  }else chat.append(element('p','','No AI conversation recorded yet. Check the paper trading workflow using the configured API environment secret.'));
  root.append(chat);
  }
  const ledger=element('section','agent-panel');
  ledger.append(element('h3','','Recent closed paper trades'));
  const trades=(s.trades||[]).slice(-8).reverse();
  if(!trades.length)ledger.append(element('p','','No simulated trades have closed yet.'));
  else{
    const table=element('table','agent-table');
    const tr=element('tr');
    ['Closed (UTC)','Side','Entry','Exit','Net P&L all fees','Best move %','Giveback %','Reason'].forEach(v=>tr.append(element('th','',v)));
    table.append(tr);
    trades.forEach(t=>{
      const row=element('tr');
      [new Date(t.closed_at).toISOString?.()||String(t.closed_at),t.side,fmt(t.entry),fmt(t.exit),money(t.net_after_all_fees??t.net_after_exit_fee),fmt(t.max_favorable_excursion_pct,3),fmt(t.giveback_from_best_pct,3),t.reason].forEach(v=>row.append(element('td','',v)));
      table.append(row);
    });
    const scroller=element('div','agent-table-wrap');scroller.append(table);ledger.append(scroller);
  }
  root.append(ledger);
  const info=element('p','agent-meta','Estimated 0.04% taker fee per side and 0.02% adverse execution slippage per side are modeled. Stops are checked first on completed 1-minute bars; divergence exits use closed 2/3/5-minute candles. Best-price excursions are historical extremes, not achievable guaranteed fills. Results are hypothetical.');
  root.append(info);
  // Chart module owns all paper markers (main account and experimental lab).
  // Do NOT issue setMarkers here: doing so erased 100-strategy signals and
  // sometimes ran before chart candles finished loading.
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
    const seenProgress=Date.parse(s.agent_progress?.updated_at||'')||0;
    if(seen===latestRun && latestProgress&&seenProgress<latestProgress)return;
    latestRun=Math.max(latestRun,seen);
    latestProgress=seenProgress;
    lastFetchedAt=new Date().toLocaleTimeString();
    render(s,result.source);
  }catch(error){
    if(!latestRun){
      root.replaceChildren(element('p','agent-error','Paper account temporarily unavailable: '+error.message));
      if(flowRoot)flowRoot.replaceChildren(element('p','agent-error','Unable to synchronize agents: '+error.message));
    }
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
