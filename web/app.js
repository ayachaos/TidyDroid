(() => {
  let report = null;
  let selections = {}; // id -> "keep" | "backup_and_delete" | "delete"
  let activeFilter = "ALL";
  let searchQuery = "";
  let pollTimer = null;
  let vizMode = "apps"; // "apps" | "dirs"
  let currentDirPath = "/sdcard";
  let currentDirEntries = [];
  let aiProviders = [];
  let cliCatalog = [];
  let aiConfig = {};
  let aiPollTimer = null;

  const $ = (id) => document.getElementById(id);

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let val = bytes;
    for (const u of units) {
      if (val < 1024 || u === "TB") return u === "B" ? `${val} B` : `${val.toFixed(2)} ${u}`;
      val /= 1024;
    }
    return `${val.toFixed(2)} TB`;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function init() {
    bindEvents();
    const env = await loadHomeEnv();
    await loadHomeDevices();
    // Always land on the clean Home View unless a specific report was explicitly passed on CLI startup
    if (env && env.has_active_report && window.location.hash === "#report") {
      await showReportView();
    } else {
      showHomeView();
    }
  }

  function showHomeView() {
    $("homeView").classList.remove("hidden");
    $("reportView").classList.add("hidden");
    $("stickyFooter").classList.add("hidden");
    loadHomeEnv();
    loadHomeDevices();
  }

  async function showReportView() {
    $("homeView").classList.add("hidden");
    $("reportView").classList.remove("hidden");
    $("stickyFooter").classList.remove("hidden");
    await loadReportData();
    await loadDeviceList();
  }

  async function loadHomeEnv() {
    try {
      const res = await fetch("/api/env");
      const env = await res.json();
      const ips = env.local_ips || [];
      $("envIpBadge").textContent = ips.length ? `电脑局域网 IP：${ips[0]}` : "未检测到局域网 IP";
      $("envAdbBadge").textContent = env.adb_ready ? "ADB 已就绪" : "未找到 ADB";
      $("envAdbBadge").className = `badge ${env.adb_ready ? "badge-l1" : "badge-l3"}`;

      aiProviders = env.ai_providers || [];
      cliCatalog = env.cli_catalog || [];
      aiConfig = env.ai_config || {};
      if ($("chkAutoAi")) {
        $("chkAutoAi").checked = aiConfig.ai_enabled !== false && aiProviders.length > 0;
      }
      if (aiConfig.ai_enabled === false) {
        $("envAiBadge").textContent = "纯本地无 AI 模式";
        $("envAiBadge").className = "badge badge-ghost";
      } else if (aiProviders.length) {
        $("envAiBadge").textContent = `AI 引擎就绪：${aiProviders.map((p) => p.id).join(" / ")}`;
        $("envAiBadge").className = "badge badge-l1";
      } else {
        $("envAiBadge").textContent = "未配置 AI（纯本地可用 · 点右侧向导接入）";
        $("envAiBadge").className = "badge badge-warn";
      }
      populateAiProviderSelect();
      renderAiSetupModalData();
      renderHistoryReports(env.history_reports || []);
      return env;
    } catch (_e) {
      return null;
    }
  }

  function renderAiSetupModalData() {
    if ($("cfgAiEnabled")) $("cfgAiEnabled").checked = aiConfig.ai_enabled !== false;
    if ($("cfgBaseUrl")) $("cfgBaseUrl").value = aiConfig.api_base_url || "";
    if ($("cfgModel")) $("cfgModel").value = aiConfig.api_model || "";
    if ($("cfgApiKey")) $("cfgApiKey").value = aiConfig.api_key_masked || "";

    const wrap = $("cliCatalogList");
    if (!wrap) return;
    wrap.innerHTML = (cliCatalog || [])
      .map((c) => {
        const badge = c.installed
          ? `<span class="badge badge-l1">已安装</span>`
          : `<span class="badge badge-warn">未安装</span>`;
        const hint = c.installed
          ? `<span class="muted">登录说明：${escapeHtml(c.login_hint)}</span>`
          : `<span class="muted">安装：<code>${escapeHtml(c.install_hint)}</code></span>`;
        const btn = c.installed
          ? `<button type="button" class="btn btn-ghost btn-xs" data-test-cli="${escapeHtml(c.id)}">测试登录态</button>`
          : "";
        return `
          <div class="cli-row">
            <div>
              <strong>${escapeHtml(c.name)}</strong> ${badge}<br/>
              ${hint}
            </div>
            <div>${btn}</div>
          </div>
        `;
      })
      .join("");
  }

  function showAiSetupFeedback(ok, msg) {
    const el = $("aiSetupFeedback");
    el.textContent = msg;
    el.className = `alert ${ok ? "alert-ok" : "alert-err"}`;
    el.classList.remove("hidden");
  }

  function renderAutopilotCard() {
    const card = $("autopilotCard");
    if (!card) return;
    const plan = report && report.autopilot_plan;
    if (!plan || !plan.total_actions || aiConfig.ai_enabled === false) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    $("autopilotStatsBadge").textContent = `建议清理 ${plan.total_actions} 项 · 预计释放 ${formatBytes(plan.estimated_bytes)}`;
    $("autopilotIntro").textContent =
      `AI 已为你制定安全托管方案：直接清理 ${plan.delete_count} 项、先备份再删 ${plan.backup_count} 项；` +
      `已自动避开并保护 ${plan.protected_count} 项主力应用/正在游玩的游戏及全部 L3 禁区。`;

    $("autopilotList").innerHTML = (plan.actions || [])
      .map((a) => {
        const actTag = a.action === "backup_and_delete"
          ? `<span class="badge badge-ai">先备份再删</span>`
          : `<span class="badge badge-l1">直接清理</span>`;
        return `
          <div class="autopilot-row">
            <div>
              ${actTag} <strong>${escapeHtml(a.title)}</strong>
              <div class="muted">${escapeHtml(a.reason)}</div>
            </div>
            <strong class="mono" style="white-space:nowrap;">${escapeHtml(a.size_human)}</strong>
          </div>
        `;
      })
      .join("");
  }

  function applyAutopilotSelections(openConfirmAfter = false) {
    const plan = report && report.autopilot_plan;
    if (!plan || !plan.actions || !plan.actions.length) return;
    for (const item of report.items || []) {
      selections[item.id] = "keep";
    }
    for (const act of plan.actions) {
      if (act.id in selections) {
        selections[act.id] = act.action;
      }
    }
    renderItems();
    updateFooter();
    if (openConfirmAfter) {
      $("btnExecute").click();
    } else {
      $("itemList").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function populateAiProviderSelect() {
    const sel = $("aiProviderSelect");
    if (!sel) return;
    const prev = sel.value || "auto";
    const opts = [`<option value="auto">自动选择 (${aiProviders[0] ? aiProviders[0].id : "无"})</option>`];
    for (const p of aiProviders) {
      opts.push(`<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`);
    }
    sel.innerHTML = opts.join("");
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }

  function pollAiDiagnosisStatus() {
    if (aiPollTimer) clearInterval(aiPollTimer);
    const banner = $("aiProgressBanner");
    aiPollTimer = setInterval(async () => {
      try {
        const res = await fetch("/api/ai-diagnose/status");
        const st = await res.json();
        if (st.phase === "running") {
          banner.textContent = `🤖 ${st.message || "AI 正在深度辨认未知包名与大目录..."}`;
          banner.className = "alert alert-info";
          banner.classList.remove("hidden");
          $("btnRunAiDiagnose").disabled = true;
        } else if (st.phase === "done") {
          clearInterval(aiPollTimer);
          aiPollTimer = null;
          $("btnRunAiDiagnose").disabled = false;
          banner.textContent = `✅ ${st.message || "AI 深度辨认已完成！"}`;
          banner.className = "alert alert-ok";
          banner.classList.remove("hidden");
          await loadReportData();
          setTimeout(() => banner.classList.add("hidden"), 4500);
        } else if (st.phase === "error") {
          clearInterval(aiPollTimer);
          aiPollTimer = null;
          $("btnRunAiDiagnose").disabled = false;
          banner.textContent = `⚠️ AI 自动辨认失败：${st.error}`;
          banner.className = "alert alert-err";
          banner.classList.remove("hidden");
        } else {
          clearInterval(aiPollTimer);
          aiPollTimer = null;
          $("btnRunAiDiagnose").disabled = false;
        }
      } catch (_e) {
        clearInterval(aiPollTimer);
        aiPollTimer = null;
      }
    }, 900);
  }

  async function triggerAiDiagnosis() {
    const provider = ($("aiProviderSelect") && $("aiProviderSelect").value) || "auto";
    const banner = $("aiProgressBanner");
    $("btnRunAiDiagnose").disabled = true;
    banner.textContent = "🤖 正在启动本地 AI 引擎深度辨认报告，请稍候（通常 10~30 秒）...";
    banner.className = "alert alert-info";
    banner.classList.remove("hidden");
    try {
      const res = await fetch("/api/ai-diagnose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        banner.textContent = `⚠️ ${data.error || data.message || "无法启动 AI 辨认"}`;
        banner.className = "alert alert-err";
        $("btnRunAiDiagnose").disabled = false;
        return;
      }
      pollAiDiagnosisStatus();
    } catch (err) {
      banner.textContent = `⚠️ 请求失败：${err.message}`;
      banner.className = "alert alert-err";
      $("btnRunAiDiagnose").disabled = false;
    }
  }

  function renderHistoryReports(list) {
    const wrap = $("historyReportList");
    if (!list.length) {
      wrap.innerHTML = `<div class="muted">暂无历史体检报告，连接设备扫描后会自动保存在这里。</div>`;
      return;
    }
    wrap.innerHTML = list
      .map((r) => {
        const icon = r.device_form === "tablet" ? "📟" : "📱";
        return `
          <div class="history-row">
            <div>
              <strong>${icon} ${escapeHtml(r.device_name)}</strong>
              <span class="muted" style="margin-left:8px;">扫描于 ${escapeHtml(r.generated_at)} · 剩余 ${escapeHtml(r.avail_human)} / ${escapeHtml(r.total_human)} (${r.use_percent}%)</span>
            </div>
            <button class="btn btn-ghost" data-open-report="${escapeHtml(r.file)}">查看历史报告</button>
          </div>
        `;
      })
      .join("");
  }

  async function loadHomeDevices() {
    const wrap = $("connectedDeviceList");
    try {
      const res = await fetch("/api/devices");
      const data = await res.json();
      const devices = data.devices || [];
      if (!devices.length) {
        wrap.innerHTML = `<div class="empty-box">当前暂未检测到已连接的手机或平板。<br/>请按下方 <b>2A (USB)</b> 或 <b>2B (Wi-Fi 无线调试)</b> 步骤连接设备。</div>`;
        return;
      }
      wrap.innerHTML = devices
        .map((d) => {
          const icon = d.device_form === "tablet" ? "📟" : "📱";
          const online = d.state === "device";
          const connTag = d.connection_type === "wifi" ? "Wi-Fi 无线" : "USB 有线";
          const statusBadge = online
            ? `<span class="badge badge-l1">在线</span>`
            : `<span class="badge badge-l3">${escapeHtml(d.state === "unauthorized" ? "请在设备点允许调试" : d.state)}</span>`;
          const btn = online
            ? `<button class="btn btn-primary" data-scan-serial="${escapeHtml(d.serial)}">开始 8 维度体检扫描</button>`
            : `<button class="btn btn-ghost" disabled>等待设备授权...</button>`;
          return `
            <div class="device-card">
              <div class="device-card-head">
                <span class="device-card-title">${icon} ${escapeHtml(d.display_name || d.serial)}</span>
                ${statusBadge}
              </div>
              <div class="device-card-meta">${connTag} · 序列号 <span class="mono">${escapeHtml(d.serial)}</span></div>
              <div>${btn}</div>
            </div>
          `;
        })
        .join("");
    } catch (err) {
      wrap.innerHTML = `<div class="empty-box">检测设备失败：${escapeHtml(err.message)}</div>`;
    }
  }

  function showWifiFeedback(ok, msg) {
    const el = $("wifiFeedback");
    el.textContent = msg;
    el.className = `alert ${ok ? "alert-ok" : "alert-err"}`;
    el.classList.remove("hidden");
  }

  async function triggerScanAndOpen(serial) {
    const banner = $("homeScanBanner");
    const autoAi = $("chkAutoAi") ? $("chkAutoAi").checked : true;
    const aiProvider = ($("aiProviderSelect") && $("aiProviderSelect").value) || "auto";
    banner.textContent = `⏳ 正在对设备 ${serial} 执行 8 维度只读存储体检，请保持设备亮屏不要断开连接（通常 15~45 秒）...`;
    banner.classList.remove("hidden");
    try {
      const res = await fetch("/api/rescan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ serial, auto_ai: autoAi, ai_provider: aiProvider }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        banner.textContent = `❌ 无法开始扫描：${data.error || data.message || "未知错误"}`;
        return;
      }
      const timer = setInterval(async () => {
        const stRes = await fetch("/api/rescan/status");
        const st = await stRes.json();
        if (st.phase === "done") {
          clearInterval(timer);
          banner.classList.add("hidden");
          await showReportView();
          if (autoAi && aiProviders.length) {
            pollAiDiagnosisStatus();
          }
        } else if (st.phase === "error") {
          clearInterval(timer);
          banner.textContent = `❌ 扫描失败：${st.error}`;
        }
      }, 600);
    } catch (err) {
      banner.textContent = `❌ 扫描请求失败：${err.message}`;
    }
  }

  async function loadReportData() {
    const res = await fetch("/api/report");
    report = await res.json();
    if (!report.loaded || report.error) {
      showHomeView();
      return;
    }

    selections = {};
    for (const item of report.items || []) {
      selections[item.id] = "keep";
    }
    searchQuery = "";
    if ($("searchInput")) $("searchInput").value = "";
    activeFilter = "ALL";
    document.querySelectorAll("#riskTabs .tab").forEach((t) => t.classList.toggle("active", t.dataset.filter === "ALL"));
    currentDirPath = "/sdcard";
    currentDirEntries = [];
    $("tmActionBar").classList.add("hidden");
    $("resultPanel").classList.add("hidden");
    $("jobSummary").classList.add("hidden");
    $("jobResultList").innerHTML = "";

    renderHeaderAndOverview();
    renderAutopilotCard();
    renderStackedBar();
    renderTreemap();
    renderItems();
    updateFooter();
  }

  async function loadDeviceList() {
    try {
      const res = await fetch("/api/devices");
      const data = await res.json();
      const sel = $("deviceSelect");
      const curSerial = (report && report.device && report.device.serial) || "";
      const devices = (data.devices || []).filter((d) => d && d.serial);
      if (!devices.length && curSerial) {
        devices.push(report.device);
      }
      sel.innerHTML = devices
        .map((d) => {
          const label = d.display_name || d.serial;
          const selected = d.serial === curSerial ? "selected" : "";
          return `<option value="${escapeHtml(d.serial)}" ${selected}>${escapeHtml(label)}</option>`;
        })
        .join("");
    } catch (_e) {
      // ignore
    }
  }

  // ---- Squarified Treemap Layout ----
  function squarifyLayout(nodes, x, y, w, h) {
    const valid = nodes.filter((n) => n.value > 0).sort((a, b) => b.value - a.value);
    const total = valid.reduce((s, n) => s + n.value, 0);
    if (!valid.length || total <= 0 || w <= 0 || h <= 0) return [];

    const scaled = valid.map((n) => ({ ...n, area: (n.value / total) * w * h }));
    const rects = [];

    function worst(row, sideLen) {
      if (!row.length || sideLen <= 0) return Infinity;
      const sum = row.reduce((s, r) => s + r.area, 0);
      const maxA = Math.max(...row.map((r) => r.area));
      const minA = Math.min(...row.map((r) => r.area));
      const s2 = sideLen * sideLen;
      return Math.max((s2 * maxA) / (sum * sum), (sum * sum) / (s2 * minA));
    }

    let rx = x, ry = y, rw = w, rh = h;
    let idx = 0;

    while (idx < scaled.length) {
      const horizontal = rw >= rh;
      const side = horizontal ? rh : rw;
      const row = [scaled[idx++]];

      while (idx < scaled.length) {
        const next = scaled[idx];
        if (worst([...row, next], side) <= worst(row, side)) {
          row.push(next);
          idx++;
        } else {
          break;
        }
      }

      const rowArea = row.reduce((s, r) => s + r.area, 0);
      const thickness = side > 0 ? rowArea / side : 0;
      let offset = 0;
      for (const item of row) {
        const len = thickness > 0 ? item.area / thickness : 0;
        if (horizontal) {
          rects.push({ ...item, x: rx, y: ry + offset, w: thickness, h: len });
        } else {
          rects.push({ ...item, x: rx + offset, y: ry, w: len, h: thickness });
        }
        offset += len;
      }

      if (horizontal) {
        rx += thickness;
        rw -= thickness;
      } else {
        ry += thickness;
        rh -= thickness;
      }
    }
    return rects;
  }

  const APP_PALETTE = [
    "#0f766e", "#0284c7", "#0d9488", "#2563eb", "#0891b2",
    "#059669", "#4f46e5", "#d97706", "#0369a1", "#e11d48",
    "#15803d", "#7c3aed", "#ea580c", "#475569",
  ];

  function renderStackedBar() {
    const ov = report.overview || {};
    const df = ov.df || {};
    const ds = ov.diskstats || {};
    const dataTotal = df.total_bytes || 1;
    const avail = df.avail_bytes || 0;
    const used = df.used_bytes || Math.max(0, dataTotal - avail);

    // Estimate nominal hardware storage (e.g. 128/256/512 GB) to show read-only system ROM partition separately
    const gb = dataTotal / (1024 ** 3);
    const nominalGb = [64, 128, 256, 512, 1024].find((t) => t >= gb) || Math.ceil(gb);
    const nominalBytes = nominalGb * (1024 ** 3);
    const sysPartitionBytes = Math.max(0, nominalBytes - dataTotal);

    const appBinBytes = ds.app_size_bytes || 0;
    const appDataBytes = (ds.app_data_size_bytes || 0) + (ds.app_cache_size_bytes || 0);
    const mediaBytes = (ds.photos_size_bytes || 0) + (ds.videos_size_bytes || 0) + (ds.audio_size_bytes || 0);

    // Normalize diskstats segments proportionally if they slightly exceed df.used_bytes due to overlap
    const rawSum = appBinBytes + appDataBytes + mediaBytes;
    const scale = rawSum > used && rawSum > 0 ? used / rawSum : 1;
    const segAppBin = Math.round(appBinBytes * scale);
    const segAppData = Math.round(appDataBytes * scale);
    const segMedia = Math.round(mediaBytes * scale);
    const segOther = Math.max(0, used - segAppBin - segAppData - segMedia);

    const segments = [
      { label: "系统只读分区 (ROM)", bytes: sysPartitionBytes, color: "#64748b" },
      { label: "应用本体", bytes: segAppBin, color: "#4f46e5" },
      { label: "应用数据与缓存", bytes: segAppData, color: "#2563eb" },
      { label: "照片 / 视频 / 音频", bytes: segMedia, color: "#059669" },
      { label: "其他文件", bytes: segOther, color: "#d97706" },
      { label: "剩余可用空间", bytes: avail, color: "#cbd5e1" },
    ];

    $("stackedBar").innerHTML = segments
      .filter((s) => s.bytes > 0)
      .map((s) => {
        const pct = ((s.bytes / nominalBytes) * 100).toFixed(1);
        return `<div class="stacked-seg" style="width:${pct}%;background:${s.color}" title="${s.label}：${formatBytes(s.bytes)} (${pct}%)"></div>`;
      })
      .join("");

    $("stackedLegend").innerHTML = segments
      .filter((s) => s.bytes > 0)
      .map((s) => {
        const pct = ((s.bytes / nominalBytes) * 100).toFixed(1);
        return `<span class="legend-item"><i class="legend-dot" style="background:${s.color}"></i>${s.label}：<b>${formatBytes(s.bytes)}</b> (${pct}%)</span>`;
      })
      .join("");
  }

  function renderBreadcrumbs() {
    const bar = $("breadcrumbBar");
    if (vizMode !== "dirs") {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    const parts = currentDirPath.split("/").filter(Boolean);
    let acc = "";
    const html = parts
      .map((seg, i) => {
        acc += "/" + seg;
        const target = acc;
        const sep = i > 0 ? `<span class="crumb-sep">/</span>` : "";
        return `${sep}<button class="crumb-btn" data-dir="${escapeHtml(target)}">${escapeHtml(seg)}</button>`;
      })
      .join("");
    bar.innerHTML = `<span class="muted">当前目录：</span>${html}`;
  }

  function showTreemapActionBar(entry) {
    const bar = $("tmActionBar");
    if (!entry || !entry.path) {
      bar.classList.add("hidden");
      return;
    }
    if (!entry.deletable) {
      bar.innerHTML = `<span>🛡️ <span class="mono">${escapeHtml(entry.path)}</span> (${escapeHtml(entry.size_human)}) 位于 L3 受保护目录，不可直接删除</span>`;
      bar.classList.remove("hidden");
      return;
    }
    bar.innerHTML = `
      <span>已选节点：<b class="mono">${escapeHtml(entry.path)}</b>（${escapeHtml(entry.size_human)}）</span>
      <div class="tm-action-btns">
        <button class="btn btn-primary" data-tm-act="backup_and_delete">加入队列：先备份再删</button>
        <button class="btn btn-danger" data-tm-act="delete">加入队列：直接删</button>
        <button class="btn btn-ghost" data-tm-act="close">关闭</button>
      </div>
    `;
    bar.classList.remove("hidden");
    bar.querySelectorAll("button[data-tm-act]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.tmAct;
        if (act === "close") {
          bar.classList.add("hidden");
          return;
        }
        addCustomItemToQueue(entry, act);
        bar.classList.add("hidden");
      });
    });
  }

  function addCustomItemToQueue(entry, action) {
    const existing = (report.items || []).find((i) => i.path === entry.path);
    if (existing) {
      selections[existing.id] = action;
    } else {
      const id = `tm_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      const newItem = {
        id,
        category: "treemap_selected",
        kind: "path",
        path: entry.path,
        package: "",
        app_name: "从空间地图选取",
        size_bytes: entry.size_bytes || 0,
        size_human: entry.size_human || formatBytes(entry.size_bytes || 0),
        risk_level: entry.risk_level === "L1" ? "L1" : "L2",
        ai_title: `地图选取：${entry.name}`,
        ai_explanation: `由你在 Treemap 文件夹视图中手动选中的${entry.is_dir ? "目录" : "文件"}。`,
        ai_consequence: action === "backup_and_delete" ? "将先拉取备份到电脑，校验无误后再删除。" : "确认不需要后直接删除。",
        recommended_action: action,
        can_peek: false,
      };
      report.items.unshift(newItem);
      selections[id] = action;
    }
    renderHeaderAndOverview();
    renderItems();
    updateFooter();
  }

  async function loadDirTree(dirPath) {
    currentDirPath = dirPath;
    renderBreadcrumbs();
    $("treemapCanvas").innerHTML = `<div class="tm-empty">正在实时读取手机目录 ${escapeHtml(dirPath)} ...</div>`;
    try {
      const res = await fetch(`/api/tree?path=${encodeURIComponent(dirPath)}`);
      const data = await res.json();
      if (!data.ok) {
        $("treemapCanvas").innerHTML = `<div class="tm-empty">无法读取目录：${escapeHtml(data.error || "未知错误")}</div>`;
        return;
      }
      currentDirEntries = data.entries || [];
      renderTreemap();
    } catch (err) {
      $("treemapCanvas").innerHTML = `<div class="tm-empty">请求失败：${escapeHtml(err.message)}</div>`;
    }
  }

  function renderTreemap() {
    renderBreadcrumbs();
    const canvas = $("treemapCanvas");
    const rect = canvas.getBoundingClientRect();
    const w = rect.width || 900;
    const h = rect.height || 360;

    let rawNodes = [];
    if (vizMode === "apps") {
      const apps = ((report.overview || {}).top_apps || []).slice(0, 28);
      rawNodes = apps.map((a, idx) => ({
        label: a.app_name || a.package,
        sub: a.total_human || formatBytes(a.total_bytes),
        value: a.total_bytes || 0,
        color: APP_PALETTE[idx % APP_PALETTE.length],
        tooltip: `<b>${escapeHtml(a.app_name || a.package)}</b><br/>包名：${escapeHtml(a.package)}<br/>总计：<b>${escapeHtml(a.total_human)}</b>（数据 ${escapeHtml(a.data_human)} · 缓存 ${escapeHtml(a.cache_human)}）<br/>点击可筛选下方相关清理项`,
        searchKey: a.package,
        clickable: true,
      }));
    } else {
      const entries = currentDirEntries.length
        ? currentDirEntries
        : ((report.overview || {}).top_sdcard_dirs || []).map((d) => ({
            name: d.path.split("/").pop(),
            path: d.path,
            size_bytes: d.size_bytes,
            size_human: d.size_human,
            is_dir: true,
          }));
      rawNodes = entries.map((e, idx) => ({
        label: (e.is_dir ? "📁 " : "📄 ") + e.name,
        sub: e.size_human || formatBytes(e.size_bytes),
        value: e.size_bytes || 0,
        color: e.is_dir ? APP_PALETTE[idx % APP_PALETTE.length] : "#64748b",
        tooltip: `<b>${escapeHtml(e.name)}</b><br/>路径：${escapeHtml(e.path)}<br/>体积：<b>${escapeHtml(e.size_human)}</b><br/>${e.is_dir ? "左键点击下钻；右键可直接加入清理队列" : "点击可直接加入清理队列"}`,
        dirPath: e.is_dir ? e.path : "",
        entry: e,
        clickable: true,
      }));
    }

    const laidOut = squarifyLayout(rawNodes, 0, 0, w, h);
    if (!laidOut.length) {
      canvas.innerHTML = `<div class="tm-empty">该目录为空或没有大于 0 B 的子项</div>`;
      return;
    }

    canvas.innerHTML = laidOut
      .map((n, i) => {
        const showTitle = n.w >= 54 && n.h >= 28;
        const showSub = n.w >= 54 && n.h >= 46;
        return `<div class="tm-node" data-idx="${i}" style="left:${n.x.toFixed(1)}px;top:${n.y.toFixed(1)}px;width:${Math.max(0, n.w).toFixed(1)}px;height:${Math.max(0, n.h).toFixed(1)}px;background:${n.color};cursor:${n.clickable ? "pointer" : "default"}">
          ${showTitle ? `<div class="tm-title">${escapeHtml(n.label)}</div>` : ""}
          ${showSub ? `<div class="tm-size">${escapeHtml(n.sub)}</div>` : ""}
        </div>`;
      })
      .join("");

    const tip = $("treemapTooltip");
    canvas.querySelectorAll(".tm-node").forEach((el) => {
      const node = laidOut[Number(el.dataset.idx)];
      el.addEventListener("mouseenter", () => {
        tip.innerHTML = node.tooltip;
        tip.classList.remove("hidden");
      });
      el.addEventListener("mousemove", (ev) => {
        tip.style.left = `${Math.min(window.innerWidth - 330, ev.clientX + 14)}px`;
        tip.style.top = `${Math.min(window.innerHeight - 110, ev.clientY + 14)}px`;
      });
      el.addEventListener("mouseleave", () => tip.classList.add("hidden"));
      el.addEventListener("click", () => {
        tip.classList.add("hidden");
        if (vizMode === "apps" && node.searchKey) {
          $("searchInput").value = node.searchKey;
          searchQuery = node.searchKey.toLowerCase();
          activeFilter = "ALL";
          document.querySelectorAll("#riskTabs .tab").forEach((t) => t.classList.toggle("active", t.dataset.filter === "ALL"));
          renderItems();
          $("itemList").scrollIntoView({ behavior: "smooth", block: "start" });
        } else if (vizMode === "dirs") {
          if (node.dirPath) {
            loadDirTree(node.dirPath);
          } else if (node.entry) {
            showTreemapActionBar(node.entry);
          }
        }
      });
      el.addEventListener("contextmenu", (ev) => {
        if (vizMode === "dirs" && node.entry) {
          ev.preventDefault();
          tip.classList.add("hidden");
          showTreemapActionBar(node.entry);
        }
      });
    });
  }

  function renderHeaderAndOverview() {
    const dev = report.device || {};
    const conn = dev.connection_type === "wifi" ? "Wi-Fi 无线调试" : "USB 有线";
    $("deviceSubtitle").textContent = `${dev.display_name || dev.serial || "未知设备"} · ${conn} · 序列号 ${dev.serial || "--"}`;
    $("scanTime").textContent = `扫描时间：${report.generated_at || "--"}`;

    if (report.dry_run) $("dryRunBadge").classList.remove("hidden");
    else $("dryRunBadge").classList.add("hidden");

    if (report.ai_annotated) {
      $("aiBadge").textContent = report.ai_provider ? `AI 已辨认 (${report.ai_provider})` : "AI 已辨认注释";
      $("aiBadge").classList.remove("hidden");
      $("btnRunAiDiagnose").textContent = "🤖 重新 AI 辨认";
      $("btnRunAiDiagnose").className = "btn btn-ghost";
    } else {
      $("aiBadge").classList.add("hidden");
      $("btnRunAiDiagnose").textContent = "🤖 AI 自动深度辨认";
      $("btnRunAiDiagnose").className = "btn btn-primary";
    }

    const df = (report.overview || {}).df || {};
    const pct = df.use_percent || 0;
    $("storagePercent").textContent = `${pct}%`;
    $("storageBar").style.width = `${Math.min(100, pct)}%`;
    if (pct >= 85) $("storageBar").classList.add("danger");
    $("mTotal").textContent = df.total_human || "--";
    $("mUsed").textContent = df.used_human || "--";
    $("mAvail").textContent = df.avail_human || "--";

    if ((report.overview || {}).multi_user_warning) {
      const users = (report.overview.users || []).map((u) => `${u.name || "用户"}(id=${u.id})`).join("、");
      const alertEl = $("multiUserAlert");
      alertEl.textContent = `检测到多个系统用户/应用分身：${users}。分身或隐私空间常导致“系统/其他”空间额外暴涨。`;
      alertEl.classList.remove("hidden");
    }

    $("aiSummaryText").textContent =
      report.ai_summary ||
      "已完成 8 维度只读体检。你可以先点“一键全选 L1”安全清理缓存，再逐项检查 L2 大文件与卸载残留，不确定时选择“先备份再删”。";

    const topDirs = ((report.overview || {}).top_sdcard_dirs || []).slice(0, 8);
    $("topDirsWrap").innerHTML = topDirs
      .map((d) => `<span class="dir-chip">${escapeHtml(d.path.replace("/sdcard/", ""))} · <b>${escapeHtml(d.size_human)}</b></span>`)
      .join("");

    const items = report.items || [];
    $("cntAll").textContent = items.length;
    $("cntL1").textContent = items.filter((i) => i.risk_level === "L1").length;
    $("cntL2").textContent = items.filter((i) => i.risk_level === "L2").length;
    $("cntL3").textContent = items.filter((i) => i.risk_level === "L3").length;
  }

  function renderItems() {
    const items = (report.items || []).filter((item) => {
      if (activeFilter !== "ALL" && item.risk_level !== activeFilter) return false;
      if (searchQuery) {
        const hay = `${item.path} ${item.ai_title} ${item.ai_explanation} ${item.app_name}`.toLowerCase();
        if (!hay.includes(searchQuery)) return false;
      }
      return true;
    });

    if (!items.length) {
      const clearBtn = searchQuery
        ? `<div style="margin-top:10px;"><button id="btnClearSearchInline" class="btn btn-ghost">清除搜索筛选 “${escapeHtml(searchQuery)}” 并显示全部</button></div>`
        : "";
      $("itemList").innerHTML = `<div class="card muted" style="text-align:center;padding:32px;">当前筛选条件下暂无项目${clearBtn}</div>`;
      const inlineBtn = $("btnClearSearchInline");
      if (inlineBtn) {
        inlineBtn.addEventListener("click", () => {
          searchQuery = "";
          $("searchInput").value = "";
          renderItems();
        });
      }
      return;
    }

    $("itemList").innerHTML = items
      .map((item) => {
        const act = selections[item.id] || "keep";
        const riskClass = item.risk_level === "L1" ? "badge-l1" : item.risk_level === "L2" ? "badge-l2" : "badge-l3";
        const riskBorderClass = item.risk_level === "L1" ? "risk-l1" : item.risk_level === "L2" ? "risk-l2" : "risk-l3";
        const cardSelClass = act === "delete" ? "selected-delete" : act === "backup_and_delete" ? "selected-backup" : "";
        const isL3 = item.risk_level === "L3" || item.kind === "info_only";
        const canBackup = item.kind === "path";
        const deleteLabel =
          item.kind === "pm_clear"
            ? "重置数据(需重登)"
            : item.kind === "pm_uninstall"
            ? "卸载应用"
            : "直接删";

        const controlHtml = isL3
          ? `<div class="l3-lock">L3 禁区 · 只读保护</div>`
          : `<div class="tri-toggle" data-id="${escapeHtml(item.id)}">
               <button data-act="keep" class="${act === "keep" ? "active-keep" : ""}">保留</button>
               ${canBackup ? `<button data-act="backup_and_delete" class="${act === "backup_and_delete" ? "active-backup" : ""}">先备份再删</button>` : ""}
               <button data-act="delete" class="${act === "delete" ? "active-delete" : ""}">${deleteLabel}</button>
             </div>`;

        return `
          <article class="item-card ${riskBorderClass} ${cardSelClass}">
            <div>
              <div class="item-head">
                <span class="badge ${riskClass}">${escapeHtml(item.risk_level)}</span>
                <span class="item-title">${escapeHtml(item.ai_title || item.path)}</span>
                <span class="item-size">${escapeHtml(item.size_human || "")}</span>
              </div>
              <div class="item-path">${escapeHtml(item.path)}</div>
              <p class="item-desc">${escapeHtml(item.ai_explanation || "")}</p>
              <p class="item-conseq">影响说明：${escapeHtml(item.ai_consequence || "")}</p>
            </div>
            <div>${controlHtml}</div>
          </article>
        `;
      })
      .join("");
  }

  function updateFooter() {
    let delCnt = 0;
    let bakCnt = 0;
    let totalBytes = 0;

    for (const item of report.items || []) {
      const act = selections[item.id];
      if (act === "delete") {
        delCnt++;
        totalBytes += item.size_bytes || 0;
      } else if (act === "backup_and_delete") {
        bakCnt++;
        totalBytes += item.size_bytes || 0;
      }
    }
    const totalSel = delCnt + bakCnt;
    $("selCount").textContent = totalSel;
    $("selDeleteCount").textContent = delCnt;
    $("selBackupCount").textContent = bakCnt;
    $("selSize").textContent = formatBytes(totalBytes);
    $("btnExecute").disabled = totalSel === 0;
  }

  function bindEvents() {
    // ---- Home View Events ----
    $("btnOpenAiSetup").addEventListener("click", () => {
      $("aiSetupFeedback").classList.add("hidden");
      renderAiSetupModalData();
      $("aiSetupModal").classList.remove("hidden");
    });
    $("btnCloseAiSetup").addEventListener("click", () => $("aiSetupModal").classList.add("hidden"));

    $("aiSetupModal").addEventListener("click", async (e) => {
      const presetBtn = e.target.closest("button[data-preset]");
      if (presetBtn) {
        const p = presetBtn.dataset.preset;
        if (p === "deepseek") {
          $("cfgBaseUrl").value = "https://api.deepseek.com/v1";
          $("cfgModel").value = "deepseek-chat";
        } else if (p === "openai") {
          $("cfgBaseUrl").value = "https://api.openai.com/v1";
          $("cfgModel").value = "gpt-4o-mini";
        } else if (p === "ollama") {
          $("cfgBaseUrl").value = "http://localhost:11434/v1";
          $("cfgModel").value = "qwen2.5:7b";
          $("cfgApiKey").value = "";
        }
        return;
      }
      const testCliBtn = e.target.closest("button[data-test-cli]");
      if (testCliBtn) {
        const pid = testCliBtn.dataset.testCli;
        testCliBtn.disabled = true;
        showAiSetupFeedback(true, `正在测试 ${pid} 登录状态与响应（约需 3~15 秒）...`);
        try {
          const res = await fetch("/api/ai-test", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ provider: pid }),
          });
          const data = await res.json();
          showAiSetupFeedback(!!data.ok, data.message || (data.ok ? "测试通过" : "测试失败"));
        } catch (err) {
          showAiSetupFeedback(false, `测试请求失败：${err.message}`);
        } finally {
          testCliBtn.disabled = false;
        }
      }
    });

    async function saveAiConfigFromModal() {
      const payload = {
        ai_enabled: $("cfgAiEnabled").checked,
        api_base_url: $("cfgBaseUrl").value.trim(),
        api_model: $("cfgModel").value.trim(),
        api_key: $("cfgApiKey").value.trim(),
      };
      const res = await fetch("/api/ai-config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (data.ok) {
        await loadHomeEnv();
        return { ok: true };
      }
      return { ok: false, error: data.error || "未知错误" };
    }

    $("btnSaveAiConfig").addEventListener("click", async () => {
      const r = await saveAiConfigFromModal();
      if (r.ok) {
        showAiSetupFeedback(true, "✅ AI 配置已保存到本机 config.json！");
      } else {
        showAiSetupFeedback(false, `保存失败：${r.error}`);
      }
    });

    $("btnTestApiConfig").addEventListener("click", async () => {
      const r = await saveAiConfigFromModal();
      if (!r.ok) {
        showAiSetupFeedback(false, `保存失败：${r.error}`);
        return;
      }
      showAiSetupFeedback(true, "正在测试 API 连通性...");
      const res = await fetch("/api/ai-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider: "openai_api" }),
      });
      const data = await res.json();
      showAiSetupFeedback(!!data.ok, data.message || (data.ok ? "API 连通正常" : "API 测试失败"));
    });

    $("btnAutopilotRun").addEventListener("click", () => applyAutopilotSelections(true));
    $("btnAutopilotFill").addEventListener("click", () => applyAutopilotSelections(false));

    $("btnRefreshDevices").addEventListener("click", () => loadHomeDevices());
    $("btnDetectUsb").addEventListener("click", () => loadHomeDevices());

    $("connectedDeviceList").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-scan-serial]");
      if (!btn) return;
      triggerScanAndOpen(btn.dataset.scanSerial);
    });

    $("btnWifiPair").addEventListener("click", async () => {
      const hostPort = $("pairHostInput").value.trim();
      const code = $("pairCodeInput").value.trim();
      if (!hostPort || !code) {
        showWifiFeedback(false, "请填写配对 IP:端口 和 6 位配对码。");
        return;
      }
      $("btnWifiPair").disabled = true;
      showWifiFeedback(true, "正在配对...");
      try {
        const res = await fetch("/api/pair", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ host_port: hostPort, code }),
        });
        const data = await res.json();
        showWifiFeedback(!!data.ok, data.message || (data.ok ? "配对成功！请继续执行步骤 2 连接设备。" : "配对失败"));
      } catch (err) {
        showWifiFeedback(false, `请求失败：${err.message}`);
      } finally {
        $("btnWifiPair").disabled = false;
      }
    });

    $("btnWifiConnect").addEventListener("click", async () => {
      const hostPort = $("connHostInput").value.trim();
      if (!hostPort) {
        showWifiFeedback(false, "请填写无线调试主页面上方的 IP:端口。");
        return;
      }
      $("btnWifiConnect").disabled = true;
      showWifiFeedback(true, "正在连接设备...");
      try {
        const res = await fetch("/api/connect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ host_port: hostPort }),
        });
        const data = await res.json();
        showWifiFeedback(!!data.ok, data.message || (data.ok ? "连接成功！" : "连接失败"));
        if (data.ok) {
          await loadHomeDevices();
        }
      } catch (err) {
        showWifiFeedback(false, `请求失败：${err.message}`);
      } finally {
        $("btnWifiConnect").disabled = false;
      }
    });

    $("historyReportList").addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-open-report]");
      if (!btn) return;
      const res = await fetch("/api/open-report", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file: btn.dataset.openReport }),
      });
      const data = await res.json();
      if (data.ok) {
        await showReportView();
      } else {
        alert(data.message || "打开历史报告失败");
      }
    });

    // ---- Report View Events ----
    $("btnBackHome").addEventListener("click", () => showHomeView());
    $("btnRunAiDiagnose").addEventListener("click", () => triggerAiDiagnosis());

    $("btnCopyAiPrompt").addEventListener("click", async () => {
      const rptPath = (report && (report.report_full_path || report.report_file)) || "最新报告";
      const promptText = `请帮我深度辨认并注释刚才扫描的报告 ${rptPath} ，把里面的未知包名、大目录和清理建议用大白话写回网页控制台。`;
      try {
        await navigator.clipboard.writeText(promptText);
        const orig = $("btnCopyAiPrompt").textContent;
        $("btnCopyAiPrompt").textContent = "📋 已复制！粘贴给 AI 即可";
        setTimeout(() => { $("btnCopyAiPrompt").textContent = orig; }, 2200);
      } catch (_e) {
        window.prompt("请复制下面指令发给 AI：", promptText);
      }
    });

    $("btnRescan").addEventListener("click", async () => {
      const targetSerial = $("deviceSelect").value || (report && report.device && report.device.serial) || "";
      const autoAi = aiConfig.ai_enabled !== false && aiProviders.length > 0;
      const aiProvider = ($("aiProviderSelect") && $("aiProviderSelect").value) || "auto";
      $("btnRescan").disabled = true;
      $("btnRescan").textContent = "⏳ 扫描中...";
      try {
        const res = await fetch("/api/rescan", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ serial: targetSerial, auto_ai: autoAi, ai_provider: aiProvider }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          alert(data.error || data.message || "无法启动重扫");
          $("btnRescan").disabled = false;
          $("btnRescan").textContent = "🔄 重新扫描";
          return;
        }
        const timer = setInterval(async () => {
          const stRes = await fetch("/api/rescan/status");
          const st = await stRes.json();
          if (st.phase === "done") {
            clearInterval(timer);
            $("btnRescan").disabled = false;
            $("btnRescan").textContent = "🔄 重新扫描";
            await loadReportData();
            await loadDeviceList();
            if (autoAi) pollAiDiagnosisStatus();
          } else if (st.phase === "error") {
            clearInterval(timer);
            $("btnRescan").disabled = false;
            $("btnRescan").textContent = "🔄 重新扫描";
            alert(`重新扫描失败：${st.error}`);
          }
        }, 600);
      } catch (err) {
        $("btnRescan").disabled = false;
        $("btnRescan").textContent = "🔄 重新扫描";
        alert(`重扫请求失败：${err.message}`);
      }
    });

    $("deviceSelect").addEventListener("change", () => {
      $("btnRescan").click();
    });

    $("vizSwitch").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-mode]");
      if (!btn) return;
      vizMode = btn.dataset.mode;
      document.querySelectorAll("#vizSwitch .tab").forEach((t) => t.classList.remove("active"));
      btn.classList.add("active");
      if (vizMode === "dirs" && !currentDirEntries.length) {
        currentDirPath = "/sdcard";
        renderTreemap();
      } else {
        renderTreemap();
      }
    });

    $("breadcrumbBar").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-dir]");
      if (!btn) return;
      loadDirTree(btn.dataset.dir);
    });

    window.addEventListener("resize", () => {
      if (report) renderTreemap();
    });

    $("riskTabs").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-filter]");
      if (!btn) return;
      activeFilter = btn.dataset.filter;
      document.querySelectorAll("#riskTabs .tab").forEach((t) => t.classList.remove("active"));
      btn.classList.add("active");
      renderItems();
    });

    $("searchInput").addEventListener("input", (e) => {
      searchQuery = e.target.value.trim().toLowerCase();
      renderItems();
    });

    $("itemList").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn) return;
      const wrap = btn.closest(".tri-toggle");
      if (!wrap) return;
      selections[wrap.dataset.id] = btn.dataset.act;
      renderItems();
      updateFooter();
    });

    $("btnSelectL1").addEventListener("click", () => {
      for (const item of report.items || []) {
        if (item.risk_level === "L1" && item.kind !== "info_only") {
          selections[item.id] = "delete";
        }
      }
      renderItems();
      updateFooter();
    });

    $("btnResetAll").addEventListener("click", () => {
      for (const item of report.items || []) {
        selections[item.id] = "keep";
      }
      renderItems();
      updateFooter();
    });

    $("btnExecute").addEventListener("click", () => {
      const count = $("selCount").textContent;
      const size = $("selSize").textContent;
      $("confirmDesc").textContent = `即将处理 ${count} 个项目，预计释放约 ${size}。是否确认执行？`;
      $("confirmModal").classList.remove("hidden");
    });

    $("btnCancelModal").addEventListener("click", () => {
      $("confirmModal").classList.add("hidden");
    });

    $("btnConfirmModal").addEventListener("click", async () => {
      $("confirmModal").classList.add("hidden");
      await startExecution();
    });
  }

  async function startExecution() {
    const actions = (report.items || [])
      .filter((item) => selections[item.id] === "delete" || selections[item.id] === "backup_and_delete")
      .map((item) => ({
        id: item.id,
        kind: item.kind,
        path: item.path,
        package: item.package || "",
        size_bytes: item.size_bytes || 0,
        action: selections[item.id],
      }));

    $("btnExecute").disabled = true;
    $("resultPanel").classList.remove("hidden");
    $("resultPanel").scrollIntoView({ behavior: "smooth" });

    const res = await fetch("/api/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actions }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      $("jobPhaseBadge").textContent = "启动失败";
      $("jobCurrentText").textContent = data.error || data.message || "未知错误";
      $("btnExecute").disabled = false;
      return;
    }

    pollStatus();
  }

  function pollStatus() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(async () => {
      const res = await fetch("/api/status");
      const job = await res.json();
      const pct = job.total > 0 ? Math.round((job.current / job.total) * 100) : 0;
      $("jobProgressBar").style.width = `${pct}%`;
      $("jobPhaseBadge").textContent =
        job.phase === "running" ? `执行中 (${job.current}/${job.total})` : job.phase === "done" ? "已完成" : "错误";
      $("jobCurrentText").textContent = job.current_path || (job.error ? `错误：${job.error}` : "全部处理完毕");

      $("jobResultList").innerHTML = (job.results || [])
        .map((r) => {
          const tag = r.status === "success" ? "✅" : r.status === "blocked" ? "🛡️" : "❌";
          const bak = r.backup_path ? ` · 备份：${escapeHtml(r.backup_path)}` : "";
          return `<li>${tag} <span class="mono">${escapeHtml(r.path)}</span> — ${escapeHtml(r.message)}${bak}</li>`;
        })
        .join("");

      if (job.phase === "done" || job.phase === "error") {
        clearInterval(pollTimer);
        if (job.audit) {
          const sum = job.audit.summary || {};
          const bakInfo = job.audit.backup_dir ? `｜备份目录：${escapeHtml(job.audit.backup_dir)}` : "";
          $("jobSummary").innerHTML = `真实释放空间：<strong>${escapeHtml(job.audit.freed_human)}</strong>（成功 ${sum.success || 0} / 拦截 ${sum.blocked || 0} / 失败 ${sum.failed || 0}）${bakInfo}`;
          $("jobSummary").classList.remove("hidden");
          if (!report.dry_run) {
            loadReportData();
          }
        }
        $("btnExecute").disabled = false;
      }
    }, 400);
  }

  init();
})();
