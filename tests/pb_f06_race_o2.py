"""peatbriq-06 / pb_f06 · 锁争用：「氧探配风锁」争用段单列。

夹具「争用：双调双成」——事故形态是两个工号并发调风，旧直写口双调双成、
正式主行被后写覆盖且无世代。修复后：

- 争用段使用固定锁名 ``氧探配风锁``，原子抢占，落败方只留 ``lost`` 痕迹；
- 正式主行覆盖走 generation CAS，同一基线世代只允许一次原子落库；
- 并发两个 ``apply_receipt`` 恰好一个 ``applied``，主行世代只 +1；
- ``scripts/race_pb_f06_o2`` 可独立复跑并以退出码汇报。
"""
from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCK_NAME = "氧探配风锁"
BOILER_ID = 1


def _bootstrap_domain(db_path: Path):
    from backend import air_setting, boiler_room, combustion_curve, o2_joint, store

    conn = store.bootstrap(db_path)
    boiler_room.ensure(conn)
    o2_joint.ensure(conn)
    combustion_curve.ensure(conn)
    air_setting.ensure(conn)
    return conn


def _seed_connected_proof_and_pending(db_path: Path, *, damper: float = 73.5):
    from backend import air_setting, o2_joint

    conn = _bootstrap_domain(db_path)
    o2_joint.record_inspection(
        conn,
        inspect_code="IJ-RACE-PROOF",
        boiler_id=BOILER_ID,
        connected=True,
        o2_pct=3.4,
        load_pct=80,
        sticker="PB-F06",
        note="race proof",
        actor="briquer",
    )
    air_setting.buffer_manual(
        conn,
        boiler_id=BOILER_ID,
        damper_pct=damper,
        air_flow_nm3h=None,
        actor="briquer",
        note="race manual",
    )
    main = air_setting.get_main(conn, BOILER_ID)
    conn.close()
    return main["generation"]


def _thread_conn(db_path: Path):
    from backend import store

    c = store.open_db(db_path)
    c.execute("PRAGMA busy_timeout=8000")
    return c


def test_o2_air_lock_segment_has_single_winner(tmp_path):
    """持锁期间另一工号抢锁必须原子落败并留 lost 痕迹（争用段单列）。"""
    from backend import o2_lock, store

    db_path = tmp_path / "lock_race.db"
    conn = _bootstrap_domain(db_path)
    conn.close()

    holder = _thread_conn(db_path)
    first = o2_lock.acquire_segment(holder, "briquer")
    assert first["won"] is True
    assert first["lock"]["holder"] == "briquer"

    # 第二工号用独立连接（= 另一个工班进程/会话）在锁未释时抢锁
    loser_conn = _thread_conn(db_path)
    verdict: dict = {}

    def contender():
        verdict["seg"] = o2_lock.acquire_segment(loser_conn, "viewer")

    t = threading.Thread(target=contender)
    t.start()
    t.join(timeout=30)
    assert not t.is_alive()
    seg = verdict["seg"]
    assert seg["won"] is False, seg
    assert seg["reason"] == "held"

    # 持锁人之外不得释锁
    bad_release = o2_lock.release_segment(loser_conn, "viewer")
    assert bad_release["ok"] is False

    traces = store.fetchall(
        _thread_conn(db_path),
        "SELECT actor, outcome FROM mutex_traces WHERE lock_name=? ORDER BY id",
        (LOCK_NAME,),
    )
    outcomes = {(t["actor"], t["outcome"]) for t in traces}
    assert ("briquer", "won") in outcomes
    assert ("viewer", "lost") in outcomes

    # 持锁人释锁后，另一工号可正常接管
    released = o2_lock.release_segment(holder, "briquer")
    assert released["ok"] is True
    takeover_conn = _thread_conn(db_path)
    takeover = o2_lock.acquire_segment(takeover_conn, "viewer")
    assert takeover["won"] is True
    o2_lock.release_segment(takeover_conn, "viewer")

    holder.close()
    loser_conn.close()
    takeover_conn.close()


def test_generation_cas_allows_only_one_overwrite_per_base(tmp_path):
    from backend import air_setting

    db_path = tmp_path / "cas_race.db"
    base_gen = _seed_connected_proof_and_pending(db_path, damper=66.0)
    assert base_gen == 1

    c1 = _thread_conn(db_path)
    c2 = _thread_conn(db_path)
    r1 = air_setting.atomic_overwrite_main(
        c1, boiler_id=BOILER_ID, expected_generation=base_gen,
        damper_pct=61.0, air_flow_nm3h=3660.0, target_o2_pct=3.4,
        source="测试覆盖甲", proof_token="tok-a", actor="briquer",
    )
    r2 = air_setting.atomic_overwrite_main(
        c2, boiler_id=BOILER_ID, expected_generation=base_gen,
        damper_pct=62.0, air_flow_nm3h=3720.0, target_o2_pct=3.4,
        source="测试覆盖乙", proof_token="tok-b", actor="viewer",
    )
    assert r1["ok"] is True
    assert r2["ok"] is False  # 同一基线世代，CAS 只许一次落库

    main = air_setting.get_main(_thread_conn(db_path), BOILER_ID)
    assert main["generation"] == base_gen + 1
    assert float(main["damper_pct"]) == pytest.approx(61.0)
    c1.close(); c2.close()


def test_double_adjust_concurrent_exactly_one_formal_commit(tmp_path):
    from backend import air_setting

    db_path = tmp_path / "apply_race.db"
    base_gen = _seed_connected_proof_and_pending(db_path, damper=73.5)

    outcomes: list[dict] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(actor: str):
        c = _thread_conn(db_path)
        try:
            barrier.wait()
            # 两个工号都基于赛前读到的同一基线世代发起覆盖（双调同点）
            res = air_setting.apply_receipt(
                c, BOILER_ID, actor, expected_generation=base_gen
            )
            outcomes.append({"actor": actor, "outcome": res["outcome"],
                             "generation": res.get("generation")})
        except BaseException as e:  # 并发段不应抛出未处理异常
            errors.append(e)
        finally:
            c.close()

    t1 = threading.Thread(target=worker, args=("briquer",))
    t2 = threading.Thread(target=worker, args=("viewer",))
    t1.start(); t2.start(); t1.join(timeout=60); t2.join(timeout=60)

    assert not errors, errors
    assert len(outcomes) == 2, outcomes
    applied = [o for o in outcomes if o["outcome"] == "applied"]
    assert len(applied) == 1, outcomes
    assert applied[0]["generation"] == base_gen + 1

    main = air_setting.get_main(_thread_conn(db_path), BOILER_ID)
    assert int(main["generation"]) == base_gen + 1          # 世代只 +1，无双调双成
    assert float(main["damper_pct"]) == pytest.approx(73.5)  # 取待校缓冲值，无撕裂
    assert main["proof_token"]

    pending = air_setting.get_pending(_thread_conn(db_path), BOILER_ID)
    assert pending["status"] == "已回执覆盖"
    assert int(pending["resolved_generation"]) == base_gen + 1

    logs = air_setting.list_apply_logs(_thread_conn(db_path), BOILER_ID)
    applied_logs = [l for l in logs if l["outcome"] == "applied"]
    lost_logs = [
        l for l in logs
        if l["outcome"] in ("lost_lock", "rejected_stale", "already_resolved")
    ]
    assert len(applied_logs) == 1
    assert len(lost_logs) >= 1


def test_race_script_runs_and_reports_pass():
    script = ROOT / "scripts" / "race_pb_f06_o2.py"
    assert script.is_file(), "scripts/race_pb_f06_o2.py 必须存在"
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"race script failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "PASS" in proc.stdout
