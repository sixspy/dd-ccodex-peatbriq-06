"""燃烧曲线服务（peatbriq-06）。

曲线是「氧含量 → 负荷 → 风门/配风量」的正式整定表。只有 **已检定（verified=1）
且状态为正式** 的曲线才能驱动配风主行覆盖；未登记、影子、作废、未检定曲线
以及越界 O2 读数一律视为「假燃烧曲线 / 假读数」，拒绝参与正式落库。

曲线点按负荷线性插值；实测 O2 相对该负荷目标 O2 的偏差再做固定增益修正
（O2 偏高 = 风多 → 关小风门），修正后值夹在物理可行域内。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from backend import boiler_room, store
from backend.policy import PolicyError

# 烟气氧探头物理有效域（%）。超出即疑似假读数 / 探头故障。
O2_MIN = 0.0
O2_MAX = 21.0
# 控制整定常用可信域，超出不给曲线推荐（避免把 99% 之类脏读当控制量）。
O2_CONTROL_MIN = 0.5
O2_CONTROL_MAX = 15.0
DAMPER_MIN = 5.0
DAMPER_MAX = 100.0
# 每 1 个百分点 O2 偏差对应的风门修正（百分点）。
O2_TRIM_GAIN = 3.0

SEED_CURVES = [
    {
        "curve_code": "CURVE-BLR01-V3",
        "boiler_code": "BLR-01",
        "name": "1#炉泥炭砖掺烧燃烧整定曲线 V3（检定正式）",
        "version": 3,
        "points": [
            {"load_pct": 40, "target_o2_pct": 7.0, "damper_pct": 42.0, "air_flow_nm3h": 2520.0},
            {"load_pct": 60, "target_o2_pct": 5.2, "damper_pct": 55.0, "air_flow_nm3h": 3300.0},
            {"load_pct": 80, "target_o2_pct": 3.6, "damper_pct": 68.0, "air_flow_nm3h": 4080.0},
            {"load_pct": 100, "target_o2_pct": 2.6, "damper_pct": 82.0, "air_flow_nm3h": 4920.0},
        ],
    },
    {
        "curve_code": "CURVE-BLR02-V1",
        "boiler_code": "BLR-02",
        "name": "2#炉泥炭砖燃烧整定曲线 V1（检定正式）",
        "version": 1,
        "points": [
            {"load_pct": 40, "target_o2_pct": 7.5, "damper_pct": 40.0, "air_flow_nm3h": 1800.0},
            {"load_pct": 70, "target_o2_pct": 4.6, "damper_pct": 62.0, "air_flow_nm3h": 2790.0},
            {"load_pct": 100, "target_o2_pct": 2.8, "damper_pct": 80.0, "air_flow_nm3h": 3600.0},
        ],
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure(conn) -> None:
    now = _now()
    for seed in SEED_CURVES:
        boiler = boiler_room.get_boiler_by_code(conn, seed["boiler_code"])
        if not boiler:
            continue
        if store.fetchone(conn, "SELECT id FROM combustion_curves WHERE curve_code=?",
                          (seed["curve_code"],)):
            continue
        conn.execute(
            """INSERT INTO combustion_curves(curve_code, boiler_id, name, version, status,
                   verified, points_json, created_at)
               VALUES (?,?,?,?, '正式', 1, ?, ?)""",
            (
                seed["curve_code"],
                boiler["id"],
                seed["name"],
                seed["version"],
                json.dumps(seed["points"], ensure_ascii=False),
                now,
            ),
        )
    conn.commit()


def _parse_points(row: dict) -> list[dict]:
    try:
        points = json.loads(row.get("points_json") or "[]")
    except json.JSONDecodeError as e:
        raise PolicyError(f"燃烧曲线 {row['curve_code']} 点表损坏，禁止驱动配风") from e
    if not isinstance(points, list) or len(points) < 2:
        raise PolicyError(f"燃烧曲线 {row['curve_code']} 整定点点数不足，禁止驱动配风")
    return sorted(points, key=lambda p: float(p["load_pct"]))


def list_curves(conn, boiler_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM combustion_curves"
    args: tuple = ()
    if boiler_id is not None:
        sql += " WHERE boiler_id=?"
        args = (boiler_id,)
    sql += " ORDER BY id"
    rows = store.fetchall(conn, sql, args)
    for row in rows:
        row["points"] = _safe_points(row)
    return rows


def _safe_points(row: dict) -> list[dict]:
    try:
        return json.loads(row.get("points_json") or "[]")
    except json.JSONDecodeError:
        return []


def get_curve(conn, boiler_id: int, curve_code: str | None = None) -> dict:
    """取可用于正式配风的曲线；假曲线 / 影子 / 未检定一律拒。"""
    if curve_code:
        row = store.fetchone(
            conn, "SELECT * FROM combustion_curves WHERE curve_code=?", (curve_code,)
        )
        if not row:
            raise LookupError(f"燃烧曲线未登记: {curve_code}")
        if row["boiler_id"] != boiler_id:
            raise LookupError(f"燃烧曲线 {curve_code} 不属于锅炉 {boiler_id}")
    else:
        row = store.fetchone(
            conn,
            """SELECT * FROM combustion_curves
               WHERE boiler_id=? AND status='正式' AND verified=1
               ORDER BY version DESC, id DESC LIMIT 1""",
            (boiler_id,),
        )
        if not row:
            raise PolicyError("该锅炉无经检定的正式燃烧曲线，禁止曲线驱动配风")
    if row.get("status") != "正式":
        raise PolicyError(f"燃烧曲线 {row['curve_code']} 状态为「{row['status']}」，"
                          "影子/作废曲线禁止驱动正式配风（假燃烧曲线）")
    if not int(row.get("verified") or 0):
        raise PolicyError(f"燃烧曲线 {row['curve_code']} 未经检定，禁止驱动正式配风（假燃烧曲线）")
    return row


def _interpolate(points: list[dict], load_pct: float) -> dict:
    load = min(max(float(load_pct), float(points[0]["load_pct"])),
               float(points[-1]["load_pct"]))
    for a, b in zip(points, points[1:]):
        la, lb = float(a["load_pct"]), float(b["load_pct"])
        if la <= load <= lb:
            if abs(lb - la) < 1e-9:
                return dict(b)
            t = (load - la) / (lb - la)
            return {
                "load_pct": load,
                "target_o2_pct": float(a["target_o2_pct"])
                + t * (float(b["target_o2_pct"]) - float(a["target_o2_pct"])),
                "damper_pct": float(a["damper_pct"])
                + t * (float(b["damper_pct"]) - float(a["damper_pct"])),
                "air_flow_nm3h": float(a["air_flow_nm3h"])
                + t * (float(b["air_flow_nm3h"]) - float(a["air_flow_nm3h"])),
            }
    return dict(points[-1])


def validate_o2(o2_pct: float) -> float:
    o2 = float(o2_pct)
    if not (O2_MIN <= o2 <= O2_MAX):
        raise PolicyError(f"烟气氧含量 {o2}% 超出探头物理域 0~21%，疑似假连通/假读数")
    if not (O2_CONTROL_MIN <= o2 <= O2_CONTROL_MAX):
        raise PolicyError(f"烟气氧含量 {o2}% 超出燃烧控制可信域 0.5~15%，禁止据此整定配风")
    return o2


def recommend_air(
    conn,
    boiler_id: int,
    *,
    o2_pct: float,
    load_pct: float = 80.0,
    curve_code: str | None = None,
) -> dict:
    """按正式曲线 + 实测 O2 给出配风建议（不落库）。"""
    boiler = boiler_room.get_boiler(conn, boiler_id)
    if not boiler:
        raise LookupError(f"锅炉不存在: {boiler_id}")
    o2 = validate_o2(o2_pct)
    load = float(load_pct)
    if not (0.0 <= load <= 100.0):
        raise PolicyError(f"负荷 {load}% 越界（0~100）")

    curve_row = get_curve(conn, boiler_id, curve_code)
    points = _parse_points(curve_row)
    base = _interpolate(points, load)

    trim = (o2 - float(base["target_o2_pct"])) * O2_TRIM_GAIN
    damper = min(DAMPER_MAX, max(DAMPER_MIN, float(base["damper_pct"]) - trim))
    scale = damper / float(base["damper_pct"]) if base["damper_pct"] else 1.0
    air_flow = float(base["air_flow_nm3h"]) * scale
    rated = float(boiler["rated_air_nm3h"])
    # 与锅炉额定风量做物理一致性夹取
    air_flow = min(air_flow, rated * 1.2)

    return {
        "boiler_id": boiler_id,
        "boiler_code": boiler["boiler_code"],
        "curve_code": curve_row["curve_code"],
        "curve_name": curve_row["name"],
        "version": int(curve_row["version"]),
        "status": curve_row["status"],
        "verified": int(curve_row["verified"]),
        "load_pct": round(load, 2),
        "o2_pct": round(o2, 2),
        "target_o2_pct": round(float(base["target_o2_pct"]), 2),
        "o2_trim_pct": round(trim, 2),
        "base_damper_pct": round(float(base["damper_pct"]), 2),
        "damper_pct": round(damper, 2),
        "air_flow_nm3h": round(air_flow, 1),
    }
