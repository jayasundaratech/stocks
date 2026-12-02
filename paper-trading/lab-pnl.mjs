// Read-only, fee-aware P&L for *independent* experimental strategy trials.
// Matches strategy_lab.py: $100 virtual notional per trial, 0.04% taker
// fees per side and 0.02% adverse exit slippage. Not an account balance.
export const LAB_FEE_PER_SIDE=0.0004;
export const LAB_EXIT_SLIPPAGE=0.0002;
const finitePositive=x=>typeof x==='number'&&Number.isFinite(x)&&x>0;

export function computeLabPnl(lab, referencePrice){
  const state=lab||{};
  const realized=typeof state.total_net_usdt==='number'&&Number.isFinite(state.total_net_usdt)
    ? state.total_net_usdt : 0;
  const open=Object.values(state.open||{});
  const priceOk=finitePositive(referencePrice);
  if(!priceOk){
    return {realized,unrealized:open.length?null:0,total:open.length?null:realized,active:open.length,
      priced:0,unpriced:open.length,winOpen:0,loseOpen:0,
      totalOpened:Number(state.total_opened||0),totalClosed:Number(state.total_closed||0)};
  }
  let unrealized=0,priced=0,unpriced=0,winOpen=0,loseOpen=0;
  for(const p of open){
    const direction=p.side==='BUY'?1:p.side==='SELL'?-1:0;
    if(!direction||!finitePositive(p.entry)||!finitePositive(p.quantity)){
      unpriced++;continue;
    }
    const assumedExit=referencePrice*(1-direction*LAB_EXIT_SLIPPAGE);
    const pnl=direction*(assumedExit-p.entry)*p.quantity-
      p.entry*p.quantity*LAB_FEE_PER_SIDE-
      assumedExit*p.quantity*LAB_FEE_PER_SIDE;
    if(!Number.isFinite(pnl)){unpriced++;continue;}
    unrealized+=pnl;
    priced++;
    if(pnl>0)winOpen++;
    else loseOpen++;
  }
  // If any position could not be priced, do not present a partial sum as
  // complete lab P&L. Realized fills are still independently reliable.
  return {realized,unrealized:unpriced?null:unrealized,
    total:unpriced?null:realized+unrealized,
    active:open.length,priced,unpriced,winOpen,loseOpen,
    totalOpened:Number(state.total_opened||0),totalClosed:Number(state.total_closed||0)};
}

export function chooseLabMark(state,chartQuote,now=Date.now()){
  const last=state?.last_run?Date.parse(state.last_run):NaN;
  const recorded=state?.market_source;
  if(recorded?.market_type!=='linear_perpetual'||recorded?.pair!=='XAUTUSDT')
    return {price:null,kind:'wrong_market',at:null};
  const chartProvider=chartQuote?.provider==='gate'?'gate_futures':
                      chartQuote?.provider==='binance'?'binance_futures':null;
  const age=now-Number(chartQuote?.receivedAt);
  const backendAge=now-last;
  const stateFresh=Number.isFinite(backendAge)&&backendAge>=-60000&&backendAge<=5*60000;
  const freshQuote=stateFresh&&chartProvider&&chartProvider===recorded?.provider&&
    finitePositive(chartQuote.price)&&Number.isFinite(age)&&age>=-30000&&age<=75000;
  if(freshQuote){
    return {price:chartQuote.price,kind:'live_chart',at:Number(chartQuote.receivedAt)};
  }
  if(stateFresh&&finitePositive(recorded?.price)){
    return {price:recorded.price,kind:'recorded_backend',at:last};
  }
  return {price:null,kind:'stale_or_unavailable',at:null};
}
