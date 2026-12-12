// The browser and the isolated process use the same planner. No world log or stored routes.
import {digest, dock, openRoom, route, stops} from '../memory.mjs';

function unique(rows) {
  return rows.length===1 && rows[0].station!==null ? rows[0] : null;
}

export function plan(events, day, item) {
  const stopped = {day,item,status:'unknown',evidence:[],legs:[]};
  const seen = events.filter(e=>e.source==='seen');
  const first = unique(seen.filter(e=>e.day===day && e.item===item));
  if (!first) return stopped;
  const middle = unique(seen.filter(e=>e.day===day+1 && e.station===first.station));
  if (!middle) return stopped;
  const last = unique(seen.filter(e=>e.day===day+2 && e.item===middle.item));
  if (!last) return stopped;
  const evidence = [first,middle,last].map(({day,item,station,stamp})=>({day,item,station,stamp}));
  const legs = [route(dock,first.station), route(stops[first.station],last.station),
    route(dock,last.station).reverse()];
  return {day,item,status:'ready',evidence,legs};
}

export async function readTasks(raw,pin) {
  let events;
  if (raw.byteLength===2097152 && raw.every(n=>n===255)) {
    if (await digest(raw)!==pin) throw Error('integrity');
    events = [];
  } else {
    const room = await openRoom(raw,pin).catch(()=>{ throw Error('integrity'); });
    if (room.through!==4) throw Error('integrity');
    events = room.events;
  }
  return [1,2].flatMap(day=>[0,1,2,3].map(item=>plan(events,day,item)));
}
