"""配风设定服务（peatbriq-06 主链路核心，架构择一：**乙**）。

落库正确性架构：**待校缓冲 + 回执原子覆盖 + 世代**。

- ``POST /api/air/manual`` 的手填配风**只** upsert 进 ``air_pending`` 待校缓冲，
  代码路径上不存在「未通直接改 ``air_main``」的写口；正式主行保持旧值。
- 氧探联检产生有效连通证明（``o2_joint.latest_valid_proof``）后，
  ``apply_receipt`` 在「氧探配风锁」争用段内：
  读主行世代 → 取待校值（无待校则用检定正式燃烧曲线推荐值）→
  带 ``generation=?`` CAS 原子 UPDATE（世代 +1）→ 核销缓冲 → 写世代流水与台账。
- 锁负责争用串行与痕迹，generation CAS 负责「同一基线世代只许一次落库」，
  并发双调不可能双成。

（甲方案「连通证明与主行捆成一次提交、未连通整行回滚」同样能挡住事故，
但它要求手填写口本身参与正式行事务；本事故按工单择定乙：手填先缓冲、
回执后覆盖，主行在探头回执前恒为旧值，更贴合巡检贴条后的现场作业节奏。）
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import boiler_room, combustion_curve, o2_joint, o2_lock, store
from backend.policy import PolicyError

DAMPER_MIN = 0.0
DAMPER_MAX = 100.0
PENDING_STATUS_WAIT = "待校"
PENDING_STATUS_DONE = "已回执覆盖"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- 正式主行 / 待校缓冲读取 ----------

def list_mains(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """SELECT m.*, b.boiler_code, b.name AS boiler_name
           FROM air_main m JOIN boiler_units b ON b.id=m.boiler_id
           ORDER BY m.boiler_id""",
    )


def get_main(conn, boiler_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM air_main WHERE boiler_id=?", (boiler_id,))


def list_pending(conn, boiler_id: int | None = None) -> list[dict]:
    sql = """SELECT p.*, b.boiler_code
             FROM air_pending p JOIN boiler_units b ON b.id=p.boiler_id"""
    args: tuple = ()
    if boiler_id is not None:
        sql += " WHERE p.boiler_id=?"
        args = (boiler_id,)
    sql += " ORDER BY p.id DESC"
    return store.fetchall(conn, sql, args)


def get_pending(conn, boiler_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM air_pending WHERE boiler_id=?", (boiler_id,))


def list_apply_logs(conn, boiler_id: int, limit: int = 20) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM air_apply_log WHERE boiler_id=? ORDER BY id DESC LIMIT ?",
        (boiler_id, limit),
    )


# ---------- 播种与校验 ----------

def ensure(conn) -> None:
    """为每台锅炉播种配风正式主行基线（世代 1，台账来源）。"""
    now = _now()
    for b in boiler_room.list_boilers(conn):
        if get_main(conn, b["id"]):
            continue
        damper = 62.0 if b["id"] == 1 else 58.0
        flow = round(damper / 100.0 * float(b["rated_air_nm3h"]), 1)
        conn.execute(
            """INSERT INTO air_main(boiler_id, damper_pct, air_flow_nm3h, target_o2_pct,
                   generation, source, proof_token, applied_by, applied_at, updated_at)
               VALUES (?,?,?,NULL,1,'台账基线','','',?,?)""",
            (b["id"], damper, flow, now, now),
        )
    conn.commit()


def validate_damper(damper_pct: float) -> float:
    d = float(damper_pct)
    if not (DAMPER_MIN <= d <= DAMPER_MAX):
        raise PolicyError(f"送风风门开度 {d}% 越界，须在 0~100% 之间")
    return d


def normalize_flow(air_flow_nm3h: float | None, damper_pct: float, boiler: dict) -> float:
    rated = float(boiler["rated_air_nm3h"])
    if air_flow_nm3h is None:
        return round(damper_pct / 100.0 * rated, 1)
    f = float(air_flow_nm3h)
    if f <= 0:
        raise PolicyError("配风量须为正数（Nm³/h）")
    if f > rated * 1.5 + 1.0:
        raise PolicyError(f"配风量 {f} 超出锅炉额定 {rated} 的物理上限")
    return round(f, 1)


# ---------- 乙方案第一半：手填只进待校缓冲 ----------

def buffer_manual(
    conn,
    *,
    boiler_id: int,
    damper_pct: float,
    air_flow_nm3h: float | None = None,
    actor: str,
    note: str = "",
) -> dict:
    """把手填配风收进待校缓冲。绝不写 air_main。"""
    boiler = boiler_room.get_boiler(conn, boiler_id)
    if not boiler:
        raise LookupError(f"锅炉不存在: {boiler_id}")
    damper = validate_damper(damper_pct)
    flow = normalize_flow(air_flow_nm3h, damper, boiler)
    now = _now()

    existing = get_pending(conn, boiler_id)
    if existing:
        conn.execute(
            """UPDATE air_pending SET damper_pct=?, air_flow_nm3h=?, manual_by=?, note=?,
                   status=?, submitted_at=?, resolved_at='', resolved_generation=NULL
               WHERE boiler_id=?""",
            (damper, flow, actor, note, PENDING_STATUS_WAIT, now, boiler_id),
        )
    else:
        conn.execute(
            """INSERT INTO air_pending(
                 boiler_id, damper_pct, air_flow_nm3h, manual_by, note,
                 status, submitted_at)
               VALUES (?,?,?,?,?,?,?)""",
            (boiler_id, damper, flow, actor, note, PENDING_STATUS_WAIT, now),
        )

    store.write_journal(
        conn,
        actor,
        "air.manual_buffer",
        f"air_pending:{boiler_id}",
        {
            "boiler_id": boiler_id,
            "boiler_code": boiler["boiler_code"],
            "damper_pct": damper,
            "air_flow_nm3h": flow,
            "note": note,
            "guard": "probe_down_keep_main_old",
        },
    )
    conn.commit()
    return {
        "buffered": True,
        "applied": False,
        "boiler_id": boiler_id,
        "pending": get_pending(conn, boiler_id),
        "main": get_main(conn, boiler_id),
    }


# ---------- 世代 CAS ----------

def _cas_update_main(
    conn,
    *,
    boiler_id: int,
    expected_generation: int,
    damper_pct: float,
    air_flow_nm3h: float,
    target_o2_pct: float | None,
    source: str,
    proof_token: str,
    actor: str,
) -> bool:
    """带世代条件的正式主行原子覆盖；命中才把 generation +1。"""
    now = _now()
    cur = conn.execute(
        """UPDATE air_main SET
               damper_pct=?, air_flow_nm3h=?, target_o2_pct=?,
               generation=generation+1, source=?, proof_token=?,
               applied_by=?, applied_at=?, updated_at=?
           WHERE boiler_id=? AND generation=?""",
        (
            damper_pct,
            air_flow_nm3h,
            target_o2_pct,
            source,
            proof_token,
            actor,
            now,
            now,
            boiler_id,
            expected_generation,
        ),
    )
    return cur.rowcount == 1


def atomic_overwrite_main(
    conn,
    *,
    boiler_id: int,
    expected_generation: int,
    damper_pct: float,
    air_flow_nm3h: float,
    target_o2_pct: float | None,
    source: str,
    proof_token: str,
    actor: str,
) -> dict:
    """供争用测试 / 外部编排直接调用的世代 CAS 覆盖（自带提交）。"""
    ok = _cas_update_main(
        conn,
        boiler_id=boiler_id,
        expected_generation=expected_generation,
        damper_pct=damper_pct,
        air_flow_nm3h=air_flow_nm3h,
        target_o2_pct=target_o2_pct,
        source=source,
        proof_token=proof_token,
        actor=actor,
    )
    if ok:
        conn.commit()
        return {"ok": True, "generation": int(expected_generation) + 1}
    conn.rollback()
    return {"ok": False, "generation": int(expected_generation)}


def _write_apply_log(
    conn,
    boiler_id: int,
    generation: int,
    outcome: str,
    actor: str,
    proof_token: str,
    detail: str,
    *,
    commit: bool = True,
) -> None:
    conn.execute(
        """INSERT INTO air_apply_log(boiler_id, generation, outcome, actor, proof_token,
               detail, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (boiler_id, generation, outcome, actor, proof_token or "", detail, _now()),
    )
    if commit:
        conn.commit()


# ---------- 乙方案第二半：回执后锁内原子覆盖 ----------

def apply_receipt(
    conn,
    boiler_id: int,
    actor: str,
    *,
    expected_generation: int | None = None,
    use_curve: bool = True,
) -> dict:
    """探头连通回执到达后，把待校配风（或曲线推荐）原子覆盖进正式主行。

    未连通 / 无有效证明 → PolicyError（路由映射 400），主行不动。
    争用落败 → ``outcome=lost_lock``；世代过期 → ``outcome=stale``；
    无待校且不使用曲线 → ``outcome=empty``。
    """
    boiler = boiler_room.get_boiler(conn, boiler_id)
    if not boiler:
        raise LookupError(f"锅炉不存在: {boiler_id}")

    proof = o2_joint.latest_valid_proof(conn, boiler_id)
    if not proof:
        raise PolicyError(
            "烟气氧探头未通或缺少有效联检连通证明，禁止以手填配风顶替正式配风主行"
        )

    seg = o2_lock.acquire_segment(conn, actor)
    if not seg["won"]:
        _write_apply_log(
            conn, boiler_id, 0, "lost_lock", actor, proof.get("proof_token", ""),
            "氧探配风锁被其他工号持有，本次覆盖落败",
        )
        return {
            "outcome": "lost_lock",
            "lock": seg.get("lock"),
            "main": get_main(conn, boiler_id),
        }

    try:
        main = get_main(conn, boiler_id)
        assert main is not None  # ensure 已播种

        if expected_generation is not None and int(main["generation"]) != int(expected_generation):
            _write_apply_log(
                conn,
                boiler_id,
                int(main["generation"]),
                "rejected_stale",
                actor,
                proof.get("proof_token", ""),
                f"期望世代 {expected_generation}，主行当前世代 {main['generation']}",
            )
            return {"outcome": "stale", "generation": int(main["generation"]), "main": main}

        pending = get_pending(conn, boiler_id)
        target: dict | None = None
        if pending and pending["status"] == PENDING_STATUS_WAIT:
            flow = pending.get("air_flow_nm3h")
            target = {
                "damper_pct": float(pending["damper_pct"]),
                "air_flow_nm3h": float(flow) if flow is not None
                else round(float(pending["damper_pct"]) / 100.0 * float(boiler["rated_air_nm3h"]), 1),
                "target_o2_pct": float(proof["o2_pct"]),
                "source": "手填待校·氧探回执原子覆盖",
            }
        elif pending and pending["status"] == PENDING_STATUS_DONE:
            # 同一待校缓冲已被本轮争用的赢家核销：败者/重复回执不得再借曲线
            # 制造第二次正式覆盖（双调双成的另一张面孔）。
            _write_apply_log(
                conn, boiler_id, int(main["generation"]), "already_resolved", actor,
                proof.get("proof_token", ""),
                f"待校缓冲已在世代 {pending.get('resolved_generation')} 核销，跳过重复覆盖",
            )
            return {"outcome": "already_resolved", "generation": int(main["generation"]),
                    "main": main, "pending": pending}
        elif use_curve:
            rec = combustion_curve.recommend_air(
                conn,
                boiler_id,
                o2_pct=float(proof["o2_pct"]),
                load_pct=float(proof["load_pct"] or 80.0),
            )
            target = {
                "damper_pct": rec["damper_pct"],
                "air_flow_nm3h": rec["air_flow_nm3h"],
                "target_o2_pct": rec["o2_pct"],
                "source": "氧探回执·燃烧曲线覆盖",
            }

        if target is None:
            return {"outcome": "empty", "generation": int(main["generation"]), "main": main}

        damper = validate_damper(target["damper_pct"])
        flow = normalize_flow(target["air_flow_nm3h"], damper, boiler)
        base_gen = int(main["generation"])
        new_gen = base_gen + 1

        ok = _cas_update_main(
            conn,
            boiler_id=boiler_id,
            expected_generation=base_gen,
            damper_pct=damper,
            air_flow_nm3h=flow,
            target_o2_pct=target["target_o2_pct"],
            source=target["source"],
            proof_token=proof.get("proof_token", ""),
            actor=actor,
        )
        if not ok:
            _write_apply_log(
                conn, boiler_id, base_gen, "rejected_stale", actor,
                proof.get("proof_token", ""), "世代 CAS 未命中，放弃本次覆盖",
            )
            return {"outcome": "stale", "generation": int(get_main(conn, boiler_id)["generation"]),
                    "main": get_main(conn, boiler_id)}

        now = _now()
        if pending and pending["status"] == PENDING_STATUS_WAIT:
            conn.execute(
                "UPDATE air_pending SET status=?, resolved_at=?, resolved_generation=? WHERE id=?",
                (PENDING_STATUS_DONE, now, new_gen, pending["id"]),
            )

        _write_apply_log(
            conn, boiler_id, new_gen, "applied", actor,
            proof.get("proof_token", ""), target["source"], commit=False,
        )
        store.write_journal(
            conn,
            actor,
            "air.main_apply",
            f"air_main:{boiler_id}",
            {
                "boiler_id": boiler_id,
                "boiler_code": boiler["boiler_code"],
                "generation": new_gen,
                "damper_pct": damper,
                "air_flow_nm3h": flow,
                "target_o2_pct": target["target_o2_pct"],
                "source": target["source"],
                "proof_token": proof.get("proof_token", ""),
                "lock": o2_lock.O2_AIR_LOCK,
            },
        )
        conn.commit()

        return {
            "outcome": "applied",
            "generation": new_gen,
            "main": get_main(conn, boiler_id),
            "pending": get_pending(conn, boiler_id),
            "proof": proof,
            "lock_name": o2_lock.O2_AIR_LOCK,
        }
    finally:
        o2_lock.release_segment(conn, actor)


# ---------- 燃烧页 / 锅炉页 / 总览聚合看板 ----------

GATE_RULE = (
    "烟气氧探头无有效连通证明（最近一次联检结论为连通且 O2 回执有效）时，"
    "禁止手填配风顶替正式配风主行；手填只入待校缓冲，"
    "待联检连通回执到达后，经「氧探配风锁」争用段与世代 CAS 原子覆盖主行并写世代。"
)


def combustion_board(conn) -> dict:
    boilers = []
    for b in boiler_room.list_boilers(conn):
        bid = b["id"]
        proof = o2_joint.latest_valid_proof(conn, bid)
        curve = None
        try:
            crow = combustion_curve.get_curve(conn, bid)
            curve = {k: v for k, v in crow.items() if k != "points_json"}
            curve["points"] = combustion_curve._parse_points(crow)
        except (LookupError, PolicyError):
            curve = None
        boilers.append(
            {
                "boiler": b,
                "probe": o2_joint.probe_for_boiler(conn, bid),
                "proof": proof,
                "probe_connected": bool(proof),
                "air_adjustable": bool(proof),
                "main": get_main(conn, bid),
                "pending": get_pending(conn, bid),
                "curve": curve,
                "apply_log": list_apply_logs(conn, bid, limit=10),
            }
        )
    return {
        "lock_name": o2_lock.O2_AIR_LOCK,
        "gate": {
            "requires_proof": True,
            "rule": GATE_RULE,
            "buffer_endpoint": "/api/air/manual",
            "apply_endpoint": "/api/air/apply",
            "inspection_endpoint": "/api/o2/inspections",
        },
        "boilers": boilers,
        "lock": o2_lock.lock_state(conn),
    }
