import { Fighter } from "/src/fighter.js?v=16";

const $ = id => document.getElementById(id);
const canvas = $("stage");
const ctx = canvas.getContext("2d");
const W = 800, H = 400, FLOOR = 240, FPS = 60;
const colors = ["#73e699", "#ff758a"];
const neonColors = ["#31dfff", "#ff466a"];
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const loadImage = filename => {
  const image = new Image();
  image.src = "./" + filename;
  return image;
};
const background = loadImage("bg.png");
const fighters = colors.map((color, i) => {
  const fighter = new Fighter(400, FLOOR, i ? -1 : 1, color);
  fighter.sprite = loadImage("char" + (i + 1) + "_sprite.png");
  return fighter;
});

let frames = [], events = [], camera = [], beats = [], time = 0, last = 0, hitPause = 0;
let playing = false, enhanced = true, neon = false, slow = false;
const labels = {attack_hit: "命中", attack_blocked: "格挡", clash: "相杀", attack_miss: "落空"};
const sides = ["p1", "p2"];
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function pose(fighter, state, frame) {
  Object.assign(fighter, {
    x: state.x, y: state.y, facing: state.facing, state: state.state,
    currentAttack: state.current_attack, attackFrame: state.attack_frame,
    attackHasHit: state.attack_has_hit, stunFrames: state.stun_frames,
    attackContext: state.attack_context, isFlipping: state.is_flipping,
    flipAngle: state.flip_angle, animTimer: frame / FPS,
  });
}

function neonBackground() {
  const sky = ctx.createLinearGradient(0, 0, 0, H);
  sky.addColorStop(0, "#050912");
  sky.addColorStop(FLOOR / H, "#152332");
  sky.addColorStop(1, "#05070c");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, W, H);
  const haze = ctx.createRadialGradient(400, FLOOR, 5, 400, FLOOR, 330);
  haze.addColorStop(0, "#48678150");
  haze.addColorStop(1, "#182e4d00");
  ctx.fillStyle = haze;
  ctx.fillRect(0, 0, W, H);
  const horizon = ctx.createLinearGradient(0, 0, W, 0);
  horizon.addColorStop(0, "#6d9bbb00");
  horizon.addColorStop(.5, "#6d9bbb65");
  horizon.addColorStop(1, "#6d9bbb00");
  ctx.fillStyle = horizon;
  ctx.fillRect(0, FLOOR, W, 1);
}

function sceneBackground() {
  if (neon) {
    neonBackground();
    return;
  }
  ctx.fillStyle = "#1b2330";
  ctx.fillRect(0, 0, W, H);
  if (background.naturalWidth) {
    const crop = background.naturalWidth * H / W;
    ctx.imageSmoothingQuality = "high";
    ctx.filter = enhanced ? "brightness(.87) contrast(1.1) saturate(.81)" : "none";
    ctx.drawImage(background, 0, (background.naturalHeight - crop) / 2,
      background.naturalWidth, crop, 0, 0, W, H);
    ctx.filter = "none";
  }
  if (!enhanced) return;
  const shade = ctx.createRadialGradient(400, 164, 65, 400, 184, 440);
  shade.addColorStop(0, "#09132400");
  shade.addColorStop(1, "#091324a6");
  ctx.fillStyle = shade;
  ctx.fillRect(0, 0, W, H);
}

function groundLight(state, index) {
  const color = neonColors[index];
  ctx.save();
  ctx.translate(state.x, FLOOR + 3);
  ctx.scale(1, .19);
  const light = ctx.createRadialGradient(0, 0, 1, 0, 0, 67);
  light.addColorStop(0, color + "a6");
  light.addColorStop(.32, color + "52");
  light.addColorStop(1, color + "00");
  ctx.fillStyle = light;
  ctx.fillRect(-67, -67, 134, 134);
  ctx.restore();
}

function shadow(state) {
  const width = enhanced ? 35 : 23;
  ctx.save();
  ctx.translate(state.x, FLOOR + 3);
  ctx.scale(1, .23);
  const gradient = ctx.createRadialGradient(0, 0, 2, 0, 0, width);
  gradient.addColorStop(0, enhanced ? "#050a12ce" : "#0007");
  gradient.addColorStop(1, "#0000");
  ctx.fillStyle = gradient;
  ctx.fillRect(-width, -width, width * 2, width * 2);
  ctx.restore();
}

function limb(side, index, attack) {
  const fighter = fighters[sides.indexOf(side)];
  pose(fighter, frames[index][side], index);
  const body = fighter._buildSkeleton();
  const [x, y] = /kick|sweep/i.test(attack) ? body.footFront : body.handFront;
  return [fighter.x + x, fighter.y + y];
}

function trail(side, index) {
  const attack = frames[index][side].current_attack;
  if (!attack || index < 3) return;
  const span = neon ? 9 : 5;
  const tone = (neon ? neonColors : colors)[sides.indexOf(side)];
  ctx.save();
  if (neon) {
    ctx.shadowColor = tone;
    ctx.shadowBlur = 17;
    ctx.globalCompositeOperation = "lighter";
  }
  const points = [];
  for (let offset = span; offset >= 0; offset--) {
    const earlier = Math.max(0, index - offset);
    if (frames[earlier][side].current_attack === attack) points.push(limb(side, earlier, attack));
  }
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i], [px, py] = points[i - 1];
    if (Math.hypot(x - px, y - py) < 2) continue;
    ctx.globalAlpha = .11 + i / points.length * .52;
    ctx.strokeStyle = tone;
    ctx.lineWidth = 2 + i * 1.5;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.lineTo(x, y);
    ctx.stroke();
    if (neon) {
      ctx.lineWidth *= .32;
      ctx.strokeStyle = "#e2f9ff";
      ctx.stroke();
    }
  }
  ctx.restore();
}

function contact(event) {
  const {actor, target, attack, index, type} = event;
  if (type === "clash") {
    const a = limb("p1", index, attack), b = limb("p2", index, event.other_attack);
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  }
  const attacker = frames[index][actor];
  const defender = frames[index][target];
  if (!attacker || !defender || !attack) return [event.x ?? 400, FLOOR - 55];
  const [x, y] = limb(actor, index, attack);
  const min = Math.min(attacker.x, defender.x);
  const max = Math.max(attacker.x, defender.x);
  return [clamp(x, min, max), y];
}

function effect(event, index) {
  if (event.type === "attack_miss") return;
  const age = (index - event.index) / FPS;
  const blocked = event.type === "attack_blocked";
  const clash = event.type === "clash";
  const force = event.attack === "shadowRush" ? 3 : event.attack === "heavyPunch" ? 2 : 1;
  const color = blocked ? "#9be2ff" : clash ? "#ffe493" : force >= 2 ? "#ffbc81" : "#fff2c7";
  const [x, y] = event.point;
  ctx.save();
  ctx.translate(x, y);
  if (neon && age < .32 && (clash || force === 3)) {
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.shadowBlur = 18;
    for (let i = 0; i < 2; i++) {
      const progress = Math.max(0, (age - i * .038) / .32);
      if (progress === 0 && i > 0) continue;
      const radius = 8 + progress * (clash ? 138 : 104);
      ctx.globalAlpha = (1 - progress) ** 2 * .7;
      ctx.strokeStyle = i ? neonColors[1] : neonColors[0];
      ctx.shadowColor = ctx.strokeStyle;
      ctx.lineWidth = 1.4 - progress;
      ctx.beginPath();
      ctx.ellipse(0, 0, radius, radius * .79, .13, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
  }
  if (enhanced && age < .32) {
    const fade = 1 - age / .32;
    ctx.globalAlpha = fade;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.8;
    if (blocked || clash) {
      ctx.beginPath();
      const radius = 7 + age * 106;
      ctx.ellipse(0, 0, radius * (blocked ? .65 : 1), radius, blocked ? -.3 : 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    const count = 6 + force * 4;
    const facing = frames[event.index][event.actor]?.facing ?? 1;
    for (let i = 0; i < count; i++) {
      const angle = blocked || clash ? i / count * Math.PI * 2 : (i / (count - 1) - .5) * Math.PI * 1.5;
      const distance = (4 + age * 155) * (.65 + (i % 4) * .24);
      const dx = Math.cos(angle) * facing, dy = Math.sin(angle);
      ctx.beginPath();
      ctx.moveTo(dx * distance, dy * distance + age * age * 55);
      ctx.lineTo(dx * (distance + 4 + force * 5 * fade), dy * (distance + 4 + force * 5 * fade) + age * age * 55);
      ctx.stroke();
    }
  }
  if (age < .15) {
    const glow = ctx.createRadialGradient(0, 0, 1, 0, 0, enhanced ? 12 + force * 5 : 17);
    glow.addColorStop(0, color);
    glow.addColorStop(1, color + "00");
    ctx.globalAlpha = (1 - age / .15) * (enhanced ? .8 : .45);
    ctx.fillStyle = glow;
    ctx.fillRect(-35, -35, 70, 70);
  }
  ctx.globalAlpha = 1 - age / .55;
  ctx.font = "bold " + (enhanced ? 14 : 12) + "px system-ui";
  ctx.textAlign = "center";
  const text = event.damage ? "−" + Math.round(event.damage) : labels[event.type];
  ctx.strokeStyle = "#0c101a";
  ctx.lineWidth = 3;
  ctx.strokeText(text, 0, -17 - age * 28);
  ctx.fillStyle = enhanced ? color : "#ffc3a9";
  ctx.fillText(text, 0, -17 - age * 28);
  ctx.restore();
}

function drawAfterimages(side, index) {
  const state = frames[index][side];
  const earlier = frames[Math.max(0, index - 3)][side];
  if (Math.abs(state.x - earlier.x) < 20) return;
  const i = sides.indexOf(side);
  const fighter = fighters[i];
  const portrait = fighter.sprite;
  fighter.sprite = null;
  fighter.color = neonColors[i];
  ctx.save();
  for (const [offset, alpha] of [[7, .10], [4, .18], [2, .28]]) {
    const past = Math.max(0, index - offset);
    if (past === index) continue;
    ctx.globalAlpha = alpha;
    pose(fighter, frames[past][side], past);
    fighter.draw(ctx, { preserveColor: true });
  }
  ctx.restore();
  fighter.sprite = portrait;
  fighter.color = colors[i];
}

function impactWeight(event) {
  if (event.type === "clash") return 2;
  if (event.type !== "attack_hit") return 0;
  if (event.attack === "shadowRush") return 3;
  return ["heavyPunch", "uppercut"].includes(event.attack) ? 2 : 0;
}

function buildCamera() {
  let shot = { center: 400, zoom: 1.25 };
  return frames.map(({p1, p2}) => {
    const gap = Math.abs(p1.x - p2.x);
    const zoom = clamp(1.65 - (gap - 40) / 390, 1.05, 1.65);
    const center = clamp((p1.x + p2.x) / 2, 235, 565);
    shot = {
      center: shot.center + (center - shot.center) * .075,
      zoom: shot.zoom + (zoom - shot.zoom) * .065,
    };
    return shot;
  });
}

function draw(index) {
  const frame = frames[index];
  const seen = events.filter(e => e.index <= index);
  const recent = seen.filter(e => index - e.index < .55 * FPS);
  const animated = !reducedMotion.matches;
  const shake = enhanced && animated && recent.findLast(e => index - e.index < 12 && impactWeight(e));
  const age = shake ? index - shake.index : 12;
  const offset = Math.sin(age * 1.3 + 1) * (1 - age / 12) * (shake ? 2 * impactWeight(shake) : 0);
  ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
  sceneBackground();
  ctx.save();
  if (enhanced) {
    ctx.translate(400 + offset, FLOOR + offset * .35);
    const shot = neon && animated ? camera[index] : { center: 400, zoom: neon ? 1.32 : 1.18 };
    ctx.scale(shot.zoom, shot.zoom);
    ctx.translate(-shot.center, -FLOOR);
  }
  sides.forEach((side, i) => {
    if (neon) groundLight(frame[side], i);
    else shadow(frame[side]);
  });
  if (neon && animated) sides.forEach(side => drawAfterimages(side, index));
  if (enhanced) sides.forEach(side => trail(side, index));
  fighters.forEach((fighter, i) => {
    pose(fighter, frame[sides[i]], index);
    if (neon) {
      const portrait = fighter.sprite;
      fighter.sprite = null;
      fighter.color = neonColors[i];
      ctx.save();
      ctx.shadowColor = neonColors[i];
      ctx.shadowBlur = 18;
      fighter.draw(ctx, { preserveColor: neon });
      ctx.restore();
      fighter.color = "#dcfaff";
      ctx.save();
      ctx.globalAlpha = .68;
      fighter.draw(ctx, { preserveColor: neon });
      ctx.restore();
      fighter.sprite = portrait;
      fighter.color = colors[i];
    } else {
      fighter.draw(ctx, { preserveColor: neon });
    }
  });
  recent.forEach(event => effect(event, index));
  ctx.restore();
  for (const [i, suffix] of ["A", "B"].entries()) {
    const hp = Math.round(frame[sides[i]].hp);
    $("hp" + suffix).textContent = hp;
    $("bar" + suffix).value = hp;
  }
  $("result").textContent = labels[seen.at(-1)?.type] ?? "准备";
  $("seek").value = index;
  $("clock").textContent = index + " / " + (frames.length - 1);
  $("play").textContent = playing ? "暂停" : "播放";
}

function select(key, clip, start) {
  frames = clip.frames;
  events = frames.flatMap((frame, index) => frame.events.map(e => ({...e, index})));
  for (const event of events) if (event.type !== "attack_miss") event.point = contact(event);
  camera = buildCamera();
  beats = events.filter(event => impactWeight(event));
  time = 0;
  hitPause = 0;
  playing = start;
  $("seek").max = frames.length - 1;
  for (const button of $("actions").children) button.setAttribute("aria-pressed", button.dataset.clip === key);
}

function seek(frame) {
  if (!frames.length) return;
  playing = false;
  time = clamp(frame, 0, frames.length - 1);
  hitPause = 0;
}

$("look").onclick = () => {
  playing = false;
  enhanced = neon || !enhanced;
  neon = false;
  updateLook();
};
$("neon").onclick = () => {
  playing = false;
  neon = !neon;
  enhanced = true;
  updateLook();
};
function updateLook() {
  $("look").setAttribute("aria-pressed", enhanced && !neon);
  $("neon").setAttribute("aria-pressed", neon);
  $("mode").textContent = neon ? "霓虹夜战" : enhanced ? "增强特效" : "基础参考";
}
$("play").onclick = () => {
  if (!frames.length) return;
  if (time >= frames.length - 1) {
    time = 0;
    hitPause = 0;
  }
  playing = !playing;
};
$("slow").onclick = () => {
  slow = !slow;
  $("slow").setAttribute("aria-pressed", slow);
};
$("seek").oninput = event => seek(Number(event.target.value));
$("prev").onclick = () => seek(Math.floor(time) - 1);
$("next").onclick = () => seek(Math.floor(time) + 1);

function loop(now) {
  const delta = last ? Math.min((now - last) / 1000, .05) : 0;
  last = now;
  if (playing) {
    const useHitPause = neon && !slow && !reducedMotion.matches;
    const advance = Math.max(0, delta - (useHitPause ? hitPause : 0));
    hitPause = useHitPause ? Math.max(0, hitPause - delta) : 0;
    const target = Math.min(frames.length - 1, time + advance * FPS * (slow ? .25 : 1));
    const beat = useHitPause && beats.find(event => event.index > time && event.index <= target);
    time = beat ? beat.index : target;
    if (beat) hitPause = impactWeight(beat) === 3 ? .092 : .055;
    if (time >= frames.length - 1) playing = false;
  }
  if (frames.length) draw(Math.floor(time));
  requestAnimationFrame(loop);
}

async function initialize() {
  const response = await fetch("./visual-demo-clips.json?v=3");
  if (!response.ok) throw new Error(response.status);
  const clips = await response.json();
  for (const [key, clip] of Object.entries(clips)) {
    const button = document.createElement("button");
    button.textContent = clip.label;
    button.dataset.clip = key;
    button.onclick = () => select(key, clip, true);
    $("actions").append(button);
  }
  neon = true;
  updateLook();
  select("sparring", clips.sparring, false);
  requestAnimationFrame(loop);
}
initialize().catch(() => {
  $("result").textContent = "载入失败";
  $("help").textContent = "演示数据未载入，请刷新页面。";
});
