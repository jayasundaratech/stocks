// XAUTUSDT read-only live paper position view. Never places orders.
// The paper ledger is authoritative for positions; price ticks are display-only.
export const FEE_PER_SIDE = 0.0004;
export const EXIT_SLIPPAGE = 0.0002;
export const PRICE_TICK_SIZE = 0.01; // Gate XAUTUSDT published tick size, Oct 2026
const STATE_MAX_AGE_MS = 8 * 60 * 1000;
const QUOTE_MAX_AGE_MS = 75 * 1000;

const valid = v => typeof v === 'number' && Number.isFinite(v);
const textNumber = (v, digits=2) => Number(v).toLocaleString('en-US',
  {minimumFractionDigits:digits, maximumFractionDigits:digits});
const asNum = value => Number(value);
const venueName = provider => provider === 'gate' ? 'gate_futures' :
  provider === 'binance' ? 'binance_futures' : provider;
const svgNS = 'http://www.w3.org/2000/svg';

export function estimatedNetForExit(position, referencePrice) {
  if (!position || !valid(referencePrice) || referencePrice <= 0) return null;
  const dir = position.side === 'LONG' ? 1 : position.side === 'SHORT' ? -1 : 0;
  const entry = asNum(position.entry);
  const qty = asNum(position.quantity);
  if (!dir || !valid(entry) || !valid(qty) || entry <= 0 || qty <= 0) return null;
  // A hypothetical exit, not an actual exchange fill; the entry price already
  // includes simulated entry slippage and the ledger recorded the entry fee.
  const simulatedExit = referencePrice * (1 - dir * EXIT_SLIPPAGE);
  const entryFee = valid(Number(position.entry_fee))
    ? Number(position.entry_fee) : entry * qty * FEE_PER_SIDE;
  const exitFee = simulatedExit * qty * FEE_PER_SIDE;
  return dir * (simulatedExit - entry) * qty - exitFee - entryFee;
}

export function pricePnlBreakdown(position, referencePrice) {
  if (!position || !valid(referencePrice) || referencePrice <= 0) return null;
  const dir = position.side==='LONG'?1:position.side==='SHORT'?-1:0;
  const entry=Number(position.entry),qty=Number(position.quantity);
  if (!dir || !valid(entry) || !valid(qty) || entry<=0 || qty<=0)return null;
  const gross=dir*(referencePrice-entry)*qty;
  const exitSlip=referencePrice*qty*EXIT_SLIPPAGE;
  const hypotheticalFill=referencePrice*(1-dir*EXIT_SLIPPAGE);
  const entryFee=Number.isFinite(Number(position.entry_fee))
    ? Number(position.entry_fee) : entry*qty*FEE_PER_SIDE;
  const exitFee=hypotheticalFill*qty*FEE_PER_SIDE;
  const costs=exitSlip+entryFee+exitFee;
  return {priceGap:dir*(referencePrice-entry),ticks:dir*(referencePrice-entry)/PRICE_TICK_SIZE,
    gross,slippage:exitSlip,fees:entryFee+exitFee,costs,net:gross-costs};
}

export function computePositionView(position, quote, options={}) {
  if (!position) return null;
  const side = position.side;
  const entry = asNum(position.entry), stop = asNum(position.stop);
  const qty = asNum(position.quantity);
  const openedAt = asNum(position.opened_at);
  if (!(side === 'LONG' || side === 'SHORT') ||
      ![entry, stop, qty, openedAt].every(valid) ||
      entry <= 0 || stop <= 0 || qty <= 0 || openedAt <= 0) return null;

  const direction = side === 'LONG' ? 1 : -1;
  // +0.60% is an informational review level, NOT a limit take-profit order.
  const savedReview = asNum(position.profit_review_price ?? position.target);
  const review = valid(savedReview) && savedReview > 0 ? savedReview
    : entry * (1 + direction * 0.006);
  const now = options.nowMs ?? Date.now();
  const stateAt = Date.parse(options.stateLastRun || '');
  const stateAge = now - stateAt;
  const stateFresh = valid(stateAt) && stateAge >= -60000 && stateAge <= STATE_MAX_AGE_MS;
  const price = quote && asNum(quote.price);
  const quoteTime = quote && asNum(quote.receivedAt);
  const quoteAge = now - quoteTime;
  const quoteFresh = valid(price) && price > 0 &&
    valid(quoteTime) && quoteAge >= -30000 && quoteAge <= QUOTE_MAX_AGE_MS;

  const source = position.market_source;
  const recordedVenue = typeof source === 'string' ? source : source?.provider;
  const sameVenue = Boolean(recordedVenue) &&
    recordedVenue === venueName(quote?.provider);
  const live = stateFresh && quoteFresh && sameVenue;
  const breakdown = live ? pricePnlBreakdown(position, price) : null;
  const currentNet = breakdown ? breakdown.net : null;
  const stopNet = estimatedNetForExit(position, stop);
  const reviewNet = estimatedNetForExit(position, review);

  let label = 'LIVE PAPER ESTIMATE';
  if (!stateFresh) label = 'SAVED ACCOUNT STATE STALE';
  else if (!sameVenue) label = 'QUOTE VENUE DIFFERS FROM PAPER TRADE';
  else if (!quoteFresh) label = 'WAITING FOR FRESH MARKET PRICE';

  return {side, direction, entry, stop, review, qty, openedAt, price,
    live, stateFresh, quoteFresh, sameVenue, label, currentNet, breakdown,
    quoteAt: quote?.receivedAt,
    stopNet, reviewNet, isTrailing: Boolean(position.trailing_active),
    venue: recordedVenue || 'unknown'};
}

function makeSvg(tag, attrs) {
  const el=document.createElementNS(svgNS,tag);
  for(const [name,value] of Object.entries(attrs))el.setAttribute(name,String(value));
  return el;
}

export function createPaperPositionOverlay({chart, candles, mount}) {
  if (!chart || !candles || !mount) throw new Error('Chart is required');
  const svg = makeSvg('svg', {'class':'paper-position-zones',
    'aria-hidden':'true', 'preserveAspectRatio':'none'});
  const hud=document.createElement('aside');
  hud.className='paper-position-hud';
  hud.hidden=true;
  hud.setAttribute('aria-label','Open simulated XAUTUSDT position');
  const title=document.createElement('div'), pnl=document.createElement('strong'),
        prices=document.createElement('div'), breakdown=document.createElement('div'),
        levels=document.createElement('div'),status=document.createElement('small');
  title.className='paper-position-title';
  pnl.className='paper-position-pnl';
  prices.className='paper-position-prices';
  breakdown.className='paper-position-breakdown';
  levels.className='paper-position-prices';
  status.className='paper-position-status';
  hud.append(title,pnl,prices,breakdown,levels,status);
  mount.replaceChildren(svg,hud);

  let latestState=null,latestQuote=null,lines=[],lineIdentity='';
  const line = (price,color,name,dashed=false) => candles.createPriceLine({
    price,color,lineWidth:dashed ? 1 : 2,
    lineStyle:dashed ? 2 : 0,
    axisLabelVisible:true,title:name,
  });
  function updatePriceLines(view) {
    const sr=latestState?.live_structure;
    const uniqueStructure=mount.id!=='paper-hedge-overlay' && sr?.status==='ok';
    const supp=uniqueStructure && sr.support && Math.abs(sr.support/view?.entry-1)<=0.015
      ? sr.support : null;
    const res=uniqueStructure && sr.resistance && Math.abs(sr.resistance/view?.entry-1)<=0.015
      ? sr.resistance : null;
    const signature=view ? [
      view.openedAt,view.side,view.entry,view.stop,view.review,supp,res
    ].join('|') : '';
    if (signature===lineIdentity)return;
    for(const item of lines)candles.removePriceLine(item);
    lines=[];lineIdentity=signature;
    if (!view)return;
    lines.push(line(view.entry,'#66b4ff','ENTRY'));
    lines.push(line(view.stop,'#ef6874','STOP'));
    lines.push(line(view.review,'#35bd88','REVIEW',true));
    if(supp)lines.push(line(supp,'#c6ac70','S 2m',true));
    if(res)lines.push(line(res,'#b88ace','R 2m',true));
  }
  function addZone(x0,x1,y0,y1,color,plotH) {
    if (![x0,x1,y0,y1].every(valid))return;
    const top=Math.max(0,Math.min(y0,y1));
    const bottom=Math.min(plotH,Math.max(y0,y1));
    if (bottom<=top || x1-x0<1)return;
    svg.append(makeSvg('rect',{x:x0,y:top,width:x1-x0,
      height:bottom-top,fill:color}));
  }
  function render() {
    const view=computePositionView(latestState?.position,latestQuote,
      {stateLastRun:latestState?.last_run});
    updatePriceLines(view);
    if (!view) {
      hud.hidden=true;svg.replaceChildren();return;
    }
    hud.hidden=false;
    title.textContent=view.side+' · OPEN PAPER POSITION · '+textNumber(view.qty,5)+' XAUT';
    pnl.textContent=view.live
      ? (view.currentNet>=0?'+':'−')+'$'+textNumber(Math.abs(view.currentNet))+' estimated net'
      : 'Net P&L unavailable';
    pnl.classList.toggle('paper-pnl-profit',view.live && view.currentNet>=0);
    pnl.classList.toggle('paper-pnl-loss',view.live && view.currentNet<0);
    const moneySigned=value=>value===null ? '—' :
      (value>=0?'+':'−')+'$'+textNumber(Math.abs(value));
    prices.textContent='ENTRY '+textNumber(view.entry,3)+
      '  ·  STOP '+textNumber(view.stop,3)+' ('+moneySigned(view.stopNet)+' est)' +
      '  ·  REVIEW '+textNumber(view.review,3)+' ('+moneySigned(view.reviewNet)+' est; not an order)';
    if(view.live){
      const b=view.breakdown;
      const movement=(b.priceGap>=0?'+':'−')+textNumber(Math.abs(b.priceGap),4);
      const gross=(b.gross>=0?'+':'−')+'
    status.textContent=view.label+
      (view.live?' · projected after simulated fees/slippage':' · levels from last saved paper trade')+
      (view.isTrailing?' · TRAILING STOP ACTIVE':'')+
      (latestState?.error?' · BACKEND ERROR REPORTED':'');
    svg.replaceChildren();
    if(!latestQuote || !view.sameVenue)return;
    const plotW=chart.timeScale().width();
    const plotH=mount.clientHeight;
    const openTime=Math.floor(view.openedAt/120000)*120;
    const openX=chart.timeScale().timeToCoordinate(openTime);
    const latestCandle=latestQuote.candleTime;
    const lastX=valid(latestCandle)
      ? chart.timeScale().timeToCoordinate(latestCandle) : null;
    if(!valid(plotW) || plotW<60)return;
    const x0=valid(openX)?Math.min(plotW-34,Math.max(4,openX)):4;
    const x1=valid(lastX)
      ? Math.max(x0+16,Math.min(plotW-4,lastX+8))
      : Math.max(x0+16,plotW-14);
    const entryY=candles.priceToCoordinate(view.entry);
    const stopY=candles.priceToCoordinate(view.stop);
    const reviewY=candles.priceToCoordinate(view.review);
    svg.setAttribute('viewBox','0 0 '+mount.clientWidth+' '+plotH);
    addZone(x0,x1,entryY,reviewY,'rgba(48,190,123,0.18)',plotH);
    addZone(x0,x1,entryY,stopY,'rgba(235,85,105,0.16)',plotH);
    if(valid(entryY))svg.append(makeSvg('line',{x1:x0,y1:entryY,x2:x1,y2:entryY,
      stroke:'#66b4ff','stroke-width':'1.4','stroke-dasharray':'5 4'}));
  }

  const onRange=()=>render();
  chart.timeScale().subscribeVisibleTimeRangeChange(onRange);
  return {
    setPaperState(value) {latestState=value;render();},
    setMarketQuote(value) {latestQuote=value;render();},
    render,
    destroy() {
      chart.timeScale().unsubscribeVisibleTimeRangeChange(onRange);
      for(const item of lines)candles.removePriceLine(item);
      lines=[];mount.replaceChildren();
    }
  };
}
+textNumber(Math.abs(b.gross));
      const stamp=new Date(view.quoteAt-7*3600000).toISOString().slice(11,19);
      breakdown.textContent='QUOTE '+textNumber(view.price,2)+' @ '+stamp+
        ' UTC−7 · price move '+movement+' USDT (~'+textNumber(Math.abs(b.ticks),0)+
        ' ticks × $0.01) · gross '+gross+' − modeled fees/slip 
    status.textContent=view.label+
      (view.live?' · projected after simulated fees/slippage':' · levels from last saved paper trade')+
      (view.isTrailing?' · TRAILING STOP ACTIVE':'')+
      (latestState?.error?' · BACKEND ERROR REPORTED':'');
    svg.replaceChildren();
    if(!latestQuote || !view.sameVenue)return;
    const plotW=chart.timeScale().width();
    const plotH=mount.clientHeight;
    const openTime=Math.floor(view.openedAt/120000)*120;
    const openX=chart.timeScale().timeToCoordinate(openTime);
    const latestCandle=latestQuote.candleTime;
    const lastX=valid(latestCandle)
      ? chart.timeScale().timeToCoordinate(latestCandle) : null;
    if(!valid(plotW) || plotW<60)return;
    const x0=valid(openX)?Math.min(plotW-34,Math.max(4,openX)):4;
    const x1=valid(lastX)
      ? Math.max(x0+16,Math.min(plotW-4,lastX+8))
      : Math.max(x0+16,plotW-14);
    const entryY=candles.priceToCoordinate(view.entry);
    const stopY=candles.priceToCoordinate(view.stop);
    const reviewY=candles.priceToCoordinate(view.review);
    svg.setAttribute('viewBox','0 0 '+mount.clientWidth+' '+plotH);
    addZone(x0,x1,entryY,reviewY,'rgba(48,190,123,0.18)',plotH);
    addZone(x0,x1,entryY,stopY,'rgba(235,85,105,0.16)',plotH);
    if(valid(entryY))svg.append(makeSvg('line',{x1:x0,y1:entryY,x2:x1,y2:entryY,
      stroke:'#66b4ff','stroke-width':'1.4','stroke-dasharray':'5 4'}));
  }

  const onRange=()=>render();
  chart.timeScale().subscribeVisibleTimeRangeChange(onRange);
  return {
    setPaperState(value) {latestState=value;render();},
    setMarketQuote(value) {latestQuote=value;render();},
    render,
    destroy() {
      chart.timeScale().unsubscribeVisibleTimeRangeChange(onRange);
      for(const item of lines)candles.removePriceLine(item);
      lines=[];mount.replaceChildren();
    }
  };
}
+
        textNumber(b.costs)+' = net '+moneySigned(b.net);
    }else breakdown.textContent='Awaiting matching fresh same-venue quote; P&L not current.';
    const sr=latestState?.live_structure;
    levels.textContent=sr?.status==='ok'
      ? 'Confirmed 2m pivots · Support '+(sr.support?textNumber(sr.support,2):'unconfirmed')+
        ' · Resistance '+(sr.resistance?textNumber(sr.resistance,2):'unconfirmed')+
        ' · ATR '+textNumber(sr.atr_2m,2)
      : '2m support/resistance pending verified closed-candle pivots';
    status.textContent=view.label+
      (view.live?' · projected after simulated fees/slippage':' · levels from last saved paper trade')+
      (view.isTrailing?' · TRAILING STOP ACTIVE':'')+
      (latestState?.error?' · BACKEND ERROR REPORTED':'');
    svg.replaceChildren();
    if(!latestQuote || !view.sameVenue)return;
    const plotW=chart.timeScale().width();
    const plotH=mount.clientHeight;
    const openTime=Math.floor(view.openedAt/120000)*120;
    const openX=chart.timeScale().timeToCoordinate(openTime);
    const latestCandle=latestQuote.candleTime;
    const lastX=valid(latestCandle)
      ? chart.timeScale().timeToCoordinate(latestCandle) : null;
    if(!valid(plotW) || plotW<60)return;
    const x0=valid(openX)?Math.min(plotW-34,Math.max(4,openX)):4;
    const x1=valid(lastX)
      ? Math.max(x0+16,Math.min(plotW-4,lastX+8))
      : Math.max(x0+16,plotW-14);
    const entryY=candles.priceToCoordinate(view.entry);
    const stopY=candles.priceToCoordinate(view.stop);
    const reviewY=candles.priceToCoordinate(view.review);
    svg.setAttribute('viewBox','0 0 '+mount.clientWidth+' '+plotH);
    addZone(x0,x1,entryY,reviewY,'rgba(48,190,123,0.18)',plotH);
    addZone(x0,x1,entryY,stopY,'rgba(235,85,105,0.16)',plotH);
    if(valid(entryY))svg.append(makeSvg('line',{x1:x0,y1:entryY,x2:x1,y2:entryY,
      stroke:'#66b4ff','stroke-width':'1.4','stroke-dasharray':'5 4'}));
  }

  const onRange=()=>render();
  chart.timeScale().subscribeVisibleTimeRangeChange(onRange);
  return {
    setPaperState(value) {latestState=value;render();},
    setMarketQuote(value) {latestQuote=value;render();},
    render,
    destroy() {
      chart.timeScale().unsubscribeVisibleTimeRangeChange(onRange);
      for(const item of lines)candles.removePriceLine(item);
      lines=[];mount.replaceChildren();
    }
  };
}
