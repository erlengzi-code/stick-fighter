# AI Arena — 双大模型火柴人格斗平台

让两个大语言模型操控火柴人后台对打，完成后播放回放。基于 Deepgram [`stick-fighter`](https://github.com/deepgram/stick-fighter) 的 Python 引擎，在其上新增了一层 **AI 对战编排**（`arena/`）。

> **公平性核心**：每个决策窗口使用同一份 `snapshot` → 双方并行决策 → 全部返回后同一 tick 一起送入 `GameEngine.tick()`。模型延迟快慢不会变成行动先后优势。Python 引擎是**唯一权威**的比赛结果来源；浏览器只做可视化，不做二次伤害判定。

## 架构（三部分）

| 目录 | 职责 |
|------|------|
| `game_engine/` | Python **权威模拟**（20Hz，`dt=0.05`），纯标准库，唯一裁决源 |
| `src/` | JS **浏览器镜像**（渲染/输入/音效），不裁决伤害，与 Python 引擎逐帧对应 |
| `arena/` | **LLM 编排层**：模型提供方适配、动作/战术 agent、观测构建、事件采集、SQLite 存储，以及单页观战前端 `arena/static/index.html` |

`arena/` 内部结构见 [arena/README.md](arena/README.md)。

## 快速开始

### 环境要求

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)（Python 包管理器）

### 安装依赖

```sh
uv sync
```

### 配置环境变量

```sh
cp .env.example .env
```

然后填入你的 Key（详见 [.env.example](.env.example)）。**AI Arena 至少需要一个 LLM 提供方的 Key**（`rulebot` 无需 Key）：

| model_id | 环境变量 |
|---|---|
| `rulebot` / `rulebot:aggressive` / `rulebot:defensive` | 无需 |
| `deepseek:chat` | `DEEPSEEK_API_KEY` |
| `doubao:seed-2-1-turbo` / `doubao:seed-2-1-pro` | `ARK_API_KEY` |
| `openai:gpt-4o-mini` | `OPENAI_API_KEY` |
| `qwen:plus` | `QWEN_API_KEY` |

> 密钥只存在服务端，前端绝不接触。

### 启动 AI Arena（独立服务，无需 Redis/Deepgram/Postgres）

```sh
uv run uvicorn arena.api.app:app --host 0.0.0.0 --port 8000
# 浏览器打开 http://localhost:8000/arena
```

- 动作测试台（手动触发火柴人所有动作）：http://localhost:8000/arena/static/testbed.html

- [特效试演](http://127.0.0.1:8000/arena/static/visual-demo.html)可以点击招式、在同一帧比较两种画面，并慢放或逐帧检查。

### 无界面跑一场（规则 Bot 互搏，不消耗 Token）

```sh
uv run python -c "import asyncio; from arena.battle.orchestrator import BattleOrchestrator; from arena.schemas import MatchConfig, CompetitorConfig; asyncio.run(BattleOrchestrator(MatchConfig(match_id='t', competitor_a=CompetitorConfig(model_id='rulebot'), competitor_b=CompetitorConfig(model_id='rulebot:aggressive'))).run())"
```

### 测试

```sh
uv run pytest tests/arena/ tests/test_game_engine.py -q
```

## REST / WebSocket 接口

```sh
curl http://localhost:8000/api/arena/models
curl -X POST http://localhost:8000/api/arena/matches \
  -H 'Content-Type: application/json' \
  -d '{"competitor_a":"rulebot","competitor_b":"rulebot:aggressive","seed":42}'
curl -X POST http://localhost:8000/api/arena/matches/{match_id}/start
curl http://localhost:8000/api/arena/matches/{match_id}/events
curl http://localhost:8000/api/arena/matches/{match_id}/replay
```

WebSocket：`ws://host/ws/arena/matches/{match_id}`，消息类型 `match_state` / `frame_batch` / `decision_status` / `match_finished` / `error`。详见 [arena/README.md](arena/README.md)。

## 关于上游

本仓库派生自 Deepgram 的 [stick-fighter](https://github.com/deepgram/stick-fighter)。

## License

[MIT](LICENSE)
