#!/usr/bin/env python3
"""race_pb_f06_o2 · peatbriq-06「氧探配风锁」争用复跑脚本。

复现夹具「探头未通却手填配风 · 争用：双调双成」的收敛验证：

1. 锁段：两个现网工号（briquer / viewer）并发抢占固定锁「氧探配风锁」，
   必须恰好一个 won、一个 lost 并留痕；
2. 世代 CAS：同一基线 generation 的两次正式覆盖，只许一次命中；
3. 双调：两个工号并发 ``apply_receipt``（同一待校缓冲 + 有效连通证明），
   恰好一个 ``applied``，正式主行世代只 +1、风门取缓冲值无撕裂；
   连跑 ROUNDS 轮，任一违例即退出码 1。

用法：
    python scripts/race_pb_f06_o2.py
    python scripts/race_pb_f06_o2            # 无扩展名入口（同目录 shim）
"""
from __future__ import annotations

import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import (  # noqa: E402
    air_setting,
    boiler_room,
    o2_joint,
    o2_lock,
    store,
)

LOCK_NAME = o2_lock.O2_AIR_LOCK
BOILER_ID = 1
ROUNDS = 12
ACTORS = ("briquer", "viewer")


def _fresh_db() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="race_pb_f06_o2_"))
    db_path = tmp / "race_o2.db"
    conn = store.bootstrap(db_path)
    boiler_room.ensure(conn)
    o2_joint.ensure(conn)
    from backend import combustion_curve

    combustion_curve.ensure(conn)
    air_setting.ensure(conn)
    conn.close()
    return db_path


def _conn(db_path: Path):
    c = store.open_db(db_path)
    c.execute("PRAGMA busy_timeout=8000")
    return c


def _seed(db_path: Path, round_no: int, damper: float) -> int:
    conn = _conn(db_path)
    try:
        o2_joint.record_inspection(
            conn,
            inspect_code=f"IJ-RACE-R{round_no:02d}",
            boiler_id=BOILER_ID,
            connected=True,
            o2_pct=3.4,
            load_pct=80,
            sticker="PB-F06",
            note=f"race round {round_no}",
            actor="briquer",
        )
        air_setting.buffer_manual(
            conn,
            boiler_id=BOILER_ID,
            damper_pct=damper,
            actor="briquer",
            note=f"race manual r{round_no}",
        )
        return int(air_setting.get_main(conn, BOILER_ID)["generation"])
    finally:
        conn.close()


def scenario_lock(db_path: Path) -> list[str]:
    problems: list[str] = []
    holder = _conn(db_path)
    try:
        first = o2_lock.acquire_segment(holder, "briquer")
        print(f"[lock] holder acquire won={first['won']} gen={first['lock']['generation']}")
        if not first["won"]:
            problems.append("持锁方首次抢锁失败")

        verdict: dict = {}

        def contender() -> None:
            c = _conn(db_path)
            try:
                verdict["seg"] = o2_lock.acquire_segment(c, "viewer")
                verdict["conn"] = c
            except BaseException as exc:  # noqa: BLE001
                verdict["error"] = exc
                c.close()

        t = threading.Thread(target=contender)
        t.start()
        t.join(timeout=30)
        if t.is_alive():
            problems.append("抢锁线程超时")
            t.join(timeout=5)

        seg = verdict.get("seg")
        print(f"[lock] contender verdict={None if seg is None else (seg['won'], seg.get('reason'))}")
        if not seg or seg["won"] or seg.get("reason") != "held":
            problems.append(f"持锁期间第二工号应原子落败: {seg}")

        bad = o2_lock.release_segment(verdict.get("conn", holder), "viewer") if "conn" in verdict else {"ok": False}
        if bad.get("ok"):
            problems.append("非持锁人竟可释锁")

        traces = store.fetchall(
            _conn(db_path),
            "SELECT actor, outcome FROM mutex_traces WHERE lock_name=? ORDER BY id",
            (LOCK_NAME,),
        )
        outcomes = {(t["actor"], t["outcome"]) for t in traces}
        print(f"[lock] traces={sorted(outcomes)}")
        if ("viewer", "lost") not in outcomes:
            problems.append("落败方未写 lost 痕迹")

        released = o2_lock.release_segment(holder, "briquer")
        if not released.get("ok"):
            problems.append("持锁人释锁失败")
    finally:
        holder.close()
    return problems


def scenario_cas(db_path: Path) -> list[str]:
    problems: list[str] = []
    base = _seed(db_path, 99, damper=66.0)
    c1, c2 = _conn(db_path), _conn(db_path)
    try:
        r1 = air_setting.atomic_overwrite_main(
            c1, boiler_id=BOILER_ID, expected_generation=base,
            damper_pct=61.0, air_flow_nm3h=3660.0, target_o2_pct=3.4,
            source="CAS甲", proof_token="tok-a", actor="briquer",
        )
        r2 = air_setting.atomic_overwrite_main(
            c2, boiler_id=BOILER_ID, expected_generation=base,
            damper_pct=62.0, air_flow_nm3h=3720.0, target_o2_pct=3.4,
            source="CAS乙", proof_token="tok-b", actor="viewer",
        )
    finally:
        c1.close(); c2.close()
    main = air_setting.get_main(_conn(db_path), BOILER_ID)
    print(f"[cas] r1={r1['ok']} r2={r2['ok']} final_gen={main['generation']} damper={main['damper_pct']}")
    if not (r1["ok"] and not r2["ok"]):
        problems.append(f"世代 CAS 双成: r1={r1} r2={r2}")
    if int(main["generation"]) != base + 1 or float(main["damper_pct"]) != 61.0:
        problems.append("CAS 后正式主行世代/取值错误")
    return problems


def scenario_apply_round(round_no: int) -> list[str]:
    problems: list[str] = []
    db_path = _fresh_db()
    damper = 70.0 + round_no * 0.5
    base = _seed(db_path, round_no, damper=damper)

    outcomes: list[dict] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(actor: str) -> None:
        c = _conn(db_path)
        try:
            barrier.wait()
            # 双调同点：两个工号都钉在赛前基线世代上争用同一次正式覆盖
            res = air_setting.apply_receipt(
                c, BOILER_ID, actor, expected_generation=base
            )
            outcomes.append({"actor": actor, "outcome": res["outcome"],
                              "generation": res.get("generation")})
        except BaseException as exc:  # 并发段不允许逃逸
            errors.append(exc)
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(a,)) for a in ACTORS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    applied = [o for o in outcomes if o["outcome"] == "applied"]
    main = air_setting.get_main(_conn(db_path), BOILER_ID)
    pending = air_setting.get_pending(_conn(db_path), BOILER_ID)
    logs = air_setting.list_apply_logs(_conn(db_path), BOILER_ID, limit=20)
    applied_logs = [l for l in logs if l["outcome"] == "applied"]

    print(f"[apply r{round_no:02d}] outcomes={[(o['actor'], o['outcome']) for o in outcomes]} "
          f"gen={main['generation']} damper={main['damper_pct']} "
          f"pending={pending['status']} applied_logs={len(applied_logs)} errors={len(errors)}")

    if errors:
        problems.append(f"r{round_no} 并发异常: {errors!r}")
    if len(outcomes) != 2 or len(applied) != 1:
        problems.append(f"r{round_no} 双调双成/零成: {outcomes}")
    if int(main["generation"]) != base + 1:
        problems.append(f"r{round_no} 世代未只 +1: base={base} final={main['generation']}")
    if abs(float(main["damper_pct"]) - damper) > 1e-6:
        problems.append(f"r{round_no} 主行取值撕裂: {main['damper_pct']} != {damper}")
    if pending["status"] != "已回执覆盖" or int(pending["resolved_generation"]) != base + 1:
        problems.append(f"r{round_no} 缓冲核销错误: {pending['status']}/{pending['resolved_generation']}")
    if len(applied_logs) != 1:
        problems.append(f"r{round_no} applied 流水数={len(applied_logs)}")
    return problems


def main() -> int:
    print("=" * 72)
    print("race_pb_f06_o2 · 氧探配风锁争用复跑（peatbriq-06）")
    print(f"lock={LOCK_NAME} actors={ACTORS} rounds={ROUNDS}")
    print("=" * 72)
    failures: list[str] = []

    lock_db = _fresh_db()
    failures += scenario_lock(lock_db)
    cas_db = _fresh_db()
    failures += scenario_cas(cas_db)
    for r in range(1, ROUNDS + 1):
        failures += scenario_apply_round(r)

    print("-" * 72)
    if failures:
        for f in failures:
            print("FAIL:", f)
        print(f"RACE PB-F06 O2: FAIL ({len(failures)} problem(s))")
        return 1
    print(f"全部争用场景通过：锁单赢家、CAS 单命中、{ROUNDS} 轮双调恰好一次正式落库。")
    print("RACE PB-F06 O2: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
