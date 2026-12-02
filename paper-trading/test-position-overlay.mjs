// Offline regression tests for live paper-position overlay math and wiring.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {getLabOverlayState} from './trade-markers.mjs';

const code=fs.readFileSync(new URL('./position-overlay.js',import.meta.url),'utf8');
const {estimatedNetForExit,pricePnlBreakdown,computePositionView,createPaperPositionOverlay} =
  await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const now=Date.parse('2026-11-30T23:30:00.000Z');
const age=secs=>now-secs*1000;
const pos=(side,extra={})=>({
  side,entry:100,stop:side==='LONG'?99.7:100.3,
  profit_review_price:side==='LONG'?100.6:99.4,
  quantity:2,opened_at:age(120),entry_fee:0.08,
  market_source:{provider:'gate_futures',market_type:'linear_perpetual',pair:'XAUTUSDT'},
  ...extra,
});
const source=position=>({position,last_run:new Date(age(30)).toISOString()});
const liveSource=position=>({position,last_run:new Date().toISOString()});
const feed=price=>({price,provider:'gate',receivedAt:age(2),candleTime:Math.floor(age(30)/120000)*120});
const settings={nowMs:now,stateLastRun:new Date(age(30)).toISOString()};

assert.equal(computePositionView(null,feed(100),settings),null);
assert.equal(computePositionView({side:'LONG',entry:0,stop:99,quantity:1,opened_at:age(60)},feed(100),settings),null);
const long=computePositionView(pos('LONG'),feed(100.5),settings);
const short=computePositionView(pos('SHORT'),feed(99.5),settings);
assert.equal(long.live,true);
assert.equal(short.live,true);
assert.equal(long.side,'LONG');
assert.equal(short.side,'SHORT');
assert.equal(long.stop,99.7);
assert.equal(short.stop,100.3);
assert.equal(long.review,100.6);
assert.equal(short.review,99.4);
assert(long.currentNet>0 && short.currentNet>0);
assert(long.reviewNet>long.currentNet && short.reviewNet>short.currentNet);
assert(long.stopNet<0 && short.stopNet<0);
assert(Math.abs(long.currentNet-estimatedNetForExit(pos('LONG'),100.5))<1e-10);
assert(Math.abs(short.currentNet-estimatedNetForExit(pos('SHORT'),99.5))<1e-10);
assert(estimatedNetForExit(pos('LONG'),100)<0);
assert(estimatedNetForExit(pos('SHORT'),100)<0);
// The XAUT screenshot looked "wrong" only because 0.1614 XAUT exposure,
// 0.04% fee per side and 0.02% slippage reduce the gross price-gap gain.
const recorded={side:'SHORT',entry:3633.783098,quantity:.1614035,entry_fee:.234602};
const actual=pricePnlBreakdown(recorded,3625.46);
assert(Math.abs(actual.priceGap-8.323098)<1e-6);
assert(Math.abs(actual.ticks-832.3098)<.001);
assert(Math.abs(actual.gross-1.343377148)<1e-6);
assert(Math.abs(actual.costs-.585745973)<.00001);
assert(Math.abs(actual.net-.757631175)<.00001);
assert(Math.abs(estimatedNetForExit(recorded,3625.46)-actual.net)<1e-8);
const review=pricePnlBreakdown(recorded,3611.980399412);
assert(Math.abs(review.net-2.934591456)<.00001);
assert(!computePositionView(pos('LONG'),{...feed(100.5),provider:'binance'},settings).live);
assert(!computePositionView(pos('LONG'),{...feed(100.5),receivedAt:age(80)},settings).live);
assert(!computePositionView(pos('LONG'),feed(100.5),
  {nowMs:now,stateLastRun:new Date(age(9*60)).toISOString()}).live);
assert(!computePositionView(pos('LONG'),null,settings).live);
assert.equal(computePositionView(pos('SHORT'),feed(99.5),
  {nowMs:now,stateLastRun:new Date(age(9*60)).toISOString()}).label,
  'SAVED ACCOUNT STATE STALE');

// Tiny DOM/chart implementation catches accidental incorrect integration calls.
// This does not claim to reproduce TradingView or browser rendering.
class FakeNode{
  constructor(){this.children=[];this.attributes={};this.hidden=false;
    this.clientWidth=760;this.clientHeight=450;this.textContent='';
    this.classList={toggle() {}};}
  setAttribute(k,v){this.attributes[k]=v;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=[...nodes];}
}
globalThis.document={
  createElement:()=>new FakeNode(),
  createElementNS:()=>new FakeNode(),
};
const mount=new FakeNode();
const lines=[];
const series={
  createPriceLine(options){const obj={...options};lines.push(obj);return obj;},
  removePriceLine(item){const i=lines.indexOf(item);if(i>=0)lines.splice(i,1);},
  priceToCoordinate(price){return 250+(100-price)*50;},
};
let rangeCallback=null;
const timeScale={
  width(){return 690;},
  timeToCoordinate(){return 340;},
  subscribeVisibleTimeRangeChange(cb){rangeCallback=cb;},
  unsubscribeVisibleTimeRangeChange(cb){if(cb===rangeCallback)rangeCallback=null;},
};
const chart={timeScale(){return timeScale;}};
const overlay=createPaperPositionOverlay({chart,candles:series,mount});
overlay.setPaperState(liveSource(pos('LONG')));
overlay.setMarketQuote({...feed(100.5),receivedAt:Date.now()});
// A current ledger snapshot and a fresh same-venue quote permit the active zones.
assert.equal(lines.length,3);
assert.deepEqual(lines.map(x=>x.title),['ENTRY','STOP','REVIEW']);
assert.equal(mount.children.length,2);
assert.equal(mount.children[1].hidden,false);
assert(mount.children[1].children[2].textContent.includes('not an order'));
assert(mount.children[1].children[3].textContent.includes('Awaiting matching fresh'));
overlay.setPaperState(liveSource(pos('LONG',{profit_guard_floor_net:0.42})));
assert(mount.children[1].children[5].textContent.includes('PAPER profit guard floor +$0.42'));
assert(mount.children[1].children[5].textContent.includes('not guaranteed'));
// A stale ledger must NOT keep displaying a green profit zone or trade lines.
overlay.setPaperState(source(pos('LONG')));
assert.equal(lines.length,0,'Stale active positions must not leave price lines');
assert.equal(mount.children[0].children.length,0,'Stale positions must not leave risk/reward rectangles');
assert(mount.children[1].children[3].textContent.includes('TRADING ENGINE STATE STALE'));
assert(mount.children[1].children[3].textContent.includes('historic'));
assert(mount.children[1].children[1].textContent.includes('Net P&L unavailable'));
overlay.setPaperState({position:null,last_run:new Date().toISOString()});
assert.equal(lines.length,0);
assert.equal(mount.children[1].hidden,true);
// The new high-frequency lab must restore the same entry/stop/green target
// and red risk zone for a genuine active virtual strategy, not scanner ideas.
const labTrade={
  side:'SELL',entry:100,stop:100.3,target:99.4,quantity:1,
  opened_at_ms:age(120),strategy_id:'S088',name:'EMA paper trial'
};
const labState={...liveSource(null),
  market_source:{provider:'gate_futures',market_type:'linear_perpetual',pair:'XAUTUSDT'},
  strategy_lab:{open:{S088:labTrade},recent_closed:[]}};
const adapted=getLabOverlayState(labState,'S088');
assert.equal(adapted.position.side,'SHORT');
assert.equal(adapted.position.entry,100);
assert.equal(adapted.position.stop,100.3);
assert.equal(adapted.position.target,99.4);
assert.equal(adapted.position.strategy_id,'S088');
assert.equal(adapted.position.origin,'strategy_lab_paper_trial');
assert.equal(adapted.position.market_source,'gate_futures');
const labView=computePositionView(adapted.position,feed(99.5),settings);
assert.equal(labView.isLab,true);
assert.equal(labView.review,99.4);
assert(labView.stopNet<0);
assert(labView.reviewNet>0);
overlay.setPaperState(adapted);
assert.deepEqual(lines.map(x=>x.title),['LAB ENTRY','LAB STOP','LAB TARGET']);
assert(mount.children[1].children[0].textContent.includes('LAB S088'));
assert(mount.children[1].children[2].textContent.includes('TARGET'));
assert(!mount.children[1].children[2].textContent.includes('REVIEW'));
assert(mount.children[1].children[4].textContent.includes('No exchange order'));
const rectangles=mount.children[0].children.filter(x=>x.attributes.fill);
assert.equal(rectangles.length,2,'Saved LAB SHORT stop/target must draw red and green risk/reward rectangles');
assert(rectangles.some(x=>x.attributes.fill.includes('48,190,123')));
assert(rectangles.some(x=>x.attributes.fill.includes('235,85,105')));
const hidden=getLabOverlayState(labState,'none');
assert.equal(hidden.position,null);
overlay.setPaperState(hidden);
assert.equal(lines.length,0);
assert.equal(mount.children[1].hidden,true);
assert.equal(getLabOverlayState({strategy_catalog_scan:{signal_count:80}}).position,null);
overlay.destroy();
assert.equal(rangeCallback,null);

const html=fs.readFileSync(new URL('../xaut-scalp.html',import.meta.url),'utf8');
const panel=fs.readFileSync(new URL('./agents-panel.js',import.meta.url),'utf8');
assert(html.includes("createPaperPositionOverlay"));
assert(html.includes("window.__xautApplyPaperState"));
assert(html.includes("paper-lab-overlay"));
assert(html.includes("lab-position-select"));
assert(html.includes("getLabOverlayState(account,selected||'none')"));
assert(html.includes("labOverlay.setMarketQuote(quote)"));
assert(html.includes("positionOverlay.setMarketQuote"));
assert(panel.includes("window.__xautLatestPaperAccount=s"));
assert(html.includes("trade-markers.mjs"));
assert(html.includes("window.__xautRenderTradeMarkers"));
assert(panel.includes("window.__xautRenderTradeMarkers(s)"));
assert(!panel.includes("window.__xautScalpCandles.setMarkers("));
assert(panel.includes("UNCALIBRATED; NOT win probability"));
assert(panel.includes("Closed 2m EMA trend: "));
assert(!panel.includes("stance+' · '+confidence+'%'"));

console.log('Paper overlay math, venue/freshness checks, price-lines and UI wiring passed.');
