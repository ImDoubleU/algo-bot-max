/* The view sends steering changes only. All jumps and scores come from the simulation. */
(() => {
  'use strict';
  const {WIDTH, HEIGHT, METRE, platformX, platformOpen} = ArcadeSummit;
  const arrows = new Map([['ArrowLeft', -1], ['KeyA', -1], ['ArrowRight', 1], ['KeyD', 1]]);
  const levels = [
    {file: 'summit-sky.webp', top: [66, 174, 204], bottom: [221, 249, 232], parallax: .04},
    {file: 'summit-storm.webp', top: [30, 42, 122], bottom: [107, 138, 230], parallax: .025},
    {file: 'summit-space.webp', top: [8, 10, 31], bottom: [28, 73, 123], parallax: .012}
  ];
  const deck = {
    base: ['#d5ecdf', '#407d78'], solid: ['#dff7db', '#377d73'],
    moving: ['#bfe9fe', '#296a9b'], fragile: ['#ffceb1', '#a04d45'],
    boost: ['#ffe39a', '#a56a32'], phase: ['#f3d7ff', '#694399']
  };
  const feedbackLabels = {
    spring: 'Пружина!', shield: 'Щит!', jet: 'Ранец!', block: 'Щит сработал', hit: 'Удар дрона'
  };

  function cabinColor(colorA, colorB, mix) {
    return `rgb(${colorA.map((value, index) => Math.round(value + (colorB[index] - value) * mix)).join(',')})`;
  }

  function rounded(c, x, y, width, height, radius, color) {
    c.fillStyle = color;
    c.beginPath();
    c.roundRect(x, y, width, height, radius);
    c.fill();
  }

  function drawBackdrop(c, backdrop, height, rise, parallax) {
    if (!backdrop.complete || !backdrop.naturalWidth) return;
    const scale = Math.max(WIDTH / backdrop.naturalWidth, height / backdrop.naturalHeight) * 1.14;
    const drawWidth = backdrop.naturalWidth * scale;
    const drawHeight = backdrop.naturalHeight * scale;
    const range = (drawHeight - height) / 2;
    const offset = range * (rise * parallax) / (range + rise * parallax);
    c.drawImage(backdrop, (WIDTH - drawWidth) / 2, -range + offset, drawWidth, drawHeight);
  }

  function sky(c, world, height, backdrops) {
    const rise = world.summit.camera;
    const metres = world.summit.peak / METRE;
    const low = metres < 230 ? 0 : 1;
    const progress = Math.max(0, Math.min(1, low === 0 ? (metres - 65) / 85 : (metres - 230) / 112));
    const mix = progress * progress * (3 - 2 * progress);
    const gradient = c.createLinearGradient(0, 0, 0, height);
    gradient.addColorStop(0, cabinColor(levels[low].top, levels[low + 1].top, mix));
    gradient.addColorStop(1, cabinColor(levels[low].bottom, levels[low + 1].bottom, mix));
    c.fillStyle = gradient;
    c.fillRect(0, 0, WIDTH, height);
    c.save();
    if (mix < 1) drawBackdrop(c, backdrops[low], height, rise, levels[low].parallax);
    c.globalAlpha = mix;
    if (mix > 0) drawBackdrop(c, backdrops[low + 1], height, rise, levels[low + 1].parallax);
    c.restore();
    const firstMark = Math.max(100, Math.ceil((rise - 45) / (100 * METRE)) * 100);
    const y = height - 48 + rise - firstMark * METRE;
    if (y > 28 && y < height) {
      c.fillStyle = '#f8f9ffb0';
      c.fillRect(14, y, 35, 1);
      c.font = '700 14px system-ui';
      c.fillText(firstMark + ' м', 14, y - 7);
    }
  }

  function drawPlatform(c, world, platform, y) {
    c.save();
    if (!platformOpen(platform, world.time)) c.globalAlpha = .32;
    if (platform.index === world.summit.lastLanded && world.summit.bounceAt >= 0) {
      y += Math.max(0, 1 - (world.time - world.summit.bounceAt) / .18) * 3;
    }
    const x = platformX(platform, world.time) - platform.width / 2;
    const [top, body] = deck[platform.kind];
    rounded(c, x + 4, y + 10, platform.width - 8, 9, 4, '#18364b4d');
    rounded(c, x, y, platform.width, 14, 5, body);
    rounded(c, x, y, platform.width, 6, 3, top);
    for (const bolt of [x + 8, x + platform.width - 12]) rounded(c, bolt, y + 9, 4, 2, 1, top);
    const center = x + platform.width / 2;
    if (platform.kind === 'phase') {
      for (const offset of [-8, -2, 4]) rounded(c, center + offset, y + 9, 4, 2, 1, top);
    }
    if (platform.kind === 'boost' || platform.kind === 'fragile') {
      c.strokeStyle = top;
      c.lineWidth = 2;
      c.beginPath();
      c.moveTo(center - 8, y + 11);
      c.lineTo(center, y + (platform.kind === 'boost' ? 6 : 13));
      c.lineTo(center + 8, y + 11);
      c.stroke();
    }
    c.restore();
  }

  function drawItem(c, item, x, y, time) {
    c.save();
    if (!platformOpen(item.platform, time)) c.globalAlpha = .35;
    if (item.kind === 'spring') {
      rounded(c, x - 11, y - 4, 22, 5, 2, '#7d4c3a');
      c.lineWidth = 3;
      c.lineJoin = 'round';
      c.strokeStyle = '#ffe381';
      c.beginPath();
      c.moveTo(x - 8, y - 5);
      c.lineTo(x + 7, y - 8);
      c.lineTo(x - 7, y - 12);
      c.lineTo(x + 7, y - 16);
      c.stroke();
      rounded(c, x - 11, y - 20, 22, 5, 2, '#fff1ae');
    } else if (item.kind === 'jet') {
      rounded(c, x - 12, y - 10, 8, 21, 4, '#ffd483');
      rounded(c, x + 4, y - 10, 8, 21, 4, '#ffd483');
      rounded(c, x - 7, y - 13, 14, 24, 5, '#f27459');
      rounded(c, x - 3, y - 8, 6, 9, 3, '#fff1c5');
      rounded(c, x - 8, y + 10, 16, 4, 2, '#5be9ff');
    } else {
      c.fillStyle = '#143d66';
      c.strokeStyle = '#b6f5ff';
      c.lineWidth = 2;
      c.beginPath();
      c.moveTo(x, y - 13);
      c.lineTo(x + 12, y - 8);
      c.quadraticCurveTo(x + 12, y + 7, x, y + 13);
      c.quadraticCurveTo(x - 12, y + 7, x - 12, y - 8);
      c.closePath();
      c.fill();
      c.stroke();
      rounded(c, x - 5, y - 1, 10, 2, 1, '#b6f5ff');
      rounded(c, x - 1, y - 5, 2, 10, 1, '#b6f5ff');
    }
    c.restore();
  }

  function drawDrone(c, x, y) {
    rounded(c, x - 21, y - 6, 42, 11, 5, '#7d274c');
    rounded(c, x - 23, y - 8, 11, 6, 3, '#ffd9a0');
    rounded(c, x + 12, y - 8, 11, 6, 3, '#ffd9a0');
    rounded(c, x - 14, y - 12, 28, 24, 11, '#e35e76');
    rounded(c, x - 10, y - 6, 20, 12, 5, '#362440');
    rounded(c, x - 5, y - 2, 10, 4, 2, '#ffd8a1');
  }

  function drawCourier(c, sprite, x, y, run, time) {
    const launch = Math.max(0, 1 - (time - run.bounceAt) / .18);
    c.save();
    c.translate(x, y);
    c.rotate(run.vx / 1700);
    c.scale(1 + launch * .16, 1 - launch * .16);
    if (run.jetUntil > time) {
      c.fillStyle = '#ff995b';
      c.beginPath();
      c.moveTo(-11, -5);
      c.lineTo(0, 23 + Math.sin(time * 70) * 5);
      c.lineTo(11, -5);
      c.fill();
      c.fillStyle = '#fff2a4';
      c.beginPath();
      c.moveTo(-5, -5);
      c.lineTo(0, 13);
      c.lineTo(5, -5);
      c.fill();
    }
    if (sprite.complete && sprite.naturalWidth) {
      const width = 48;
      const height = width * sprite.naturalHeight / sprite.naturalWidth;
      c.drawImage(sprite, -width / 2, -height, width, height);
    } else {
      rounded(c, -15, -6, 30, 6, 3, '#254e7b');
      rounded(c, -17, -35, 34, 32, 12, '#f57b53');
      rounded(c, -12, -29, 24, 19, 9, '#17354f');
      rounded(c, -7, -23, 4, 6, 2, '#a5f9fa');
      rounded(c, 3, -23, 4, 6, 2, '#a5f9fa');
    }
    if (run.shield) {
      c.strokeStyle = '#b0f4ff';
      c.lineWidth = 2;
      c.beginPath();
      c.arc(0, -20, 26, 0, Math.PI * 2);
      c.stroke();
    }
    c.restore();
  }

  function mount(stage, send, options) {
    stage.dataset.game = 'summit';
    stage.innerHTML = `<div class="summit-field">
      <canvas width="720" height="984" tabindex="0" aria-label="Небесная станция. Управление стрелками влево и вправо."></canvas>
      <div class="summit-instruments"><output aria-label="Высота" data-summit-height>0 м</output><span data-summit-clock></span></div>
      ${options.readOnly ? '' : `<p class="summit-start">${options.device === 'touch' ? 'Удерживай сторону экрана' : 'Нажми ← или →'}</p><div class="summit-steering">
        <button type="button" data-summit-direction="-1" aria-label="Лететь влево"><span aria-hidden="true">‹</span></button>
        <button type="button" data-summit-direction="1" aria-label="Лететь вправо"><span aria-hidden="true">›</span></button>
      </div>`}
    </div>`;
    const field = stage.querySelector('.summit-field');
    const canvas = field.querySelector('canvas');
    const c = canvas.getContext('2d');
    c.scale(2, 2);
    const height = field.querySelector('[data-summit-height]');
    const clock = field.querySelector('[data-summit-clock]');
    const start = field.querySelector('.summit-start');
    const sprite = new Image();
    sprite.src = '/miniapp/static/worlds/summit-courier.webp';
    const backdrops = levels.map(({file}) => {
      const image = new Image();
      image.src = '/miniapp/static/worlds/' + file;
      return image;
    });
    const keys = new Map();
    const on = (element, type, fn) => element.addEventListener(type, fn, {signal: options.signal});
    const buttons = [...field.querySelectorAll('[data-summit-direction]')];
    let direction = 0;
    let previousHeight;
    let previousTime;
    let viewHeight = HEIGHT;

    function steer(key, value) {
      if (value) keys.set(key, value);
      else keys.delete(key);
      const next = Math.sign([...keys.values()].reduce((total, value) => total + value, 0));
      if (next === direction || options.paused()) return;
      direction = next;
      for (const button of buttons) button.classList.toggle('is-held', Number(button.dataset.summitDirection) === next);
      send({type: 'summit_move', direction: next, source: options.device});
    }

    function reset() {
      keys.clear();
      steer('', 0);
    }

    if (!options.readOnly) {
      on(document, 'keydown', event => {
        const value = arrows.get(event.code);
        if (!value || options.paused() || event.target.closest?.('input, select, textarea')) return;
        event.preventDefault();
        steer(event.code, value);
      });
      on(document, 'keyup', event => {
        if (!keys.has(event.code)) return;
        event.preventDefault();
        steer(event.code, 0);
      });
      for (const button of buttons) {
        on(button, 'pointerdown', event => {
          if (options.paused()) return;
          event.preventDefault();
          button.setPointerCapture(event.pointerId);
          steer(event.pointerId, Number(button.dataset.summitDirection));
        });
        on(button, 'pointermove', event => {
          if (!button.hasPointerCapture(event.pointerId)) return;
          const box = field.getBoundingClientRect();
          steer(event.pointerId, event.clientX < box.left + box.width / 2 ? -1 : 1);
        });
        for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
          on(button, type, event => steer(event.pointerId, 0));
        }
      }
      on(window, 'blur', reset);
      on(document, 'visibilitychange', () => { if (document.hidden) reset(); });
      on(field, 'contextmenu', event => event.preventDefault());
    }
    const fit = () => {
      const height = stage.clientHeight;
      const width = Math.min(stage.clientWidth, height * WIDTH / 430);
      if (width <= 0 || height <= 0) return;
      viewHeight = height * WIDTH / width;
      field.style.width = width + 'px';
      field.style.height = height + 'px';
      const pixels = Math.round(viewHeight * 2);
      if (canvas.height !== pixels) {
        canvas.height = pixels;
        c.setTransform(2, 0, 0, pixels / viewHeight, 0, 0);
      }
    };
    let fitFrame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(fitFrame);
      fitFrame = requestAnimationFrame(fit);
    });
    observer.observe(stage);
    options.signal.addEventListener('abort', () => {
      observer.disconnect();
      cancelAnimationFrame(fitFrame);
    }, {once: true});
    fit();

    return {update(world) {
      const run = world.summit;
      if (!run) return;
      const controlsLocked = options.paused() || world.ended;
      for (const button of buttons) {
        if (button.disabled !== controlsLocked) button.disabled = controlsLocked;
      }
      if (start) start.hidden = run.started || world.ended;
      if (world.score !== previousHeight) {
        previousHeight = world.score;
        height.textContent = world.score + ' м';
      }
      const time = ArcadeClock.format(ArcadeClock.view(world).value);
      if (time !== previousTime) {
        previousTime = time;
        clock.textContent = time;
      }
      sky(c, world, viewHeight, backdrops);
      const ground = viewHeight - 48 + run.camera;
      for (const platform of run.platforms) {
        const y = ground - platform.y;
        if (!platform.broken && y > -20 && y < viewHeight) drawPlatform(c, world, platform, y);
      }
      for (const item of run.items || []) {
        const y = ground - item.platform.y - (item.kind === 'spring' ? 0 : 38);
        if (y > -20 && y < viewHeight + 25) drawItem(c, item, platformX(item.platform, world.time), y, world.time);
      }
      for (const drone of run.drones || []) {
        const y = ground - drone.y;
        if (y > -20 && y < viewHeight + 20) drawDrone(c, platformX(drone, world.time), y);
      }
      const y = ground - run.y;
      drawCourier(c, sprite, run.x, y, run, world.time);
      if (run.x < 24) drawCourier(c, sprite, run.x + WIDTH, y, run, world.time);
      if (run.x > WIDTH - 24) drawCourier(c, sprite, run.x - WIDTH, y, run, world.time);
      if (run.feedback && world.time - run.feedback.time < .9) {
        const label = feedbackLabels[run.feedback.kind];
        const x = Math.max(62, Math.min(WIDTH - 62, run.x));
        const labelY = Math.max(76, y - 59 - (world.time - run.feedback.time) * 14);
        c.font = '800 16px system-ui';
        const width = c.measureText(label).width + 18;
        rounded(c, x - width / 2, labelY - 17, width, 24, 8, '#111c39ee');
        c.fillStyle = '#fff6d9';
        c.fillText(label, x - (width - 18) / 2, labelY);
      }
    }};
  }

  window.ArcadeSummitView = {mount};
})();
