"""氧探联检服务（peatbriq-06 主链路第一环）。

「烟气氧探头未通，燃烧配风却被手填顶替」的关口在这里：

- ``o2_probes.linked`` 只是探头通讯桩的链路位（可由联检页模拟翻牌，
  对应外置空桩式的设备通讯控制），**它本身不是连通证明**；
- 每次联检落一条 ``o2_inspections``；结论 ``connected=1`` 且 O2 读数在
  物理域内时，签发一次性 ``proof_token`` 作为「探头连通证明/回执」；
- 配风正式主行只认 ``latest_valid_proof`` —— 即该锅炉**最近一次**联检
  结论为连通的回执。最新联检判未通，则历史连通证明立即失效
  （防止「先通后断、页面仍刷可调」的假象）。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from backend import boiler_room, store
from backend.combustion_curve import O2_MAX, O2_MIN, validate_o2
from backend.policy import PolicyError

DEFAULT_PROBE_CODE = "O2-FG-01"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure(conn) -> None:
    """幂等播种每台锅炉一只烟气氧探头（默认未通）。"""
    now = _now()
    for b in boiler_room.list_boilers(conn):
        code = "O2-FG-01" if b["id"] == 1 else f"O2-FG-{b['id']:02d}"
        exists = store.fetchone(conn, "SELECT id FROM o2_probes WHERE boiler_id=?", (b["id"],))
        if exists:
            continue
        conn.execute(
            """INSERT INTO o2_probes(probe_code, boiler_id, linked, online, last_o2_pct,
                   proof_token, proven_at, updated_at)
               VALUES (?,?,0,0,NULL,'','',?)""",
            (code, b["id"], now),
        )
    conn.commit()


def list_probes(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """SELECT p.*, b.boiler_code, b.name AS boiler_name
           FROM o2_probes p JOIN boiler_units b ON b.id=p.boiler_id
           ORDER BY p.id""",
    )


def get_probe(conn, probe_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM o2_probes WHERE id=?", (probe_id,))


def get_probe_by_code(conn, probe_code: str) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM o2_probes WHERE probe_code=?", (probe_code,))


def probe_for_boiler(conn, boiler_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM o2_probes WHERE boiler_id=?", (boiler_id,))


def list_inspections(conn, boiler_id: int | None = None, limit: int = 100) -> list[dict]:
    sql = """
        SELECT i.*, b.boiler_code, p.probe_code
        FROM o2_inspections i
        JOIN boiler_units b ON b.id=i.boiler_id
        JOIN o2_probes p ON p.id=i.probe_id
    """
    args: tuple = ()
    if boiler_id is not None:
        sql += " WHERE i.boiler_id=?"
        args = (boiler_id,)
    sql += " ORDER BY i.id DESC LIMIT ?"
    return store.fetchall(conn, sql, args + (limit,))


def latest_inspection(conn, boiler_id: int) -> dict | None:
    return store.fetchone(
        conn,
        "SELECT * FROM o2_inspections WHERE boiler_id=? ORDER BY id DESC LIMIT 1",
        (boiler_id,),
    )


def latest_valid_proof(conn, boiler_id: int) -> dict | None:
    """返回当前有效的探头连通证明；无 / 最新结论未通 / 读数越界均返回 None。"""
    last = latest_inspection(conn, boiler_id)
    if not last or not int(last["connected"]):
        return None
    o2 = last.get("o2_pct")
    if o2 is None:
        return None
    try:
        validate_o2(float(o2))
    except PolicyError:
        return None
    if not last.get("proof_token"):
        return None
    return last


def set_probe_link(
    conn,
    *,
    linked: bool,
    last_o2_pct: float | None,
    probe_code: str = DEFAULT_PROBE_CODE,
    actor: str,
) -> dict:
    """通讯桩翻牌（模拟探头链路上下线）。

    注意：这只改 ``linked`` 通讯位，不产生联检连通证明，
    因此不能解锁配风正式主行 —— 这是「假连通」的专门卡口。
    """
    probe = get_probe_by_code(conn, probe_code)
    if not probe:
        raise LookupError(f"氧探头不存在: {probe_code}")
    now = _now()
    o2 = last_o2_pct
    if o2 is not None:
        o2 = float(o2)
        if not (O2_MIN <= o2 <= O2_MAX):
            raise PolicyError(f"氧含量 {o2}% 超出探头物理域，拒绝写入桩读数")
    conn.execute(
        "UPDATE o2_probes SET linked=?, last_o2_pct=?, updated_at=? WHERE id=?",
        (1 if linked else 0, o2, now, probe["id"]),
    )
    store.write_journal(
        conn,
        actor,
        "o2.probe_link",
        f"o2_probe:{probe['id']}",
        {"probe_code": probe_code, "linked": linked, "last_o2_pct": o2},
    )
    conn.commit()
    return get_probe(conn, probe["id"])


def record_inspection(
    conn,
    *,
    inspect_code: str,
    boiler_id: int,
    connected: bool,
    o2_pct: float | None = None,
    load_pct: float | None = None,
    sticker: str = "PB-F06",
    note: str = "",
    actor: str,
) -> dict:
    """登记一次氧探联检（巡检贴条闭环），签发或撤销连通证明。"""
    boiler = boiler_room.get_boiler(conn, boiler_id)
    if not boiler:
        raise LookupError(f"锅炉不存在: {boiler_id}")
    probe = probe_for_boiler(conn, boiler_id)
    if not probe:
        raise LookupError(f"锅炉 {boiler['boiler_code']} 未登记烟气氧探头")
    if store.fetchone(conn, "SELECT id FROM o2_inspections WHERE inspect_code=?", (inspect_code,)):
        raise PolicyError(f"联检单号已存在: {inspect_code}")

    proof_token = ""
    o2_value = None
    load_value = None
    if connected:
        if o2_pct is None:
            raise PolicyError("联检结论为氧探头连通时，必须录入烟气氧含量回执")
        o2_value = validate_o2(float(o2_pct))
        if load_pct is not None:
            load_value = float(load_pct)
            if not (0.0 <= load_value <= 100.0):
                raise PolicyError(f"负荷 {load_value}% 越界（0~100）")
        proof_token = secrets.token_hex(8)

    now = _now()
    cur = conn.execute(
        """INSERT INTO o2_inspections(
             inspect_code, boiler_id, probe_id, connected, o2_pct, load_pct,
             proof_token, sticker, inspector, note, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            inspect_code,
            boiler_id,
            probe["id"],
            1 if connected else 0,
            o2_value,
            load_value,
            proof_token,
            sticker,
            actor,
            note,
            now,
        ),
    )
    inspect_id = cur.lastrowid

    if connected:
        conn.execute(
            """UPDATE o2_probes SET linked=1, online=1, last_o2_pct=?,
                   proof_token=?, proven_at=?, updated_at=? WHERE id=?""",
            (o2_value, proof_token, now, now, probe["id"]),
        )
    else:
        # 最新联检判未通：通讯位与在线证明一并撤除，旧证明不得继续支撑正式配风
        conn.execute(
            """UPDATE o2_probes SET linked=0, online=0, proof_token='',
                   updated_at=? WHERE id=?""",
            (now, probe["id"]),
        )

    store.write_journal(
        conn,
        actor,
        "o2.joint_inspect",
        f"o2_inspection:{inspect_id}",
        {
            "inspect_code": inspect_code,
            "boiler_code": boiler["boiler_code"],
            "connected": connected,
            "o2_pct": o2_value,
            "proof_token": proof_token,
            "sticker": sticker,
        },
    )
    conn.commit()
    row = store.fetchone(
        conn,
        """SELECT i.*, b.boiler_code, p.probe_code
           FROM o2_inspections i
           JOIN boiler_units b ON b.id=i.boiler_id
           JOIN o2_probes p ON p.id=i.probe_id
           WHERE i.id=?""",
        (inspect_id,),
    )
    return row


def probe_board(conn) -> dict:
    """联检页数据：探头 + 最新证明 + 近期联检。"""
    return {
        "probes": list_probes(conn),
        "inspections": list_inspections(conn, limit=60),
        "latest_proof_by_boiler": {
            str(b["id"]): latest_valid_proof(conn, b["id"]) for b in boiler_room.list_boilers(conn)
        },
    }
