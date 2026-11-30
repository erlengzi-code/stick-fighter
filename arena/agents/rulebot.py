"""Deterministic rule-bot agents — no API key, used for P1 and as test opponents.

Produces the same ActionPlan / TacticOutput shapes as the LLM agents, reading
only the permission-filtered action view (no privileged state).
"""

from __future__ import annotations

from arena.actions.schema import ActionPlan, ActionSegment
from arena.agents.schemas import MemoryPatch, TacticOutput

_STYLE_GOAL = {
    "aggressive": "贴身进攻，持续压制",
    "defensive": "保持距离，格挡后反击",
    "balanced": "中距离试探，抓住破绽用重拳惩罚",
}


class RuleBot:
    def __init__(self, style: str = "balanced", window_ticks: int = 10) -> None:
        self.style = style
        self.window_ticks = window_ticks
        self._used_ultimates: set[str] = set()

    async def decide_action(self, view: dict, snapshot_id: str) -> ActionPlan:
        opp = view["opponent"]
        opp_vis = opp["visible_action"]
        opp_phase = opp.get("attack_phase")
        dist = view["relative"]["distance"]
        toward = view["relative"]["opponent_direction"]  # "left" | "right"
        back = "left" if toward == "right" else "right"   # away from opponent
        self_view = view["self"]
        state = self_view["state"]
        grounded = self_view.get("grounded", True)
        hadouken_ready = self_view.get("hadouken_ready", False)
        parry_ready = self_view.get("parry_ready", False)
        ultimate_ready = self_view.get("ultimate_ready", False)
        busy = state in ("attack", "hitstun", "blockstun", "parry", "parried")
        tick = view["match"]["tick"]
        w = self.window_ticks

        # Opponent is vulnerable: stunned or winding down an attack.
        opp_vulnerable = opp_vis in ("hitstun", "blockstun") or opp_phase == "recovery"

        # attack choice varies deterministically with tick
        heavy = "heavyPunch"
        light = "lightPunch"
        heavy_zh = "重拳"
        light_zh = "轻拳" if light == "lightPunch" else "轻踢"

        if busy:
            return ActionPlan(snapshot_id=snapshot_id, reason="等待硬直结束", actions=[
                ActionSegment(ticks=w),
            ])

        if grounded and opp_vis == "jump" and dist <= 70:
            return ActionPlan(snapshot_id=snapshot_id, reason="升龙截击跳入", actions=[
                ActionSegment(press=["uppercut"], ticks=w),
            ])

        # The second ultimate breaks a passive guard at grappling distance.
        if (ultimate_ready and "guardBreak" not in self._used_ultimates
                and self.style in ("aggressive", "balanced")
                and grounded and dist <= 65 and opp_vis in ("idle", "crouch", "blockstun")):
            self._used_ultimates.add("guardBreak")
            return ActionPlan(snapshot_id=snapshot_id, reason="近身破防：擒拿摔投", actions=[
                ActionSegment(press=["guardBreak"], ticks=w),
            ])

        # A single committed chase through long-range pressure. The attack
        # resolves only after the fighter has physically closed the gap.
        if (ultimate_ready and "shadowRush" not in self._used_ultimates
                and self.style in ("aggressive", "balanced") and 170 <= dist <= 500
                and opp_vis not in ("hitstun", "blockstun")):
            self._used_ultimates.add("shadowRush")
            return ActionPlan(snapshot_id=snapshot_id, reason="远距追击：极影冲锋后重击", actions=[
                ActionSegment(press=["shadowRush"], ticks=w),
            ])

        # 1. Hadouken zoning at mid/long range (all styles).
        if hadouken_ready and dist > 130:
            return ActionPlan(snapshot_id=snapshot_id, reason="西瓜飞刀牵制", actions=[
                ActionSegment(press=["hadouken"], ticks=1),
                ActionSegment(hold=[toward], ticks=w - 1),
            ])

        # 2. Punish an open opponent with a heavy attack when in reach.
        if opp_vulnerable and dist < 80:
            return ActionPlan(snapshot_id=snapshot_id, reason=f"抓住破绽出{heavy_zh}", actions=[
                ActionSegment(press=[heavy], ticks=1),
                ActionSegment(ticks=w - 1),
            ])

        if self.style == "aggressive":
            if opp_vis == "attack" and dist < 90:
                return ActionPlan(snapshot_id=snapshot_id, reason="格挡", actions=[
                    ActionSegment(hold=[back], ticks=w),
                ])
            elif dist > 110:
                return ActionPlan(snapshot_id=snapshot_id, reason="冲刺近身", actions=[
                    ActionSegment(press=["dashForward"], ticks=2),
                    ActionSegment(hold=[toward], ticks=max(1, w - 2)),
                ])
            elif grounded and 75 <= dist <= 110 and opp_vis == "walk":
                return ActionPlan(snapshot_id=snapshot_id, reason="扫堂截断对手步法", actions=[
                    ActionSegment(press=["sweep"], ticks=w),
                ])
            elif grounded and dist > 60:
                actions = [
                    ActionSegment(hold=[toward], press=["jump"], ticks=2),
                    ActionSegment(press=["mediumKick"], ticks=1),
                ]
                if w > 3:  # only pad when the window can hold the wind-up + kick
                    actions.append(ActionSegment(ticks=w - 3))
                return ActionPlan(snapshot_id=snapshot_id, reason="跳入中踢", actions=actions)
            seg = ActionSegment(press=[heavy], ticks=1)
            return ActionPlan(snapshot_id=snapshot_id, reason=f"{heavy_zh}压制", actions=[
                seg, ActionSegment(ticks=max(1, w - seg.ticks)),
            ])

        if self.style == "defensive":
            if opp_vis == "attack" and dist < 110:
                # 防反时机：对手前摇/判定期且冷却好了 → 架开(parry)接反击；否则格挡。
                if parry_ready and opp_phase in ("startup", "active") and dist < 90:
                    return ActionPlan(snapshot_id=snapshot_id, reason="防反架招", actions=[
                        ActionSegment(press=["parry"], ticks=1),
                        ActionSegment(hold=[back], ticks=w - 1),
                    ])
                seg = ActionSegment(hold=[back], ticks=w)
            elif dist > 90:
                seg = ActionSegment(hold=[toward], ticks=w)
            else:
                return ActionPlan(snapshot_id=snapshot_id, reason=f"{light_zh}反击", actions=[
                    ActionSegment(press=[light], ticks=1),
                    ActionSegment(hold=[back], ticks=w - 1),
                ])
            return ActionPlan(snapshot_id=snapshot_id, reason="防守走位", actions=[seg])

        # balanced (default)
        if opp_vis == "attack" and dist < 90:
            return ActionPlan(snapshot_id=snapshot_id, reason="格挡", actions=[
                ActionSegment(hold=[back], ticks=w),
            ])
        if dist > 105:
            return ActionPlan(snapshot_id=snapshot_id, reason="接近", actions=[
                ActionSegment(hold=[toward], ticks=w),
            ])
        if grounded and opp_vis == "walk" and 72 <= dist <= 105:
            return ActionPlan(snapshot_id=snapshot_id, reason="扫堂限制后退", actions=[
                ActionSegment(press=["sweep"], ticks=w),
            ])
        if dist > 60 or opp_vis == "crouch":
            return ActionPlan(snapshot_id=snapshot_id, reason="中踢控制中段距离", actions=[
                ActionSegment(press=["mediumKick"], ticks=w),
            ])
        if dist > 45 and tick // w % 3 == 0:
            return ActionPlan(snapshot_id=snapshot_id, reason="中踢试探", actions=[
                ActionSegment(press=["mediumKick"], ticks=w),
            ])
        return ActionPlan(snapshot_id=snapshot_id, reason=heavy_zh, actions=[
            ActionSegment(press=[heavy], ticks=1),
            ActionSegment(ticks=w - 1),
        ])

    async def decide_tactic(self, view: dict) -> TacticOutput:
        return TacticOutput(
            tactic=self.style,
            goal=_STYLE_GOAL[self.style],
            reason="规则 Bot 固定战术",
            memory_patch=MemoryPatch(),
        )
