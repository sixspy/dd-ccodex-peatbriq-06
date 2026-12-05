# peatbriq · 泥炭压砖燃料台

**所属领域**：其它垂类  
**子方向**：泥炭·压砖结批与热值检定发运

贯通湿基采掘登记 → 晾晒含水采集 → 压砖机次结批 → 热值检定出证 → 垛码入库 → 发运扣垛吨。

## 技术栈

- FastAPI + SQLite（环境变量 `PEATBRIQ_DB`，默认 `data/peatbriq.db`）
- Vue 3 CDN（顶栏导航）+ 静态多页 + 原生 JS 表单，泥炭褐/苔藓绿英雄区
- Docker 单服务，宿主机端口 **13440**

## 演示账号

| 工号 | 口令 | 角色 |
| --- | --- | --- |
| `briquer` | `peat-demo` | 压砖工（可写） |
| `viewer` | `peat-demo` | 只读巡察 |

## 一键起（交付）

```bash
cd projects/30-peatbriq
docker compose up -d --build
```

浏览器打开 http://localhost:13440/login.html

## 本机开发 / 测试

```bash
cd projects/30-peatbriq
pip install -r requirements.txt
uvicorn app:app --reload --port 13440
pytest -q
python scripts/loc_count.py
```

## 业务不变量

1. 采掘塘未核清湿吨 → 禁止挂晾晒架次  
2. 晾晒架未收杆 → 禁止接入压砖机次  
3. 机次未结批 → 禁止出具**正式**热值证（影子证可试算）  
4. 无合格正式热值证 → 禁止垛入库与发运扣吨  
5. 外置氧弹热量计 / 含水快测仪默认为空桩，须联机或手工录入并留痕

## peatbriq-06 · 锅炉房巡检：氧探头未通禁顶替燃烧配风

**主链路**：巡检贴条 PB-F06 → 氧探联检连通证明（`o2_inspections.proof_token` + 有效 O2 回执）
→ 手填配风收进 `air_pending` 待校缓冲 → 「氧探配风锁」争用段 → 世代 CAS 原子覆盖 `air_main`（generation +1）。

**架构择一：乙（待校缓冲 + 回执原子覆盖 + 世代）**。手填写口在代码路径上不接触正式主行；
只有最近一次联检结论为连通且 O2 读数合法时，`air_setting.apply_receipt` 才在
`backend/o2_lock.py` 的固定锁名 `氧探配风锁` 段内做带 `generation=?` 条件的 UPDATE。
未通 / 无证明 → 400 且主行不动；并发双调 → 恰好一次 `applied`，余者 `lost_lock` / `rejected_stale`。

三类假象各自有测试分账：假连通（只翻 `o2_probes.linked` 无联检证明）、
假可调（`air_adjustable` 只由服务端证明推导，燃烧页门控渲染）、
假燃烧曲线（未登记 / 影子 / 未检定曲线与越界 O2 读数拒绝驱动）。

- 服务：`backend/boiler_room.py`（锅炉台账）、`backend/o2_joint.py`（氧探联检/连通证明）、
  `backend/air_setting.py`（配风设定/缓冲/世代 CAS/看板）、`backend/o2_lock.py`（氧探配风锁争用段）、
  `backend/combustion_curve.py`（燃烧曲线与 O2 修正）。
- 页面：`frontend/inspect.html`（联检页）、`frontend/combustion.html`（燃烧页）、
  `frontend/boiler.html`（锅炉页），总览 `index.html` 与登录 `login.html` 已挂接新链路与导航。
- 接口：`GET /api/boiler/board`、`/api/combustion/board`、`/api/air/board`；
  `GET/PATCH /api/o2/state`、`/api/o2/probe`；`GET/POST /api/o2/inspections`；
  `GET /api/air/main|pending`、`POST /api/air/manual|apply`；
  `GET /api/combustion/curves`、`POST /api/combustion/recommend`；`GET /api/o2/lock`。
- 回归（先红后绿）：`tests/pb_f06_o2_air.py`（主链路落库）、
  `tests/pb_f06_mirage_air.py`（三类假象）、`tests/pb_f06_race_o2.py`（锁/世代争用 + 脚本复跑）。
- 争用复跑脚本：`python scripts/race_pb_f06_o2.py`（亦有无扩展名入口 `scripts/race_pb_f06_o2`），
  12 轮双调 + 锁单赢家 + CAS 单命中，违例退出码 1，通过打印 `RACE PB-F06 O2: PASS`。

```bash
pytest -q
python scripts/race_pb_f06_o2.py
```

## 后端模块（≥5）

`cut_flow` `dry_flow` `press_batch_flow` `calorific_flow` `stack_flow` `ship_flow`  
`calorimeter_stub` `moisture_stub` · `store` `identity` `mutex` `policy` · `peat_rules` `domain_ref`

## 前端视图（≥3）

总览、湿基采掘、晾晒含水、机次结批、热值检定、垛码入库、发运扣垛、外置空桩（8 页）