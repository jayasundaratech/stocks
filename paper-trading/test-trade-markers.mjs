// Offline browser-independent regression tests for actual paper-trade markers.
// Never manufacture a marker from scanner-only candidate signals.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {buildTradeMarkers} from './trade-markers.mjs';

const MS=1796176080000;
const SECS=Math.floor(MS/120000)*120;
const future=SECS+120;
const visible=[SECS-120,SECS,future];
const openVirtual=(id,side,when=MS)=>({
  strategy_id:id,name:"Research "+id,family:"trend",
  side,opened_at_ms:when,entry:3584.213014
});

const state={
  schema:1,mode:'paper',
  trades:[
    {side:'LONG',opened_at:MS-120000,closed_at:MS,
     entry:3580,exit:3585,net_after_all_fees:0.14}
  ],
  position:{side:'SHORT',opened_at:MS,entry:3584.213014},
  hedge_position:null,
  strategy_lab:{
    total_opened:16,total_closed:1,
    open:Object.fromEntries(Array.from({length:14},(_,i)=>[
      'S'+String(i+1).padStart(3,'0'),
      openVirtual('S'+String(i+1).padStart(3,'0'),'SELL')])),
    recent_closed:[{
      strategy_id:'S090',name:'Research S090',family:'range',
      side:'BUY',opened_at_ms:MS-120000,closed_at_ms:MS+120000,
      entry:3580,exit:3587,net_usdt:0.11
    }]
  },
  // Scanner-only candidates are NEVER trades.
  strategy_catalog_scan:{top_candidates:[{
    strategy_id:'S099',side:'BUY',time:MS,
    pattern:'test_candidate_not_filled'
  }]}
};

const {markers,summary}=buildTradeMarkers(state,visible);
assert.equal(summary.labEntriesOnChart,15);
assert.equal(summary.labExitsOnChart,1);
assert.equal(summary.mainEntriesOnChart,2);
assert.equal(summary.mainExitsOnChart,1);
assert.equal(summary.activeLab,14);
assert.equal(summary.offChartEvents,0);
assert.equal(markers.length,6);
assert(markers.every(m=>Number.isInteger(m.time)&&visible.includes(m.time)));
assert(markers.every((m,i)=>i===0||markers[i-1].time<=m.time));
const grouped=markers.find(m=>m.text==='LAB SHORT x14');
assert(grouped);
assert.equal(grouped.time,SECS);
assert.equal(grouped.shape,'arrowDown');
assert.equal(grouped.position,'aboveBar');
assert(markers.some(m=>m.text==='LAB LONG S090'));
assert(markers.some(m=>m.text.startsWith('LAB CLOSE LONG')));
assert(markers.some(m=>m.text==='PAPER SHORT'));
assert(!markers.some(m=>m.text.includes('S099')));

const {markers:off,summary:summaryOff}=buildTradeMarkers(state,[SECS+50000]);
assert.equal(off.length,0);
assert.equal(summaryOff.visibleEvents,0);
assert.equal(summaryOff.offChartEvents,19);

const {markers:empty}=buildTradeMarkers({strategy_catalog_scan:{
  signal_count:80}},visible);
assert.equal(empty.length,0,'Scanner signals must not appear as executed paper trades');

const {markers:odd}=buildTradeMarkers({
  strategy_lab:{open:{S023:openVirtual('S023','BUY',MS+60000)}}
},[SECS]);
assert.equal(odd[0].time,SECS,'Odd-minute paper fills map to containing 2m candle');

// Static integration checks: both asynchronous streams call the SAME owner.
const html=fs.readFileSync(new URL('../xaut-scalp.html',import.meta.url),'utf8');
const panel=fs.readFileSync(new URL('./agents-panel.js',import.meta.url),'utf8');
assert(html.includes("import {buildTradeMarkers,getLabOverlayState} from './paper-trading/trade-markers.mjs"));
assert(html.includes("window.__xautRenderTradeMarkers=(account)=>"));
assert(html.includes("window.__xautRenderTradeMarkers();"));
assert(html.includes("candles.setMarkers(markers);"));
assert(html.includes("id=\"trade-marker-status\""));
assert(panel.includes("window.__xautRenderTradeMarkers(s)"));
assert(!panel.includes("window.__xautScalpCandles.setMarkers("));
assert(panel.includes("Individual recent virtual trades"));
console.log('Main+lab trade markers, grouped entries/exits, loading-order redraw, no false signals: PASS');
