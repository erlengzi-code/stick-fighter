"""Generate the V1 visual demo's deterministic sample clips."""
import json
from pathlib import Path

from arena.adapters.stick_fighter import StickFighterAdapter

SCENES = [
    ("jab", "轻拳命中", 40, "lightPunch", None, None, "attack_hit"),
    ("guard", "中踢被挡", 40, "mediumKick", None, "back", "attack_blocked"),
    ("heavy", "重拳命中", 46, "heavyPunch", None, None, "attack_hit"),
    ("clash", "双拳相杀", 40, "lightPunch", "lightPunch", None, "clash"),
    ("rush", "极影追击", 270, "shadowRush", None, None, "attack_hit"),
    ("miss", "重拳落空", 150, "heavyPunch", None, None, "attack_miss"),
]

def simulate(distance, length, commands):
    adapter = StickFighterAdapter("visual-demo")
    adapter.engine.p1.x = 400 - distance / 2
    adapter.engine.p2.x = 400 + distance / 2
    for i in range(length):
        step = adapter.step_both(1 / 60, *commands(i))["subframes"][0]
        yield {
            side: dict(step["visual"][side], hp=step[side]["hp"])
            for side in ("p1", "p2")
        } | {"events": [e for e in step["events"] if e["type"] in {
            "attack_hit", "attack_blocked", "clash", "attack_miss"
        }]}


def frames_for(distance, a, b, guard):
    def commands(i):
        return (
            set(), {a} if i == 10 else set(),
            {guard} if guard and i >= 12 else set(),
            {b} if b and i == 10 else set(),
        )
    return simulate(distance, 76, commands)


def sparring_commands(frame):
    # Guard, close back in for a launcher, try the air kick, then disengage
    # before the distance-closing finisher. The engine resolves every exchange.
    first = {10: "mediumKick", 52: "uppercut", 112: "dashBack", 158: "shadowRush"}
    second = {86: "jump", 101: "mediumKick", 112: "dashBack"}
    hold_a = {"toward"} if 38 <= frame < 51 else set()
    hold_b = {"back"} if 12 <= frame < 17 else {"toward"} if 86 <= frame <= 102 else set()
    return (
        hold_a, {first[frame]} if frame in first else set(),
        hold_b, {second[frame]} if frame in second else set(),
    )


clips = {}
for key, label, distance, a, b, guard, expected in SCENES:
    frames = list(frames_for(distance, a, b, guard))
    assert any(e["type"] == expected for f in frames for e in f["events"]), (
        key, [e for f in frames for e in f["events"]]
    )
    clips[key] = {"label": label, "frames": frames}
sparring = list(simulate(40, 224, sparring_commands))
assert [(event["type"], event["attack"]) for frame in sparring for event in frame["events"]] == [
    ("attack_blocked", "mediumKick"),
    ("attack_hit", "uppercut"),
    ("attack_miss", "mediumKick"),
    ("attack_hit", "shadowRush"),
]
clips = {"sparring": {"label": "连续对练", "frames": sparring}, **clips}
Path("arena/static/visual-demo-clips.json").write_text(
    json.dumps(clips, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
)
