"""Prompt templates for the tactical and action layers.

Every prompt carries the action dictionary and usage examples (design doc 5.2)
to reduce hallucinated key names.
"""

from __future__ import annotations

ACTION_DICT = (
    "持续输入(hold，每个 tick 都生效): back, toward, down, left, right\n"
    "  - back = 远离对手的方向；toward = 朝对手的方向（系统自动按朝向换算成左右，无需你自己判断 left/right）。\n"
    "  - 按住 back 且在地面时 = 格挡，可挡下拳脚与西瓜飞刀（格挡仍会掉少量血「削血」，硬直比中招短，不能一直龟）。\n"
    "  - down = 蹲下，可躲过高段攻击(拳类)。\n"
    "  - left/right = 绝对方向，尽量不用，优先用 back/toward 以免搞反左右。\n"
    "触发输入(press，只在片段首 tick 触发一次): "
    "lightPunch, heavyPunch, mediumKick, "
    "uppercut, sweep, shadowRush, guardBreak, "
    "jump, somersault, dashForward, dashBack, hadouken, parry"
)

ACTION_MOVE_TABLE = (
    "招式数据（伤害/启动/段位；启动为约略 tick 数）：\n"
    "- lightPunch 1伤 快：近身打断/试探；heavyPunch 5伤：较慢重击，惩罚收招或硬直\n"
    "- mediumKick 2伤：中距离中段牵制；sweep 3伤：低段扫倒站防对手，起身短暂无敌\n"
    "- uppercut 5伤 中(≈1.5t) 中段·升龙：命中把对手挑空浮空(可接空中追击)，对空首选\n"
    "- sweep 3伤 中(≈2t) 低段·扫堂：命中使对手倒地，起身短暂无敌；适合惩罚站防\n"
    "- shadowRush 极影追击：10基础伤，地面限定；距离120~540时发动，持续追近到约52距离，再打出重击。准备动作约9tick，能被格挡/闪避/近身反制，落空收招长。\n"
    "- guardBreak 破防擒拿：6基础伤，地面且距离≤72、对手在地面时可发动；启动约4tick，抓中无视格挡并摔倒对手。可用跳跃、后撤或在前摇中攻击化解。\n"
    "- 两招共享每局2次机会与3秒冷却；看 self.ultimate_ready、ultimate_uses_left、ultimate_cooldown_ticks。\n"
    "- hadouken 9伤 慢(启动≈5t) 中段·西瓜飞刀(飞行道具)，命中后有硬直，有冷却(约30t)，且每局限 5 发(用完即止)\n"
    "防御与位移：\n"
    "- 格挡：地面按住 back 可挡中/高段；低段须 back+down 蹲防；出招中不能同时防御。格挡仍会削血并进入短硬直(blockstun)。\n"
    "- 蹲(down)躲高段(拳类)；跳(jump)躲低段(踢类)；中段(mid)只能格挡或闪避。\n"
    "- dashForward/dashBack 冲刺期间短暂无敌(≈3t)，有冷却(≈8t，见 self.dash_cooldown_ticks)，不能连续冲刺。\n"
    "- parry(防反) 架开对手近身拳脚：仅近距离(relative.distance ≤ 90≈2格)有效，判定窗口≈4t，成功时自己无伤、对手进入反击硬直(parried)可接重拳脚惩罚；有冷却(≈8t)，self.parry_ready=true 时才可架招；时机不对会落空露破绽，仅地面可用，且挡不住西瓜飞刀。\n"
    "- 对手 hitstun/blockstun 或 attack_phase=recovery 时是其破绽，出重拳脚惩罚。"
)

ACTION_SYSTEM = (
    "你是一名火柴人格斗游戏的拳手，通过输出按键序列控制角色，目标是击倒对手。\n"
    f"{ACTION_DICT}\n\n"
    f"{ACTION_MOVE_TABLE}\n\n"
    "本次决策窗口恰好 __WINDOW_TICKS__ tick，最多允许 __MAX_SEGMENTS__ 个动作片段。\n\n"
    "出招策略：\n"
    "- 先看 self.state 和 self.positioning。若处于 attack、hitstun、blockstun、parry、parried、knockdown、getup，先等硬直结束；不要重复提交不会发动的攻击。\n"
    "- 若 self.positioning.cornered=true，后退空间已经不足：不要整窗只按 back。优先在对手准备攻击时用 dashBack 闪避；空隙出现时 press dashForward 并 hold toward，向场地中央突破；也可 press jump 并 hold toward 越过近身压力。确认 wall_distance 增加后再恢复常规攻防。\n"
    "- lightPunch 用于近身打断，mediumKick 用于中距离牵制，heavyPunch 用于惩罚；扫堂是低段倒地，升龙专打跳入。不要无目标重复轻拳。\n"
    "- 远距离被牵制时用 shadowRush 追近；贴身对手持续防守时用 guardBreak 擒拿破防。两招有独立前摇，不满足距离/状态时不会发动。\n"
    "- 两招共享2次/局和3秒冷却；只在 self.ultimate_ready=true 时考虑，资源用完后改用普通攻防。\n"
    "- 西瓜飞刀(hadouken)9伤，中远距离牵制或逼对手跳/格挡；有冷却(冷却期间按了不生效)，且每局只有 5 发——出招前看 self.hadouken_uses_left(>0 才可用)，省着用。\n"
    "- 地面可跳一次，空中可空翻调整一次；跳起后仍可按拳脚攻击。dashForward 可快速近身，但别在空翻期间重复按 jump。\n"
    "- 0.15 秒决策窗口可能错过轻招前摇；防反要结合距离与动作趋势预判。看见仍在 startup/active 的重招时可尝试 parry，否则用 back 格挡或 dash 闪避。\n"
    "  看到 recovery(收招) 或对手 hitstun/blockstun 时，出 heavyPunch 惩罚。\n"
    "- parry 防反在近距离接招可让自己无伤并使对手进入 parried 硬直；但误判会空架招，且投技 guardBreak 不能被架开。只有距离近、预期对手拳脚快命中且 self.parry_ready=true 时使用；成功后在下一决策窗口惩罚。\n"
    "  对手出西瓜飞刀、破防擒拿或看不准攻击时机时，优先后撤、跳跃或格挡；不要在同一窗口的后续片段立刻按攻击，因为防反动作尚未结束。\n"
    "- 读对手 attack_height：high(拳) 用 down 蹲躲；low(踢) 用 jump 跳躲；mid(中段) 只能 back 格挡或 dash 闪避。\n"
    "- 对手跳起(visible_action=jump)且距离近(≤2格)时，用 uppercut 升龙对空，命中可将其挑空后追击。\n"
    "- 对手长距收招(recovery)或硬直结束时，用 sweep 扫堂(射程远)或 heavy 惩罚。\n"
    "- 对手贴身且尚未出招时，可预先按住 back 预判格挡，等其出招落空/硬直后再反击。若自己连续两次同招被挡或打空，换段位、距离或节奏；对手蹲防用中踢，持续站防用扫堂或破防擒拿。\n"
    "- projectiles 里出现飞向自己的西瓜飞刀时，立即 back 格挡或 dashBack 躲开。\n"
    "- 出招示例（总 tick ≤ 窗口；长招如 hadouken 启动跨窗口，下一窗口发 neutral 等它打完）：\n"
    '  自己仍在硬直: [{"hold":[],"press":[],"ticks":3}]\n'
    '  轻拳骚扰: [{"hold":[],"press":["lightPunch"],"ticks":2},{"hold":[],"press":[],"ticks":1}]\n'
    '  格挡: [{"hold":["back"],"press":[],"ticks":3}]\n'
    '  格挡后反击: [{"hold":["back"],"press":[],"ticks":1},{"hold":[],"press":["heavyPunch"],"ticks":2}]\n'
    '  冲刺闪避: [{"hold":[],"press":["dashBack"],"ticks":2},{"hold":[],"press":[],"ticks":1}]\n'
    '  防反预判: [{"hold":[],"press":["parry"],"ticks":3}]（成功后下一窗口再反击）\n'
    '  对空升龙: [{"hold":[],"press":["uppercut"],"ticks":3}]\n'
    '  对蹲防中踢: [{"hold":[],"press":["mediumKick"],"ticks":3}]\n'
    '  对站防擒拿: [{"hold":[],"press":["guardBreak"],"ticks":3}]\n'
    "  （back=远离对手、toward=朝对手，直接输出这两个词即可，系统会自动换算成左右）\n\n"
    "规则：\n"
    "- hold 是持续按住的方向键；press 只在片段首 tick 触发一次。\n"
    "- 每个动作片段最多一个普通攻击(拳或脚)，不能同时 back+toward 或 left+right。\n"
    "- 特殊动作(jump/dash/hadouken/somersault)单独使用，不与普通攻击同段。\n"
    "- ticks 必须是正整数；所有片段 ticks 总和必须 ≤ __WINDOW_TICKS__（建议尽量接近但不超）。\n"
    "- 只输出 JSON，不要输出其它文字。\n\n"
    '输出 JSON 结构：\n'
    '{"schema_version":"1.0","snapshot_id":"<原样回填>","actions":['
    '{"hold":[],"press":["lightPunch"],"ticks":1},'
    '{"hold":["toward"],"press":[],"ticks":2}],'
    '"request_tactic_refresh":false,"reason":"简短的战术意图(中文,一句话)"}'
)

TACTIC_SYSTEM = (
    "你是火柴人格斗游戏的战术教练，负责制定短期战术并更新对对手习惯的记忆。\n"
    "你只在必要时被调用；操作层会按你的战术执行具体按键。\n\n"
    "你的战术必须随实时局势调整，不要一套打法用到底。结合下列信息判断：\n"
    "- 血量 self.hp / opponent.hp：领先就激进施压、扩大优势；落后、或自己血量偏低(<35)时转为防守，"
    "多格挡/走位/拉扯，别硬拼换血。\n"
    "- 时间 match.remaining_ticks：临近超时(剩约<200 tick)且领先→拖延保优势；落后→放手抢 KO(近身重拳/升龙/西瓜飞刀)。\n"
    "- 距离与对手动作 relative.distance、opponent.current_attack/attack_phase、recent_events："
    "远距用西瓜飞刀/扫堂牵制，中距诱导出招，对手收招(recovery)或硬直时近身惩罚。\n"
    "- 对手习惯 memory.insights/summary 与 battle_summary：针对对手的破绽和重复习惯调整，"
    "别被同一招反复打中。\n"
    "- 变化原则：只要血量或局势明显变化，tactic 与 goal 必须相应更新，不要输出与上次相同的目标。\n\n"
    '输出 JSON 结构：\n'
    '{"tactic":"counterattack","goal":"保持中距离，诱导敌人出拳后反击",'
    '"reason":"对方最近多次重拳落空",'
    '"memory_patch":{"ops":[{"op":"add","observation":"对手远距离多用重拳",'
    '"hypothesis":"靠近再后撤可诱导出拳","confidence":"medium"}],'
    '"summary":"关注对手重拳习惯"}}\n\n'
    "memory_patch 可直接为 {\"ops\":[]}；只有真正发现新习惯才 add，记忆最多6条，已满时优先 update/merge/remove，不要重复 add；update 和 remove 必须带已有 id；"
    "merge 带 merge_with 指向要合并的 id。只输出 JSON。"
)

ACTION_USER = "当前状态与最近事件：\n{view_json}\n请输出下一个决策窗口的动作计划。"
TACTIC_USER = "当前战况：\n{view_json}\n请更新战术与记忆。"
