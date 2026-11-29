/* Canvas and controls for the Cosmos rescue expedition. */
(() => {
  'use strict';
  const palette=['#ffd480','#b9df87','#e79fc4','#73c9d3','#b4a3ef','#f5a77b','#85d3a8','#a9d8ef','#f3d271','#d18ce0','#99d1bd','#b0bbf0'];
  const py=(c,y)=>c._local?y:y*(c._stretch||1)+(c._offset||0);
  function round(c,x,y,w,h,r,color){c.fillStyle=color;c.beginPath();c.roundRect(x,py(c,y),w,c._local?h:h*(c._stretch||1),r);c.fill();}
  function disk(c,x,y,r,color){c.fillStyle=color;c.beginPath();c.arc(x,py(c,y),r,0,Math.PI*2);c.fill();}
  function line(c,points,color,width=2){c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,py(c,y)):c.moveTo(x,py(c,y)));c.strokeStyle=color;c.lineWidth=width;c.lineCap='round';c.stroke();}
  function label(c,t,x,y,size=18,color='#f5f7e8',align='center'){
    c.save();c.font=`750 ${size}px "Segoe UI",sans-serif`;c.textAlign=align;c.textBaseline='middle';c.lineJoin='round';c.lineWidth=4;c.strokeStyle='#142f3fe6';c.strokeText(t,x,py(c,y));c.fillStyle=color;c.fillText(t,x,py(c,y));c.restore();
  }
  function creature(c,x,y,level,size=21,time=0){
    const n=Math.max(0,level)%12,h=palette[n],local=c._local;c.save();c.translate(x,py(c,y));c._local=true;c.rotate(Math.sin(time*2+n)*.04);
    c.scale(size/24,size/24);c.fillStyle='#091c2933';c.beginPath();c.ellipse(0,23,22,5,0,0,7);c.fill();
    if(n===7||n===11){disk(c,-19,-4,16,h);disk(c,19,-4,16,h);disk(c,0,-20,17,h);}
    if(n%3===0){line(c,[[-12,-13],[-22,-25],[-6,-20]],h,8);line(c,[[12,-13],[22,-25],[6,-20]],h,8);}
    if(n%3===1){disk(c,-14,-16,10,h);disk(c,14,-16,10,h);disk(c,-14,-16,5,'#f7e5b6');disk(c,14,-16,5,'#f7e5b6');}
    if(n%3===2){c.fillStyle=h;c.beginPath();c.ellipse(-23,5,12,7,-.5,0,7);c.ellipse(23,5,12,7,.5,0,7);c.fill();}
    const g=c.createRadialGradient(-8,-10,2,0,4,31);g.addColorStop(0,'#fff3d8');g.addColorStop(.32,h);g.addColorStop(1,'#476478');
    round(c,-22,-19,44,43,n%2?17:12,g);disk(c,-10,-1,7,'#fff9e7');disk(c,10,-1,7,'#fff9e7');
    if(n===1){c.fillStyle='#bb7e96';c.beginPath();c.ellipse(0,-20,28,15,0,Math.PI,Math.PI*2);c.fill();disk(c,-12,-26,4,'#f5ddb3');disk(c,9,-29,4,'#f5ddb3');}
    if(n===2){line(c,[[0,-20],[5,-32],[15,-31]],'#7dba72',5);c.fillStyle='#e3a75c';c.beginPath();c.moveTo(1,4);c.lineTo(14,8);c.lineTo(1,12);c.fill();}
    if(n===4||n===6){c.fillStyle=h;c.beginPath();c.moveTo(-18,7);c.lineTo(-37,-6);c.lineTo(-31,19);c.lineTo(-18,18);c.moveTo(18,7);c.lineTo(37,-6);c.lineTo(31,19);c.lineTo(18,18);c.fill();}
    if(n===8){for(let i=0;i<8;i++){const a=i*Math.PI/4;line(c,[[Math.cos(a)*28,Math.sin(a)*28],[Math.cos(a)*33,Math.sin(a)*33]],'#f7dc79',4);}}
    if(n===10){c.fillStyle='#f2e7bf';c.beginPath();c.moveTo(-6,-18);c.lineTo(2,-37);c.lineTo(10,-17);c.fill();}
    disk(c,-9,0,3,'#253e49');disk(c,11,0,3,'#253e49');disk(c,-10,-2,1,'white');disk(c,10,-2,1,'white');
    line(c,[[-4,12],[0,14],[4,12]],'#38515c',2);disk(c,-16,9,3,'#f3ae9b');disk(c,16,9,3,'#f3ae9b');
    if(n>=4){line(c,[[-8,-21],[-4,-31],[1,-22],[6,-30],[10,-20]],'#f8d173',4);}
    if(n>=8){disk(c,0,-29,4,'#fbefbc');line(c,[[-23,18],[-32,27]],h,6);line(c,[[23,18],[32,27]],h,6);}
    c.restore();c._local=local;
  }
  function palm(c,x,y,size=1){const local=c._local;c.save();c.translate(x,py(c,y));c._local=true;c.scale(size,size);line(c,[[0,12],[4,-13],[0,-25]],'#aa8252',6);
    for(let i=0;i<5;i++){const a=i*1.1;c.fillStyle=i%2?'#83ba68':'#467b56';c.beginPath();c.ellipse(Math.cos(a)*14,-25+Math.sin(a)*8,21,7,a,0,7);c.fill();}c.restore();c._local=local;}

  function scene(c) {
    const height = c.canvas.height / 2;
    const gradient = c.createLinearGradient(0, 0, 0, height);
    ['#143e3b', '#316854', '#599262'].forEach((color, i) => gradient.addColorStop(i / 2, color));
    c.fillStyle = gradient;
    c.fillRect(0, 0, 360, height);
    for (let i = 0; i < 19; i++) {
      const x = (i * 83) % 360, y = 68 + (i * 49) % 352;
      disk(c, x, y, 10 + i % 4 * 4, '#94c98412');
      if (i % 3 === 0) palm(c, x, y, .55);
    }
  }
  function meter(c,text,value,max,x=18,y=87,width=145){
    const local=c._local;c._local=true;
    round(c,x,y,width,35,12,'#102c3de8');label(c,text,x+10,y+13,16,'#fff4d6','left');
    round(c,x+10,y+24,width-20,5,3,'#456370');round(c,x+10,y+24,Math.max(0,(width-20)*value/max),5,3,value/max<.25?'#f18a73':'#a5dfad');
    c._local=local;
  }
  function hud(c,...args){const local=c._local;c._local=true;label(c,...args);c._local=local;}

  function mount(stage, send, options) {
    stage.dataset.game = 'evolve';
    stage.classList.add('frontier-stage');
    stage.innerHTML = `<div class="frontier-field"><canvas width="720" height="860" tabindex="0" aria-label="Экспедиция. Выбери соседнюю клетку."></canvas>
      <div class="frontier-controls"><button class="frontier-action" aria-label="Сканировать">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 12 18 6M12 1v3M1 12h3m17 0h2M12 20v3"/></svg></button>
      <button class="frontier-support" aria-label="Помощь экспедиции" hidden><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v10m-5-5h10"/></svg><b></b></button></div></div>`;
    const canvas = stage.querySelector('canvas'), c = canvas.getContext('2d');
    const action = stage.querySelector('.frontier-action'), support = stage.querySelector('.frontier-support');
    const field = stage.querySelector('.frontier-field');
    const fit = () => {
      const height = Math.max(1, stage.clientHeight), width = Math.max(1, Math.min(stage.clientWidth, height > stage.clientWidth ? stage.clientWidth : height * 360 / 430));
      field.style.width = width + 'px';
      field.style.height = height + 'px';
      const pixels = Math.round(height / width * 720);
      if (canvas.height !== pixels) canvas.height = pixels;
      c.setTransform(2, 0, 0, 2, 0, 0);
      c._stretch = pixels / 860;
    };
    let fitFrame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(fitFrame);
      fitFrame = requestAnimationFrame(fit);
    });
    observer.observe(stage);
    fit();
    options.signal.addEventListener('abort', () => {
      observer.disconnect();
      cancelAnimationFrame(fitFrame);
      stage.classList.remove('frontier-stage');
    }, {once: true});
    let world;
    const on = (element, event, fn) => element.addEventListener(event, fn, {signal: options.signal});
    const input = action => {
      if (!options.paused() && !options.readOnly) send({...action, source: options.device});
    };
    const arrows = {ArrowLeft: -1, KeyA: -1, ArrowRight: 1, KeyD: 1, ArrowUp: -6, KeyW: -6, ArrowDown: 6, KeyS: 6};
    on(document, 'keydown', e => {
      if (options.paused() || options.readOnly || !world?.frontier || e.target.closest?.('input, select, textarea')) return;
      if (e.code === 'Space' && !e.target.closest?.('button')) {
        e.preventDefault();
        if (!e.repeat) input({type: 'scan'});
        return;
      }
      const offset = arrows[e.code];
      if (!offset) return;
      e.preventDefault();
      const i = world.frontier.tile, next = i + offset;
      if (Math.abs(offset) === 6 || Math.floor(next / 6) === Math.floor(i / 6)) input({type: 'cell', i: next});
    });
    on(canvas, 'pointerdown', e => {
      if (options.readOnly) return;
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const x = Math.floor(((e.clientX - rect.left) / rect.width * 360 - 24) / 52);
      const y = Math.floor(((e.clientY - rect.top) / rect.height * 430 - 125) / 40);
      if (x >= 0 && x < 6 && y >= 0 && y < 6) input({type:'cell', i: y * 6 + x});
    });
    on(action, 'click', () => input({type: 'scan'}));
    on(support, 'click', () => input({type: 'power'}));

    function draw(w) {
      const f = w.frontier, t = w.time;
      scene(c);
        hud(c,'Сектор '+(f.sector+1),75,91,20);meter(c,'Воздух '+f.oxygen,f.oxygen,f.maxOxygen,174,75,165);
        for(let i=0;i<36;i++){
          const x=24+i%6*52,y=125+Math.floor(i/6)*40,tile=f.map[i],visible=f.explored.includes(i)||f.scanUntil>t;
          round(c,x+2,y+2,47,35,8,visible?tile.kind==='hazard'?'#866b56':tile.kind==='base'?'#d4bc75':'#72a189':'#1a4545');
          if(visible){if(tile.kind==='beast')creature(c,x+25,y+17,tile.level,13,t);if(tile.kind==='air'){round(c,x+18,y+7,14,23,5,'#b0e5dc');label(c,'+',x+25,y+18,17,'#164c4e');}if(tile.kind==='base')label(c,'⌂',x+25,y+18,29,'#fff7d1');if(tile.kind==='hazard')line(c,[[x+13,y+26],[x+22,y+8],[x+35,y+26]],'#c9b491',4);}
          else label(c,'?',x+25,y+19,19,'#769b92');
          if(Math.abs(i%6-f.tile%6)+Math.abs(Math.floor(i/6)-Math.floor(f.tile/6))===1){c.strokeStyle='#d6ebaf';c.lineWidth=2;c.beginPath();c.roundRect(x+2,py(c,y+2),47,35*c._stretch,8);c.stroke();}
          if(i===f.tile){disk(c,x+25,y+20,15,'#e8f3da');disk(c,x+25,y+18,10,'#4f8695');round(c,x+18,y+17,14,5,3,'#b9e8dd');}
        }
        label(c,'Рюкзак '+f.cargo.length+'/'+f.capacity,100,384,19);f.cargo.forEach((v,i)=>creature(c,205+i*21,383,v,9,t));
        if(f.team.length)label(c,'Команда '+f.team.length+' · спасено '+f.saved,180,413,17);
      if(f.toast&&t<f.toastUntil){const local=c._local;c._local=true;round(c,18,55,324,29,12,'#102d3de8');label(c,f.toast,180,69,16,'#f9e2a7');c._local=local;}
    }

    function update(w) {
      world = w;
      if (!w.frontier) return;
      draw(w);
      action.hidden = options.readOnly;
      action.disabled = w.frontier.scan > w.time || options.paused();
      support.hidden = !w.journey || options.readOnly;
      if (!support.hidden) {
        support.disabled = options.paused() || w.journey.used >= w.journey.charges;
        support.querySelector('b').textContent = w.journey.charges - w.journey.used;
        support.setAttribute('aria-label', w.journey.power);
      }
    }
    return {update};
  }
  window.ArcadeFrontierView = {mount};
})();
