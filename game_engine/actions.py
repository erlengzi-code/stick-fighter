"""Actions enum and attack data — mirrors src/input.js Actions and src/fighter.js ATTACK_DATA."""

from dataclasses import dataclass
from enum import StrEnum


class Actions(StrEnum):
    # Directional (held)
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"

    # Attacks (edge-triggered)
    LIGHT_PUNCH = "lightPunch"
    MEDIUM_PUNCH = "mediumPunch"
    HEAVY_PUNCH = "heavyPunch"
    LIGHT_KICK = "lightKick"
    MEDIUM_KICK = "mediumKick"
    HEAVY_KICK = "heavyKick"

    # Special attacks (edge-triggered, reuse the ATTACK_DATA frame structure)
    UPPERCUT = "uppercut"   # anti-air launcher — pops the opponent up on hit
    SWEEP = "sweep"         # long low kick — big hitstun (knockdown)
    METEOR_RUSH = "meteorRush"   # grounded approach / punish
    SKY_BREAKER = "skyBreaker"   # grounded anti-air
    METEOR_DIVE = "meteorDive"   # retired; kept for old replays
    SHADOW_RUSH = "shadowRush"   # long-range chase into a close strike
    PULSE_COUNTER = "pulseCounter"  # legacy replay only
    GUARD_BREAK = "guardBreak"  # close-range unblockable grapple

    # Compound actions (edge-triggered)
    JUMP = "jump"
    SOMERSAULT = "somersault"
    DASH_FORWARD = "dashForward"
    DASH_BACK = "dashBack"
    DASH_LEFT = "dashLeft"
    DASH_RIGHT = "dashRight"
    HADOUKEN = "hadouken"
    PARRY = "parry"


@dataclass(frozen=True)
class AttackData:
    damage: int
    startup: int
    active: int
    recovery: int
    range: int
    hitstun: int
    blockstun: int
    type: str  # "high" | "mid" | "low"
    launch: float = 0.0  # upward impulse on hit (0 = no launcher)


ATTACK_DATA: dict[str, AttackData] = {
    Actions.LIGHT_PUNCH: AttackData(damage=1, startup=2, active=2, recovery=2, range=40, hitstun=5, blockstun=5, type="high"),
    Actions.MEDIUM_PUNCH: AttackData(damage=2, startup=3, active=2, recovery=3, range=50, hitstun=7, blockstun=7, type="high"),
    Actions.HEAVY_PUNCH: AttackData(damage=5, startup=4, active=3, recovery=6, range=72, hitstun=10, blockstun=10, type="high"),
    Actions.LIGHT_KICK: AttackData(damage=1, startup=2, active=2, recovery=3, range=50, hitstun=6, blockstun=5, type="low"),
    Actions.MEDIUM_KICK: AttackData(damage=2, startup=3, active=2, recovery=4, range=60, hitstun=8, blockstun=7, type="mid"),
    Actions.HEAVY_KICK: AttackData(damage=4, startup=7, active=3, recovery=9, range=78, hitstun=16, blockstun=10, type="low"),
    # Specials share the attack frame structure (triggered by the ATTACK_ACTIONS loop).
    Actions.UPPERCUT: AttackData(damage=5, startup=4, active=3, recovery=8, range=45, hitstun=20, blockstun=10, type="mid", launch=400.0),
    Actions.SWEEP: AttackData(damage=3, startup=5, active=3, recovery=9, range=70, hitstun=24, blockstun=10, type="low"),
    Actions.METEOR_RUSH: AttackData(damage=7, startup=6, active=6, recovery=18, range=86, hitstun=18, blockstun=12, type="mid"),
    Actions.SKY_BREAKER: AttackData(damage=8, startup=5, active=6, recovery=20, range=62, hitstun=22, blockstun=13, type="mid", launch=450.0),
    Actions.METEOR_DIVE: AttackData(damage=7, startup=4, active=9, recovery=18, range=72, hitstun=20, blockstun=12, type="mid"),
    Actions.SHADOW_RUSH: AttackData(damage=10, startup=27, active=9, recovery=24, range=74, hitstun=26, blockstun=16, type="mid"),
    Actions.PULSE_COUNTER: AttackData(damage=9, startup=3, active=9, recovery=27, range=105, hitstun=24, blockstun=15, type="mid", launch=180.0),
    Actions.GUARD_BREAK: AttackData(damage=6, startup=12, active=6, recovery=24, range=64, hitstun=24, blockstun=0, type="throw"),
}

# V3 replays retain their original hitstun. Each normal move in v4 gives the
# defender a recovery gap before the same move can hit again.
V3_ATTACK_OVERRIDES = {
    Actions.LIGHT_PUNCH: AttackData(damage=1, startup=2, active=2, recovery=2, range=40, hitstun=8, blockstun=5, type="high"),
    Actions.MEDIUM_PUNCH: AttackData(damage=2, startup=3, active=2, recovery=3, range=50, hitstun=12, blockstun=7, type="high"),
    Actions.HEAVY_PUNCH: AttackData(damage=5, startup=4, active=3, recovery=6, range=72, hitstun=18, blockstun=10, type="high"),
    Actions.LIGHT_KICK: AttackData(damage=1, startup=2, active=2, recovery=3, range=50, hitstun=8, blockstun=5, type="low"),
    Actions.MEDIUM_KICK: AttackData(damage=2, startup=3, active=2, recovery=4, range=60, hitstun=12, blockstun=7, type="mid"),
}

# Ruleset 1 and 2 replays retain the frame data used before the v3 heavy-attack tuning.
LEGACY_ATTACK_OVERRIDES = {
    Actions.HEAVY_PUNCH: AttackData(damage=4, startup=4, active=3, recovery=5, range=55, hitstun=16, blockstun=10, type="high"),
    Actions.HEAVY_KICK: AttackData(damage=4, startup=4, active=3, recovery=6, range=65, hitstun=16, blockstun=10, type="low"),
}
ATTACK_ACTIONS: frozenset[str] = frozenset(ATTACK_DATA.keys())
SUPER_ACTIONS: frozenset[str] = frozenset({Actions.METEOR_RUSH, Actions.SKY_BREAKER, Actions.METEOR_DIVE})
SUPER_MAX_USES = 3  # shared stock for all three moves, per fighter per match
SUPER_COOLDOWN = 2.0  # legacy replay timing
ULTIMATE_ACTIONS: frozenset[str] = frozenset({Actions.SHADOW_RUSH, Actions.PULSE_COUNTER, Actions.GUARD_BREAK})
ULTIMATE_MAX_USES = 2
ULTIMATE_COOLDOWN = 3.0

# Hadouken is separate from normal attacks — special move with projectile
HADOUKEN_DATA = AttackData(
    damage=9, startup=14, active=2, recovery=10,
    range=0, hitstun=16, blockstun=10, type="mid",
)
HADOUKEN_COOLDOWN = 1.5  # seconds
HADOUKEN_MAX_USES = 5    # per-match cap (mirrors src/fighter.js)
