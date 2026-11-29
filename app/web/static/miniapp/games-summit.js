/* Vertical platforming rules shared by the player and replay verifier. */
(() => {
  'use strict';
  const WIDTH = 360;
  const HEIGHT = 492;
  const GRAVITY = 780;
  const JUMP = 490;
  const SPEED = 238;
  const METRE = 8;
  const FOOT_RADIUS = 10;
  const JET_SPEED = 620;
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const wrap = x => (x + WIDTH) % WIDTH;
  const gapX = (a, b) => Math.min(Math.abs(a - b), WIDTH - Math.abs(a - b));
  const game = {
    id: 'summit', name: 'Небесная станция', tag: 'Прыгай выше облаков',
    goal: 120, unit: 'м', kind: 'fun', color: 'blue', icon: 'summit', fresh: true,
    hint: 'Направляй робота стрелками или касанием. Лови пружины, ранцы и щиты. На дрона можно прыгнуть сверху.',
    tutorial: 'Направь робота на жёлтую платформу. Прыжок сработает сам.'
  };

  function level(height) {
    return Math.min(10, 1 + Math.floor(height / 90));
  }

  function platformX(platform, time) {
    return platform.x + platform.travel * Math.sin(time * platform.speed + platform.phase);
  }

  function platformOpen(platform, time) {
    return platform.kind !== 'phase' || (time + platform.phase) % 3.2 < 2.2;
  }

  // Roll obstacles separately so pickups cannot change the seeded main route.
  function roll(seed, index, channel) {
    let value = seed ^ Math.imul(index, 0x9e3779b1) ^ Math.imul(channel, 0x85ebca77);
    value = Math.imul(value ^ value >>> 16, 0x7feb352d);
    value = Math.imul(value ^ value >>> 15, 0x846ca68b);
    return ((value ^ value >>> 16) >>> 0) / 4294967296;
  }

  function dressRoute(run, platform, difficulty, seed) {
    const index = platform.index;
    const midpoint = run.anchor + (platform.x - run.anchor) / 2;
    const side = midpoint < WIDTH / 2 ? WIDTH - 50 : 50;
    let pickupPad = platform;
    if (difficulty >= 3 && gapX(side, platform.x) > 92 && roll(seed, index, 1) < .23) {
      pickupPad = {index, x: side, y: platform.y, width: 48, kind: 'phase', travel: 0, speed: 0,
        phase: roll(seed, index, 2) * 3.2};
      run.platforms.push(pickupPad);
    }
    if (index === 4 || index >= 7 && roll(seed, index, 3) < (pickupPad === platform ? .17 : .66)) {
      const random = roll(seed, index, 4);
      const kind = index === 4 || random < .42 ? 'spring' : random < .73 ? 'shield' : 'jet';
      run.items.push({kind, platform: pickupPad, taken: false});
    }
    if (difficulty < 2 || platform.y < 760 || roll(seed, index, 5) >= .13 + difficulty * .024) return;
    const travel = Math.min(30, 10 + difficulty * 2);
    if (Math.min(gapX(side, run.anchor), gapX(side, platform.x)) < 98) return;
    run.drones.push({x: side, y: platform.y + 41, travel, speed: 1.8 + difficulty * .2,
      phase: roll(seed, index, 6) * Math.PI * 2});
  }

  function extend(world, H) {
    const run = world.summit;
    while (run.top < run.camera + HEIGHT + 170) {
      const index = ++run.next;
      const difficulty = Math.max(level(run.top / METRE), 1 + (world.journey?.chapter || 0));
      const step = difficulty - 1;
      const travel = index > 5 && step > 0 && index % 5 === 0 ? Math.min(31, 14 + step * 2) : 0;
      const width = index < 3 ? 112 : Math.max(62, 104 - step * 4);
      const limit = width / 2 + travel + 8;
      const side = index < 3 ? 32 : 68 + step * 4;
      run.top += index === 1 ? 73 : 73 + step * 4 + Math.floor(H.random(world) * 14);
      const offset = index === 1 ? 32 : (H.random(world) * 2 - 1) * side;
      const x = clamp(run.anchor + offset, limit, WIDTH - limit);
      const kind = index > 12 && step > 1 && index % 11 === 0 ? 'boost'
        : step > 1 && index % 7 === 0 ? 'fragile'
        : travel ? 'moving' : 'solid';
      const platform = {
        index, x, y: run.top, width, kind, travel,
        speed: 1.3 + step * .09, phase: H.random(world) * Math.PI * 2
      };
      run.platforms.push(platform);
      if (run.items) dressRoute(run, platform, difficulty, world.seed);
      run.anchor = x;
    }
  }

  function create(world, setup, H) {
    world.summit = {
      x: WIDTH / 2, y: 0, vx: 0, vy: JUMP, direction: 0, started: false,
      peak: 0, camera: 0, top: 0, anchor: WIDTH / 2, next: 0,
      platforms: [{index: 0, x: WIDTH / 2, y: 0, width: 178, kind: 'base', travel: 0, speed: 0, phase: 0}],
      landings: 0, boosts: 0, lastLanded: 0, bounceAt: -1,
    };
    world.details.summitRules = setup.summitRules === 2 ? 2 : 1;
    if (world.details.summitRules === 2) Object.assign(world.summit, {
      items: [], drones: [], jetUntil: 0, guardUntil: 0, shield: false, pickups: 0, dodged: 0,
    });
    extend(world, H);
  }

  function pickup(world, item, H) {
    const run = world.summit;
    if (item.taken || !platformOpen(item.platform, world.time)) return;
    const x = platformX(item.platform, world.time);
    // The spring is platform hardware. Other bonuses are collected in the air.
    if (item.kind === 'spring') {
      if (run.landing !== item.platform || run.bounceAt !== world.time) return;
      run.vy = Math.max(run.vy, JUMP * 1.43);
      run.boosts++;
    } else {
      if (item.platform.broken || gapX(x, run.x) > 26 || Math.abs(item.platform.y + 38 - (run.y + 19)) > 18) return;
      if (item.kind === 'jet') {
        run.jetUntil = world.time + .66;
        run.vy = JET_SPEED;
        run.boosts++;
      } else run.shield = true;
    }
    item.taken = true;
    run.pickups++;
    run.feedback = {kind: item.kind, time: world.time};
    H.emit(world, 'collect', {x});
  }

  function meetDrone(world, drone, oldY, H) {
    const run = world.summit;
    if (drone.disabled || run.jetUntil > world.time || run.guardUntil > world.time) return;
    const x = platformX(drone, world.time);
    if (gapX(x, run.x) > 25) return;
    if (run.vy < 0 && oldY >= drone.y + 12 && run.y <= drone.y + 12) {
      drone.disabled = true;
      run.y = drone.y + 12;
      run.vy = JUMP * 1.15;
      run.dodged++;
      run.bounceAt = world.time;
      H.emit(world, 'land', {x});
      return;
    }
    if (Math.abs(run.y + 19 - drone.y) > 22 || oldY > drone.y + 12 && run.vy < 0) return;
    run.guardUntil = world.time + .55;
    if (run.shield) {
      run.shield = false;
      run.feedback = {kind: 'block', time: world.time};
      H.emit(world, 'collect', {x});
      return;
    }
    run.vy = Math.min(run.vy, -145);
    run.vx = (wrap(run.x - x + WIDTH / 2) < WIDTH / 2 ? -1 : 1) * SPEED * .76;
    run.feedback = {kind: 'hit', time: world.time};
    H.emit(world, 'hit', {x});
  }

  function input(world, action) {
    const run = world.summit;
    if (action.type !== 'summit_move' || ![-1, 0, 1].includes(action.direction)
      || action.direction === run.direction) return false;
    run.direction = action.direction;
    run.started = true;
    return true;
  }

  function step(world, H) {
    const run = world.summit;
    if (!run.started) return;
    const oldX = run.x;
    const oldY = run.y;
    const wind = run.items && world.score > 205
      ? Math.sin(world.time * 1.35) * Math.min(28, (world.score - 205) * .31) : 0;
    run.vx += (run.direction * SPEED + wind - run.vx) * (run.direction ? .22 : .32);
    const dx = run.vx * H.DT;
    run.x = wrap(oldX + dx);
    run.vy = run.jetUntil > world.time ? JET_SPEED : run.vy - GRAVITY * H.DT;
    run.y += run.vy * H.DT;
    if (run.vy <= 0) {
      for (let i = run.platforms.length - 1; i >= 0; i--) {
        const platform = run.platforms[i];
        if (platform.broken || !platformOpen(platform, world.time) || oldY < platform.y || run.y > platform.y) continue;
        const fraction = (oldY - platform.y) / Math.max(.001, oldY - run.y);
        const x = wrap(oldX + dx * fraction);
        if (gapX(x, platformX(platform, world.time)) >= platform.width / 2 + FOOT_RADIUS) continue;
        run.y = platform.y;
        run.vy = platform.kind === 'boost' ? JUMP * 1.28 : JUMP;
        run.lastLanded = platform.index;
        run.bounceAt = world.time;
        if (platform.index > 0) run.landings++;
        if (platform.kind === 'boost') run.boosts++;
        if (run.items) run.landing = platform;
        if (platform.kind === 'fragile') platform.broken = true;
        H.emit(world, platform.kind === 'boost' ? 'collect' : 'land', {x});
        break;
      }
    }
    if (run.items) {
      for (const item of run.items) pickup(world, item, H);
      for (const drone of run.drones) meetDrone(world, drone, oldY, H);
      run.items = run.items.filter(item => !item.taken && !item.platform.broken && item.platform.y > run.camera - 100);
      run.drones = run.drones.filter(drone => !drone.disabled && drone.y > run.camera - 100);
      world.details.pickups = run.pickups;
      world.details.drones = run.dodged;
    }
    run.peak = Math.max(run.peak, run.y);
    run.camera = Math.max(run.camera, run.y - 170);
    run.platforms = run.platforms.filter(platform => platform.y > run.camera - 90);
    extend(world, H);
    world.score = Math.floor(run.peak / METRE);
    world.details.landings = run.landings;
    world.details.boosts = run.boosts;
    if (run.y < run.camera - 75) H.end(world, 'Подъём завершён');
  }

  function rescue(world) {
    const run = world.summit;
    if (!run.started || run.vy >= 0 || run.y > run.camera + 80) return false;
    run.vy = JUMP;
    return true;
  }

  function tutorial(world) {
    const first = world.summit.platforms[1];
    Object.assign(first, {x: WIDTH / 2, width: WIDTH - 12, kind: 'boost'});
  }

  window.ArcadeSummit = {WIDTH, HEIGHT, METRE, game, level, platformX, platformOpen, create, input, step, rescue, tutorial};
})();
