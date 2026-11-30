# AI Arena — 双大模型火柴人格斗平台

在 Deepgram `stick-fighter` 的 Python `game_engine` 之上新增的 AI 对战层。
Python 引擎是**唯一权威**的比赛结果来源；浏览器只做可视化，不做二次伤害判定。

## 已实现模块

```
arena/
├── config.py            # 集中配置（tick 率、决策窗口、预算、超时）
├── schemas.py           # 版本化 DTO（GameSnapshot / CombatEvent / MatchConfig…）
├── actions/             # ActionPlan schema、白名单校验器、逐 tick 执行器
├── adapters/            # StickFighterAdapter —— 唯一游戏适配器
├── observation/         # 快照 → 双方隔离视图（TacticalView / ActionView）
├── providers/           # OpenAI 兼容适配（DeepSeek/OpenAI/Qwen）+ 模型注册表
├── agents/              # ActionAgent（高频）、TacticalAgent（低频）、RuleBot、prompt
├── memory/              # 结构化战术记忆 + 原子 patch（add/update/remove/merge）
├── events/              # EventCollector、Stats、ReplayWriter
├── battle/              # Competitor 抽象 + BattleOrchestrator（同步主循环）
├── storage/             # SQLite 仓库（比赛元数据/事件；回放走本地文件）
├── api/                 # Litestar REST + WebSocket + 独立 app + 观战页
└── static/index.html    # 单页观战前端（大厅 / 对战 / 复盘）
```

**公平性核心**：每个决策窗口同一 `snapshot` → 双方并行决策 → 全部返回后同一 tick
一起送入 `GameEngine.tick()`。模型延迟快慢不会变成行动先后优势。后台先完成整场对战并生成回放，前端在结束后读取回放播放。

## 运行

```sh
# 1) 独立 AI Arena 服务（无需 Redis/Deepgram/Postgres）
uv run uvicorn arena.api.app:app --host 0.0.0.0 --port 8000
# 浏览器打开 http://localhost:8000/arena

# 2) 无界面跑一场（规则 Bot 互搏，不消耗 Token）
uv run python -c "import asyncio; from arena.battle.orchestrator import BattleOrchestrator; from arena.schemas import MatchConfig, CompetitorConfig; asyncio.run(BattleOrchestrator(MatchConfig(match_id='t', competitor_a=CompetitorConfig(model_id='rulebot'), competitor_b=CompetitorConfig(model_id='rulebot:aggressive'))).run())"

# 3) 测试
uv run pytest tests/arena/ -q
uv run pytest tests/arena/ tests/test_game_engine.py tests/test_guard_rules.py tests/test_supers.py -q   # 188 passed
```

真实模型需在服务端配置对应环境变量（前端绝不接触密钥）：

| model_id | 环境变量 |
|---|---|
| `deepseek:chat` | `DEEPSEEK_API_KEY` |
| `openai:gpt-4o-mini` | `OPENAI_API_KEY` |
| `qwen:plus` | `QWEN_API_KEY` |
| `rulebot` / `rulebot:aggressive` / `rulebot:defensive` | 无需 |

## REST 接口示例

```sh
curl http://localhost:8000/api/arena/models
curl -X POST http://localhost:8000/api/arena/matches \
  -H 'Content-Type: application/json' \
  -d '{"competitor_a":"rulebot","competitor_b":"rulebot:aggressive","seed":42}'
# → {"match_id":"m…","config":{…}}

curl -X POST http://localhost:8000/api/arena/matches/{match_id}/start
curl http://localhost:8000/api/arena/matches/{match_id}          # 状态/结果
curl http://localhost:8000/api/arena/matches/{match_id}/events   # 关键事件
curl http://localhost:8000/api/arena/matches/{match_id}/replay   # 回放 JSON
```

WebSocket：`ws://host/ws/arena/matches/{match_id}`，消息类型
`match_state` / `frame_batch` / `decision_status` / `match_finished` / `error`，含 `seq`。

## 观战模式（Spectator Mode）

复盘页右上角「🎬 观战模式」按钮切换两种展示，**切换不改变比赛状态/进度**（只改前端渲染）：

- **调试模式（默认）**：保留完整战术日志、决策面板、事件流，用于开发排查。
- **观战模式**：面向 B 站 16:9 录像的 1920×1080 视图，暗色街机风。

观战模式布局（1920×1080，兼容常见 16:9 自适应缩放）：

- **顶部 HUD**：双方头像/角色名/真实模型名/血条/倒计时。
- **主画面**：尽量放大的战斗区（夜间竞技场、角色动作、命中特效、飞行道具），不遮挡格斗者与地板。
- **底部**：左右战术卡 + 最下方关键事件提示条。

战术卡只显示 **中文战术名 + 一句话目标 + 当前执行动作**（用 `TACTIC_ZH`/`STATE_ZH`/`ATTACK_ZH`
映射表本地化，未映射的 token 原样回退、不编造）；**战术切换瞬间轻微高亮**，稳定执行时不重复闪烁；
历史战术日志仍只在调试模式可见。

关键事件仅展示回放数据里**确实存在**的类型（`attack_hit`/`projectile_hit`→命中、
`attack_blocked`→格挡、`clash`→相杀、`attack_miss`→落空、`ko`→KO）；无数据的类型（如 dodge/combo）
不渲染。事件提示条不遮挡血条/名字/动作。

**回放同步**：全部卡片/动作/事件按回放 JSON 的逻辑 tick 对齐（`frames[]` 逐 tick 权威帧 +
`tactics[]` 战术时间线 + `decisions[]`），用 `playTime * TICK_RATE` 计算帧索引、帧间插值补间；
不做墙钟时间实时 AI 模拟，也不会提前显示未来战术。

涉及文件与逻辑：

- `arena/static/index.html` —— 观战前端全部 UI/HUD/卡片/事件/映射表（`drawSpectator`/`updateSpecCards`/
  `updateSpecEvents`/`tacticAt`），纯前端改造，不动引擎/调度/结算。
- `arena/events/replay.py` —— `ReplayWriter` 新增 `tactics[]` 时间线字段 + `add_tactic()`（纯增量）。
- `arena/battle/orchestrator.py` —— `_do_tactic_refresh()` 在战术提交时 `add_tactic()` 记录一次（纯增量，不改决策逻辑）。

启动即用：打开 `/arena` → 跑一场或点历史复盘 → 右上角切「观战模式」；无需额外配置。

## 关键默认参数（`arena/config.py`）

- `tick_rate = 20` Hz（`dt = 0.05`，与上游一致）
- `decision_window_ticks = 3`（0.15s/窗口，保留实测设置），`max_segments_per_plan = 3`
- `max_round_ticks = 1980`（99s；**用 tick 预算判超时**，引擎 `round_timer<=0` 有浮点漂移不可靠）
- `llm_action_timeout_s = 20`，`llm_tactic_timeout_s = 30`
- `max_tactic_refresh_per_round = 80`，`max_insights = 6`
- 赛后统计记录每方动作与战术模型请求的尝试次数；`max_llm_calls_per_match`、`max_budget_usd` 仍是未执行的候选配置，不会自动截断比赛。

## 已知限制 / 待办（对应 P5/P6）

- **左右公平性（已修复）**：引擎原先「先 p1 后 p2」结算命中，同 tick 双方各自命中时 p1 的命中会清掉 p2 的
  `current_attack`，使 p2 的同步攻击被吞（左边系统性占优、把右边逼到墙角）。现改为**先解析双方命中、后统一应用**
  （`GameEngine._resolve_hit`/`_apply_hit`），同 tick 的互换两边都成立；镜像对局（同风格互搏）稳定为平局。
  交换左右再比一场仍推荐，但不再是消除出生位偏差的必要手段。
- **成本面板 / 用量计量**：`ModelCallUsage` 已定义，尚未汇总到结果页展示。
- **观战插值**：浏览器按引擎 tick 播放；`frame_batch` 已含逐 tick 权威帧，可进一步做 60fps 补间。
- **事件为状态差推断**：`attack_blocked/attack_miss` 带 `inferred=True`；出招「未发动」的精确原因仍靠状态对比。
- **伤害口径**：KO 那一击的溢出伤害被 `max(0, hp)` 截断，`damage_dealt` 记录的是实际扣血量。
- **单进程**：运行态在内存，结果落 SQLite + `replays/*.json`；未做分布式/Redis。

## 两种终结技

详细设计、启动条件和反制方式见 [终结技设计](SUPER_MOVES.md)。

极影追击 `shadowRush` 用于地面追近远敌后冲拳；破防擒拿 `guardBreak` 用于近距离抓住防守者并摔倒，能被跳跃和后撤规避。双方共享 2 次机会和 3 秒冷却。旧的流星突进、破空升龙、陨星俯冲、震荡反击只供历史回放读取，不开放给新比赛。模型从 `self.ultimate_ready`、`self.ultimate_uses_left`、`self.ultimate_cooldown_ticks` 得到自身资源。动作测试台 `/arena/static/testbed.html` 有两招直达按钮、普通防反演示、命中部位和实际伤害提示。

## 基础防御规则

后退可防御中/高段，低段必须同时按住下方向蹲防；角色在出招、受击或跳跃时不能临时格挡。权威 Python 引擎与旧版 JS 游戏采用同一规则，并有回归测试覆盖。

## 回放重算校验

比赛结束后，回放包含规则版本、模拟频率和每次决策窗口长度。新版保持 20Hz Arena tick、每 3 tick 决策一次（0.15 秒），每 tick 内做 3 个 60Hz 战斗子步；旧回放按旧规则重算。可以从双方已接受的动作计划重新运行权威引擎，逐 tick 对比画面和胜者：

```sh
uv run python -m arena.events.verify replays/<match_id>.json
```

该校验只读回放文件，不请求模型，也不改变后台先完成整场比赛、前端再播放的机制。

## 测试结果

`tests/arena/` 覆盖：校验器白名单（左右冲突/双攻击/越窗/未知键）、执行器（press 仅首 tick/中性填充/KO 截断）、
记忆原子 patch（增删改合并/回滚/上限）、观察（镜像交换/对手信息隐藏）、集成（Bot 互搏完成/确定性/超时预算/非法计划中和）。

```
188 passed   # tests/arena/ + tests/test_game_engine.py + tests/test_guard_rules.py + tests/test_supers.py
```

## 2026-10-13 回放画面与动作第一轮改进

- 角色绘制补充两段躯干、步行交替抬脚与拳脚发力时的重心移动；中踢和低扫脚部高度与攻击判定框一致。
- 已完成回放上增加短暂接触停顿、冲击环、轻微镜头反应和受击姿势补间；这些都是视觉效果，比赛结果、模型决策间隔及权威逐帧数据不变。
- 调试日志显示双方「计划攻击／实际发动」次数，分别从已接受的动作计划和权威回放 `attack_started` 事件计算；差值有助于发现硬直期间反复按招式。
- 用 `node --test tests/visual_pose.test.mjs` 检查踢击可见脚部与判定高度、步态交替。后续仍需制作极影追击和破防擒拿的独立完整动作，并用相同回放做观感对照。

## 2026-10-13 贴墙压制修复（规则第 4 版）

一次同模型测试中，左方被压在左边界，右方反复重拳；左方只发动 5 次攻击、受到 20 次命中。根因是普通招式的受击硬直长于再次出同一招的周期，边界又抵消受击位移。

规则第 4 版缩短轻／中／重拳和轻／中脚的受击硬直，使每招不能仅靠重复自身形成无限连；命中普通招式后进攻方有后坐且收招前不能立即追近，格挡会产生更明显的后推。左右两边采用完全相同的规则。模型仍每 0.15 秒决定动作，后端先完成整局再保存并让前端播放。

用同一局双方已接受的出招计划重算 162 tick：旧规则左方被 KO（0 血），第 4 版左方剩 60 血；这只是固定计划对照，不代表模型在新状态下会作出相同选择。新规则的贴墙连续重拳左右镜像回归测试通过，旧规则第 3 版回放仍可逐帧验证。历史回放继续按其记录的规则版本播放。

修复后相关 Arena 与战斗测试 191 项通过；Python 及浏览器端 JavaScript 语法检查通过。

## 2026-10-13 技能白名单与贴墙观察改进

新对局的 LLM 可选普通招式精简为轻拳（快速打断）、重拳（惩罚）、中踢（中距离中段）、扫堂（低段倒地），并保留升龙、飞刀和两种终结技。中拳、轻脚、重脚仍可供历史回放和手动测试台使用，但不会进入新模型动作白名单。

动作观察与战术观察现在会提供 `self.positioning.cornered`、`wall_side`、`wall_distance` 和 `escape_direction`。提示词要求角色贴墙时停止无效后退，抓住空隙用前冲或跳跃向场地中央脱困；前冲仍由模型决定，不会替模型自动执行。
