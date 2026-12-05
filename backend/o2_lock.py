"""「氧探配风锁」争用段（peatbriq-06，单列）。

配风正式主行的覆盖是全事故的争用焦点：两个工号并发调风时，
必须由同一把命名锁把「读证明 → 占锁 → 世代 CAS 覆盖 → 释锁」串成单段。

通用互斥痕迹仍写 ``mutex_holders`` / ``mutex_traces``（见 ``backend.mutex``
与 ``GET /api/mutex``）；本模块在其之上提供**原子抢占**：

- 抢锁首选用主键 INSERT，靠 ``mutex_holders.lock_name`` 主键冲突判定落败，
  避免「先 SELECT 再 UPSERT」在多连接并发下双双得手；
- 落败方只记 ``lost`` 痕迹并返回 ``won=False``，不抛异常给并发编排；
- 过期锁可接管、同一工号重入按世代 +1 续期。

正式主行的最后一道正确性由 ``air_setting.atomic_overwrite_main`` 的
generation CAS 保证；锁负责把争用段串行化并留痕。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from backend import store

O2_AIR_LOCK = "氧探配风锁"
DEFAULT_TTL_SECONDS = 120


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _trace(conn, actor: str, outcome: str) -> None:
    conn.execute(
        "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
        (O2_AIR_LOCK, actor, outcome, _iso(_now())),
    )


def _holder_dict(row: dict) -> dict:
    return {
        "lock_name": row["lock_name"],
        "holder": row["holder"],
        "generation": int(row["generation"]),
        "expires_at": row["expires_at"],
    }


def acquire_segment(conn, actor: str, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> dict:
    """原子抢占氧探配风锁。

    返回 ``{"won": bool, "lock": <holder dict|None>, "reason": str}``。
    落败（锁被其他未过期工号持有）时 ``won=False`` 并已写 ``lost`` 痕迹。
    """
    now = _now()
    expires = _iso(now + timedelta(seconds=ttl_seconds))

    # 快路径：尚无持锁行 —— 主键 INSERT 是跨连接的原子仲裁。
    try:
        conn.execute(
            "INSERT INTO mutex_holders(lock_name, holder, generation, expires_at) "
            "VALUES (?,?,1,?)",
            (O2_AIR_LOCK, actor, expires),
        )
        _trace(conn, actor, "won")
        conn.commit()
        return {"won": True, "lock": {"lock_name": O2_AIR_LOCK, "holder": actor,
                                      "generation": 1, "expires_at": expires}, "reason": "inserted"}
    except sqlite3.IntegrityError:
        conn.rollback()

    held = store.fetchone(
        conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (O2_AIR_LOCK,)
    )
    if held and held["holder"] != actor:
        exp = held.get("expires_at")
        fresh = False
        if exp:
            try:
                fresh = datetime.fromisoformat(exp) > now
            except ValueError:
                fresh = False
        if fresh:
            _trace(conn, actor, "lost")
            conn.commit()
            return {"won": False, "lock": _holder_dict(held), "reason": "held"}

    # 过期接管或同一工号重入：单条 UPSERT 原子续期，世代 +1。
    gen = int(held["generation"]) + 1 if held else 1
    conn.execute(
        """
        INSERT INTO mutex_holders(lock_name, holder, generation, expires_at)
        VALUES (?,?,?,?)
        ON CONFLICT(lock_name) DO UPDATE SET
          holder=excluded.holder,
          generation=excluded.generation,
          expires_at=excluded.expires_at
        """,
        (O2_AIR_LOCK, actor, gen, expires),
    )
    _trace(conn, actor, "won")
    conn.commit()
    return {"won": True, "lock": {"lock_name": O2_AIR_LOCK, "holder": actor,
                                  "generation": gen, "expires_at": expires}, "reason": "renewed"}


def release_segment(conn, actor: str) -> dict:
    """释锁；非持锁人不删锁（段内 finally 调用，不抛异常）。"""
    held = store.fetchone(
        conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (O2_AIR_LOCK,)
    )
    if not held:
        return {"ok": True, "released": False}
    if held["holder"] != actor:
        return {"ok": False, "released": False, "reason": "not_holder"}
    conn.execute("DELETE FROM mutex_holders WHERE lock_name=?", (O2_AIR_LOCK,))
    conn.commit()
    return {"ok": True, "released": True}


def lock_state(conn) -> dict:
    held = store.fetchone(
        conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (O2_AIR_LOCK,)
    )
    traces = store.fetchall(
        conn,
        "SELECT * FROM mutex_traces WHERE lock_name=? ORDER BY id DESC LIMIT 40",
        (O2_AIR_LOCK,),
    )
    return {"lock_name": O2_AIR_LOCK, "holder": held, "traces": traces}
