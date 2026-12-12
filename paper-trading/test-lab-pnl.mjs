// Offline fee-aware strategy-lab P&L tests; not exchange fills.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {computeLabPnl,chooseLabMark,LAB_FEE_PER_SIDE,LAB_EXIT_SLIPPAGE} from './lab-pnl.mjs';
const near=(a,b)=>assert(Math.abs(a-b)<1e-8,String(a)+' != '+String(b));
assert.equal(LAB_FEE_PER_SIDE,.0004);
assert.equal(LAB_EXIT_SLIPPAGE,.0002);
const lab={total_net_usdt:.461688,total_opened:64,total_closed:15,
  open:{B:{side:'BUY',entry:100,quantity:1,opened_at_ms:1796176320000},
        S:{side:'SELL',entry:100,quantity:1,opened_at_ms:1796176320000}}};
const at101=computeLabPnl(lab,101);
const longExit=101*(1-.0002),shortExit=101*(1+.0002);
const longNet=longExit-100-100*.0004-longExit*.0004;
const shortNet=100-shortExit-100*.0004-shortExit*.0004;
near(at101.realized,.461688);
near(at101.unrealized,longNet+shortNet);
near(at101.total,.461688+longNet+shortNet);
assert.equal(at101.active,2);
assert.equal(at101.priced,2);
assert.equal(at101.winOpen,1);
assert.equal(at101.loseOpen,1);
assert.equal(at101.totalOpened,64);
assert.equal(at101.totalClosed,15);
assert.equal(computeLabPnl(lab,null).total,null);
assert.equal(computeLabPnl(lab,undefined).unrealized,null);
assert.equal(computeLabPnl(lab,NaN).unrealized,null);
assert.equal(computeLabPnl(lab,0).total,null);
const noOpen=computeLabPnl({total_net_usdt:4,open:{}},null);
assert.equal(noOpen.total,4);
assert.equal(noOpen.unrealized,0);
const invalid=computeLabPnl({total_net_usdt:4,open:{x:{side:'BUY',entry:100,quantity:0}}},101);
assert.equal(invalid.unpriced,1);
assert.equal(invalid.total,null);
assert.equal(invalid.realized,4);

const now=Date.parse('2026-12-02T01:58:24.000Z');
const state={last_run:new Date(now-60000).toISOString(),
  market_source:{price:3582.52,pair:'XAUTUSDT',market_type:'linear_perpetual',provider:'gate_futures'}};
const live={price:3583.77,receivedAt:now-2000,provider:'gate'};
assert.deepEqual(chooseLabMark(state,live,now),{price:3583.77,kind:'live_chart',at:now-2000});
const wrongVenue=chooseLabMark(state,{...live,provider:'binance'},now);
assert.equal(wrongVenue.kind,'recorded_backend');
assert.equal(wrongVenue.price,3582.52);
assert.equal(chooseLabMark(state,{...live,receivedAt:now-90000},now).kind,'recorded_backend');
assert.equal(chooseLabMark({...state,last_run:new Date(now-6*60000).toISOString()},live,now).kind,
  'stale_or_unavailable');
assert.equal(chooseLabMark({...state,market_source:{...state.market_source,market_type:'spot_proxy'}},live,now).kind,
  'wrong_market');
assert.equal(chooseLabMark({...state,market_source:{...state.market_source,pair:'BTCUSDT'}},live,now).price,null);

const panel=fs.readFileSync(new URL('./agents-panel.js',import.meta.url),'utf8');
const html=fs.readFileSync(new URL('../xaut-scalp.html',import.meta.url),'utf8');
assert(panel.includes("import {computeLabPnl,chooseLabMark} from './lab-pnl.mjs"));
assert(panel.includes("window.__xautUpdateLabPnl=quote=>"));
assert(panel.includes("appendMetric('LAB net modeled P&L"));
assert(panel.includes("appendMetric('LAB realized P&L"));
assert(panel.includes("appendMetric('LAB open estimated P&L"));
assert(panel.includes("Original $1,000 paper account (separate from strategy experiments)"));
assert(panel.includes("line(stats,'Original account net P&L'"));
assert(html.includes("window.__xautUpdateLabPnl(quote)"));
assert(html.includes("window.__xautLastChartQuote=quote"));
assert(html.includes("agents-panel.js?v=24"));
assert(panel.includes('Separate P&L table'));
assert(panel.includes('Gold structure scalp'));
assert(panel.includes("['VWAP + 8/21 EMA',trialLab]"));
console.log('Two independent strategy P&L ledgers, fee-aware and same-venue live marks: PASS');
