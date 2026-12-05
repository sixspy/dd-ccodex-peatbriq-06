/** 泥炭压砖燃料台 · 页内逻辑 */
(function () {
  const PAGE = document.body.dataset.page || "home";
  const main = document.getElementById("main");
  const flashEl = document.getElementById("flash");

  function flash(msg, kind) {
    if (!flashEl) return;
    flashEl.className = "flash " + (kind || "");
    flashEl.textContent = msg;
    flashEl.hidden = !msg;
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  function badge(ok, a, b) {
    // 两种调用约定都支持：badge(cond, text) 单文案；badge(cond, okText, warnText) 双文案。
    const text = ok ? a : (b !== undefined && b !== null && b !== "" ? b : a);
    return `<span class="badge ${ok ? "ok" : "warn"}">${esc(text)}</span>`;
  }

  function fmtTime(s) {
    return s ? esc(String(s).replace("T", " ").slice(0, 19)) : "—";
  }

  function tableFrom(rows, cols) {
    if (!rows || !rows.length) return "<p class='muted'>暂无记录</p>";
    let h = "<table class='data'><thead><tr>";
    cols.forEach((c) => {
      h += `<th>${c.label}</th>`;
    });
    h += "</tr></thead><tbody>";
    rows.forEach((row) => {
      h += "<tr>";
      cols.forEach((c) => {
        const v = c.fmt ? c.fmt(row) : row[c.key];
        h += `<td>${v ?? ""}</td>`;
      });
      h += "</tr>";
    });
    h += "</tbody></table>";
    return h;
  }

  async function renderHome() {
    const [dash, meta] = await Promise.all([API.get("/api/dashboard"), API.get("/api/meta")]);
    const chain = (meta.trace_chain || [])
      .map((s) => `<span>${s}</span>`)
      .join("");
    const br = dash.boiler_room;
    const primary = br && br.boilers
      ? br.boilers.find((b) => b.boiler.id === 1) || br.boilers[0]
      : null;
    const bm = primary && primary.main ? primary.main : {};
    const bp = primary ? primary.pending : null;
    const f06Card = primary ? `
      <div class="card">
        <h2>锅炉房巡检 · 氧探配风主链路（peatbriq-06）</h2>
        <div class="chain">
          <span>巡检贴条 PB-F06</span><span>氧探联检连通证明</span>
          <span>手填收待校缓冲</span><span>氧探配风锁</span><span>世代CAS原子覆盖</span>
        </div>
        <div class="grid">
          <div class="card">
            <h2>烟气氧探头</h2>
            <p>${primary.probe_connected
              ? badge(true, "有效连通证明", "")
              : badge(false, "未通 · 禁顶替", "")}</p>
            <span class="muted">${primary.proof ? `回执 O2 ${primary.proof.o2_pct}% · ${esc(primary.proof.inspect_code)}` : "最近联检无连通证明；通讯位翻牌不算通"}</span>
          </div>
          <div class="card">
            <h2>正式配风主行</h2>
            <div class="stat">${bm.damper_pct ?? "—"}%</div>
            <span class="muted">${bm.air_flow_nm3h ?? "—"} Nm³/h · 世代 <span class="gen-chip ${bm.generation > 1 ? "live" : ""}">G${bm.generation ?? "—"}</span> · ${esc(bm.source || "台账")}</span>
          </div>
          <div class="card">
            <h2>待校缓冲</h2>
            <div class="stat">${bp ? bp.damper_pct + "%" : "无"}</div>
            <span class="muted">${bp ? `${esc(bp.status)} · ${esc(bp.manual_by)} 手填` : "未通手填只进缓冲，不抬主行"}</span>
          </div>
          <div class="card">
            <h2>氧探配风锁</h2>
            <p>${br.lock && br.lock.holder ? badge(true, `持锁 ${br.lock.holder.holder}`, "") : badge(false, "空闲", "")}</p>
            <span class="muted">争用段单列；痕迹 ${(br.lock && br.lock.traces || []).length} 条 · 双调不得双成</span>
          </div>
        </div>
        <p class="muted" style="margin-top:.6rem">
          不变量：烟气氧探头未通，禁止手填配风顶替燃烧配风正式主行。
          前往 <a href="/inspect.html">联检页</a> 登记连通证明 ·
          <a href="/combustion.html">燃烧页</a> 填配风/看正式点 ·
          <a href="/boiler.html">锅炉页</a> 台账与世代流水。
        </p>
      </div>` : "";
    main.innerHTML = `
      <div class="card"><h2>主链路追溯</h2><div class="chain">${chain}</div>
      <p class="muted">${meta.blurb || ""}</p></div>
      ${f06Card}
      <div class="grid">
        <div class="card"><h2>湿基采掘</h2><div class="stat">${dash.cut.wet_tons_total}</div>
          <span class="muted">累计湿吨 · 已清塘 ${dash.cut.cleared_count}/${dash.cut.pit_count}</span></div>
        <div class="card"><h2>晾晒架次</h2><div class="stat">${dash.dry.open_racks}</div>
          <span class="muted">进行中 / 共 ${dash.dry.rack_total} 架</span></div>
        <div class="card"><h2>压砖机次</h2><div class="stat">${dash.press.batched_count}</div>
          <span class="muted">已结批</span></div>
        <div class="card"><h2>垛场余吨</h2><div class="stat">${dash.stack.remain_tons_total}</div>
          <span class="muted">垛位 ${dash.stack.stack_count}</span></div>
        <div class="card"><h2>累计发运</h2><div class="stat">${dash.ship.shipped_tons}</div>
          <span class="muted">扣垛吨</span></div>
        <div class="card"><h2>外置仪器</h2>
          <p>热量计：<span class="badge ${dash.calorimeter.linked ? "ok" : "warn"}">${dash.calorimeter.linked ? "已联" : "空桩"}</span></p>
          <p>含水仪：<span class="badge ${dash.moisture_meter.linked ? "ok" : "warn"}">${dash.moisture_meter.linked ? "已联" : "空桩"}</span></p>
        </div>
      </div>
      <div class="card handbook"><h2>作业手册</h2><ul>
        ${(meta.handbook || []).map((b) => `<li><strong>${b.title}</strong> — ${b.body}</li>`).join("")}
      </ul></div>`;
  }

  async function renderCut() {
    const pits = await API.get("/api/pits");
    const ledgers = await API.get("/api/ledgers");
    const zones = await API.get("/api/ref/zones");
    const zoneOpts = zones.map((z) => `<option value="${z.zone}">${z.zone}</option>`).join("");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>新建采掘塘</h2>
          <form class="inline" id="form-pit">
            <label>塘号<input name="pit_code" required /></label>
            <label>采区<select name="zone_name">${zoneOpts}</select></label>
            <label>预报湿吨<input name="wet_reserve_t" type="number" step="0.1" required /></label>
            <label>备注<input name="note" /></label>
            <button type="submit">登记塘</button>
          </form>
        </div>
        <div class="card">
          <h2>湿基采掘单</h2>
          <form class="inline" id="form-ledger">
            <label>单号<input name="ledger_code" required /></label>
            <label>塘<select name="pit_id">${pits.map((p) => `<option value="${p.id}">${p.pit_code}</option>`).join("")}</select></label>
            <label>湿吨<input name="wet_tons" type="number" step="0.1" required /></label>
            <label>品级<input name="fibre_grade" value="混合" /></label>
            <button type="submit">登记湿吨</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>采掘塘一览</h2>
        ${tableFrom(pits, [
          { key: "pit_code", label: "塘号" },
          { key: "zone_name", label: "采区" },
          { key: "wet_reserve_t", label: "余量预报" },
          {
            key: "cleared",
            label: "核清",
            fmt: (r) =>
              r.cleared
                ? "<span class='badge ok'>已清</span>"
                : "<span class='badge warn'>未清</span>",
          },
          { key: "operator", label: "工长" },
        ])}
        <p class="muted">未核清塘禁止挂晾晒架次。</p>
        <div id="pit-actions"></div>
      </div>
      <div class="card">
        <h2>采掘单</h2>
        ${tableFrom(ledgers, [
          { key: "ledger_code", label: "单号" },
          { key: "pit_code", label: "塘" },
          { key: "wet_tons", label: "湿吨" },
          { key: "fibre_grade", label: "纤维品级" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    const act = document.getElementById("pit-actions");
    pits
      .filter((p) => !p.cleared)
      .forEach((p) => {
        const b = el("button", "secondary", `核清 ${p.pit_code}`);
        b.type = "button";
        b.onclick = async () => {
          try {
            await API.post(`/api/pits/${p.id}/clear`, {});
            flash("已核清湿吨", "ok");
            renderCut();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        act.appendChild(b);
      });
    document.getElementById("form-pit").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/pits", Object.fromEntries(fd));
        flash("采掘塘已登记", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-ledger").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = Object.fromEntries(fd);
      body.pit_id = parseInt(body.pit_id, 10);
      body.wet_tons = parseFloat(body.wet_tons);
      try {
        await API.post("/api/ledgers", body);
        flash("采掘单已入账", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderDry() {
    const racks = await API.get("/api/racks");
    const ledgers = await API.get("/api/ledgers");
    const elig = ledgers.filter((l) => l.cleared && l.status !== "晾晒中");
    main.innerHTML = `
      <div class="card">
        <h2>开晾晒架次</h2>
        <form class="inline" id="form-rack">
          <label>架号<input name="rack_code" required /></label>
          <label>模式<select name="drying_mode">
            <option>露天条架</option><option>棚内翻晒</option><option>热风辅助</option>
          </select></label>
          <label>挂接采掘单<select name="ledger_id">${elig.map((l) => `<option value="${l.id}">${l.ledger_code}</option>`).join("")}</select></label>
          <label>备注<input name="note" /></label>
          <button type="submit">开架</button>
        </form>
      </div>
      <div class="card">
        <h2>含水采集</h2>
        <form class="inline" id="form-moist">
          <label>架次<select name="rack_id">${racks.filter((r) => !r.closed).map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>手工含水%<input name="moisture_pct" type="number" step="0.1" /></label>
          <label><input name="use_stub" type="checkbox" /> 用快测仪空桩</label>
          <button type="submit">记含水</button>
        </form>
      </div>
      <div class="card">
        <h2>晾晒架一览</h2>
        ${tableFrom(racks, [
          { key: "rack_code", label: "架号" },
          { key: "drying_mode", label: "模式" },
          { key: "target_moisture", label: "目标%" },
          {
            key: "closed",
            label: "收杆",
            fmt: (r) => (r.closed ? `已收 ${r.avg_moisture?.toFixed?.(1) ?? r.avg_moisture}%` : "进行中"),
          },
        ])}
        <div id="rack-close"></div>
      </div>`;
    const rc = document.getElementById("rack-close");
    racks
      .filter((r) => !r.closed)
      .forEach((r) => {
        const b = el("button", "", `收杆 ${r.rack_code}`);
        b.onclick = async () => {
          try {
            await API.post(`/api/racks/${r.id}/close`, {});
            flash("架次已收杆", "ok");
            renderDry();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        rc.appendChild(b);
      });
    document.getElementById("form-rack").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const lid = parseInt(fd.get("ledger_id"), 10);
      try {
        await API.post("/api/racks", {
          rack_code: fd.get("rack_code"),
          drying_mode: fd.get("drying_mode"),
          ledger_ids: [lid],
          note: fd.get("note") || "",
        });
        flash("晾晒架已开启", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-moist").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dry-readings", {
          rack_id: parseInt(fd.get("rack_id"), 10),
          moisture_pct: fd.get("moisture_pct") ? parseFloat(fd.get("moisture_pct")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("含水已采集", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderPress() {
    const machines = await API.get("/api/machines");
    const racks = (await API.get("/api/racks")).filter((r) => r.closed);
    const shifts = await API.get("/api/shifts");
    main.innerHTML = `
      <div class="card">
        <h2>开压砖机次</h2>
        <form class="inline" id="form-shift">
          <label>机次号<input name="shift_code" required /></label>
          <label>机台<select name="machine_id">${machines.map((m) => `<option value="${m.id}">${m.machine_code}</option>`).join("")}</select></label>
          <label>晾晒架<select name="rack_id">${racks.map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>计划砖数<input name="brick_plan" type="number" value="300" /></label>
          <button type="submit">开机次</button>
        </form>
      </div>
      <div class="card">
        <h2>结批</h2>
        <p class="muted">须先录入实际砖数，再点结批。未结批禁止正式热值证。</p>
        <div id="shift-ops"></div>
      </div>
      <div class="card">
        <h2>机次列表</h2>
        ${tableFrom(shifts, [
          { key: "shift_code", label: "机次" },
          { key: "machine_code", label: "机台" },
          { key: "brick_count", label: "砖数" },
          { key: "feed_tons", label: "投料干吨" },
          {
            key: "batched",
            label: "结批",
            fmt: (r) => (r.batched ? `<span class="badge ok">${r.batch_token}</span>` : "进行中"),
          },
        ])}
      </div>`;
    const ops = document.getElementById("shift-ops");
    shifts
      .filter((s) => !s.batched)
      .forEach((s) => {
        const wrap = el("div", "inline");
        const inp = el("input");
        inp.type = "number";
        inp.value = s.brick_count || s.brick_plan || 100;
        const b1 = el("button", "", "记砖数");
        b1.onclick = async () => {
          try {
            await API.patch(`/api/shifts/${s.id}/bricks`, { brick_count: parseInt(inp.value, 10) });
            flash("砖数已更新", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        const b2 = el("button", "secondary", "结批");
        b2.onclick = async () => {
          try {
            await API.post(`/api/shifts/${s.id}/batch`, {});
            flash("机次已结批", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        wrap.append(`机次 ${s.shift_code} `, inp, b1, b2);
        ops.appendChild(wrap);
      });
    document.getElementById("form-shift").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/shifts", {
          shift_code: fd.get("shift_code"),
          machine_id: parseInt(fd.get("machine_id"), 10),
          rack_ids: [parseInt(fd.get("rack_id"), 10)],
          brick_plan: parseInt(fd.get("brick_plan"), 10) || 0,
          note: "",
        });
        flash("机次已开启", "ok");
        renderPress();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderCalorific() {
    const shifts = await API.get("/api/shifts");
    const certs = await API.get("/api/certs");
    const open = shifts.filter((s) => s.batched || true);
    main.innerHTML = `
      <div class="card">
        <h2>热值采样</h2>
        <form class="inline" id="form-sample">
          <label>机次<select name="shift_id">${open.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label>绑水%<input name="moisture_pct" type="number" step="0.1" value="22" required /></label>
          <label>手工 MJ/kg<input name="mj_per_kg" type="number" step="0.01" /></label>
          <label><input name="use_stub" type="checkbox" checked /> 热量计空桩</label>
          <button type="submit">记样</button>
        </form>
      </div>
      <div class="card">
        <h2>出热值证</h2>
        <form class="inline" id="form-cert">
          <label>证号<input name="cert_code" required /></label>
          <label>机次<select name="shift_id">${shifts.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label><input name="as_shadow" type="checkbox" /> 影子证</label>
          <button type="submit">出证</button>
        </form>
        <p class="muted">正式证须机次已结批。影子证不能垛入库或发运。</p>
      </div>
      <div class="card">
        <h2>热值证列表</h2>
        ${tableFrom(certs, [
          { key: "cert_code", label: "证号" },
          { key: "shift_code", label: "机次" },
          { key: "grade", label: "档位" },
          { key: "mj_per_kg", label: "MJ/kg" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-sample").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/cal-samples", {
          shift_id: parseInt(fd.get("shift_id"), 10),
          moisture_pct: parseFloat(fd.get("moisture_pct")),
          mj_per_kg: fd.get("mj_per_kg") ? parseFloat(fd.get("mj_per_kg")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("热值样已记", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-cert").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/certs", {
          cert_code: fd.get("cert_code"),
          shift_id: parseInt(fd.get("shift_id"), 10),
          as_shadow: fd.get("as_shadow") === "on",
        });
        flash("热值证已出", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStack() {
    const stacks = await API.get("/api/stacks");
    const certs = (await API.get("/api/certs")).filter((c) => !c.is_shadow && c.status === "正式");
    const intakes = await API.get("/api/intakes");
    main.innerHTML = `
      <div class="card">
        <h2>垛码入库</h2>
        <form class="inline" id="form-intake">
          <label>入库单<input name="intake_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code}</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_in" type="number" step="0.1" required /></label>
          <button type="submit">入库</button>
        </form>
      </div>
      <div class="card">
        <h2>垛位</h2>
        ${tableFrom(stacks, [
          { key: "stack_code", label: "垛码" },
          { key: "yard_slot", label: "场位" },
          { key: "remain_tons", label: "余吨" },
          { key: "cap_tons", label: "容量" },
          { key: "status", label: "状态" },
        ])}
      </div>
      <div class="card">
        <h2>入库记录</h2>
        ${tableFrom(intakes, [
          { key: "intake_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "cert_code", label: "热值证" },
          { key: "tons_in", label: "吨" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-intake").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/intakes", {
          intake_code: fd.get("intake_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_in: parseFloat(fd.get("tons_in")),
          as_shadow: false,
        });
        flash("已垛入库", "ok");
        renderStack();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderShip() {
    const stacks = (await API.get("/api/stacks")).filter((s) => s.remain_tons > 0);
    const certs = (await API.get("/api/certs")).filter(
      (c) => !c.is_shadow && c.status === "正式" && (c.grade === "优燃" || c.grade === "合格")
    );
    const rows = await API.get("/api/dispatches");
    const berths = await API.get("/api/ref/berths");
    main.innerHTML = `
      <div class="card">
        <h2>发运扣垛</h2>
        <form class="inline" id="form-ship">
          <label>发运单<input name="dispatch_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code} (${s.remain_tons}t)</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_out" type="number" step="0.1" required /></label>
          <label>泊位<select name="berth">${berths.map((b) => `<option>${b.berth}</option>`).join("")}</select></label>
          <button type="submit">扣垛发运</button>
        </form>
        <p class="muted">无合格正式热值证禁止扣吨。</p>
      </div>
      <div class="card">
        <h2>发运记录</h2>
        ${tableFrom(rows, [
          { key: "dispatch_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "tons_out", label: "吨" },
          { key: "berth", label: "泊位" },
          { key: "grade", label: "证档" },
        ])}
      </div>`;
    document.getElementById("form-ship").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dispatches", {
          dispatch_code: fd.get("dispatch_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_out: parseFloat(fd.get("tons_out")),
          berth: fd.get("berth"),
        });
        flash("发运已记账", "ok");
        renderShip();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStubs() {
    const cal = await API.get("/api/stubs/calorimeter");
    const moist = await API.get("/api/stubs/moisture");
    const mutex = await API.get("/api/mutex");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>氧弹热量计空桩</h2>
          <p>联机：${cal.linked ? "是" : "否"} · 最近 ${cal.last_mj_kg ?? "—"} MJ/kg</p>
          <form class="inline" id="form-cal">
            <label><input name="linked" type="checkbox" ${cal.linked ? "checked" : ""}/> 联机</label>
            <label>MJ/kg<input name="last_mj_kg" type="number" step="0.01" value="${cal.last_mj_kg ?? 19}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
        <div class="card">
          <h2>含水快测仪空桩</h2>
          <p>联机：${moist.linked ? "是" : "否"} · 最近 ${moist.last_pct ?? "—"} %</p>
          <form class="inline" id="form-mst">
            <label><input name="linked" type="checkbox" ${moist.linked ? "checked" : ""}/> 联机</label>
            <label>含水%<input name="last_pct" type="number" step="0.1" value="${moist.last_pct ?? 25}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>互斥痕迹</h2>
        ${tableFrom(mutex.traces || [], [
          { key: "lock_name", label: "锁" },
          { key: "actor", label: "工号" },
          { key: "outcome", label: "结果" },
          { key: "created_at", label: "时间" },
        ])}
      </div>`;
    document.getElementById("form-cal").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/calorimeter", {
        linked: fd.get("linked") === "on",
        last_mj_kg: parseFloat(fd.get("last_mj_kg")),
      });
      flash("热量计桩已更新", "ok");
      renderStubs();
    };
    document.getElementById("form-mst").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/moisture", {
        linked: fd.get("linked") === "on",
        last_pct: parseFloat(fd.get("last_pct")),
      });
      flash("含水仪桩已更新", "ok");
      renderStubs();
    };
  }

  // ---------- peatbriq-06 · 锅炉 / 联检 / 燃烧 ----------
  const APPLY_OUTCOME_BADGE = {
    applied: ["ok", "已原子覆盖"],
    lost_lock: ["warn", "锁落败"],
    rejected_stale: ["warn", "世代过期"],
    already_resolved: ["warn", "缓冲已核销"],
    empty: ["", "无待覆盖"],
  };

  function applyOutcomeBadge(outcome) {
    const [cls, text] = APPLY_OUTCOME_BADGE[outcome] || ["warn", outcome];
    return cls ? `<span class="badge ${cls}">${esc(text)}</span>` : esc(text);
  }

  async function renderBoiler() {
    const board = await API.get("/api/boiler/board");
    const rows = board.boilers || [];
    const proven = rows.filter((r) => r.probe_connected).length;
    const pendingCount = rows.filter((r) => r.pending && r.pending.status === "待校").length;
    const maxGen = Math.max(0, ...rows.map((r) => (r.main ? r.main.generation : 0)));
    const allLogs = rows
      .flatMap((r) => (r.apply_log || []).map((l) => ({ ...l, boiler_code: r.boiler.boiler_code })))
      .sort((a, b) => b.id - a.id)
      .slice(0, 30);
    main.innerHTML = `
      <div class="grid">
        <div class="card"><h2>锅炉台账</h2><div class="stat">${rows.length}</div>
          <span class="muted">台锅炉 · 工号与库卷沿用现网</span></div>
        <div class="card"><h2>氧探有效证明</h2><div class="stat">${proven}/${rows.length}</div>
          <span class="muted">最近联检结论为连通且回执有效</span></div>
        <div class="card"><h2>待校缓冲</h2><div class="stat">${pendingCount}</div>
          <span class="muted">条手填尚未回执覆盖</span></div>
        <div class="card"><h2>最高配风世代</h2><div class="stat">G${maxGen}</div>
          <span class="muted">正式主行单调世代</span></div>
      </div>
      <div class="card">
        <h2>锅炉与配风正式点</h2>
        ${tableFrom(rows, [
          { key: "boiler", label: "锅炉", fmt: (r) => `${esc(r.boiler.boiler_code)} ${esc(r.boiler.name)}` },
          { key: "bst", label: "状态", fmt: (r) => badge(r.boiler.status === "运行", r.boiler.status, r.boiler.status) },
          { key: "fuel", label: "燃料", fmt: (r) => esc(r.boiler.fuel) },
          { key: "rated", label: "额定风量", fmt: (r) => `${r.boiler.rated_air_nm3h} Nm³/h` },
          { key: "probe", label: "氧探", fmt: (r) => (r.probe_connected ? badge(true, "已通证明", "") : badge(false, "未通", "")) },
          {
            key: "main", label: "正式配风",
            fmt: (r) => (r.main
              ? `${r.main.damper_pct}% / ${r.main.air_flow_nm3h} Nm³/h
                 <span class="gen-chip ${r.main.generation > 1 ? "live" : ""}">G${r.main.generation}</span>`
              : "—"),
          },
          { key: "pending", label: "待校", fmt: (r) => (r.pending ? `${r.pending.damper_pct}% · ${esc(r.pending.status)}` : "无") },
          {
            key: "curve", label: "燃烧曲线",
            fmt: (r) => (r.curve
              ? `${esc(r.curve.curve_code)} ${esc(r.curve.status)}/${r.curve.verified ? "检定" : "未检定"}`
              : `<span class="badge warn">无正式曲线</span>`),
          },
        ])}
        <p class="muted" style="margin-top:.6rem">
          <a href="/inspect.html">去联检页登记氧探连通证明</a> ·
          <a href="/combustion.html">去燃烧页填配风 / 看正式点</a>
        </p>
      </div>
      <div class="card">
        <h2>配风世代覆盖流水（氧探配风锁争用段）</h2>
        ${tableFrom(allLogs, [
          { key: "created_at", label: "时间", fmt: (r) => fmtTime(r.created_at) },
          { key: "boiler_code", label: "锅炉" },
          { key: "generation", label: "世代" },
          { key: "outcome", label: "结果", fmt: (r) => applyOutcomeBadge(r.outcome) },
          { key: "actor", label: "工号" },
          { key: "detail", label: "明细", fmt: (r) => esc(r.detail || "") },
        ])}
      </div>`;
  }

  async function renderInspect() {
    const [state, lock] = await Promise.all([API.get("/api/o2/state"), API.get("/api/o2/lock")]);
    const codeDefault = "IJ-F06-" + new Date().toISOString().slice(11, 19).replace(/:/g, "");
    main.innerHTML = `
      <div class="card">
        <h2>巡检联检登记（贴条 PB-F06）</h2>
        <p class="subhead">登记氧探头联检结论与 O2 回执：结论「连通」时签发连通证明并联动配风回执覆盖；结论「未通」时撤销证明，正式配风主行保持旧值。</p>
        <form class="inline" id="form-inspection">
          <label>贴条编号<input name="sticker" value="PB-F06" required /></label>
          <label>联检单号<input name="inspect_code" value="${codeDefault}" required /></label>
          <label>锅炉<select name="boiler_id">
            ${(state.probes || []).map((p) => `<option value="${p.boiler_id}">${esc(p.boiler_code)} ${esc(p.boiler_name || "")}</option>`).join("")}
          </select></label>
          <label>联检结论<select name="connected">
            <option value="0">未通（探头未通 · 贴条）</option>
            <option value="1">连通（有 O2 回执证明）</option>
          </select></label>
          <label>烟气 O2 %<input name="o2_pct" type="number" step="0.1" placeholder="连通必填，如 3.2" /></label>
          <label>负荷 %<input name="load_pct" type="number" step="1" value="80" /></label>
          <label>备注<input name="note" placeholder="巡检情况" /></label>
          <button type="submit">提交联检</button>
        </form>
      </div>
      <div class="card">
        <h2>氧探头通讯桩（模拟链路 · 非连通证明）</h2>
        ${tableFrom(state.probes || [], [
          { key: "probe_code", label: "探头" },
          { key: "boiler_code", label: "锅炉" },
          { key: "linked", label: "通讯位", fmt: (r) => (r.linked ? badge(true, "linked=1", "") : badge(false, "linked=0", "")) },
          { key: "online", label: "联检证明", fmt: (r) => (r.online ? badge(true, "已证明", "") : badge(false, "无证明", "")) },
          { key: "last_o2_pct", label: "最近 O2" },
          { key: "proof_token", label: "证明令牌", fmt: (r) => esc((r.proof_token || "").slice(0, 12) || "—") },
        ])}
        <div id="probe-link-forms" class="grid" style="margin-top:.75rem"></div>
        <p class="muted">只翻通讯位 = 假连通：看板仍判「无有效连通证明」，配风正式点不可被手填抬起。</p>
      </div>
      <div class="card">
        <h2>联检记录与连通证明</h2>
        ${tableFrom(state.inspections || [], [
          { key: "created_at", label: "时间", fmt: (r) => fmtTime(r.created_at) },
          { key: "inspect_code", label: "联检单号" },
          { key: "boiler_code", label: "锅炉" },
          { key: "sticker", label: "贴条" },
          { key: "connected", label: "结论", fmt: (r) => (r.connected ? badge(true, "连通", "") : badge(false, "未通", "")) },
          { key: "o2_pct", label: "O2%" },
          { key: "inspector", label: "工号" },
          { key: "proof_token", label: "证明令牌", fmt: (r) => esc((r.proof_token || "—").slice(0, 16)) },
          { key: "note", label: "备注", fmt: (r) => esc(r.note || "") },
        ])}
      </div>
      <div class="card">
        <h2>「${esc(lock.lock_name)}」争用痕迹</h2>
        ${tableFrom(lock.traces || [], [
          { key: "created_at", label: "时间", fmt: (r) => fmtTime(r.created_at) },
          { key: "actor", label: "工号" },
          { key: "outcome", label: "结果", fmt: (r) => (r.outcome === "won" ? badge(true, "won", "") : badge(false, "lost", "")) },
        ])}
        <p class="muted">当前持锁：${lock.holder ? `${esc(lock.holder.holder)}（世代 ${lock.holder.generation}）` : "空闲"}；全量痕迹见 <a href="/stubs.html">外置空桩页</a> 与 <code>/api/mutex</code>。</p>
      </div>`;

    const form = document.getElementById("form-inspection");
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(form);
      const connected = fd.get("connected") === "1";
      try {
        const res = await API.post("/api/o2/inspections", {
          sticker: fd.get("sticker") || "PB-F06",
          inspect_code: fd.get("inspect_code"),
          boiler_id: parseInt(fd.get("boiler_id"), 10),
          connected,
          o2_pct: fd.get("o2_pct") ? parseFloat(fd.get("o2_pct")) : null,
          load_pct: fd.get("load_pct") ? parseFloat(fd.get("load_pct")) : null,
          note: fd.get("note") || "",
        });
        const ap = res.air_apply;
        if (connected && ap) {
          flash(`联检已登记并签发连通证明；配风回执覆盖：${ap.outcome}`
            + `${ap.generation ? `（世代 G${ap.generation}，风门 ${ap.main ? ap.main.damper_pct : "?"}%）` : ""}`,
            ap.outcome === "applied" ? "ok" : "err");
        } else {
          flash("联检已登记：结论未通，配风正式主行保持旧值；手填仅入待校缓冲。", "ok");
        }
        renderInspect();
      } catch (e) {
        flash(e.message, "err");
      }
    };

    const wrap = document.getElementById("probe-link-forms");
    (state.probes || []).forEach((p) => {
      const f = el("form", "card");
      f.style.boxShadow = "none";
      f.dataset.probeLink = p.probe_code;
      f.innerHTML = `
        <h2 style="font-size:.95rem">${esc(p.probe_code)} 通讯桩</h2>
        <div class="inline">
          <label>探头编码<input name="probe_code" value="${esc(p.probe_code)}" readonly /></label>
          <label><input type="checkbox" name="linked" ${p.linked ? "checked" : ""} /> 通讯位联机</label>
          <label>桩 O2%<input name="last_o2_pct" type="number" step="0.1" value="${p.last_o2_pct ?? ""}" /></label>
          <button type="submit" class="secondary">翻牌通讯桩</button>
        </div>`;
      f.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(f);
        try {
          await API.patch("/api/o2/probe", {
            probe_code: fd.get("probe_code"),
            linked: fd.get("linked") === "on",
            last_o2_pct: fd.get("last_o2_pct") ? parseFloat(fd.get("last_o2_pct")) : null,
          });
          flash("通讯桩已翻牌；若无联检连通证明，配风仍不可正式覆盖（防假连通）。", "ok");
          renderInspect();
        } catch (e) {
          flash(e.message, "err");
        }
      };
      wrap.appendChild(f);
    });
  }

  function combustionBoilerCard(b) {
    const bid = b.boiler.id;
    const probe = b.probe || {};
    const main = b.main || {};
    const pending = b.pending;
    const curve = b.curve;
    const proof = b.proof;
    return `
      <div class="card" data-boiler-card="${bid}">
        <h2>${esc(b.boiler.boiler_code)} · ${esc(b.boiler.name)}
          ${badge(b.boiler.status === "运行", b.boiler.status, b.boiler.status)}
          ${b.probe_connected ? badge(true, "氧探连通证明有效", "") : badge(false, "氧探未通·禁顶替", "")}
        </h2>
        <div class="grid">
          <div>
            <h3>正式配风主行（落库正式点）</h3>
            <dl class="kv">
              <dt>风门开度</dt><dd>${main.damper_pct ?? "—"}%</dd>
              <dt>配风量</dt><dd>${main.air_flow_nm3h ?? "—"} Nm³/h</dd>
              <dt>世代</dt><dd><span class="gen-chip ${main.generation > 1 ? "live" : ""}">G${main.generation}</span></dd>
              <dt>落账来源</dt><dd>${esc(main.source || "—")}</dd>
              <dt>依据 O2</dt><dd>${main.target_o2_pct ?? "—"}%</dd>
              <dt>覆盖工号/时间</dt><dd>${esc(main.applied_by || "台账")} · ${fmtTime(main.applied_at || main.updated_at)}</dd>
              <dt>证明令牌</dt><dd><code>${esc((main.proof_token || "").slice(0, 12) || "—")}</code></dd>
            </dl>
          </div>
          <div>
            <h3>氧探头状态（识破假连通）</h3>
            <dl class="kv">
              <dt>探头</dt><dd>${esc(probe.probe_code || "—")}</dd>
              <dt>通讯位 linked</dt><dd>${probe.linked ? badge(true, "linked=1", "") : badge(false, "linked=0", "")}
                <span class="muted">${probe.linked ? "仅通讯桩，非连通证明" : ""}</span></dd>
              <dt>最新联检证明</dt><dd>${proof
                ? `${badge(true, `连通 O2 ${proof.o2_pct}%`, "")} ${esc(proof.inspect_code)} · ${esc(proof.inspector)}`
                : badge(false, "无有效连通证明", "")}</dd>
              <dt>证明时间</dt><dd>${proof ? fmtTime(proof.created_at) : "—"}</dd>
            </dl>
          </div>
          <div>
            <h3>待校缓冲（手填落点）</h3>
            ${pending ? `<dl class="kv">
                <dt>手填风门</dt><dd>${pending.damper_pct}%（${pending.air_flow_nm3h ?? "自动折算"} Nm³/h）</dd>
                <dt>状态</dt><dd>${pending.status === "已回执覆盖"
                  ? badge(true, `已回执覆盖 G${pending.resolved_generation}`, "")
                  : badge(false, "待校 · 未抬主行", "")}</dd>
                <dt>手填工号/时间</dt><dd>${esc(pending.manual_by)} · ${fmtTime(pending.submitted_at)}</dd>
                ${pending.note ? `<dt>备注</dt><dd>${esc(pending.note)}</dd>` : ""}
              </dl>`
              : `<p class="muted">暂无待校手填。探头未通时提交的手填只落这里，不进正式主行。</p>`}
          </div>
        </div>
        <div class="grid">
          <div class="card" style="box-shadow:none;border-style:dashed">
            <h3>手填配风 → 待校缓冲</h3>
            <form class="inline" data-air-manual="${bid}">
              <label>风门%<input name="damper_pct" type="number" step="0.1" min="0" max="100" required placeholder="如 88" /></label>
              <label>风量 Nm³/h<input name="air_flow_nm3h" type="number" step="1" min="0" placeholder="留空按额定折算" /></label>
              <label>备注<input name="note" placeholder="巡检贴条说明" /></label>
              <button type="submit">收入待校缓冲</button>
              <button type="button" class="secondary" data-air-apply="${bid}">回执覆盖主行</button>
            </form>
            <p class="muted">未通时提交只写缓冲、正式主行不变；联检页登记连通回执后自动覆盖，也可用「回执覆盖」在氧探配风锁段内原子落库。</p>
          </div>
          <div class="card" style="box-shadow:none;border-style:dashed">
            <h3>燃烧曲线（识破假曲线）</h3>
            ${curve ? `
              <p>${badge(curve.verified === 1 && curve.status === "正式", `${curve.curve_code} V${curve.version}`, "非检定正式曲线")}
                <span class="muted">${esc(curve.name)}</span></p>
              ${tableFrom(curve.points || [], [
                { key: "load_pct", label: "负荷%" },
                { key: "target_o2_pct", label: "目标O2%" },
                { key: "damper_pct", label: "风门%" },
                { key: "air_flow_nm3h", label: "风量" },
              ])}
              <form class="inline" data-curve-recommend="${bid}">
                <label>实测 O2%<input name="o2_pct" type="number" step="0.1" value="${proof && proof.o2_pct ? proof.o2_pct : 3.6}" required /></label>
                <label>负荷%<input name="load_pct" type="number" step="1" value="${proof && proof.load_pct ? proof.load_pct : 80}" /></label>
                <button type="submit">曲线试算</button>
              </form>
              <div id="curve-rec-${bid}" class="muted" style="margin-top:.5rem"></div>`
              : `<p class="badge warn">无经检定正式曲线，禁止曲线驱动配风</p>`}
          </div>
        </div>
        <h3>世代覆盖流水</h3>
        ${tableFrom(b.apply_log || [], [
          { key: "created_at", label: "时间", fmt: (r) => fmtTime(r.created_at) },
          { key: "generation", label: "世代" },
          { key: "outcome", label: "结果", fmt: (r) => applyOutcomeBadge(r.outcome) },
          { key: "actor", label: "工号" },
          { key: "detail", label: "明细", fmt: (r) => esc(r.detail || "") },
        ])}
      </div>`;
  }

  function wireCombustion() {
    main.querySelectorAll("form[data-air-manual]").forEach((form) => {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const bid = parseInt(form.dataset.airManual, 10);
        const fd = new FormData(form);
        const flow = fd.get("air_flow_nm3h");
        try {
          const res = await API.post("/api/air/manual", {
            boiler_id: bid,
            damper_pct: parseFloat(fd.get("damper_pct")),
            air_flow_nm3h: flow ? parseFloat(flow) : null,
            note: fd.get("note") || "",
          });
          flash(`已收入待校缓冲（正式主行保持 G${res.main.generation} / ${res.main.damper_pct}%，未被手填抬起）`, "ok");
          renderCombustion();
        } catch (e) {
          flash(e.message, "err");
        }
      };
    });
    main.querySelectorAll("button[data-air-apply]").forEach((btn) => {
      btn.onclick = async () => {
        const bid = parseInt(btn.dataset.airApply, 10);
        try {
          const res = await API.post("/api/air/apply", { boiler_id: bid });
          flash(`回执覆盖结果：${res.outcome}${res.generation ? `（世代 G${res.generation}）` : ""}`,
            res.outcome === "applied" ? "ok" : "");
          renderCombustion();
        } catch (e) {
          flash(e.message, "err");
        }
      };
    });
    main.querySelectorAll("form[data-curve-recommend]").forEach((form) => {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const bid = parseInt(form.dataset.curveRecommend, 10);
        const fd = new FormData(form);
        const out = document.getElementById(`curve-rec-${bid}`);
        try {
          const rec = await API.post("/api/combustion/recommend", {
            boiler_id: bid,
            o2_pct: parseFloat(fd.get("o2_pct")),
            load_pct: parseFloat(fd.get("load_pct") || "80"),
          });
          if (out) {
            out.innerHTML = `推荐风门 <strong>${rec.damper_pct}%</strong> · 风量 ${rec.air_flow_nm3h} Nm³/h · `
              + `曲线 ${esc(rec.curve_code)}（基准风门 ${rec.base_damper_pct}%，O2 修正 ${rec.o2_trim_pct}）`;
          }
        } catch (e) {
          if (out) out.textContent = "曲线拒算：" + e.message;
          flash(e.message, "err");
        }
      };
    });
  }

  async function renderCombustion() {
    const board = await API.get("/api/combustion/board");
    const gate = document.getElementById("air-gate");
    const primary = board.boilers.find((b) => b.boiler.id === 1) || board.boilers[0];
    if (gate && primary) {
      gate.hidden = false;
      if (primary.air_adjustable) {
        gate.className = "gate-banner gate-ok";
        gate.textContent = `氧探连通证明有效：正式配风仅在回执后经「${board.lock_name}」与世代 CAS 原子覆盖（BLR-01 当前世代 G${primary.main.generation}）。`;
      } else {
        gate.className = "gate-banner gate-warn";
        gate.textContent = board.gate.rule;
      }
    }
    main.innerHTML = `
      <div class="card">
        <h2>燃烧配风正式点（架构乙：待校缓冲 + 回执原子覆盖 + 世代）</h2>
        <p class="subhead">手填配风一律先进待校缓冲；氧探联检给出有效连通证明后，才在「${esc(board.lock_name)}」争用段内覆盖正式主行。探头未通时，正式点恒为旧值。</p>
      </div>
      ${(board.boilers || []).map(combustionBoilerCard).join("")}`;
    wireCombustion();
  }

  function bindNav() {
    /* 顶栏由 vue-shell.js 托管 */
  }

  const routes = {
    home: renderHome,
    boiler: renderBoiler,
    inspect: renderInspect,
    combustion: renderCombustion,
    cut: renderCut,
    dry: renderDry,
    press: renderPress,
    calorific: renderCalorific,
    stack: renderStack,
    ship: renderShip,
    stubs: renderStubs,
  };

  async function boot() {
    if (PAGE !== "login") API.requireAuth();
    bindNav();
    const fn = routes[PAGE];
    if (fn && main) {
      try {
        await fn();
      } catch (e) {
        flash(e.message, "err");
      }
    }
  }

  if (PAGE === "login") {
    const form = document.getElementById("login-form");
    if (form) {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          const res = await API.login(fd.get("login_name"), fd.get("password"));
          localStorage.setItem("peatbriq_token", res.token);
          localStorage.setItem("peatbriq_user", JSON.stringify(res.user));
          window.location.href = "/index.html";
        } catch (e) {
          flash(e.message, "err");
        }
      };
    }
  } else {
    boot();
  }
})();