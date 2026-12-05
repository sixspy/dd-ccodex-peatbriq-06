"""锅炉房台账（peatbriq-06）：工号与库卷沿用现网 identity / PEATBRIQ_DB。

只维护锅炉主档；氧探、配风主行、燃烧曲线分别在
``o2_joint`` / ``air_setting`` / ``combustion_curve`` 服务中落库。
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store

# 现网锅炉房主炉：压砖车间供热蒸汽锅炉，燃泥炭压砖（可掺煤）。
SEED_BOILERS = [
    {
        "id": 1,
        "boiler_code": "BLR-01",
        "name": "1#锅炉房·蒸汽锅炉",
        "fuel": "泥炭砖掺煤",
        "status": "运行",
        "rated_air_nm3h": 6000.0,
    },
    {
        "id": 2,
        "boiler_code": "BLR-02",
        "name": "2#锅炉房·备用锅炉",
        "fuel": "泥炭砖",
        "status": "停炉备用",
        "rated_air_nm3h": 4500.0,
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure(conn) -> None:
    """幂等播种锅炉台账（不覆盖现网已改主档）。"""
    now = _now()
    for b in SEED_BOILERS:
        exists = store.fetchone(conn, "SELECT id FROM boiler_units WHERE boiler_code=?", (b["boiler_code"],))
        if exists:
            continue
        conn.execute(
            """INSERT INTO boiler_units(id, boiler_code, name, fuel, status, rated_air_nm3h, updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                b["id"],
                b["boiler_code"],
                b["name"],
                b["fuel"],
                b["status"],
                b["rated_air_nm3h"],
                now,
            ),
        )
    conn.commit()


def list_boilers(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM boiler_units ORDER BY id")


def get_boiler(conn, boiler_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM boiler_units WHERE id=?", (boiler_id,))


def get_boiler_by_code(conn, boiler_code: str) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM boiler_units WHERE boiler_code=?", (boiler_code,))
