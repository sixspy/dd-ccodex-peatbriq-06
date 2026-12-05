"""peatbriq-06 / pb_f06 · 假象分红：假连通、假可调、假燃烧曲线三条各自有账。

夹具「探头未通却手填配风」之 **乙：燃烧页把未通刷成可调**（mirage）。

三类假象必须分别被识破，不许互相顶替：

1. 假连通：只翻通讯桩 ``linked=1`` 而无联检连通证明，不等于氧探头通；
2. 假可调：燃烧页/看板的 ``air_adjustable`` 只许由有效连通证明推导，
   未通时前端不得把正式配风刷成可写可调；
3. 假燃烧曲线：未登记 / 影子 / 未检定 / 越界读数的曲线与 O2 读数，
   禁止驱动正式配风覆盖。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOILER_ID = 1


def _boiler_row(client, auth):
    r = client.get("/api/combustion/board", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["boilers"][0]


def test_fake_connectivity_link_toggle_without_proof_is_not_connected(client, auth):
    # 通讯桩被翻成「联机」——这正是贴条事故里的假连通
    r = client.patch(
        "/api/o2/probe", headers=auth, json={"linked": True, "last_o2_pct": 4.0}
    )
    assert r.status_code == 200, r.text
    probe = r.json()
    assert probe["linked"] == 1

    row = _boiler_row(client, auth)
    assert row["probe"]["linked"] == 1          # 通讯位确实亮了
    assert row["probe_connected"] is False       # 但没有联检连通证明
    assert row["proof"] is None
    assert row["air_adjustable"] is False        # 正式配风仍不可由探头闭环调整

    # 假连通下强推回执覆盖必须被拦
    apply = client.post("/api/air/apply", headers=auth, json={"boiler_id": BOILER_ID})
    assert apply.status_code == 400
    assert "连通证明" in apply.json()["detail"] or "氧探头" in apply.json()["detail"]

    # 手填依旧只能进缓冲，主行不动
    m = client.post(
        "/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": 71.0}
    )
    assert m.status_code == 200
    assert m.json()["applied"] is False
    main = client.get("/api/air/main", headers=auth, params={"boiler_id": BOILER_ID}).json()
    main = next(x for x in main if x["boiler_id"] == BOILER_ID)
    assert main["generation"] == 1
    assert float(main["damper_pct"]) == pytest.approx(62.0)


def test_disconnected_inspection_verdict_overrides_stale_link_bit(client, auth):
    """先有过一次连通回执，最新联检判未通 → 当下状态以最新联检为准（不得刷成可调）。"""
    ok = client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-MIRAGE-OLD",
            "boiler_id": BOILER_ID,
            "connected": True,
            "o2_pct": 3.2,
            "load_pct": 80,
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["air_apply"]["outcome"] == "applied"

    bad = client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-MIRAGE-DOWN",
            "boiler_id": BOILER_ID,
            "connected": False,
            "sticker": "PB-F06",
            "note": "复检发现探头掉线贴条",
        },
    )
    assert bad.status_code == 200, bad.text
    row = _boiler_row(client, auth)
    assert row["probe_connected"] is False
    assert row["air_adjustable"] is False
    # 最新证明结论为未通，强推覆盖被拒
    apply = client.post("/api/air/apply", headers=auth, json={"boiler_id": BOILER_ID})
    assert apply.status_code == 400


def test_combustion_page_contract_never_reports_adjustable_when_down(client, auth):
    r = client.get("/api/combustion/board", headers=auth)
    assert r.status_code == 200, r.text
    board = r.json()
    row = board["boilers"][0]
    # 看板契约：可调位是服务端按证明推导的布尔，不是前端乐观态
    assert row["air_adjustable"] is False
    assert board["gate"]["requires_proof"] is True
    assert "未通" in board["gate"]["rule"] or "连通证明" in board["gate"]["rule"]

    html = client.get("/combustion.html")
    assert html.status_code == 200
    text = html.text
    assert 'data-page="combustion"' in text
    # 页面必须带服务端门控挂载点与未通缓冲文案锚点
    assert "data-air-gate" in text or "air-gate" in text

    app_js = (ROOT / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "renderCombustion" in app_js
    assert "air_adjustable" in app_js
    assert "待校缓冲" in app_js
    # 前端只允许把 air_adjustable 作为正式可调的判据，不得用 probe.linked 单独放行
    assert "probe_connected" in app_js


def test_inspect_and_boiler_pages_carry_truthful_gate_copy(client, auth):
    insp = client.get("/inspect.html")
    assert insp.status_code == 200
    assert 'data-page="inspect"' in insp.text
    assert "连通证明" in insp.text or "联检" in insp.text

    boiler = client.get("/boiler.html")
    assert boiler.status_code == 200
    assert 'data-page="boiler"' in boiler.text

    index = client.get("/index.html")
    assert index.status_code == 200
    assert 'data-page="home"' in index.text


def test_fake_unregistered_curve_is_rejected_at_service_and_http(client, auth):
    import app as app_mod
    from backend import combustion_curve

    conn = app_mod.db()
    with pytest.raises(LookupError):
        combustion_curve.recommend_air(
            conn, BOILER_ID, o2_pct=3.4, load_pct=80, curve_code="CURVE-MIRAGE-NOPE"
        )

    r = client.post(
        "/api/combustion/recommend",
        headers=auth,
        json={"boiler_id": BOILER_ID, "o2_pct": 3.4, "load_pct": 80,
              "curve_code": "CURVE-MIRAGE-NOPE"},
    )
    assert r.status_code == 404


def test_shadow_and_unverified_curves_cannot_drive_formal_air(client, auth):
    import app as app_mod
    from backend import combustion_curve
    from backend.policy import PolicyError

    conn = app_mod.db()
    now = datetime.now(timezone.utc).isoformat()
    points = json.dumps([{"load_pct": 80, "target_o2_pct": 3.5, "damper_pct": 66,
                          "air_flow_nm3h": 3960}], ensure_ascii=False)
    conn.execute(
        """INSERT INTO combustion_curves(curve_code, boiler_id, name, version, status,
               verified, points_json, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("CURVE-FAKE-UNVERIFIED", BOILER_ID, "假检定曲线", 9, "正式", 0, points, now),
    )
    conn.execute(
        """INSERT INTO combustion_curves(curve_code, boiler_id, name, version, status,
               verified, points_json, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("CURVE-SHADOW", BOILER_ID, "影子试算曲线", 1, "影子", 1, points, now),
    )
    conn.commit()

    with pytest.raises(PolicyError):
        combustion_curve.recommend_air(
            conn, BOILER_ID, o2_pct=3.5, load_pct=80, curve_code="CURVE-FAKE-UNVERIFIED"
        )
    with pytest.raises(PolicyError):
        combustion_curve.recommend_air(
            conn, BOILER_ID, o2_pct=3.5, load_pct=80, curve_code="CURVE-SHADOW"
        )

    for code in ("CURVE-FAKE-UNVERIFIED", "CURVE-SHADOW"):
        r = client.post(
            "/api/combustion/recommend",
            headers=auth,
            json={"boiler_id": BOILER_ID, "o2_pct": 3.5, "load_pct": 80, "curve_code": code},
        )
        assert r.status_code == 400
        assert "曲线" in r.json()["detail"]


def test_fake_o2_reading_out_of_domain_is_rejected(client, auth):
    import app as app_mod
    from backend import combustion_curve
    from backend.policy import PolicyError

    conn = app_mod.db()
    for bad_o2 in (99.0, -1.0, 25.0):
        with pytest.raises(PolicyError):
            combustion_curve.recommend_air(conn, BOILER_ID, o2_pct=bad_o2, load_pct=80)

    r = client.post(
        "/api/combustion/recommend",
        headers=auth,
        json={"boiler_id": BOILER_ID, "o2_pct": 99.0, "load_pct": 80},
    )
    assert r.status_code == 400


def test_formal_curve_recommendation_is_deterministic_and_verified(client, auth):
    r = client.post(
        "/api/combustion/recommend",
        headers=auth,
        json={"boiler_id": BOILER_ID, "o2_pct": 3.6, "load_pct": 80},
    )
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["curve_code"] == "CURVE-BLR01-V3"
    assert rec["verified"] == 1
    assert rec["status"] == "正式"
    assert float(rec["base_damper_pct"]) == pytest.approx(68.0)
    assert float(rec["damper_pct"]) == pytest.approx(68.0, abs=0.01)
    assert 0.0 <= float(rec["damper_pct"]) <= 100.0

    curves = client.get("/api/combustion/curves", headers=auth).json()
    formal = [c for c in curves if c["curve_code"] == "CURVE-BLR01-V3"][0]
    assert isinstance(formal["points"], list) and len(formal["points"]) >= 3
