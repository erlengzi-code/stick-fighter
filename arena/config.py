"""Central AI Arena configuration.

Values here are the design doc's *suggested defaults* (section 4.2) and are
tunable. The authoritative tick rate matches the upstream game loop (20 Hz).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ArenaConfig:
    # ── Simulation ─────────────────────────────────────────────
    tick_rate: float = 20.0            # Hz — matches upstream game_loop.TICK_RATE
    width: float = 800.0
    height: float = 400.0

    # ── Decision window ────────────────────────────────────────
    decision_window_ticks: int = 3     # ticks per decision window (0.15s @20Hz)
    max_segments_per_plan: int = 3
    max_tactic_age_windows: int = 13   # ≈2.0s @20Hz (windows shrunk → scaled up)
    max_tactic_refresh_per_round: int = 80  # high enough to never freeze mid-match
    tactic_hp_change_threshold: float = 12.0  # extra refresh when a side's HP shifts this much

    # ── Observation ────────────────────────────────────────────
    recent_events_n: int = 12
    max_insights: int = 6
    tactic_summary_max_chars: int = 240

    # ── LLM budgets ────────────────────────────────────────────
    llm_action_timeout_s: float = 20.0
    llm_tactic_timeout_s: float = 30.0
    max_output_tokens_action: int = 320
    max_output_tokens_tactic: int = 480

    # ── Match ──────────────────────────────────────────────────
    max_round_ticks: int = 1980        # 99 s at 20 Hz
    max_llm_calls_per_match: int = 400
    max_budget_usd: float = 5.0

    @property
    def tick_dt(self) -> float:
        return 1.0 / self.tick_rate


DEFAULT_CONFIG = ArenaConfig()
