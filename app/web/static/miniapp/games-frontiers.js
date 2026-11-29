/* The expedition route of Космозвери, shared with the replay verifier. */
(() => {
  'use strict';

  function create(w, H) {
    w.frontier = {
      phase: 'play', tile: 30, oxygen: 36, maxOxygen: 36, cargo: [], team: [],
      capacity: 4, map: [], explored: [], sector: 0, moves: 0, scan: 0,
      saved: 0, merges: 0, cool: 0, chapter: w.journey?.chapter || 0,
    };
    w.details.frontierRules = 1;
    rescueMap(w, H);
  }

  function note(w, H, text) {
    w.frontier.toast = text;
    w.frontier.toastUntil = w.time + 2;
    H.emit(w, 'frontier', {text});
  }

  function rescueMap(w,H){
    const f=w.frontier;f.tile=30;f.explored=[30,24,31];f.oxygen=f.maxOxygen;
    // A connected grid; obstacles cost oxygen but never make a target unreachable.
    f.map=Array.from({length:36},(_,i)=>({kind:i===30?'base':i%6===0||i>=30?'path':H.random(w)<.22?'hazard':'path',level:0}));
    const slots=H.shuffled(w,Array.from({length:29},(_,i)=>i+1).filter(i=>i!==24));
    for(let n=0;n<9;n++)f.map[slots[n]]={kind:'beast',level:1+Math.floor(H.random(w)*Math.min(9,2+f.sector+f.chapter))};
    for(let n=9;n<12;n++)f.map[slots[n]]={kind:'air',level:0};
    f.map[30]={kind:'base',level:0};
  }
  function rescueMove(w,i,H){
    const f=w.frontier;if(f.cool||!Number.isInteger(i)||i<0||i>=36)return false;
    const x=f.tile%6,y=Math.floor(f.tile/6);if(Math.abs(i%6-x)+Math.abs(Math.floor(i/6)-y)!==1)return false;
    const t=f.map[i],cost=t.kind==='hazard'?(f.team.some(v=>v>=4)?1:3):1;
    if(t.kind==='beast'&&f.cargo.length>=f.capacity){note(w,H,'Рюкзак полон. Вернись на базу');return false;}
    f.tile=i;f.moves++;f.cool=.14;f.oxygen-=cost;
    for(const n of [i,i-6,i+6,i%6?i-1:-1,i%6<5?i+1:-1])if(n>=0&&n<36&&!f.explored.includes(n))f.explored.push(n);
    if(t.kind==='air'){f.oxygen=Math.min(f.maxOxygen,f.oxygen+12);t.kind='path';note(w,H,'Воздух +12');}
    if(t.kind==='beast'){f.cargo.push(t.level);t.kind='path';H.emit(w,'collect',{x:i%6*52+50,y:Math.floor(i/6)*48+90});}
    if(i===30){
      f.oxygen=f.maxOxygen;
      if(f.cargo.length){const points=f.cargo.reduce((a,v)=>a+v*12,0);w.score+=points;f.saved+=f.cargo.length;f.delivered=f.saved;
        f.team.push(...f.cargo);f.cargo=[];f.team=f.team.sort((a,b)=>b-a).slice(0,12);
        // Each pair becomes a stronger companion. Its passive applies next sortie.
        for(let v=1;v<9;v++)while(f.team.filter(n=>n===v).length>=2){f.team.splice(f.team.indexOf(v),1);f.team.splice(f.team.indexOf(v),1);f.team.push(v+1);f.merges++;}
        f.maxOxygen=36+Math.min(18,f.saved*2);f.capacity=Math.min(7,4+Math.floor(f.saved/6));
        note(w,H,'Спасено '+f.saved+' · +'+points);
        if(f.map.every(n=>n.kind!=='beast')){f.sector++;rescueMap(w,H);note(w,H,'Новый сектор '+(f.sector+1));}
      }
    }
    w.merges=f.merges;w.details.rescued=f.saved;
    if(f.oxygen<=0)H.end(w,'Воздух закончился. Спасённые звери в безопасности.');return true;
  }

  function step(w, H) {
    const f = w.frontier;
    f.cool = Math.max(0, f.cool - H.DT);
    if (ArcadeClock.time(w) >= (w.journey?.seconds || 240)) H.end(w, 'Экспедиция завершена');
    w.details.delivered = f.saved;
    w.details.damages = 0;
    w.details.rescued = f.saved;
    w.details.species = [...new Set(f.team)];
  }

  function input(w, action, H) {
    const f = w.frontier;
    if (action.type === 'cell') return rescueMove(w, action.i, H);
    if (action.type !== 'scan' || f.scan > w.time) return false;
    f.scan = w.time + 12;
    f.scanUntil = w.time + 3;
    note(w, H, 'Сектор просканирован');
    return true;
  }

  function tutorial(w) {
    w.frontier.map[24] = {kind: 'beast', level: 1};
    if (!w.frontier.explored.includes(24)) w.frontier.explored.push(24);
  }

  window.ArcadeFrontiers = {create, step, input, tutorial, tutorialDone: w => w.frontier.saved > 0};
})();
