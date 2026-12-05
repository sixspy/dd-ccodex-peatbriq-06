"""peatbriq-06 / pb_f06 · 主链路：烟气氧探头未通禁顶替燃烧配风。

架构择一落地为 **乙（待校缓冲 + 回执原子覆盖 + 世代）**：

- 手填配风只写 ``air_pending`` 待校缓冲，任何情况下都不直接改 ``air_main`` 正式主行；
- 氧探联检给出「连通证明」（最近一次 connected=1 的联检回执）后，
  在「氧探配风锁」争用段内对正式主行做带世代 CAS 的原子覆盖，generation 单调 +1；
- 探头未通 / 无有效连通证明时，正式主行保持旧值。

本文件钉死主链路的落库正确性（夹具：探头未通却手填配风 —— 甲：未通仍改正式配风）。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

BOILER_ID = 1
BOILER_CODE = "BLR-01"
LOCK_NAME = "氧探配风锁"


def _board(client, auth):
    r = client.get("/api/combustion/board", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["boilers"][0]


def _main(client, auth, boiler_id=BOILER_ID):
    r = client.get("/api/air/main", headers=auth, params={"boiler_id": boiler_id})
    assert r.status_code == 200, r.text
    rows = r.json()
    return next(m for m in rows if m["boiler_id"] == boiler_id)


def test_board_seeds_baseline_formal_row_with_generation(client, auth):
    board = _board(client, auth)
    assert board["boiler"]["boiler_code"] == BOILER_CODE
    # 事故起点：氧探无连通证明，正式配风是台账基线旧值（世代 1）
    assert board["probe_connected"] is False
    assert board["air_adjustable"] is False
    main = board["main"]
    assert main["generation"] == 1
    assert main["source"] == "台账基线"
    assert float(main["damper_pct"]) == pytest.approx(62.0)
    assert board["pending"] is None


def test_manual_air_when_probe_down_only_enters_pending_buffer(client, auth):
    """夹具「甲：未通仍改正式配风」的反转：未通手填不得抬正式主行。"""
    before = _main(client, auth)
    r = client.post(
        "/api/air/manual",
        headers=auth,
        json={"boiler_id": BOILER_ID, "damper_pct": 88.0, "note": "巡检贴条后手填"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["buffered"] is True
    assert body["applied"] is False
    assert body["pending"]["status"] == "待校"
    assert float(body["pending"]["damper_pct"]) == pytest.approx(88.0)
    assert body["pending"]["manual_by"] == "briquer"

    after = _main(client, auth)
    # 正式点一个字节都不许动：旧值 + 旧世代
    assert after["generation"] == before["generation"] == 1
    assert float(after["damper_pct"]) == pytest.approx(62.0)
    assert after["source"] == "台账基线"

    board = _board(client, auth)
    assert board["pending"]["status"] == "待校"
    assert float(board["main"]["damper_pct"]) == pytest.approx(62.0)
    assert board["air_adjustable"] is False


def test_repeated_manual_fills_upsert_buffer_but_never_main(client, auth):
    for val in (70.0, 74.5, 81.25):
        r = client.post(
            "/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": val}
        )
        assert r.status_code == 200, r.text
    pending = client.get("/api/air/pending", headers=auth, params={"boiler_id": BOILER_ID}).json()
    rows = [p for p in pending if p["boiler_id"] == BOILER_ID]
    assert len(rows) == 1  # 每炉一条待校缓冲，最新手填覆盖缓冲
    assert float(rows[0]["damper_pct"]) == pytest.approx(81.25)
    main = _main(client, auth)
    assert main["generation"] == 1
    assert float(main["damper_pct"]) == pytest.approx(62.0)


def test_manual_air_validates_range(client, auth):
    bad = client.post(
        "/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": 130.0}
    )
    assert bad.status_code == 400
    assert "风门" in bad.json()["detail"] or "配风" in bad.json()["detail"]
    missing = client.post(
        "/api/air/manual", headers=auth, json={"boiler_id": 9999, "damper_pct": 50.0}
    )
    assert missing.status_code == 404


def test_apply_without_proof_is_refused_and_main_untouched(client, auth):
    client.post("/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": 90.0})
    r = client.post("/api/air/apply", headers=auth, json={"boiler_id": BOILER_ID})
    assert r.status_code == 400
    assert "氧探头" in r.json()["detail"] or "连通证明" in r.json()["detail"]
    main = _main(client, auth)
    assert main["generation"] == 1
    assert float(main["damper_pct"]) == pytest.approx(62.0)


def test_disconnected_joint_inspection_keeps_main_old(client, auth):
    client.post("/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": 86.0})
    r = client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-F06-STICK",
            "boiler_id": BOILER_ID,
            "connected": False,
            "sticker": "PB-F06",
            "note": "锅炉房巡检贴条：烟气氧探头未通",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["connected"] == 0
    assert r.json()["air_apply"] is None
    board = _board(client, auth)
    assert board["probe_connected"] is False
    assert board["proof"] is None
    main = _main(client, auth)
    assert main["generation"] == 1
    assert float(main["damper_pct"]) == pytest.approx(62.0)
    assert board["pending"]["status"] == "待校"


def test_connected_receipt_atomically_overwrites_main_with_generation(client, auth):
    """联检给出连通证明 + 回执后：待校手填原子覆盖正式主行，世代 +1 并写证明令牌。"""
    m = client.post(
        "/api/air/manual",
        headers=auth,
        json={"boiler_id": BOILER_ID, "damper_pct": 88.0, "note": "夜班手填待校"},
    )
    assert m.status_code == 200, m.text

    insp = client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-F06-LINK",
            "boiler_id": BOILER_ID,
            "connected": True,
            "o2_pct": 3.1,
            "load_pct": 80,
            "sticker": "PB-F06",
            "note": "氧探头复联，回执正常",
        },
    )
    assert insp.status_code == 200, insp.text
    data = insp.json()
    assert data["connected"] == 1
    proof_token = data["proof_token"]
    assert proof_token  # 连通证明令牌
    apply = data["air_apply"]
    assert apply["outcome"] == "applied", apply
    assert apply["generation"] == 2
    assert float(apply["main"]["damper_pct"]) == pytest.approx(88.0)

    main = _main(client, auth)
    assert main["generation"] == 2
    assert float(main["damper_pct"]) == pytest.approx(88.0)
    assert main["proof_token"] == proof_token
    assert main["target_o2_pct"] == pytest.approx(3.1)
    assert "氧探" in main["source"]

    board = _board(client, auth)
    assert board["probe_connected"] is True
    assert board["air_adjustable"] is True
    assert board["proof"]["proof_token"] == proof_token
    assert board["pending"]["status"] == "已回执覆盖"
    assert board["pending"]["resolved_generation"] == 2


def test_connected_receipt_without_manual_uses_formal_curve(client, auth):
    """无待校手填时，连通回执驱动正式燃烧曲线落主行（曲线必须是检定正式曲线）。"""
    r = client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-F06-CURVE",
            "boiler_id": BOILER_ID,
            "connected": True,
            "o2_pct": 3.6,
            "load_pct": 80,
        },
    )
    assert r.status_code == 200, r.text
    apply = r.json()["air_apply"]
    assert apply["outcome"] == "applied", apply
    assert apply["generation"] == 2
    # CURVE-BLR01-V3 在 load=80 / O2 目标 3.6 处的基准风门为 68%，偏差修正为 0
    assert float(apply["main"]["damper_pct"]) == pytest.approx(68.0, abs=0.01)
    assert "曲线" in apply["main"]["source"]


def test_journal_and_lock_traces_record_the_chain(client, auth):
    client.post("/api/air/manual", headers=auth, json={"boiler_id": BOILER_ID, "damper_pct": 77.0})
    client.post(
        "/api/o2/inspections",
        headers=auth,
        json={
            "inspect_code": "IJ-F06-AUDIT",
            "boiler_id": BOILER_ID,
            "connected": True,
            "o2_pct": 3.4,
            "load_pct": 80,
        },
    )
    journal = client.get("/api/journal", headers=auth, params={"limit": 200}).json()
    verbs = {j["verb"]: j for j in journal}
    assert "air.manual_buffer" in verbs
    assert "air.main_apply" in verbs
    apply_payload = json.loads(verbs["air.main_apply"]["payload"])
    assert apply_payload["generation"] == 2
    assert apply_payload["lock"] == LOCK_NAME

    mutex = client.get("/api/mutex", headers=auth).json()
    f06_traces = [t for t in mutex["traces"] if t["lock_name"] == LOCK_NAME]
    assert any(t["outcome"] == "won" and t["actor"] == "briquer" for t in f06_traces)


def test_viewer_readonly_cannot_buffer_manual_air(client):
    r = client.post("/api/login", json={"login_name": "viewer", "password": "peat-demo"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    bad = client.post(
        "/api/air/manual", headers=h, json={"boiler_id": BOILER_ID, "damper_pct": 50.0}
    )
    assert bad.status_code == 401


def test_all_five_required_pages_are_served(client, auth):
    for page in ("login.html", "index.html", "inspect.html", "combustion.html", "boiler.html"):
        r = client.get(f"/{page}")
        assert r.status_code == 200, page
        assert "text/html" in r.headers.get("content-type", "")
    # 新页已挂进顶栏导航
    shell = (ROOT / "frontend" / "assets" / "vue-shell.js").read_text(encoding="utf-8")
    for href in ("/inspect.html", "/combustion.html", "/boiler.html"):
        assert href in shell
