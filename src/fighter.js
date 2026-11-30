import { Actions } from "./input.js";

// ─────────────────────────────────────────────
// Constants
// ─────────────────────────────────────────────
const GRAVITY = 1800;
const JUMP_VELOCITY = -620;
const WALK_SPEED = 200;
const GROUND_Y = 0; // set relative to stage floor
const DASH_SPEED = 600;
const DASH_DURATION = 0.15; // seconds
const DASH_COOLDOWN = 0.4; // seconds between dashes
const BLOCK_CHIP = 0.25; // fraction of damage that still lands through a block
const PARRY_WINDOW = 0.2, PARRY_COOLDOWN = 0.4, PARRIED_STUN = 12;

const ATTACK_DATA = {
  [Actions.LIGHT_PUNCH]: {
    damage: 1,
    startup: 2,
    active: 2,
    recovery: 2,
    range: 40,
    hitstun: 5,
    blockstun: 5,
    type: "high",
  },
  [Actions.MEDIUM_PUNCH]: {
    damage: 2,
    startup: 3,
    active: 2,
    recovery: 3,
    range: 50,
    hitstun: 7,
    blockstun: 7,
    type: "high",
  },
  [Actions.HEAVY_PUNCH]: {
    damage: 5,
    startup: 4,
    active: 3,
    recovery: 6,
    range: 72,
    hitstun: 10,
    blockstun: 10,
    type: "high",
  },
  [Actions.LIGHT_KICK]: {
    damage: 1,
    startup: 2,
    active: 2,
    recovery: 3,
    range: 50,
    hitstun: 6,
    blockstun: 5,
    type: "low",
  },
  [Actions.MEDIUM_KICK]: {
    damage: 2,
    startup: 3,
    active: 2,
    recovery: 4,
    range: 60,
    hitstun: 8,
    blockstun: 7,
    type: "mid",
  },
  [Actions.HEAVY_KICK]: {
    damage: 4,
    startup: 7,
    active: 3,
    recovery: 9,
    range: 78,
    hitstun: 16,
    blockstun: 10,
    type: "low",
  },
  // Specials share the attack frame structure (triggered by the ATTACK_ACTIONS loop).
  [Actions.UPPERCUT]: {
    damage: 5,
    startup: 4,
    active: 3,
    recovery: 8,
    range: 45,
    hitstun: 20,
    blockstun: 10,
    type: "mid",
    launch: 400, // pops the opponent into the air on hit
  },
  [Actions.METEOR_RUSH]: {
    damage: 7, startup: 6, active: 6, recovery: 18, range: 86,
    hitstun: 18, blockstun: 12, type: "mid",
  },
  [Actions.SKY_BREAKER]: {
    damage: 8, startup: 5, active: 6, recovery: 20, range: 62,
    hitstun: 22, blockstun: 13, type: "mid", launch: 450,
  },
  [Actions.SHADOW_RUSH]: {
    damage: 10, startup: 27, active: 9, recovery: 24, range: 74,
    hitstun: 26, blockstun: 16, type: "mid",
  },
  [Actions.PULSE_COUNTER]: {
    damage: 9, startup: 3, active: 9, recovery: 27, range: 105,
    hitstun: 24, blockstun: 15, type: "mid", launch: 180,
  },
  [Actions.GUARD_BREAK]: {
    damage: 6, startup: 12, active: 6, recovery: 24, range: 64,
    hitstun: 24, blockstun: 0, type: "throw",
  },
  [Actions.METEOR_DIVE]: {
    damage: 7, startup: 4, active: 9, recovery: 18, range: 72,
    hitstun: 20, blockstun: 12, type: "mid",
  },
  [Actions.SWEEP]: {
    damage: 3,
    startup: 5,
    active: 3,
    recovery: 9,
    range: 70,
    hitstun: 24, // long hitstun = knockdown
    blockstun: 10,
    type: "low",
  },
};

const SUPER_ATTACKS = new Set([Actions.METEOR_RUSH, Actions.SKY_BREAKER, Actions.METEOR_DIVE]);
const SUPER_MAX_USES = 3;
const SUPER_COOLDOWN = 2.0; // legacy replay timing
const ULTIMATE_ATTACKS = new Set([Actions.SHADOW_RUSH, Actions.PULSE_COUNTER, Actions.GUARD_BREAK]);
const ULTIMATE_MAX_USES = 2;
const ULTIMATE_COOLDOWN = 3.0;
const ATTACK_ACTIONS = new Set(Object.keys(ATTACK_DATA));

// Hadouken is a special move — separate from normal attacks to avoid
// triggering via the regular attack input loop. Uses same frame structure.
const HADOUKEN_DATA = {
  damage: 9,
  startup: 14,   // ~233ms windup at 60fps
  active: 2,
  recovery: 10,
  range: 0,      // no melee range — spawns projectile
  hitstun: 16,
  blockstun: 10,
  type: "mid",
};
const HADOUKEN_COOLDOWN = 1.5; // seconds
const HADOUKEN_MAX_USES = 5;   // per-match cap (mirrors game_engine/actions.py)

export { HADOUKEN_DATA };

// ─────────────────────────────────────────────
// Fighter
// ─────────────────────────────────────────────
export class Fighter {
  constructor(x, floorY, facing, color) {
    // Position / physics
    this.x = x;
    this.y = floorY;
    this.floorY = floorY;
    this.vx = 0;
    this.vy = 0;
    this.facing = facing; // 1 = right, -1 = left

    // Dimensions (stick figure bounding)
    this.width = 40;
    this.height = 120;

    // State
    this.state = "idle"; // idle | walk | jump | crouch | attack | hitstun | blockstun
    this.health = 100;
    this.color = color;

    // Character portrait (head/bust PNG). When set and loaded, draw() replaces
    // the stick figure's circle head with it. Falls back to the circle otherwise.
    this.sprite = null;

    // Attack state
    this.currentAttack = null;
    this.attackFrame = 0;
    this.attackContext = "stand"; // 'stand' | 'crouch' | 'air'
    this.attackHasHit = false; // true once this attack connects
    this.stunFrames = 0;

    // Previous frame impact point for sweep detection
    this._prevImpact = null; // [wx, wy] or null

    // Animation helpers
    this.animTimer = 0;

    // Double jump
    this.jumpCount = 0;
    this.maxJumps = 1;
    this.flipAngle = 0; // radians, for somersault
    this.isFlipping = false;
    this.flipCount = 0;
    this.maxFlips = 1;

    // Dash
    this.dashTimer = 0; // time remaining in dash
    this.dashDir = 0; // -1 or 1
    this.dashCooldown = 0; // seconds until next dash allowed
    this.parryTimer = 0;
    this.parryCooldown = 0;

    // Hadouken cooldown + per-match use cap
    this.hadoukenCooldown = 0; // seconds remaining
    this.hadoukenUsesLeft = HADOUKEN_MAX_USES;
    this.superUsesLeft = SUPER_MAX_USES;
    this.superCooldown = 0;
    this.ultimateUsesLeft = ULTIMATE_MAX_USES;
    this.ultimateCooldown = 0;

    // Per-frame events for SFX (consumed by Game each frame)
    this.events = new Set();
  }

  get grounded() {
    return this.y >= this.floorY;
  }

  /** Serialize all simulation state to a plain object (server snapshot format). */
  toSnapshot() {
    return {
      x: this.x, y: this.y, vx: this.vx, vy: this.vy,
      facing: this.facing, state: this.state, health: this.health,
      current_attack: this.currentAttack,
      attack_frame: this.attackFrame,
      attack_context: this.attackContext,
      attack_has_hit: this.attackHasHit,
      stun_frames: this.stunFrames,
      dash_timer: this.dashTimer,
      dash_dir: this.dashDir,
      dash_cooldown: this.dashCooldown,
      parry_timer: this.parryTimer,
      parry_cooldown: this.parryCooldown,
      is_flipping: this.isFlipping,
      flip_angle: this.flipAngle,
      jump_count: this.jumpCount,
      flip_count: this.flipCount,
      hadouken_cooldown: this.hadoukenCooldown,
      hadouken_uses_left: this.hadoukenUsesLeft,
      super_uses_left: this.superUsesLeft,
      super_cooldown: this.superCooldown,
      ultimate_uses_left: this.ultimateUsesLeft,
      ultimate_cooldown: this.ultimateCooldown,
    };
  }

  /** Restore simulation state from a snapshot (server format, snake_case keys). */
  fromSnapshot(s) {
    this.x = s.x;
    this.y = s.y;
    this.vx = s.vx;
    this.vy = s.vy;
    this.facing = s.facing;
    this.state = s.state;
    this.health = s.health;
    this.currentAttack = s.current_attack;
    this.attackFrame = s.attack_frame;
    this.attackContext = s.attack_context;
    this.attackHasHit = s.attack_has_hit;
    this.stunFrames = s.stun_frames;
    this.dashTimer = s.dash_timer;
    this.dashDir = s.dash_dir;
    this.dashCooldown = s.dash_cooldown || 0;
    this.parryTimer = s.parry_timer || 0;
    this.parryCooldown = s.parry_cooldown || 0;
    this.isFlipping = s.is_flipping;
    this.flipAngle = s.flip_angle;
    this.jumpCount = s.jump_count;
    this.flipCount = s.flip_count;
    this.hadoukenCooldown = s.hadouken_cooldown || 0;
    this.hadoukenUsesLeft =
      s.hadouken_uses_left != null ? s.hadouken_uses_left : HADOUKEN_MAX_USES;
    this.superUsesLeft = s.super_uses_left != null ? s.super_uses_left : SUPER_MAX_USES;
    this.superCooldown = s.super_cooldown || 0;
    this.ultimateUsesLeft = s.ultimate_uses_left != null ? s.ultimate_uses_left : ULTIMATE_MAX_USES;
    this.ultimateCooldown = s.ultimate_cooldown || 0;
    this._prevImpact = null;
  }

  get centerX() {
    return this.x;
  }

  get hurtboxLeft() {
    return this.x - this.width / 2;
  }

  get hurtboxRight() {
    return this.x + this.width / 2;
  }

  update(dt, actions, justPressed, opponent, stageLeft, stageRight) {
    this.events.clear();
    const frames = dt * 60; // convert to ~60fps frame units
    this.animTimer += dt;

    // Tick hadouken cooldown
    if (this.hadoukenCooldown > 0) this.hadoukenCooldown -= dt;
    if (this.superCooldown > 0) this.superCooldown = Math.max(0, this.superCooldown - dt);
    if (this.ultimateCooldown > 0) this.ultimateCooldown = Math.max(0, this.ultimateCooldown - dt);

    // Tick dash cooldown
    if (this.dashCooldown > 0) this.dashCooldown -= dt;
    if (this.parryCooldown > 0) this.parryCooldown = Math.max(0, this.parryCooldown - dt);

    // Progress somersault
    if (this.isFlipping && !this.grounded) {
      this.flipAngle += dt * Math.PI * 4; // full rotation in ~0.5s
      if (this.flipAngle >= Math.PI * 2) {
        this.flipAngle = 0;
        this.isFlipping = false;
      }
    }

    // --- Stun states ---
    if (["hitstun", "blockstun", "parried", "knockdown", "getup"].includes(this.state)) {
      this.stunFrames -= frames;
      if (this.stunFrames <= 0) {
        if (this.state === "knockdown") { this.state = "getup"; this.stunFrames = 12; }
        else { this.stunFrames = 0; this.state = "idle"; }
      }
      this._applyPhysics(dt, stageLeft, stageRight, opponent);
      return;
    }

    // --- Attack state (still allows movement) ---
    if (this.state === "attack") {
      const prevAttackFrame = this.attackFrame;
      this.attackFrame += frames;
      const data = this.currentAttack === Actions.HADOUKEN ? HADOUKEN_DATA : ATTACK_DATA[this.currentAttack];

      // Hadouken: emit fire event when entering active frames
      if (this.currentAttack === Actions.HADOUKEN && prevAttackFrame < data.startup && this.attackFrame >= data.startup) {
        this.events.add('hadouken:fire');
        this.hadoukenCooldown = HADOUKEN_COOLDOWN;
        this.hadoukenUsesLeft -= 1;
      }

      const totalFrames = data.startup + data.active + data.recovery;
      if (this.attackFrame >= totalFrames) {
        if (!this.grounded) this.state = "jump";
        else if (actions.has(Actions.DOWN)) this.state = "crouch";
        else this.state = "idle";
        this.currentAttack = null;
      }
      // Supers commit to a fixed trajectory.
      this.vx = 0;
      if (this.currentAttack === Actions.SHADOW_RUSH && this.attackFrame < 27 && opponent) {
        const gap = opponent.x - this.x;
        const remaining = Math.max(0, Math.abs(gap) - 52);
        this.vx = Math.sign(gap) * Math.min(1050, remaining / dt);
      } else if (this.currentAttack === Actions.METEOR_RUSH && this.attackFrame < 12) {
        this.vx = this.facing * 260;
      } else if (this.currentAttack === Actions.METEOR_DIVE && this.attackFrame >= 4) {
        this.vx = this.facing * 180;
        this.vy = Math.max(this.vy, 360);
      } else if (!SUPER_ATTACKS.has(this.currentAttack) && !ULTIMATE_ATTACKS.has(this.currentAttack) && !this.attackHasHit) {
        if (actions.has(Actions.LEFT)) this.vx = -WALK_SPEED;
        if (actions.has(Actions.RIGHT)) this.vx = WALK_SPEED;
      }
      this._applyPhysics(dt, stageLeft, stageRight, opponent);
      return;
    }

    if (this.state === "parry") {
      this.parryTimer -= dt;
      if (this.parryTimer <= 0) { this.parryTimer = 0; this.state = "idle"; }
      this.vx = 0;
      this._applyPhysics(dt, stageLeft, stageRight, opponent);
      return;
    }

    // --- Dash (from compound actions) ---
    // Directional dashes (from keyboard: always left/right)
    if (justPressed.has(Actions.DASH_LEFT) && this.dashCooldown <= 0) {
      this.dashTimer = DASH_DURATION;
      this.dashCooldown = DASH_COOLDOWN;
      this.dashDir = -1;
      this.events.add("dash");
    }
    if (justPressed.has(Actions.DASH_RIGHT) && this.dashCooldown <= 0) {
      this.dashTimer = DASH_DURATION;
      this.dashCooldown = DASH_COOLDOWN;
      this.dashDir = 1;
      this.events.add("dash");
    }
    // Semantic dashes (from voice/LLM: relative to facing)
    if (justPressed.has(Actions.DASH_FORWARD) && this.dashCooldown <= 0) {
      this.dashTimer = DASH_DURATION;
      this.dashCooldown = DASH_COOLDOWN;
      this.dashDir = this.facing;
      this.events.add("dash");
    }
    if (justPressed.has(Actions.DASH_BACK) && this.dashCooldown <= 0) {
      this.dashTimer = DASH_DURATION;
      this.dashCooldown = DASH_COOLDOWN;
      this.dashDir = -this.facing;
      this.events.add("dash");
    }

    if (justPressed.has(Actions.PARRY) && this.grounded && this.parryCooldown <= 0) {
      this.state = "parry";
      this.parryTimer = PARRY_WINDOW;
      this.parryCooldown = PARRY_COOLDOWN;
      this.vx = 0; this.dashTimer = 0; this.currentAttack = null;
      this.events.add("parry");
      this._applyPhysics(dt, stageLeft, stageRight, opponent);
      return;
    }

    // --- Movement ---
    this.vx = 0;

    if (this.dashTimer > 0) {
      this.dashTimer -= dt;
      this.vx = this.dashDir * DASH_SPEED;
    } else {
      if (actions.has(Actions.LEFT)) this.vx = -WALK_SPEED;
      if (actions.has(Actions.RIGHT)) this.vx = WALK_SPEED;
    }

    if (actions.has(Actions.DOWN) && this.grounded) {
      this.state = "crouch";
      this.vx = 0;
      this.dashTimer = 0;
    } else if (!this.grounded) {
      this.state = "jump";
    } else if (this.vx !== 0) {
      this.state = "walk";
    } else {
      this.state = "idle";
    }

    // Reset jump count on landing
    if (this.grounded) {
      this.jumpCount = 0;
      this.flipCount = 0;
      this.isFlipping = false;
      this.flipAngle = 0;
    }

    // Jump (from compound action)
    if (justPressed.has(Actions.JUMP) && this.jumpCount < this.maxJumps) {
      this.vy = JUMP_VELOCITY;
      if (this.grounded) this.y -= 1;
      this.jumpCount++;
      this.state = "jump";
    }

    // Somersault (from compound action)
    if (
      justPressed.has(Actions.SOMERSAULT) &&
      !this.grounded &&
      this.flipCount < this.maxFlips
    ) {
      this.vy = JUMP_VELOCITY * 0.85;
      this.jumpCount = this.maxJumps; // consume remaining jumps
      this.flipCount++;
      this.isFlipping = true;
      this.flipAngle = 0;
      this.events.add("somersault");
    }

    // Hadouken input (check before normal attacks — takes priority)
    if (
      justPressed.has(Actions.HADOUKEN) &&
      this.state !== "attack" &&
      this.hadoukenCooldown <= 0 &&
      this.hadoukenUsesLeft > 0 &&
      this.grounded
    ) {
      this.attackContext = "stand";
      this.state = "attack";
      this.currentAttack = Actions.HADOUKEN;
      this.attackFrame = 0;
      this.attackHasHit = false;
      this.dashTimer = 0; // cancel any active dash
      this.events.add("hadouken:windup");
    }

    // Attack input (edge-triggered) — allowed from any non-attack, non-stun state
    for (const action of justPressed) {
      if (ATTACK_ACTIONS.has(action) && this.state !== "attack") {
        if (ULTIMATE_ATTACKS.has(action)) {
          if (!this.grounded || this.ultimateUsesLeft <= 0 || this.ultimateCooldown > 0 || !opponent) continue;
          const distance = Math.abs(opponent.x - this.x);
          if (action === Actions.SHADOW_RUSH && (distance < 120 || distance > 540)) continue;
          if (action === Actions.PULSE_COUNTER && (distance > 115 || opponent.state !== "attack")) continue;
          if (action === Actions.GUARD_BREAK && (distance > 72 || !opponent.grounded)) continue;
          this.ultimateUsesLeft--;
          this.ultimateCooldown = ULTIMATE_COOLDOWN;
          this.vx = 0;
          this.dashTimer = 0;
        }
        if (SUPER_ATTACKS.has(action)) {
          if (this.superUsesLeft <= 0 || this.superCooldown > 0) continue;
          if (action === Actions.METEOR_DIVE ? this.grounded : !this.grounded) continue;
          this.superUsesLeft--;
          this.superCooldown = SUPER_COOLDOWN;
        }
        // Track context for skeleton poses
        if (!this.grounded) this.attackContext = "air";
        else if (this.state === "crouch") this.attackContext = "crouch";
        else this.attackContext = "stand";

        this.state = "attack";
        this.currentAttack = action;
        this.attackFrame = 0;
        this.attackHasHit = false;
        const atkData = ATTACK_DATA[action];
        const isPunch = action.includes("Punch") || action === Actions.UPPERCUT;
        this.events.add(
          isPunch ? `punch:${atkData.damage}` : `kick:${atkData.damage}`,
        );
        break;
      }
    }

    this._applyPhysics(dt, stageLeft, stageRight, opponent);
  }

  _applyPhysics(dt, stageLeft, stageRight, opponent) {
    // Gravity
    if (!this.grounded || this.vy < 0) {
      this.vy += GRAVITY * dt;
    }

    this.x += this.vx * dt;
    this.y += this.vy * dt;

    // Floor clamp
    if (this.y >= this.floorY) {
      this.y = this.floorY;
      this.vy = 0;
    }

    // Stage bounds
    if (this.x - this.width / 2 < stageLeft)
      this.x = stageLeft + this.width / 2;
    if (this.x + this.width / 2 > stageRight)
      this.x = stageRight - this.width / 2;

    // Push apart (no overlapping)
    if (opponent) {
      const overlap = this._getOverlap(opponent);
      if (overlap > 0) {
        const push = overlap / 2;
        if (this.x < opponent.x) {
          this.x -= push;
          opponent.x += push;
        } else {
          this.x += push;
          opponent.x -= push;
        }
      }
    }
  }

  _getOverlap(other) {
    const myLeft = this.hurtboxLeft;
    const myRight = this.hurtboxRight;
    const otherLeft = other.hurtboxLeft;
    const otherRight = other.hurtboxRight;
    return Math.max(
      0,
      Math.min(myRight, otherRight) - Math.max(myLeft, otherLeft),
    );
  }

  // ─────────────────────────────────────────
  // Hitbox / Hurtbox system
  // ─────────────────────────────────────────

  /** Rotate a local skeleton point through flip angle, return world coords */
  _localToWorld(lx, ly) {
    if (this.isFlipping) {
      const pivotY = -55;
      const rx = lx;
      const ry = ly - pivotY;
      const angle = this.flipAngle * this.facing;
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      const rotX = rx * cos - ry * sin;
      const rotY = rx * sin + ry * cos;
      return [this.x + rotX, this.y + rotY + pivotY];
    }
    return [this.x + lx, this.y + ly];
  }

  /**
   * Build a hurtbox for a limb segment from world-space endpoints.
   * Ensures minimum thickness so boxes don't collapse on any axis,
   * keeping them snug around the limb geometry.
   */
  _limbBox(zone, _localA, _localB, worldA, worldB, thickness, multiplier) {
    const cx = (worldA[0] + worldB[0]) / 2;
    const cy = (worldA[1] + worldB[1]) / 2;
    const spanX = Math.abs(worldA[0] - worldB[0]);
    const spanY = Math.abs(worldA[1] - worldB[1]);
    const w = Math.max(spanX + 4, thickness);
    const h = Math.max(spanY + 4, thickness);
    return { zone, x: cx - w / 2, y: cy - h / 2, w, h, multiplier };
  }

  /** Returns hurtboxes for every limb, in world coords */
  getHurtboxes() {
    const s = this._buildSkeleton();

    // World-space joints
    const head = this._localToWorld(s.head[0], s.head[1]);
    const shoulder = this._localToWorld(s.shoulder[0], s.shoulder[1]);
    const hip = this._localToWorld(s.hip[0], s.hip[1]);
    const kneeBack = this._localToWorld(s.kneeBack[0], s.kneeBack[1]);
    const kneeFront = this._localToWorld(s.kneeFront[0], s.kneeFront[1]);
    const footBack = this._localToWorld(s.footBack[0], s.footBack[1]);
    const footFront = this._localToWorld(s.footFront[0], s.footFront[1]);
    const elbowBack = this._localToWorld(s.elbowBack[0], s.elbowBack[1]);
    const elbowFront = this._localToWorld(s.elbowFront[0], s.elbowFront[1]);
    const handBack = this._localToWorld(s.handBack[0], s.handBack[1]);
    const handFront = this._localToWorld(s.handFront[0], s.handFront[1]);

    const LIMB_PAD = 4;
    const TORSO_PAD = 6;

    return [
      // Head — small fixed-size precision target (2x)
      {
        zone: "head",
        x: head[0] - 7,
        y: head[1] - 7,
        w: 14,
        h: 14,
        multiplier: 1.25,
      },
      // Crotch — tiny precision target (3x)
      {
        zone: "crotch",
        x: hip[0] - 2,
        y: hip[1] - 2,
        w: 4,
        h: 4,
        multiplier: 1,
      },
      // Torso (1x)
      this._limbBox("body", s.shoulder, s.hip, shoulder, hip, TORSO_PAD, 1),
      // Arms (0.5x)
      this._limbBox(
        "arm",
        s.shoulder,
        s.elbowBack,
        shoulder,
        elbowBack,
        LIMB_PAD,
        0.5,
      ),
      this._limbBox(
        "arm",
        s.elbowBack,
        s.handBack,
        elbowBack,
        handBack,
        LIMB_PAD,
        0.5,
      ),
      this._limbBox(
        "arm",
        s.shoulder,
        s.elbowFront,
        shoulder,
        elbowFront,
        LIMB_PAD,
        0.5,
      ),
      this._limbBox(
        "arm",
        s.elbowFront,
        s.handFront,
        elbowFront,
        handFront,
        LIMB_PAD,
        0.5,
      ),
      // Legs (0.5x)
      this._limbBox("leg", s.hip, s.kneeBack, hip, kneeBack, LIMB_PAD, 0.5),
      this._limbBox(
        "leg",
        s.kneeBack,
        s.footBack,
        kneeBack,
        footBack,
        LIMB_PAD,
        0.5,
      ),
      this._limbBox("leg", s.hip, s.kneeFront, hip, kneeFront, LIMB_PAD, 0.5),
      this._limbBox(
        "leg",
        s.kneeFront,
        s.footFront,
        kneeFront,
        footFront,
        LIMB_PAD,
        0.5,
      ),
    ];
  }

  /** Returns the current attack impact point in world coords, or null */
  _getImpactPoint() {
    if (this.state !== "attack" || !this.currentAttack) return null;
    const skeleton = this._buildSkeleton();
    const isPunch = this._isPunchAttack();
    const joint = isPunch ? skeleton.handFront : skeleton.footFront;
    return this._localToWorld(joint[0], joint[1]);
  }

  /** World-space endpoints of the striking limb (forearm for punches, shin for kicks) */
  _getStrikeLimb() {
    if (this.state !== "attack" || !this.currentAttack) return null;
    const skeleton = this._buildSkeleton();
    const isPunch = this._isPunchAttack();
    const a = isPunch ? skeleton.elbowFront : skeleton.kneeFront;
    const b = isPunch ? skeleton.handFront : skeleton.footFront;
    return [this._localToWorld(a[0], a[1]), this._localToWorld(b[0], b[1])];
  }

  /** Returns the attack hitbox rect in world coords, or null if not in active frames or already hit */
  getAttackHitbox() {
    if (this.state !== "attack" || !this.currentAttack || this.attackHasHit)
      return null;
    // Hadouken has no melee hitbox — projectile handles damage
    if (this.currentAttack === Actions.HADOUKEN) return null;
    const data = ATTACK_DATA[this.currentAttack];
    if (
      this.attackFrame < data.startup ||
      this.attackFrame >= data.startup + data.active
    ) {
      return null;
    }

    const boxesV2 = {
      [Actions.LIGHT_PUNCH]: [8, -110, 45, 42],
      [Actions.MEDIUM_PUNCH]: [8, -112, 58, 45],
      [Actions.HEAVY_PUNCH]: [8, -115, 72, 50],
      [Actions.LIGHT_KICK]: [8, -57, 56, 34],
      [Actions.MEDIUM_KICK]: [8, -64, 68, 42],
      [Actions.HEAVY_KICK]: [8, -62, 78, 48],
      [Actions.UPPERCUT]: [4, -175, 54, 145],
      [Actions.SWEEP]: [8, -38, 82, 32],
      [Actions.GUARD_BREAK]: [8, -104, 64, 82],
    };
    if (boxesV2[this.currentAttack]) {
      const [forward, dy, w, h] = boxesV2[this.currentAttack];
      return { x: this.facing === 1 ? this.x + forward : this.x - forward - w,
        y: this.y + dy, w, h };
    }
    if (SUPER_ATTACKS.has(this.currentAttack)) {
      const boxes = {
        [Actions.METEOR_RUSH]: [14, -100, 86, 68],
        [Actions.SKY_BREAKER]: [4, -155, 62, 130],
        [Actions.METEOR_DIVE]: [8, -90, 72, 78],
      };
      const [forward, dy, w, h] = boxes[this.currentAttack];
      return { x: this.facing === 1 ? this.x + forward : this.x - forward - w,
        y: this.y + dy, w, h };
    }
    if (this.currentAttack === Actions.SHADOW_RUSH) {
      return { x: this.facing === 1 ? this.x + 8 : this.x - 82,
        y: this.y - 110, w: 74, h: 78 };
    }
    if (this.currentAttack === Actions.PULSE_COUNTER) {
      return { x: this.x - 105, y: this.y - 125, w: 210, h: 110 };
    }
    const limb = this._getStrikeLimb();
    if (!limb) return null;
    const [a, b] = limb;
    const pad = 4;
    const minX = Math.min(a[0], b[0]) - pad;
    const minY = Math.min(a[1], b[1]) - pad;
    const maxX = Math.max(a[0], b[0]) + pad;
    const maxY = Math.max(a[1], b[1]) + pad;
    return { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
  }

  /** Store current impact point for next frame's sweep. Call at end of update. */
  updateImpactTracking() {
    if (this.state === "attack" && this.currentAttack) {
      const data = this.currentAttack === Actions.HADOUKEN ? HADOUKEN_DATA : ATTACK_DATA[this.currentAttack];
      // Track only during ACTIVE frames so the sweep covers real extension,
      // not the wind-up→extension snap (which over-inflated the hitbox).
      if (this.attackFrame >= data.startup && this.attackFrame < data.startup + data.active) {
        this._prevImpact = this._getImpactPoint();
        return;
      }
    }
    this._prevImpact = null;
  }

  /** Returns the current attack's data, or null */
  getAttackData() {
    if (this.currentAttack === Actions.HADOUKEN) return HADOUKEN_DATA;
    return this.currentAttack ? ATTACK_DATA[this.currentAttack] : null;
  }

  /** Check if current attack hits opponent. Returns { hitData, zone, multiplier } or null */
  getAttackHit(opponent) {
    if (this.currentAttack === Actions.GUARD_BREAK && !opponent.grounded) return null;
    if (ATTACK_DATA[this.currentAttack]?.type === "high" && opponent.grounded && opponent.state === "crouch") return null;
    const hitbox = this.getAttackHitbox();
    if (!hitbox) return null;

    const hurtboxes = opponent.getHurtboxes();

    // Check each zone — return highest multiplier hit
    let bestHit = null;
    for (const hurtbox of hurtboxes) {
      if (this._rectsOverlap(hitbox, hurtbox)) {
        if (!bestHit || hurtbox.multiplier > bestHit.multiplier) {
          bestHit = {
            hitData: this.currentAttack === Actions.HADOUKEN ? HADOUKEN_DATA : ATTACK_DATA[this.currentAttack],
            zone: hurtbox.zone,
            multiplier: hurtbox.multiplier,
          };
        }
      }
    }
    if (bestHit && this.currentAttack === Actions.GUARD_BREAK) {
      return { ...bestHit, zone: "body", multiplier: 1 };
    }
    return bestHit;
  }

  _rectsOverlap(a, b) {
    return (
      a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y
    );
  }

  applyHit(hitData, multiplier, attackerX) {
    const totalDamage = hitData.damage * multiplier;
    this.health = Math.max(0, this.health - totalDamage);
    this.state = [ATTACK_DATA[Actions.SWEEP], ATTACK_DATA[Actions.GUARD_BREAK]].includes(hitData) ? "knockdown" : "hitstun";
    this.stunFrames = this.state === "knockdown" ? 30 : hitData.hitstun;
    // Knockback scales with multiplier
    const dir = this.x > attackerX ? 1 : -1;
    this.vx = dir * (100 + multiplier * 50);
    // Launchers (uppercut) pop the opponent into the air; gravity pulls them
    // back down during hitstun (see _applyPhysics — vy < 0 forces gravity).
    if (hitData.launch > 0) this.vy = -hitData.launch;
    this.currentAttack = null;
  }

  applyBlock(hitData) {
    this.state = "blockstun";
    this.stunFrames = hitData.blockstun;
    this.vx = 0;
    this.currentAttack = null;
    // Chip damage — blocking is not free.
    this.health = Math.max(0, this.health - hitData.damage * BLOCK_CHIP);
  }

  isBlocking(actions) {
    // Attacking or being hit cannot become an instant guard.
    if (!["idle", "walk", "crouch", "blockstun"].includes(this.state)) return false;
    if (this.facing === 1 && actions.has(Actions.LEFT)) return true;
    if (this.facing === -1 && actions.has(Actions.RIGHT)) return true;
    return false;
  }

  canBlock(actions, attackType) {
    return attackType !== "throw" && this.grounded && this.isBlocking(actions)
      && (attackType !== "low" || actions.has(Actions.DOWN));
  }

  isParrying() { return this.state === "parry" && this.parryTimer > 0; }

  applyParried() {
    this.state = "parried";
    this.stunFrames = PARRIED_STUN;
    this.vx = 0; this.vy = 0; this.currentAttack = null; this.attackFrame = 0;
  }

  isInvulnerable() {
    // Dashing grants brief i-frames (dodge) — matches game_engine/fighter.py
    return this.dashTimer > 0 || ["knockdown", "getup"].includes(this.state) || (this.state === "attack" &&
      this.currentAttack === Actions.PULSE_COUNTER && this.attackFrame < 12);
  }

  _isPunchAttack() {
    // Uppercut is a punch-flavoured special (hand strike) — matches game_engine/fighter.py
    return (
      this.currentAttack != null &&
      (this.currentAttack.includes("Punch") ||
        this.currentAttack === Actions.UPPERCUT ||
        this.currentAttack === Actions.METEOR_RUSH ||
        this.currentAttack === Actions.SKY_BREAKER ||
        this.currentAttack === Actions.SHADOW_RUSH ||
        this.currentAttack === Actions.PULSE_COUNTER ||
        this.currentAttack === Actions.GUARD_BREAK)
    );
  }

  // ─────────────────────────────────────────
  // Rendering — stick figure, anchored at feet
  // ─────────────────────────────────────────

  // All positions built UPWARD from feet (0,0 = ground contact)
  // Skeleton: feet → knees → hips → torso → shoulders → head
  //           shoulders → elbows → hands

  draw(ctx, { preserveColor = false } = {}) {
    ctx.save();
    // Translate to foot position (this.y = ground level when grounded)
    ctx.translate(this.x, this.y);

    // Somersault rotation — rotate around the body center
    if (this.isFlipping) {
      const pivotY = -55; // roughly center of body
      ctx.translate(0, pivotY);
      ctx.rotate(this.flipAngle * this.facing);
      ctx.translate(0, -pivotY);
    }

    ctx.strokeStyle = this.color;
    ctx.fillStyle = this.color;
    ctx.lineWidth = 4.5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (!preserveColor && this.state === "hitstun") {
      ctx.strokeStyle = "#ff4444";
      ctx.fillStyle = "#ff4444";
    } else if (!preserveColor && this.state === "blockstun") {
      ctx.strokeStyle = "#4488ff";
      ctx.fillStyle = "#4488ff";
    }

    if (this.state === "attack" && (SUPER_ATTACKS.has(this.currentAttack) || ULTIMATE_ATTACKS.has(this.currentAttack))) {
      const palette = {
        [Actions.METEOR_RUSH]: "#ff9d40",
        [Actions.SKY_BREAKER]: "#65cfff",
        [Actions.METEOR_DIVE]: "#d582ff",
        [Actions.SHADOW_RUSH]: "#ffdc69",
        [Actions.PULSE_COUNTER]: "#62e6ef",
        [Actions.GUARD_BREAK]: "#ff7159",
      };
      ctx.strokeStyle = preserveColor ? this.color : palette[this.currentAttack];
      ctx.fillStyle = ctx.strokeStyle;
      ctx.shadowColor = ctx.strokeStyle;
      ctx.shadowBlur = 18;
      ctx.lineWidth = 5;
    }
    const f = this.facing;
    const skeleton = this._buildSkeleton();

    // Draw limbs (lines between joints)
    this._drawLimb(ctx, skeleton.footBack, skeleton.kneeBack);
    this._drawLimb(ctx, skeleton.kneeBack, skeleton.hip);
    this._drawLimb(ctx, skeleton.footFront, skeleton.kneeFront);
    this._drawLimb(ctx, skeleton.kneeFront, skeleton.hip);
    // A two-segment spine follows the pelvis and shoulders, so strikes read as
    // weight transfer instead of a rigid torso swinging as one straight stick.
    const spineMid = [
      (skeleton.hip[0] + skeleton.shoulder[0]) * 0.5 -
        (this.state === "attack" ? this.facing * 3 : 0),
      (skeleton.hip[1] + skeleton.shoulder[1]) * 0.5,
    ];
    this._drawLimb(ctx, skeleton.hip, spineMid);
    this._drawLimb(ctx, spineMid, skeleton.shoulder);
    this._drawLimb(ctx, skeleton.shoulder, skeleton.elbowBack);
    this._drawLimb(ctx, skeleton.elbowBack, skeleton.handBack);
    this._drawLimb(ctx, skeleton.shoulder, skeleton.elbowFront);
    this._drawLimb(ctx, skeleton.elbowFront, skeleton.handFront);

    // Head — character portrait PNG replaces the stick figure's circle head.
    // The portrait is a bust (head + shoulders), so it rests on the shoulder line.
    const headImg = this.sprite;
    if (headImg && headImg.complete && headImg.naturalWidth > 0) {
      const rh = 43; // keep the portrait in proportion with the body
      const rw = rh * (headImg.naturalWidth / headImg.naturalHeight);
      const cx = skeleton.head[0];
      const bottomY = skeleton.head[1] + 12; // align bust bottom with shoulder/neck
      if (this.facing === -1) {
        ctx.drawImage(headImg, cx + rw / 2, bottomY - rh, -rw, rh);
      } else {
        ctx.drawImage(headImg, cx - rw / 2, bottomY - rh, rw, rh);
      }
    } else {
      ctx.beginPath();
      ctx.arc(skeleton.head[0], skeleton.head[1], 10, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Fist/foot impact indicator during active attack frames (skip hadouken — projectile handles it)
    if (this.state === "attack" && this.currentAttack && this.currentAttack !== Actions.HADOUKEN) {
      const data = ATTACK_DATA[this.currentAttack];
      if (
        data &&
        this.attackFrame >= data.startup &&
        this.attackFrame < data.startup + data.active
      ) {
        const isPunch = this._isPunchAttack();
        const impactPoint = isPunch ? skeleton.handFront : skeleton.footFront;
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(impactPoint[0], impactPoint[1], 5, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    if (this.state === "attack" && SUPER_ATTACKS.has(this.currentAttack)) {
      const data = ATTACK_DATA[this.currentAttack];
      const active = this.attackFrame >= data.startup && this.attackFrame < data.startup + data.active;
      ctx.save();
      ctx.globalAlpha = active ? 0.9 : 0.35;
      ctx.lineWidth = active ? 8 : 3;
      ctx.beginPath();
      if (this.currentAttack === Actions.METEOR_RUSH) {
        ctx.moveTo(-f * 48, -65);
        ctx.quadraticCurveTo(f * 15, -118, f * 100, -58);
      } else if (this.currentAttack === Actions.SKY_BREAKER) {
        ctx.moveTo(-f * 22, -20);
        ctx.quadraticCurveTo(f * 85, -90, f * 27, -160);
      } else {
        ctx.moveTo(-f * 34, -132);
        ctx.quadraticCurveTo(f * 56, -72, f * 92, -12);
      }
      ctx.stroke();
      ctx.restore();
    }

    if (this.state === "attack" && ULTIMATE_ATTACKS.has(this.currentAttack)) {
      const data = ATTACK_DATA[this.currentAttack];
      ctx.save();
      ctx.shadowBlur = 0;
      if (this.currentAttack === Actions.SHADOW_RUSH) {
        if (this.attackFrame < data.startup) {
          ctx.strokeStyle = "rgba(255,220,105,.55)";
          ctx.lineWidth = 3;
          for (let i = 0; i < 4; i++) {
            ctx.beginPath();
            ctx.moveTo(-f * (22 + i * 14), -36 - i * 15);
            ctx.lineTo(-f * (67 + i * 17), -36 - i * 15);
            ctx.stroke();
          }
        } else if (this.attackFrame < data.startup + data.active + 12) {
          const fade = Math.max(0, 1 - (this.attackFrame - data.startup) / (data.active + 12));
          ctx.strokeStyle = `rgba(255,242,165,${0.9 * fade})`;
          ctx.lineWidth = 4 + 5 * fade;
          ctx.beginPath();
          ctx.arc(f * 88, -80, 27 + 24 * (1 - fade), -1.2, 1.2);
          ctx.stroke();
        }
      } else if (this.currentAttack === Actions.PULSE_COUNTER && this.attackFrame >= data.startup && this.attackFrame < data.startup + data.active + 18) {
        const progress = (this.attackFrame - data.startup) / (data.active + 18);
        const radius = 35 + 125 * progress;
        ctx.strokeStyle = `rgba(94,236,250,${0.85 * (1 - progress)})`;
        ctx.lineWidth = 4 + 5 * (1 - progress);
        ctx.beginPath();
        ctx.ellipse(0, -65, radius, radius * 0.7, 0, 0, Math.PI * 2);
        ctx.stroke();
      } else if (this.currentAttack === Actions.GUARD_BREAK) {
        const flash = Math.max(0, 1 - Math.abs(this.attackFrame - data.startup) / 18);
        ctx.strokeStyle = `rgba(255,113,89,${0.9 * flash})`;
        ctx.lineWidth = 3 + flash * 5;
        ctx.beginPath();
        ctx.moveTo(f * 22, -92);
        ctx.quadraticCurveTo(f * 83, -105 - 20 * flash, f * 77, -43);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(f * 67, -65, 15 + 35 * flash, -1.1, 1.1);
        ctx.stroke();
      }
      ctx.restore();
    }

    ctx.restore();
  }

  /** Draw hitboxes and hurtboxes (call from game with world-space ctx) */
  drawHitboxes(ctx) {
    ctx.save();
    ctx.globalAlpha = 0.2;

    const hurtboxes = this.getHurtboxes();
    const zoneColors = {
      head: "#ff0", // yellow — 2x
      crotch: "#f0f", // magenta — 3x
      body: "#0f0", // green — 1x
      arm: "#0aa", // teal — 0.5x
      leg: "#0aa", // teal — 0.5x
    };
    for (const box of hurtboxes) {
      ctx.fillStyle = zoneColors[box.zone] || "#0f0";
      ctx.fillRect(box.x, box.y, box.w, box.h);
    }

    // Attack hitbox
    const hitbox = this.getAttackHitbox();
    if (hitbox) {
      ctx.globalAlpha = 0.5;
      ctx.fillStyle = "#f00";
      ctx.fillRect(hitbox.x, hitbox.y, hitbox.w, hitbox.h);
    }

    ctx.restore();
  }

  _drawLimb(ctx, from, to) {
    ctx.beginPath();
    ctx.moveTo(from[0], from[1]);
    ctx.lineTo(to[0], to[1]);
    ctx.stroke();
  }

  _buildSkeleton() {
    const f = this.facing;

    // Base measurements
    const legLen = 32;
    const thighLen = 30;
    const torsoLen = 40;
    const upperArm = 22;
    const forearm = 20;
    const headRadius = 10;

    switch (this.state) {
      case "idle":
        return this._skeletonIdle(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "walk":
        return this._skeletonWalk(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "jump":
        return this._skeletonJump(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "crouch":
        return this._skeletonCrouch(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "attack":
        return this._skeletonAttack(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "parried":
      case "hitstun":
        return this._skeletonHitstun(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      case "knockdown":
        return this._skeletonKnockdown(f);
      case "getup":
        return this._skeletonCrouch(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius);
      case "parry":
      case "blockstun":
        return this._skeletonBlock(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
      default:
        return this._skeletonIdle(
          f,
          legLen,
          thighLen,
          torsoLen,
          upperArm,
          forearm,
          headRadius,
        );
    }
  }

  _skeletonIdle(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius) {
    // Subtle idle breathing — bob the shoulders slightly
    const breathe = Math.sin(this.animTimer * 3) * 1.5;

    const footBack = [-f * 8, 0];
    const footFront = [f * 8, 0];
    const kneeBack = [-f * 4, -legLen];
    const kneeFront = [f * 4, -legLen];
    const hip = [0, -(legLen + thighLen * 0.3)];
    const shoulder = [0, -(legLen + thighLen + torsoLen) + breathe];
    const head = [
      0,
      -(legLen + thighLen + torsoLen + headRadius + 2) + breathe,
    ];
    // Fighter stance — guard up
    const elbowFront = [f * 15, shoulder[1] + 12];
    const handFront = [f * 10, shoulder[1] - 2];
    const elbowBack = [-f * 8, shoulder[1] + 15];
    const handBack = [-f * 4, shoulder[1] + 5];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonWalk(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius) {
    const cycle = Math.sin(this.animTimer * 10);
    const stride = cycle * 12;

    const liftFront = Math.max(0, cycle) * 8;
    const liftBack = Math.max(0, -cycle) * 8;
    const bodyRise = Math.abs(cycle) * 1.5;
    const footBack = [-f * 8 - stride * 0.5, -liftBack];
    const footFront = [f * 8 + stride * 0.5, -liftFront];
    const kneeBack = [-f * 4 - stride * 0.3, -legLen + liftBack * 0.45];
    const kneeFront = [f * 4 + stride * 0.3, -legLen + liftFront * 0.45];
    const hip = [stride * 0.1, -(legLen + thighLen * 0.3) - bodyRise];
    const shoulder = [stride * 0.05, -(legLen + thighLen + torsoLen) - bodyRise];
    const head = [
      stride * 0.05,
      -(legLen + thighLen + torsoLen + headRadius + 2),
    ];
    // Arms swing opposite to legs
    const armSwing = -cycle * 8;
    const elbowFront = [f * 14 + armSwing, shoulder[1] + 14];
    const handFront = [f * 10 + armSwing * 0.5, shoulder[1] + 2];
    const elbowBack = [-f * 8 - armSwing, shoulder[1] + 14];
    const handBack = [-f * 5 - armSwing * 0.5, shoulder[1] + 2];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonJump(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius) {
    // Tuck legs when rising, extend when falling
    const airPhase = this.vy < 0 ? "rising" : "falling";
    const tuck = airPhase === "rising" ? 0.6 : 0.2;
    const spread = airPhase === "rising" ? 0.3 : 0.8;

    const totalLeg = legLen + thighLen;
    const legDrop = totalLeg * spread;

    const footBack = [-f * 10, -totalLeg * tuck];
    const footFront = [f * 6, -totalLeg * tuck + 5];
    const kneeBack = [-f * 12, -totalLeg * tuck - legLen * 0.4];
    const kneeFront = [f * 10, -totalLeg * tuck - legLen * 0.3];
    const hip = [0, -(legLen + thighLen * 0.3)];
    const shoulder = [f * 2, -(legLen + thighLen + torsoLen)];
    const head = [f * 3, -(legLen + thighLen + torsoLen + headRadius + 2)];
    // Arms up when rising, down when falling
    const armLift = airPhase === "rising" ? -15 : 8;
    const elbowFront = [f * 18, shoulder[1] + armLift];
    const handFront = [f * 25, shoulder[1] + armLift - 8];
    const elbowBack = [-f * 15, shoulder[1] + armLift + 5];
    const handBack = [-f * 22, shoulder[1] + armLift];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonCrouch(
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
  ) {
    // Feet stay planted, knees bend out, body drops
    const crouchDepth = 25;

    const footBack = [-f * 12, 0];
    const footFront = [f * 12, 0];
    const kneeBack = [-f * 16, -legLen + crouchDepth];
    const kneeFront = [f * 16, -legLen + crouchDepth];
    const hip = [0, -(legLen + thighLen * 0.3) + crouchDepth];
    const shoulder = [
      f * 2,
      -(legLen + thighLen + torsoLen) + crouchDepth + 10,
    ];
    const head = [
      f * 3,
      -(legLen + thighLen + torsoLen + headRadius + 2) + crouchDepth + 10,
    ];
    // Guard up while crouching
    const elbowFront = [f * 14, shoulder[1] + 8];
    const handFront = [f * 12, shoulder[1] - 4];
    const elbowBack = [-f * 6, shoulder[1] + 10];
    const handBack = [-f * 4, shoulder[1] + 2];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonAttack(
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
  ) {
    if (!this.currentAttack)
      return this._skeletonIdle(
        f,
        legLen,
        thighLen,
        torsoLen,
        upperArm,
        forearm,
        headRadius,
      );

    const data =
      this.currentAttack === Actions.HADOUKEN ? HADOUKEN_DATA : ATTACK_DATA[this.currentAttack];

    // Phase: 0=startup, 1=active, 2=recovery
    let phase, phaseT;
    if (this.attackFrame < data.startup) {
      phase = 0;
      phaseT = this.attackFrame / data.startup;
    } else if (this.attackFrame < data.startup + data.active) {
      phase = 1;
      phaseT = (this.attackFrame - data.startup) / data.active;
    } else {
      phase = 2;
      phaseT = (this.attackFrame - data.startup - data.active) / data.recovery;
    }

    // Specials get dedicated poses so they read as distinct moves, not just
    // "a longer punch" (uppercut) or "a low kick" (sweep).
    if (this.currentAttack === Actions.HADOUKEN) {
      return this._skeletonHadouken(
        f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT,
      );
    }
    if (this.currentAttack === Actions.SKY_BREAKER || this.currentAttack === Actions.UPPERCUT) {
      return this._skeletonUppercut(
        f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT,
      );
    }
    if (this.currentAttack === Actions.SHADOW_RUSH) {
      return this._skeletonShadowRush(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT);
    }
    if (this.currentAttack === Actions.PULSE_COUNTER) {
      return this._skeletonPulseCounter(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT);
    }
    if (this.currentAttack === Actions.GUARD_BREAK) {
      return this._skeletonGuardBreak(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT);
    }
    if (this.currentAttack === Actions.METEOR_RUSH) {
      return this._skeletonPunch("heavy", f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT);
    }
    if (this.currentAttack === Actions.METEOR_DIVE) {
      return this._skeletonKick("heavy", f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT);
    }
    if (this.currentAttack === Actions.SWEEP) {
      return this._skeletonSweep(
        f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT,
      );
    }

    // Normal strikes: weight (light/medium/heavy) drives a distinct silhouette,
    // not damage — light/medium/heavy punches & kicks must read differently.
    const weight = this.currentAttack.includes("light")
      ? "light"
      : this.currentAttack.includes("medium")
        ? "medium"
        : "heavy";

    if (this._isPunchAttack()) {
      return this._skeletonPunch(
        weight, f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT,
      );
    }
    return this._skeletonKick(
      weight, f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT,
    );
  }

  _attackBaseStance(f, legLen, thighLen, torsoLen, headRadius) {
    const crouchDepth = 25;
    if (this.attackContext === "crouch") {
      return {
        footBack: [-f * 12, 0],
        footFront: [f * 12, 0],
        kneeBack: [-f * 16, -legLen + crouchDepth],
        kneeFront: [f * 14, -legLen + crouchDepth],
        hip: [0, -(legLen + thighLen * 0.3) + crouchDepth],
        shoulder: [0, -(legLen + thighLen + torsoLen) + crouchDepth + 10],
        head: [0, -(legLen + thighLen + torsoLen + headRadius + 2) + crouchDepth + 10],
      };
    }
    if (this.attackContext === "air") {
      const tuck = 0.5;
      const totalLeg = legLen + thighLen;
      return {
        footBack: [-f * 8, -totalLeg * tuck],
        footFront: [f * 6, -totalLeg * tuck + 5],
        kneeBack: [-f * 10, -totalLeg * tuck - legLen * 0.4],
        kneeFront: [f * 8, -totalLeg * tuck - legLen * 0.3],
        hip: [0, -(legLen + thighLen * 0.3)],
        shoulder: [0, -(legLen + thighLen + torsoLen)],
        head: [0, -(legLen + thighLen + torsoLen + headRadius + 2)],
      };
    }
    return {
      footBack: [-f * 10, 0],
      footFront: [f * 10, 0],
      kneeBack: [-f * 6, -legLen],
      kneeFront: [f * 8, -legLen],
      hip: [0, -(legLen + thighLen * 0.3)],
      shoulder: [0, -(legLen + thighLen + torsoLen)],
      head: [0, -(legLen + thighLen + torsoLen + headRadius + 2)],
    };
  }

  _skeletonKnockdown(f) {
    return {
      footBack: [f * 30, 0], footFront: [f * 42, 0],
      kneeBack: [f * 15, -8], kneeFront: [f * 24, -8],
      hip: [0, -12], shoulder: [-f * 22, -14], head: [-f * 42, -14],
      elbowFront: [-f * 18, -2], handFront: [-f * 4, -1],
      elbowBack: [-f * 30, -2], handBack: [-f * 42, -1],
    };
  }

  _skeletonGuardBreak(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    const reach = phase === 0 ? 12 + 18 * phaseT : phase === 1 ? 70 : 70 * (1 - phaseT) + 12 * phaseT;
    const dip = phase === 0 ? 10 * phaseT : phase === 1 ? 12 : 12 * (1 - phaseT);
    s.hip[1] += dip; s.shoulder[1] += dip; s.head[1] += dip;
    s.shoulder[0] += f * (phase === 1 ? 15 : 5);
    s.head[0] += f * (phase === 1 ? 18 : 6);
    s.elbowFront = [f * reach * 0.55, s.shoulder[1] + 16];
    s.handFront = [f * reach, s.shoulder[1] + 27];
    s.elbowBack = [f * reach * 0.45, s.shoulder[1] + 5];
    s.handBack = [f * reach * 0.85, s.shoulder[1] + 18];
    s.kneeFront = [f * 25, -20]; s.footFront = [f * 34, 0];
    return s;
  }

  _skeletonShadowRush(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    s.elbowFront = [f * 15, -88];
    s.handFront = [f * 27, -85];
    s.elbowBack = [-f * 13, -87];
    s.handBack = [-f * 21, -76];
    if (phase === 0) {
      const stride = Math.sin(this.attackFrame * 1.25) * 18;
      s.footFront = [f * (13 + stride), 0];
      s.footBack = [-f * (15 + stride), 0];
      s.kneeFront = [f * (16 + stride * 0.5), -30];
      s.kneeBack = [-f * (12 + stride * 0.5), -29];
      s.hip = [f * 5, -43];
      s.shoulder = [f * 24, -76];
      s.head = [f * 36, -96];
      s.elbowFront = [-f * 8, -78];
      s.handFront = [-f * 28, -65];
      s.elbowBack = [-f * 24, -69];
      s.handBack = [-f * 42, -52];
    } else if (phase === 1) {
      s.footFront = [f * 24, 0];
      s.footBack = [-f * 29, 0];
      s.kneeFront = [f * 21, -28];
      s.kneeBack = [-f * 17, -28];
      s.hip = [f * 9, -44];
      s.shoulder = [f * 27, -88];
      s.head = [f * 32, -109];
      s.elbowFront = [f * 53, -86];
      s.handFront = [f * 88, -80];
      s.elbowBack = [-f * 7, -77];
      s.handBack = [-f * 22, -58];
    } else {
      s.shoulder = [f * (26 * (1 - phaseT)), -88];
      s.head = [f * (30 * (1 - phaseT)), -108];
      s.elbowFront = [f * (50 * (1 - phaseT)), -84];
      s.handFront = [f * (82 * (1 - phaseT)), -78];
    }
    return s;
  }

  _skeletonPulseCounter(f, legLen, thighLen, torsoLen, headRadius, phase, phaseT) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    s.elbowFront = [f * 15, -88];
    s.handFront = [f * 27, -85];
    s.elbowBack = [-f * 13, -87];
    s.handBack = [-f * 21, -76];
    s.footFront = [f * 27, 0];
    s.footBack = [-f * 27, 0];
    s.kneeFront = [f * 16, -30];
    s.kneeBack = [-f * 16, -30];
    if (phase === 0) {
      s.hip = [0, -37];
      s.shoulder = [-f * 8, -78];
      s.head = [-f * 11, -97];
      s.elbowFront = [f * 16, -69];
      s.handFront = [-f * 6, -71];
      s.elbowBack = [-f * 19, -69];
      s.handBack = [f * 4, -75];
    } else if (phase === 1) {
      s.hip = [0, -52];
      s.shoulder = [0, -103];
      s.head = [0, -123];
      s.elbowFront = [f * 39, -100];
      s.handFront = [f * 90, -80];
      s.elbowBack = [-f * 39, -100];
      s.handBack = [-f * 90, -80];
    } else {
      s.elbowFront = [f * (39 - 20 * phaseT), -91];
      s.handFront = [f * (90 - 70 * phaseT), -77];
      s.elbowBack = [-f * (39 - 20 * phaseT), -91];
      s.handBack = [-f * (90 - 70 * phaseT), -77];
    }
    return s;
  }

  _skeletonPunch(
    weight,
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
    phase,
    phaseT,
  ) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    const footBack = s.footBack;
    const footFront = s.footFront;
    const kneeBack = s.kneeBack;
    const kneeFront = s.kneeFront;
    const hip = s.hip;
    const shoulder = s.shoulder;
    const head = s.head;

    const armLen = upperArm + forearm;
    // Weight → distinct silhouette: reach, wind-up depth, body lean.
    const reachMul = weight === "light" ? 0.85 : weight === "medium" ? 1.15 : 1.45;
    const windBack = weight === "light" ? 0.2 : weight === "medium" ? 0.35 : 0.6;
    const lean = weight === "light" ? 6 : weight === "medium" ? 10 : 15;
    const reach = armLen * reachMul;
    const punchY = shoulder[1] + (hip[1] - shoulder[1]) * 0.3;
    const drop = weight === "heavy" ? 12 : 0; // heavy haymaker lands with a downward arc

    let elbowFront, handFront;
    if (phase === 0) {
      // Wind-up: fist pulls back behind the shoulder; heavy pulls way back.
      const t = phaseT;
      const back = -f * armLen * windBack * t;
      hip[0] -= f * lean * 0.18 * t;
      hip[1] += 3 * t;
      shoulder[0] += -f * lean * 0.4 * t;
      head[0] += -f * lean * 0.3 * t;
      elbowFront = [-f * 4 + back * 0.6, shoulder[1] + 6 + 8 * t];
      handFront = [-f * 6 + back, shoulder[1] + 6 + (weight === "heavy" ? 14 * t : 6 * t)];
    } else if (phase === 1) {
      // Strike: fist extended to full reach; heavy arcs down onto the target.
      const t = phaseT;
      hip[0] += f * lean * 0.42;
      footFront[0] += f * 5;
      footBack[0] -= f * 3;
      shoulder[0] += f * lean;
      head[0] += f * lean * 0.9;
      const arc = weight === "heavy" ? drop * (1 - t) : 0;
      elbowFront = [f * reach * 0.55, punchY - 2 + arc];
      handFront = [f * reach, punchY + arc];
    } else {
      // Recovery: retract back to guard.
      const retract = 1 - phaseT;
      hip[0] += f * lean * 0.42 * retract;
      shoulder[0] += f * lean * retract;
      head[0] += f * lean * 0.9 * retract;
      elbowFront = [
        f * reach * 0.55 * retract + f * 15 * (1 - retract),
        (punchY - 2) * retract + (shoulder[1] + 12) * (1 - retract),
      ];
      handFront = [
        f * reach * retract + f * 10 * (1 - retract),
        (punchY + drop) * retract + (shoulder[1] - 2) * (1 - retract),
      ];
    }

    const elbowBack = [-f * 10, shoulder[1] + 12];
    const handBack = [-f * 8, shoulder[1] + 5];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonKick(
    weight,
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
    phase,
    phaseT,
  ) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    const footBack = s.footBack;
    const kneeBack = s.kneeBack;
    const hip = s.hip;
    const shoulder = s.shoulder;
    const head = s.head;

    const legLenFull = legLen + thighLen;
    // Weight → distinct silhouette: reach, kick height, body counter-lean.
    const cfg = {
      light: { reach: 0.85, height: -10, lean: 5 },
      medium: { reach: 1.05, height: -19, lean: 10 },
      // Heavy kick is a committed LOW strike; a head-height pose lied about its hitbox.
      heavy: { reach: 1.24, height: 4, lean: 16 },
    }[weight];
    const reach = legLenFull * cfg.reach;
    const kickY = hip[1] + cfg.height; // negative = above the hip
    const chamberY = hip[1] - 6;

    let kickFoot, kickKnee;
    if (phase === 0) {
      // Chamber: knee lifts toward the target height, foot tucks under.
      const t = phaseT;
      kickKnee = [f * 8, hip[1] - 10 * t];
      kickFoot = [f * 5, chamberY + 5 * (1 - t)];
      hip[0] += f * cfg.lean * 0.18 * t;
      shoulder[0] += -f * cfg.lean * 0.4 * t;
      head[0] += -f * cfg.lean * 0.3 * t;
    } else if (phase === 1) {
      // Snap out: foot whips to full reach at this weight's height.
      kickKnee = [f * reach * 0.4, hip[1] + cfg.height * 0.55];
      kickFoot = [f * reach, kickY];
      hip[0] += f * cfg.lean * 0.45;
      kneeBack[0] -= f * 4;
      shoulder[0] += -f * cfg.lean;
      head[0] += -f * cfg.lean;
    } else {
      // Retract back to chamber.
      const retract = 1 - phaseT;
      kickKnee = [
        f * reach * 0.4 * retract + f * 8 * (1 - retract),
        (hip[1] + cfg.height * 0.55) * retract + (hip[1] - 10) * (1 - retract),
      ];
      kickFoot = [
        f * reach * retract + f * 5 * (1 - retract),
        kickY * retract + chamberY * (1 - retract),
      ];
      hip[0] += f * cfg.lean * 0.45 * retract;
      shoulder[0] += -f * cfg.lean * retract;
      head[0] += -f * cfg.lean * retract;
    }

    // Guard arms — front arm counters the kick's lean.
    const elbowFront = [f * 12, shoulder[1] + 10];
    const handFront = [f * 8, shoulder[1] - 2];
    const elbowBack = [-f * 8, shoulder[1] + 12];
    const handBack = [-f * 6, shoulder[1] + 4];

    return {
      footBack,
      footFront: kickFoot,
      kneeBack,
      kneeFront: kickKnee,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonUppercut(
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
    phase,
    phaseT,
  ) {
    const s = this._attackBaseStance(f, legLen, thighLen, torsoLen, headRadius);
    const footBack = s.footBack;
    const footFront = s.footFront;
    const kneeBack = s.kneeBack;
    const kneeFront = s.kneeFront;
    const hip = s.hip;
    const shoulder = s.shoulder;
    const head = s.head;

    const topY = head[1] - 26; // fist apex: above the head

    let elbowFront, handFront;
    if (phase === 0) {
      // Load: sink down, fist drops to the hip, knees bend.
      const t = phaseT;
      const sink = 8 * t;
      shoulder[1] += sink;
      head[1] += sink;
      hip[1] += sink * 0.5;
      kneeBack[1] += sink * 0.6;
      kneeFront[1] += sink * 0.6;
      elbowFront = [f * 6, hip[1] - 2];
      handFront = [f * 2, hip[1] - 8 * (1 - t)];
    } else if (phase === 1) {
      // Rise: fist drives straight up from the hip to above the head.
      const t = phaseT;
      const fistY = hip[1] + (topY - hip[1]) * t;
      const fistX = f * (4 + 41 * t); // extends to ~45px forward — close-range anti-air
      const lift = 6 * Math.sin(t * Math.PI); // body pops up with the punch
      shoulder[1] -= lift;
      head[1] -= lift;
      elbowFront = [f * (2 + 20 * t), fistY + 12];
      handFront = [fistX, fistY];
    } else {
      // Follow-through: fist stays high, then returns to guard.
      const retract = 1 - phaseT;
      elbowFront = [
        f * 4 * retract + f * 15 * (1 - retract),
        (topY + 12) * retract + (shoulder[1] + 12) * (1 - retract),
      ];
      handFront = [
        f * 12 * retract + f * 10 * (1 - retract),
        topY * retract + (shoulder[1] - 2) * (1 - retract),
      ];
    }

    const elbowBack = [-f * 10, shoulder[1] + 12];
    const handBack = [-f * 8, shoulder[1] + 5];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonSweep(
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
    phase,
    phaseT,
  ) {
    // Deep low stance — lower than a normal crouch — so the sweeping leg hugs
    // the ground and the move reads as a leg sweep, not a kick.
    const crouchDepth = 34;
    const footBack = [-f * 14, 0];
    const kneeBack = [-f * 18, -legLen + crouchDepth];
    const hip = [0, -(legLen + thighLen * 0.3) + crouchDepth];
    const shoulder = [f * 2, -(legLen + thighLen + torsoLen) + crouchDepth + 14];
    const head = [f * 4, -(legLen + thighLen + torsoLen + headRadius + 2) + crouchDepth + 14];

    const reach = (legLen + thighLen) * 1.3; // wide sweeping arc

    let kickFoot, kickKnee;
    if (phase === 0) {
      // Wind-up: tuck the sweeping leg back and coil the upper body.
      const t = phaseT;
      kickKnee = [-f * 6, hip[1] - 4 * t];
      kickFoot = [-f * 10, -2 * t];
      shoulder[0] += -f * 5 * t;
      head[0] += -f * 5 * t;
    } else if (phase === 1) {
      // Sweep: leg whips across the ground, foot skimming the floor.
      const t = phaseT;
      kickKnee = [f * 6 + f * reach * 0.45 * t, -5];
      kickFoot = [f * reach * t, 0];
      shoulder[0] += f * 12;
      head[0] += f * 14;
    } else {
      // Recovery: pull the leg back underneath.
      const retract = 1 - phaseT;
      kickKnee = [f * 6 + f * reach * 0.45 * retract, -5 * retract];
      kickFoot = [f * reach * retract + f * 12 * (1 - retract), 0];
      shoulder[0] += f * 12 * retract;
      head[0] += f * 14 * retract;
    }

    // Guard arms, low and forward.
    const elbowFront = [f * 14, shoulder[1] + 10];
    const handFront = [f * 12, shoulder[1] - 2];
    const elbowBack = [-f * 6, shoulder[1] + 12];
    const handBack = [-f * 4, shoulder[1] + 2];

    return {
      footBack,
      footFront: kickFoot,
      kneeBack,
      kneeFront: kickKnee,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonHadouken(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius, phase, phaseT) {
    // Wide power stance
    const footBack = [-f * 14, 0];
    const footFront = [f * 14, 0];
    const kneeBack = [-f * 10, -legLen + 3];
    const kneeFront = [f * 10, -legLen + 3];
    const hip = [0, -(legLen + thighLen * 0.3)];
    const shoulder = [0, -(legLen + thighLen + torsoLen)];
    const head = [0, -(legLen + thighLen + torsoLen + 10 + 2)];

    const reach = (upperArm + forearm) * 1.5;
    const thrustY = shoulder[1] + (hip[1] - shoulder[1]) * 0.35;

    let elbowFront, handFront, elbowBack, handBack;

    if (phase === 0) {
      // Gathering energy: both hands pull back to hip
      const gather = phaseT;
      const pullBack = -f * 6 * gather;
      shoulder[0] += pullBack * 0.5;
      head[0] += pullBack * 0.3;

      elbowFront = [f * 5 - f * 12 * gather, shoulder[1] + 8 + 12 * gather];
      handFront = [f * 2 - f * 8 * gather, hip[1] - 5 * (1 - gather)];
      elbowBack = [-f * 5 - f * 5 * gather, shoulder[1] + 8 + 12 * gather];
      handBack = [-f * 2 - f * 5 * gather, hip[1] - 5 * (1 - gather)];
    } else if (phase === 1) {
      // Release: both arms thrust forward together
      const leanFwd = f * 10;
      shoulder[0] += leanFwd;
      head[0] += leanFwd;

      elbowFront = [f * reach * 0.4, thrustY - 3];
      handFront = [f * reach, thrustY];
      elbowBack = [f * reach * 0.35, thrustY + 3];
      handBack = [f * reach * 0.9, thrustY + 2];
    } else {
      // Recovery: return to guard
      const retract = 1 - phaseT;
      const leanFwd = f * 10 * retract;
      shoulder[0] += leanFwd;
      head[0] += leanFwd;

      elbowFront = [
        f * reach * 0.4 * retract + f * 15 * (1 - retract),
        thrustY * retract + (shoulder[1] + 12) * (1 - retract),
      ];
      handFront = [
        f * reach * retract + f * 10 * (1 - retract),
        thrustY * retract + (shoulder[1] - 2) * (1 - retract),
      ];
      elbowBack = [
        f * reach * 0.35 * retract + (-f * 8) * (1 - retract),
        (thrustY + 3) * retract + (shoulder[1] + 15) * (1 - retract),
      ];
      handBack = [
        f * reach * 0.9 * retract + (-f * 4) * (1 - retract),
        (thrustY + 2) * retract + (shoulder[1] + 5) * (1 - retract),
      ];
    }

    return {
      footBack, footFront, kneeBack, kneeFront,
      hip, shoulder, head,
      elbowFront, handFront, elbowBack, handBack,
    };
  }

  _skeletonHitstun(
    f,
    legLen,
    thighLen,
    torsoLen,
    upperArm,
    forearm,
    headRadius,
  ) {
    // Reel back
    const shake = Math.sin(this.stunFrames * 0.65) * 2.5;

    const footBack = [-f * 12, 0];
    const footFront = [f * 5, 0];
    const kneeBack = [-f * 8, -legLen + 5];
    const kneeFront = [f * 2, -legLen + 3];
    const hip = [-f * 5 + shake, -(legLen + thighLen * 0.3)];
    const shoulder = [-f * 10 + shake, -(legLen + thighLen + torsoLen) + 5];
    const head = [
      -f * 12 + shake,
      -(legLen + thighLen + torsoLen + headRadius + 2) + 5,
    ];
    const elbowFront = [f * 2 + shake, shoulder[1] + 15];
    const handFront = [f * 8 + shake, shoulder[1] + 20];
    const elbowBack = [-f * 15 + shake, shoulder[1] + 10];
    const handBack = [-f * 12 + shake, shoulder[1] + 18];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }

  _skeletonBlock(f, legLen, thighLen, torsoLen, upperArm, forearm, headRadius) {
    const push = Math.sin(this.stunFrames * 3) * 2;

    const footBack = [-f * 12, 0];
    const footFront = [f * 6, 0];
    const kneeBack = [-f * 10, -legLen + 3];
    const kneeFront = [f * 4, -legLen + 2];
    const hip = [-f * 3 + push, -(legLen + thighLen * 0.3)];
    const shoulder = [-f * 2 + push, -(legLen + thighLen + torsoLen)];
    const head = [
      -f * 2 + push,
      -(legLen + thighLen + torsoLen + headRadius + 2),
    ];
    // Arms crossed in front for guard
    const elbowFront = [f * 8, shoulder[1] + 3];
    const handFront = [f * 4, shoulder[1] - 12];
    const elbowBack = [f * 3, shoulder[1] + 8];
    const handBack = [f * 6, shoulder[1] - 5];

    return {
      footBack,
      footFront,
      kneeBack,
      kneeFront,
      hip,
      shoulder,
      head,
      elbowFront,
      handFront,
      elbowBack,
      handBack,
    };
  }
}
