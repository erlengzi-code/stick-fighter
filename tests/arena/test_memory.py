"""TacticalMemory atomic patch tests (design doc section 8.2, 14.1)."""

from arena.agents.schemas import MemoryOp, MemoryPatch
from arena.memory.tactical import TacticalMemory


def test_add():
    m = TacticalMemory(max_insights=6)
    ok, err = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="对手远距离多用重拳")]), tick=10)
    assert ok, err
    assert len(m.insights) == 1
    assert m.insights[0].id.startswith("mi_")
    assert m.insights[0].updated_at_tick == 10
    assert m.version == 1


def test_update_requires_existing_id():
    m = TacticalMemory(max_insights=6)
    m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="a")]), tick=1)
    ok, _ = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="update", id="mi_01", confidence="high")]), tick=2)
    assert ok
    assert m.insights[0].confidence == "high"

    ok, err = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="update", id="mi_zzz")]), tick=3)
    assert not ok


def test_remove():
    m = TacticalMemory(max_insights=6)
    m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="a")]), tick=1)
    m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="b")]), tick=2)
    ok, _ = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="remove", id="mi_01")]), tick=3)
    assert ok and len(m.insights) == 1


def test_merge_combines_and_removes_source():
    m = TacticalMemory(max_insights=6)
    m.apply_patch(MemoryPatch(ops=[
        MemoryOp(op="add", observation="对方爱跳"),
        MemoryOp(op="add", observation="对方爱后撤"),
    ]), tick=1)
    ok, _ = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="merge", id="mi_02", merge_with="mi_01")]), tick=2)
    assert ok
    assert len(m.insights) == 1
    assert "后撤" in m.insights[0].observation


def test_patch_is_atomic_on_failure():
    m = TacticalMemory(max_insights=6)
    m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="a")]), tick=1)
    before = m.snapshot()
    # second op references unknown id -> whole patch must fail
    ok, _ = m.apply_patch(MemoryPatch(ops=[
        MemoryOp(op="add", observation="b"),
        MemoryOp(op="remove", id="mi_nope"),
    ]), tick=2)
    assert not ok
    assert m.snapshot() == before


def test_insight_limit_rejected():
    m = TacticalMemory(max_insights=2)
    ok, _ = m.apply_patch(MemoryPatch(ops=[
        MemoryOp(op="add", observation="a"),
        MemoryOp(op="add", observation="b"),
        MemoryOp(op="add", observation="c"),
    ]), tick=1)
    assert not ok
    assert m.insights == []


def test_bad_confidence_rejected():
    m = TacticalMemory(max_insights=6)
    ok, _ = m.apply_patch(MemoryPatch(ops=[MemoryOp(op="add", observation="a", confidence="certain")]), tick=1)
    assert not ok


def test_summary_too_long_rejected():
    m = TacticalMemory(max_insights=6, summary_max_chars=10)
    ok, _ = m.apply_patch(MemoryPatch(summary="x" * 11), tick=1)
    assert not ok
