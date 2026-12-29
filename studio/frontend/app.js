/* WeinviewStudio P4-2 · 像素级精修画布 + 7 大高级域工作区 + 跨页地址反查与 CSV 导出（Clean-Room，零 CDN） */
(() => {
  "use strict";

  const COATER_DEMO_REL =
    "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp";

  const state = {
    archive: null,
    activeTab: "controls",
    otherSubTab: "datalogs", // datalogs | recipes | oplog | syswins
    selectedMacroIdx: 0,
    macroFilter: "",
    macroCodeFilter: "",
    selectedJsKey: null,
    selectedSysWinId: null,
    sysWinFilter: "",
    lastBusinessWinId: null,
    winGroup: "business",
    winFilter: "",
    activeWindowId: null,
    selectedObjKey: null,
    zoom: 1,
    tryRun: false,
    simTimer: null,
    simTick: 0,
    simBits: new Map(),
    tagFilter: "",
    alarmFilter: "",
    remapResult: null,
    udtResult: null,
    udtBuildPreview: null,
    missingTagResult: null,
    diffResult: null,
    diffOverlayIds: new Set(),
    surgicalResult: null,
    safetyResult: null,
    doctorResult: null,
    kbRecall: null,
    liveTimer: null,
    liveOnline: false,
    plcAnnotations: new Map(), // addr -> { name, data_type, struct, comment }
    drivers: [],
    simBus: new Map(), // 真实同地址 LB/LW 状态总线（试跑模式联动）
    simWords: new Map(),
    activeLang: "L1",  // L1 | L2 | L3 | L4
    activeState: 0,    // S0..S5
    showAddrOverlay: false,
    showUnderlay: true,
    picFilter: "",
    selectedPicGuid: null,
    changes: [], // [{ id, ts, winId, objId, field, oldVal, newVal, target: 'obj'|'win'|'project' }]
    changeSeq: 1,
    drawerOpen: false,
  };

  const $ = (id) => document.getElementById(id);

  const el = {
    badgeProject: $("project-badge"),
    badgeVersion: $("version-badge"),
    fileInput: $("file-upload-input"),
    btnImport: $("btn-topbar-import"),
    btnCoater: $("btn-quick-coater"),
    btnTryRun: $("btn-tryrun-toggle"),
    btnZoomOut: $("btn-zoom-out"),
    btnZoomIn: $("btn-zoom-in"),
    btnZoomFit: $("btn-zoom-fit"),
    zoomLabel: $("zoom-label"),
    btnToolbox: $("btn-open-toolbox"),
    tabs: $("domain-tabs"),
    btnOpenChanges: $("btn-open-changes"),
    viewControls: $("view-controls"),
    viewDomain: $("view-domain"),
    domainContent: $("domain-content"),
    winGroup: $("win-group-select"),
    winSearch: $("win-search-input"),
    winList: $("win-list"),
    winMeta: $("win-meta-summary"),
    activeTitle: $("active-win-title"),
    activeDims: $("active-win-dims"),
    underlayPill: $("underlay-pill"),
    tryRunPill: $("tryrun-pill"),
    addrHlPill: $("addr-hl-pill"),
    viewport: $("canvas-viewport"),
    emptyState: $("empty-state"),
    btnEmptyImport: $("btn-empty-import"),
    btnEmptyCoater: $("btn-empty-coater"),
    stageWrap: $("canvas-stage-wrap"),
    stage: $("canvas-stage"),
    layerUnderlay: $("layer-underlay"),
    layerObjects: $("layer-objects"),
    inspector: $("inspector-body"),
    pathModal: $("path-import-modal"),
    pathInput: $("path-import-input"),
    pathError: $("path-import-error"),
    btnClosePath: $("btn-close-path-modal"),
    btnCancelPath: $("btn-cancel-path-modal"),
    btnConfirmPath: $("btn-confirm-path-import"),
    drawer: $("changes-drawer"),
    drawerBody: $("changes-drawer-body"),
    btnCloseChanges: $("btn-close-changes"),
    btnClearChanges: $("btn-clear-changes"),
    btnPatchExport: $("btn-patch-export"),
    btnPatchDownload: $("btn-patch-download"),
    btnPatchReload: $("btn-patch-reload"),
    patchAuditBox: $("patch-audit-box"),
    toast: $("wb-toast"),
  };

  // 离线工业多语言术语预览词表（工程仅含 L1 时用于 L2~L4 超宽溢出预检）
  const LANG_PREVIEW_MAP = {
    "当前机器速度": { L2: "Line Speed", L3: "ライン速度", L4: "Liniengeschwindigkeit" },
    "累计基材长度": { L2: "Total Film Length", L3: "累計基材長さ", L4: "Gesamtfolienlänge" },
    "定长牵引长度": { L2: "Fixed Feed Length", L3: "定長送り長さ", L4: "Feste Vorschublänge" },
    "小张力设定": { L2: "Low Tension Set", L3: "低張力設定", L4: "Niederspannung" },
    "预定长度": { L2: "Target Length", L3: "目標長さ", L4: "Ziellänge" },
    "预定片数": { L2: "Target Sheets", L3: "目標枚数", L4: "Zielstückzahl" },
    "实测数据": { L2: "Measured Data", L3: "実測データ", L4: "Messdaten" },
    "设备状态": { L2: "Machine Status", L3: "設備状態", L4: "Maschinenstatus" },
    "运行中": { L2: "Running", L3: "運転中", L4: "Läuft" },
    "登陆权限": { L2: "User Login", L3: "ログイン", L4: "Anmeldung" },
    "入料压辊": { L2: "Infeed Roller", L3: "入口ローラ", L4: "Einzugswalze" },
    "出料压辊": { L2: "Outfeed Roller", L3: "出口ローラ", L4: "Auslaufwalze" },
    "操作监控": { L2: "Monitor", L3: "操作監視", L4: "Überwachung" },
    "加热参数": { L2: "Heating", L3: "加熱設定", L4: "Heizung" },
    "供料系统": { L2: "Feeding", L3: "供給系", L4: "Zuführung" },
  };

  const JS_TEMPLATES = [
    {
      id: "js_ring_gauge",
      name: "工业环形仪表盘 (Canvas)",
      desc: "自适应尺寸渲染 0~100% 工艺参数环形仪表与阈值变色。",
      code: "const ctx = this.canvas.getContext('2d');\nconst val = Number(this.read('LW16') || 68);\nconst pct = Math.max(0, Math.min(1, val / 100));\nctx.clearRect(0, 0, this.width, this.height);\nctx.beginPath();\nctx.arc(this.width/2, this.height/2, 42, -Math.PI/2, -Math.PI/2 + Math.PI*2*pct);\nctx.lineWidth = 10;\nctx.strokeStyle = val > 85 ? '#DC2626' : '#1668DC';\nctx.stroke();",
    },
    {
      id: "js_spark_trend",
      name: "实时迷你趋势曲线 (Canvas)",
      desc: "低开销折线趋势图，适合卡片角落展示速度/张力波动。",
      code: "const ctx = this.canvas.getContext('2d');\nconst pts = this.history || [40, 52, 48, 61, 58, 66];\nctx.clearRect(0, 0, this.width, this.height);\nctx.beginPath();\npts.forEach((v, i) => {\n  const x = (i / (pts.length - 1)) * this.width;\n  const y = this.height - (v / 100) * this.height;\n  i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);\n});\nctx.strokeStyle = '#059669'; ctx.lineWidth = 2; ctx.stroke();",
    },
    {
      id: "js_status_matrix",
      name: "工位状态灯阵 (Canvas)",
      desc: "批量渲染 8 路气缸/传感器到位状态指示灯。",
      code: "const ctx = this.canvas.getContext('2d');\nfor (let i = 0; i < 8; i++) {\n  const on = Boolean(this.read('LB' + (10 + i)));\n  ctx.fillStyle = on ? '#10B981' : '#94A3B8';\n  ctx.beginPath();\n  ctx.arc(16 + i * 24, 16, 7, 0, Math.PI * 2);\n  ctx.fill();\n}",
    },
    {
      id: "js_servo_bar",
      name: "伺服定位进度条 (Canvas)",
      desc: "带目标刻度线的双向伺服位置指示条。",
      code: "const ctx = this.canvas.getContext('2d');\nconst cur = Number(this.read('LW20') || 45);\nctx.fillStyle = '#E2E8F0'; ctx.fillRect(0, 8, this.width, 12);\nctx.fillStyle = '#1668DC'; ctx.fillRect(0, 8, (cur / 100) * this.width, 12);",
    },
    {
      id: "js_iso_25d_factory",
      name: "2.5D 等轴测数字孪生产线 (Canvas)",
      desc: "银灰工业风 + ctx.transform 仿射变换，含黄行车/4工位冲压辊筒/输送带工件（可访问 /demo/25d-factory 体验全屏版）。",
      code: "const ctx = this.canvas.getContext('2d');\nconst W = this.width, H = this.height;\nconst t = (Number(this.read('LW100') || 0) % 100) / 100 * Math.PI * 2;\nconst iso = (x, y, z=0) => [W*0.5 + (x-y)*0.866, H*0.62 + (x+y)*0.44 - z];\nconst box = (x,y,z,dx,dy,dz,tc,lc,rc) => {\n  const p=(a,b,c)=>iso(a,b,c);\n  const poly=(ps,f)=>{ctx.beginPath();ps.forEach((q,i)=>i?ctx.lineTo(...q):ctx.moveTo(...q));ctx.closePath();ctx.fillStyle=f;ctx.fill();};\n  poly([p(x,y+dy,z),p(x+dx,y+dy,z),p(x+dx,y+dy,z+dz),p(x,y+dy,z+dz)],lc);\n  poly([p(x+dx,y,z),p(x+dx,y+dy,z),p(x+dx,y+dy,z+dz),p(x+dx,y,z+dz)],rc);\n  poly([p(x,y,z+dz),p(x+dx,y,z+dz),p(x+dx,y+dy,z+dz),p(x,y+dy,z+dz)],tc);\n};\nctx.clearRect(0,0,W,H); ctx.fillStyle='#DDE3EA'; ctx.fillRect(0,0,W,H);\nbox(-120,-20,0,240,40,14,'#64748B','#475569','#334155');\nconst wx = -100 + ((t/(Math.PI*2))%1)*200;\nbox(wx,-10,14,28,20,16,'#60A5FA','#2E86DE','#1D68B8');\nconst cx = -80 + (Math.sin(t)*0.5+0.5)*160;\nbox(cx,-45,62,10,90,10,'#FFE066','#F5B800','#CA8A04');",
    },
  ];

  function translateLabel(text) {
    if (!text || state.activeLang === "L1") return text;
    const hit = LANG_PREVIEW_MAP[text.trim()];
    return hit ? (hit[state.activeLang] || text) : text;
  }

  function resolvePicKeyForState(o) {
    if (Array.isArray(o.preview_images) && o.preview_images.length > 0) {
      return o.preview_images[state.activeState % o.preview_images.length];
    }
    return o.preview_image || "";
  }

  let toastTimer = null;
  function showToast(msg, ms = 2400) {
    el.toast.textContent = msg;
    el.toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.toast.hidden = true;
    }, ms);
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function csvCell(val) {
    const s = String(val ?? "");
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  }

  function downloadCsv(filename, headers, rows) {
    const lines = [headers.map(csvCell).join(",")];
    for (const r of rows) lines.push(r.map(csvCell).join(","));
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`已导出 ${filename}（${rows.length} 行）`);
  }

  function picUrl(key) {
    if (!state.archive || !key) return "";
    return `${state.archive.picture_url_prefix}${encodeURIComponent(key)}`;
  }

  function getActiveWindow() {
    return (state.archive?.scene?.windows || []).find((w) => w.id === state.activeWindowId) || null;
  }

  function getWindowById(id) {
    return (state.archive?.scene?.windows || []).find((w) => w.id === id) || null;
  }

  function resolveSelectedEntry() {
    if (!state.selectedObjKey || !state.archive) return null;
    const parts = state.selectedObjKey.split(":");
    if (parts[0] === "main") {
      const win = getActiveWindow();
      const obj = win?.objects?.find((o) => o.id === parts[1]);
      return obj ? { scope: "main", win, obj } : null;
    }
    if (parts[0] === "underlay") {
      const uWin = getWindowById(Number(parts[1]));
      const obj = uWin?.objects?.find((o) => o.id === parts[2]);
      return obj ? { scope: "underlay", win: uWin, obj } : null;
    }
    return null;
  }

  // 跨全工程地址反查（覆盖所有业务窗口）
  function findAddressAcrossProject(address) {
    if (!address || !state.archive) return [];
    const target = address.trim().toUpperCase();
    const hits = [];
    for (const w of state.archive.scene?.windows || []) {
      for (const o of w.objects || []) {
        if ((o.address || "").trim().toUpperCase() === target) {
          hits.push({
            winId: w.id,
            winName: w.name || `窗口 ${w.id}`,
            obj: o,
            key: w.id === state.activeWindowId ? `main:${o.id}` : `jump:${w.id}:${o.id}`,
          });
        }
      }
    }
    return hits;
  }

  function jumpToWindowControl(winId, objId) {
    state.activeWindowId = Number(winId);
    state.selectedObjKey = `main:${objId}`;
    switchTab("controls");
    renderWindowList();
    renderCanvas(true);
    renderInspector();
  }

  function isNonVisualObject(o) {
    if (!o) return true;
    if (o.hidden) return true;
    if (Number(o.w || 0) <= 0 || Number(o.h || 0) <= 0) return true;
    // 过滤非可视启动赋值触发器（如 pt=26 "初始值设定"）与极细异常伪条
    if (o.part_type === 26 && (o.text === "初始值设定" || (o.w <= 12 && o.h >= 100))) return true;
    return false;
  }

  function updateHeaderBadgesAndCounts() {
    const arc = state.archive;
    if (!arc) return;
    const sc = arc.scene || {};
    const nat = arc.native || {};
    el.badgeProject.textContent = arc.file_name || "未命名工程";
    el.badgeVersion.textContent = `EBPro ${nat.version_str || "-"} · 0x${Number(nat.archive_version || 0).toString(16).toUpperCase()}`;
    el.badgeVersion.hidden = false;

    const totalObjs = (sc.windows || []).reduce((acc, w) => acc + (w.objects?.length || 0), 0);
    const boundCtrls = (sc.windows || []).reduce(
      (acc, w) => acc + (w.objects || []).filter((o) => o.address).length,
      0
    );
    $("cnt-controls").textContent = String(totalObjs);
    $("cnt-devices").textContent = String((sc.devices || []).length);
    $("cnt-tags").textContent = String((sc.symbolic_tags || []).length || boundCtrls);
    $("cnt-pictures").textContent = String((sc.pictures_index?.items || []).length || arc.picture_count || 0);
    $("cnt-alarms").textContent = String((sc.alarms || []).length);
    $("cnt-macros").textContent = String((sc.macros || []).length);
    const jsCnt = (sc.windows || []).reduce((acc, w) => acc + (w.objects || []).filter((o) => o.part_type === 0x68 || o.kind === "jsObject").length, 0);
    $("cnt-jsobj").textContent = String(jsCnt);
    $("cnt-others").textContent = String((sc.datalogs || []).length + (sc.recipes || []).length + (sc.system_windows || []).length);
    $("cnt-safety").textContent = String(state.doctorResult?.defect_count ?? state.safetyResult?.summary?.total ?? 0);
    $("cnt-notes").textContent = String((sc.warnings || []).length);
    $("cnt-changes").textContent = String(state.changes.length);
  }

  function renderChangesDrawer() {
    if (!state.changes.length) {
      el.drawerBody.innerHTML = `<p class="insp-muted">暂无未保存修改。在检查器调整坐标或在工程属性中修改启动窗/背景色后，将实时记录在此。</p>`;
      return;
    }
    el.drawerBody.innerHTML = state.changes
      .map(
        (c) => `
        <div class="chg-item">
          <div class="chg-top">
            <strong>${c.target === "project" ? "工程属性" : `W${c.winId} · ${esc(c.objId)}`} · ${esc(c.field)}</strong>
            <button class="dom-link-btn" data-undo-id="${c.id}" type="button">撤回</button>
          </div>
          <div class="chg-diff">
            <span class="chg-old">${esc(c.oldVal)}</span>
            <span>→</span>
            <span class="chg-new">${esc(c.newVal)}</span>
          </div>
          <span class="insp-muted" style="font-size:11px">${esc(c.ts)}</span>
        </div>`
      )
      .join("");

    el.drawerBody.querySelectorAll("[data-undo-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = Number(btn.dataset.undoId);
        undoChange(id);
      });
    });
  }

  function recordChange(winId, objId, field, oldVal, newVal, target = "obj") {
    if (String(oldVal) === String(newVal)) return;
    state.changes.unshift({
      id: state.changeSeq++,
      ts: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
      winId,
      objId,
      field,
      oldVal,
      newVal,
      target,
    });
    updateHeaderBadgesAndCounts();
    if (state.drawerOpen) renderChangesDrawer();
  }

  function undoChange(id) {
    const idx = state.changes.findIndex((c) => c.id === id);
    if (idx < 0) return;
    const c = state.changes[idx];
    if (c.target === "project" && state.archive?.scene) {
      state.archive.scene[c.field] = c.oldVal;
    } else if (c.target === "win") {
      const w = getWindowById(c.winId);
      if (w) w[c.field] = c.oldVal;
    } else {
      const w = getWindowById(c.winId);
      const o = w?.objects?.find((x) => x.id === c.objId);
      if (o) o[c.field] = c.oldVal;
    }
    state.changes.splice(idx, 1);
    updateHeaderBadgesAndCounts();
    renderChangesDrawer();
    if (state.activeTab === "controls") {
      renderCanvas(false);
      renderInspector();
    } else {
      renderDomainView();
    }
    showToast(`已撤回 ${c.field}`);
  }

  function renderWindowList() {
    const arc = state.archive;
    if (!arc) {
      el.winList.innerHTML = "";
      el.winMeta.textContent = "0 个窗口";
      return;
    }
    const sc = arc.scene || {};
    const list = state.winGroup === "system" ? (sc.system_windows || []) : (sc.windows || []);
    const q = state.winFilter.trim().toLowerCase();
    const matchFn = (txt, query) => (window.WVS_PINYIN ? window.WVS_PINYIN.matches(txt, query) : String(txt || "").toLowerCase().includes(query));
    const filtered = list.filter(
      (w) => !q || String(w.id).includes(q) || matchFn(w.name || "", q)
    );
    el.winMeta.textContent = `${filtered.length} / ${list.length} 个${state.winGroup === "system" ? "系统" : "业务"}窗口`;
    el.winList.innerHTML = filtered
      .map((w) => {
        const cnt = state.winGroup === "system" ? (w.widget_count || 0) : (w.objects?.length || 0);
        const activeCls = state.winGroup === "business" && w.id === state.activeWindowId ? " active" : "";
        return `
          <button class="win-item${activeCls}" data-wid="${w.id}" data-group="${state.winGroup}" type="button">
            <span class="win-id">${w.id}</span>
            <span class="win-name">${esc(w.name || `窗口 ${w.id}`)}</span>
            <span class="win-count">${cnt}</span>
          </button>`;
      })
      .join("");

    el.winList.querySelectorAll(".win-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wid = Number(btn.dataset.wid);
        if (btn.dataset.group === "system") {
          if (state.activeWindowId != null) state.lastBusinessWinId = state.activeWindowId;
          state.selectedSysWinId = wid;
          state.otherSubTab = "syswins";
          switchTab("others");
          return;
        }
        state.activeWindowId = wid;
        state.selectedObjKey = null;
        renderWindowList();
        renderCanvas(true);
        renderInspector();
      });
    });
  }

  function computeFitZoom(w, h) {
    const pad = 40;
    const vw = Math.max(200, el.viewport.clientWidth - pad);
    const vh = Math.max(160, el.viewport.clientHeight - pad);
    return Math.max(0.25, Math.round(Math.min(vw / w, vh / h, 1.5) * 100) / 100);
  }

  function applyZoom(newZoom) {
    const win = getActiveWindow();
    if (!win) return;
    state.zoom = Math.max(0.25, Math.min(3, Math.round(newZoom * 100) / 100));
    el.zoomLabel.textContent = `${Math.round(state.zoom * 100)}%`;
    el.stage.style.width = `${win.width}px`;
    el.stage.style.height = `${win.height}px`;
    el.stage.style.transform = `scale(${state.zoom})`;
    el.stageWrap.style.width = `${Math.round(win.width * state.zoom)}px`;
    el.stageWrap.style.height = `${Math.round(win.height * state.zoom)}px`;
  }

  function createObjectNode(o, key, isUnderlay, highlightAddr) {
    const div = document.createElement("div");
    const activePicKey = resolvePicKeyForState(o);
    const hasPic = Boolean(activePicKey);
    div.className = `hmi-obj kind-${o.kind || "other"} ${hasPic ? "has-pic" : "no-pic"}${isUnderlay ? " underlay" : ""}`;
    div.dataset.objKey = key;

    div.style.left = `${Number(o.x || 0)}px`;
    div.style.top = `${Number(o.y || 0)}px`;
    div.style.width = `${Math.max(2, Number(o.w || 0))}px`;
    div.style.height = `${Math.max(2, Number(o.h || 0))}px`;
    if (o.z_index !== undefined && o.z_index !== null) {
      div.style.zIndex = String(o.z_index);
    }
    if (!hasPic && o.font_name) {
      div.style.fontFamily = `"${o.font_name}", "Microsoft YaHei UI", sans-serif`;
    }
    if (!hasPic && o.align) {
      div.style.textAlign = o.align;
      if (o.align === "left") div.style.justifyContent = "flex-start";
      else if (o.align === "right") div.style.justifyContent = "flex-end";
      else div.style.justifyContent = "center";
    }

    if (state.selectedObjKey === key) div.classList.add("selected");
    if (state.diffOverlayIds.has(o.id)) {
      div.style.outline = "2px solid #DC2626";
      div.style.boxShadow = "0 0 0 3px rgba(16, 185, 129, 0.35)";
    }
    if (highlightAddr && o.address && o.address.trim().toUpperCase() === highlightAddr) {
      div.classList.add("same-addr-hl");
    }

    if (hasPic) {
      const img = document.createElement("img");
      img.src = picUrl(activePicKey);
      img.alt = o.text || o.kind || "";
      img.draggable = false;
      img.decoding = "async";
      if (state.activeState > 0 && Array.isArray(o.preview_images) && o.preview_images.length > 1) {
        div.dataset.stateFrame = activePicKey;
      }
      div.appendChild(img);
    } else if (o.kind === "number" || o.kind === "input") {
      if (state.tryRun) {
        const addrKey = (o.address || o.id).trim().toUpperCase();
        if (state.simBus.has(addrKey) && typeof state.simBus.get(addrKey) !== "boolean") {
          div.textContent = String(state.simBus.get(addrKey));
        } else {
          const seed = (o.id.charCodeAt(o.id.length - 1) || 1) * 7 + state.simTick * 3;
          div.textContent = (20 + (seed % 75) + (state.simTick % 9) * 0.1).toFixed(1);
        }
        div.dataset.simAddr = addrKey;
        div.title = `试运行中：双击模拟写入 ${addrKey}（同地址显示控件实时同步）`;
        div.addEventListener("dblclick", (ev) => {
          ev.stopPropagation();
          const cur = div.textContent || "0";
          const next = window.prompt(`模拟写入 ${addrKey} 数值（驱动同地址控件联动，不污染原工程）`, cur);
          if (next !== null && next.trim() !== "") {
            state.simBus.set(addrKey, next.trim());
            renderCanvas(false);
          }
        });
      } else {
        div.textContent = o.address || (o.kind === "input" ? "0.0" : "###");
      }
    } else if (o.kind === "virtualKeypad") {
      // 方案 A 轻量化矢量兜底：还原 EBPro 内置 pt=36 ASCII/Unicode 组合键盘布局（零外链/零图片膨胀）
      div.classList.add("vk-fallback");
      const rows = [
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "BS"],
        ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "Clr"],
        ["A", "S", "D", "F", "G", "H", "J", "K", "L", "-", "Ent"],
        ["Shift", "Z", "X", "C", "V", "B", "N", "M", ".", "/", "Esc"],
      ];
      div.innerHTML = `<div class="vk-grid">${rows
        .map((r) => `<div class="vk-row">${r.map((k) => `<span class="vk-key${k.length > 1 ? " vk-fn" : ""}">${esc(k)}</span>`).join("")}</div>`)
        .join("")}</div>`;
    } else if (o.kind === "text") {
      const shownTxt = translateLabel(o.text || "");
      div.textContent = shownTxt;
      if (state.activeLang !== "L1" && shownTxt.length * 7 > Math.max(24, Number(o.w || 0)) + 16) {
        div.classList.add("lang-overflow-warn");
      }
    } else {
      const span = document.createElement("span");
      span.className = "obj-fallback-lbl";
      span.textContent = translateLabel(o.text || o.address || "");
      div.appendChild(span);
    }

    if (state.showAddrOverlay && o.address) {
      const tag = document.createElement("span");
      tag.className = "addr-overlay-tag";
      tag.textContent = o.address;
      div.appendChild(tag);
    }

    if (state.tryRun && ["bitSwitch", "wordSwitch", "lamp", "wordLamp", "button"].includes(o.kind)) {
      const addrKey = (o.address || o.id).trim().toUpperCase();
      const on = state.simBus.has(addrKey) ? Boolean(state.simBus.get(addrKey)) : (o.kind === "wordLamp" && o.text === "运行中");
      div.dataset.simAddr = addrKey;
      div.dataset.simState = on ? "ON" : "OFF";
      div.classList.add(on ? "sim-active-on" : "sim-active-off");
      if (!hasPic && (o.kind === "lamp" || o.kind === "wordLamp")) {
        div.classList.toggle("sim-off", !on);
      }
    }

    div.title = `${o.kind} · ${o.id}${o.address ? ` · ${o.address}` : ""}${o.text ? ` · ${o.text}` : ""}`;
    div.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (state.tryRun && ["bitSwitch", "wordSwitch", "lamp", "wordLamp", "button"].includes(o.kind)) {
        const addrKey = (o.address || o.id).trim().toUpperCase();
        const prev = Boolean(state.simBus.get(addrKey));
        state.simBus.set(addrKey, !prev);
      }
      state.selectedObjKey = key;
      renderCanvas(false);
      renderInspector();
    });
    return div;
  }

  function renderCanvas(autoFit = false) {
    const win = getActiveWindow();
    if (!win) {
      el.emptyState.hidden = false;
      el.stageWrap.hidden = true;
      el.activeTitle.textContent = "请打开工程或点击「涂布机示例」";
      el.activeDims.textContent = "";
      el.underlayPill.hidden = true;
      el.addrHlPill.hidden = true;
      return;
    }

    el.emptyState.hidden = true;
    el.stageWrap.hidden = false;
    el.activeTitle.textContent = `${win.id} | ${win.name || `窗口 ${win.id}`}`;
    el.activeDims.textContent = `${win.width} × ${win.height} · ${win.objects?.length || 0} 控件`;
    const underlays = win.underlay_slots || [];
    if (underlays.length) {
      el.underlayPill.textContent = `叠底窗口：${underlays.join(", ")}`;
      el.underlayPill.hidden = false;
    } else {
      el.underlayPill.hidden = true;
    }
    el.tryRunPill.hidden = !state.tryRun;

    const sel = resolveSelectedEntry();
    const highlightAddr = sel?.obj?.address ? sel.obj.address.trim().toUpperCase() : "";
    const allHits = highlightAddr ? findAddressAcrossProject(highlightAddr) : [];
    if (highlightAddr && allHits.length > 1) {
      el.addrHlPill.textContent = `全工程同址：${highlightAddr}（${allHits.length} 处）`;
      el.addrHlPill.hidden = false;
    } else {
      el.addrHlPill.hidden = true;
    }

    el.stage.style.backgroundColor = win.bg_color || "#D8E1ED";

    // 1. 渲染叠底窗口（如 W10 蓝顶栏与侧栏 PNG）+ 左侧导航栏快捷切换（受「底层窗」开关控制）
    const fragU = document.createDocumentFragment();
    let hasSidebarBackdrop = false;
    if (state.showUnderlay) {
      for (const uId of underlays) {
        const uWin = getWindowById(uId);
        if (!uWin) continue;
        for (const o of uWin.objects || []) {
          if (o.kind === "background" || isNonVisualObject(o)) continue;
          if (o.x <= 4 && o.y >= 56 && o.w >= 110 && o.w <= 160 && o.h >= 400) hasSidebarBackdrop = true;
          fragU.appendChild(createObjectNode(o, `underlay:${uId}:${o.id}`, true, highlightAddr));
        }
      }
    }
    if (hasSidebarBackdrop) {
      const navRail = document.createElement("div");
      navRail.className = "hmi-nav-rail";
      navRail.title = "工作台快捷导航（对应底窗左侧栏，点击直接切换业务窗口）";
      const navTargets = (state.archive?.scene?.windows || []).filter(
        (w) => !underlays.includes(w.id) && w.name && w.id !== 16
      );
      for (const tw of navTargets) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = `hmi-nav-btn${tw.id === win.id ? " active" : ""}`;
        b.textContent = tw.name;
        b.addEventListener("click", (ev) => {
          ev.stopPropagation();
          state.activeWindowId = tw.id;
          state.selectedObjKey = null;
          renderWindowList();
          renderCanvas(false);
          renderInspector();
        });
        navRail.appendChild(b);
      }
      fragU.appendChild(navRail);
    }
    el.layerUnderlay.replaceChildren(fragU);

    // 2. 渲染当前窗口业务控件（过滤隐藏/非可视触发对象）
    const fragM = document.createDocumentFragment();
    for (const o of win.objects || []) {
      if (o.kind === "background" || isNonVisualObject(o)) continue;
      fragM.appendChild(createObjectNode(o, `main:${o.id}`, false, highlightAddr));
    }
    el.layerObjects.replaceChildren(fragM);

    if (autoFit) {
      applyZoom(computeFitZoom(win.width, win.height));
    } else {
      applyZoom(state.zoom);
    }
  }

  function renderInspector() {
    const sel = resolveSelectedEntry();
    const win = getActiveWindow();

    if (!sel) {
      if (!win) {
        el.inspector.innerHTML = `
          <div class="insp-card">
            <div class="insp-title">检查器</div>
            <p class="insp-muted">导入 .cmtp / .emtp 工程后，点击任意控件查看原图缩略图、四宫格坐标与跨全工程地址反查。</p>
          </div>`;
        return;
      }
      const picHits = (win.objects || []).filter((o) => o.preview_image).length;
      el.inspector.innerHTML = `
        <div class="insp-card">
          <div class="insp-title"><span>当前窗口属性</span><span class="insp-mono">#${win.id}</span></div>
          <div class="insp-kv"><span class="insp-k">窗口名称</span><span class="insp-v">${esc(win.name || "-")}</span></div>
          <div class="insp-kv"><span class="insp-k">画面尺寸</span><span class="insp-v insp-mono">${win.width} × ${win.height}</span></div>
          <div class="insp-kv"><span class="insp-k">背景色</span><span class="insp-v insp-mono"><span class="swatch" style="background:${esc(win.bg_color || "#D8E1ED")}"></span>${esc(win.bg_color || "-")}</span></div>
          <div class="insp-kv"><span class="insp-k">叠底窗口</span><span class="insp-v insp-mono">${(win.underlay_slots || []).length ? win.underlay_slots.join(", ") : "无"}</span></div>
          <div class="insp-kv"><span class="insp-k">控件 / 原图</span><span class="insp-v insp-mono">${win.objects?.length || 0} / ${picHits}</span></div>
        </div>
        <div class="insp-card">
          <div class="insp-title">快捷提示</div>
          <p class="insp-muted">点击带地址控件自动触发跨全工程引用反查，支持一键跳转至其他窗口对应控件。</p>
        </div>`;
      return;
    }

    const { obj, scope, win: ownerWin } = sel;
    const allHits = obj.address ? findAddressAcrossProject(obj.address) : [];
    const thumbHtml = obj.preview_image
      ? `
        <div class="insp-card">
          <div class="insp-title"><span>原图缩略图</span><span class="insp-mono">PNG</span></div>
          <div class="insp-thumb-box"><img src="${picUrl(obj.preview_image)}" alt="原图预览" /></div>
          <div class="insp-kv"><span class="insp-k">资源键</span><span class="insp-v insp-mono">${esc(obj.preview_image)}</span></div>
        </div>`
      : "";

    const xrefHtml =
      allHits.length > 0
        ? `<div class="xref-list">
            ${allHits
              .map(
                (h) => `
              <button class="xref-btn" data-jump-win="${h.winId}" data-jump-obj="${esc(h.obj.id)}" type="button">
                <span>W${h.winId} · ${esc(h.obj.kind)}</span>
                <span class="insp-mono">${esc(h.obj.id)}</span>
              </button>`
              )
              .join("")}
          </div>`
        : "";

    el.inspector.innerHTML = `
      <div class="insp-card">
        <div class="insp-title">
          <span>${esc(obj.kind)}</span>
          <span class="insp-mono">${scope === "underlay" ? `叠底 W${ownerWin.id}` : `W${ownerWin.id}`}</span>
        </div>
        <div class="insp-kv"><span class="insp-k">对象 ID</span><span class="insp-v insp-mono">${esc(obj.id)}</span></div>
        <div class="insp-kv"><span class="insp-k">part_type</span><span class="insp-v insp-mono">0x${Number(obj.part_type || 0).toString(16).toUpperCase()} (${obj.part_type})</span></div>
        <div class="insp-kv" style="flex-direction:column;align-items:stretch;gap:4px">
          <label class="insp-k" for="insp-text">显示文本</label>
          <input id="insp-text" class="wb-input" type="text" value="${esc(obj.text || "")}" placeholder="${obj.text ? "" : "可输入新文本"}" />
        </div>
      </div>

      ${thumbHtml}

      <div class="insp-card">
        <div class="insp-title"><span>坐标与尺寸</span><span class="insp-mono">px</span></div>
        <div class="insp-grid-4">
          <div class="insp-num-box"><label for="insp-x">X</label><input id="insp-x" type="number" value="${Number(obj.x || 0)}" /></div>
          <div class="insp-num-box"><label for="insp-y">Y</label><input id="insp-y" type="number" value="${Number(obj.y || 0)}" /></div>
          <div class="insp-num-box"><label for="insp-w">W</label><input id="insp-w" type="number" min="4" value="${Number(obj.w || 0)}" /></div>
          <div class="insp-num-box"><label for="insp-h">H</label><input id="insp-h" type="number" min="4" value="${Number(obj.h || 0)}" /></div>
        </div>
      </div>

      <div class="insp-card">
        <div class="insp-title"><span>跨全工程地址反查</span><span class="insp-mono">${allHits.length ? `${allHits.length} 处引用` : "未绑定"}</span></div>
        ${
          obj.address
            ? `<div class="insp-kv" style="flex-direction:column;align-items:stretch;gap:4px">
                 <label class="insp-k" for="insp-addr">地址槽（回写前自动执行防呆互锁）</label>
                 <input id="insp-addr" class="wb-input insp-mono" type="text" value="${esc(obj.address)}" />
               </div>`
            : `<p class="insp-muted">该控件未识别到独立地址槽。</p>`
        }
        ${xrefHtml}
      </div>

      ${(() => {
        const aKey = String(obj.address || "").trim().toUpperCase();
        const plcInfo = aKey ? state.plcAnnotations.get(aKey) : null;
        if (!aKey) return "";
        return `<div class="insp-card plc-xray-card">
          <div class="insp-title"><span>PLC 侧透视卡</span><span class="insp-mono">${esc(aKey)}</span></div>
          ${
            plcInfo
              ? `<div class="insp-kv"><span class="insp-k">符号变量</span><span class="insp-v insp-mono">${esc(plcInfo.name)}</span></div>
                 <div class="insp-kv"><span class="insp-k">数据类型</span><span class="insp-v insp-mono">${esc(plcInfo.data_type)}</span></div>
                 <div class="insp-kv"><span class="insp-k">所属结构</span><span class="insp-v insp-mono">${esc(plcInfo.struct || "-")}</span></div>
                 <div class="insp-kv"><span class="insp-k">工艺注释</span><span class="insp-v">${esc(plcInfo.comment || "-")}</span></div>`
              : `<p class="insp-muted">尚未关联 PLC 符号注释。导入 CODESYS XML 或点表后自动透视变量名、类型与工艺注释。</p>`
          }
        </div>`;
      })()}`;

    const inspText = $("insp-text");
    if (inspText) {
      inspText.addEventListener("change", () => {
        const oldVal = obj.text || "";
        const nextVal = inspText.value;
        obj.text = nextVal;
        recordChange(ownerWin.id, obj.id, "text", oldVal, nextVal, "obj");
        renderCanvas(false);
      });
    }
    const inspAddr = $("insp-addr");
    if (inspAddr) {
      inspAddr.addEventListener("change", () => {
        const oldVal = obj.address || "";
        const nextVal = inspAddr.value.trim();
        obj.address = nextVal;
        recordChange(ownerWin.id, obj.id, "address", oldVal, nextVal, "obj");
        renderCanvas(false);
      });
    }

    ["x", "y", "w", "h"].forEach((field) => {
      const inp = $(`insp-${field}`);
      if (!inp) return;
      inp.addEventListener("change", () => {
        const oldVal = obj[field];
        const nextVal = Math.max(field === "w" || field === "h" ? 4 : 0, Math.round(Number(inp.value) || 0));
        obj[field] = nextVal;
        recordChange(ownerWin.id, obj.id, field, oldVal, nextVal, "obj");
        renderCanvas(false);
      });
    });

    el.inspector.querySelectorAll("[data-jump-win]").forEach((btn) => {
      btn.addEventListener("click", () => {
        jumpToWindowControl(Number(btn.dataset.jumpWin), btn.dataset.jumpObj);
      });
    });
  }

  function renderDomainView() {
    const arc = state.archive;
    if (!arc) {
      el.domainContent.innerHTML = `<div class="dom-card"><p class="insp-muted">请先打开工程以查看此数据域。</p></div>`;
      return;
    }
    const sc = arc.scene || {};
    const nat = arc.native || {};
    const tab = state.activeTab;

    if (tab === "project") {
      const winOptions = (sc.windows || [])
        .map((w) => `<option value="${w.id}"${w.id === sc.startup_window_id ? " selected" : ""}>W${w.id} · ${esc(w.name)}</option>`)
        .join("");
      const winRows = (sc.windows || [])
        .map(
          (w) => `
          <tr>
            <td class="insp-mono">W${w.id}</td>
            <td>${esc(w.name || "-")}</td>
            <td class="insp-mono">${w.width} × ${w.height}</td>
            <td class="insp-mono">${(w.underlay_slots || []).join(", ") || "无"}</td>
            <td><input type="color" data-win-bg="${w.id}" value="${/^#[0-9a-fA-F]{6}$/.test(w.bg_color || "") ? w.bg_color : "#D8E1ED"}" /> <span class="insp-mono">${esc(w.bg_color || "-")}</span></td>
            <td><button class="dom-link-btn" data-open-win="${w.id}" type="button">打开画面</button></td>
          </tr>`
        )
        .join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head"><h3>工程属性（支持在线修改并记入修改清单）</h3><span class="insp-mono">${esc(arc.format)}</span></div>
          <div class="dom-kpi-grid">
            <div class="dom-kpi"><div class="dom-kpi-label">文件名</div><div class="dom-kpi-val" style="font-size:13px">${esc(arc.file_name)}</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">EBPro 版本</div><div class="dom-kpi-val">${esc(nat.version_str || "-")}</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">分辨率</div><div class="dom-kpi-val">${sc.width} × ${sc.height}</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">起始窗口</div><select id="proj-startup-select" class="wb-select" style="margin-top:4px">${winOptions}</select></div>
            <div class="dom-kpi"><div class="dom-kpi-label">内嵌原图</div><div class="dom-kpi-val">${arc.picture_count || 0} 张</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">操作记录开关</div><div class="dom-kpi-val">${sc.operation_log_enabled === null ? "未定位" : sc.operation_log_enabled ? "开启" : "关闭"}</div></div>
          </div>
        </div>
        <div class="dom-card">
          <div class="dom-head"><h3>业务窗口背景与叠底槽</h3></div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>编号</th><th>窗口名称</th><th>尺寸</th><th>叠底槽</th><th>背景色</th><th>操作</th></tr></thead><tbody>${winRows}</tbody></table></div>
        </div>
        <div class="dom-card">
          <div class="dom-head"><h3>完整性指纹</h3></div>
          <div class="insp-kv"><span class="insp-k">文件 SHA-256</span><span class="insp-v insp-mono">${esc(nat.sha256 || "-")}</span></div>
          <div class="insp-kv"><span class="insp-k">Binding Audit (${esc(sc.binding_audit?.algorithm || "SHA-256")})</span><span class="insp-v insp-mono">${esc(sc.binding_audit?.digest || "-")}</span></div>
        </div>`;

      const selStartup = $("proj-startup-select");
      if (selStartup) {
        selStartup.addEventListener("change", () => {
          const oldVal = sc.startup_window_id;
          const nextVal = Number(selStartup.value);
          sc.startup_window_id = nextVal;
          recordChange(0, "project", "startup_window_id", oldVal, nextVal, "project");
        });
      }
      el.domainContent.querySelectorAll("[data-win-bg]").forEach((inp) => {
        inp.addEventListener("change", () => {
          const wid = Number(inp.dataset.winBg);
          const w = getWindowById(wid);
          if (!w) return;
          const oldVal = w.bg_color;
          w.bg_color = inp.value.toUpperCase();
          recordChange(wid, `W${wid}`, "bg_color", oldVal, w.bg_color, "win");
          renderDomainView();
        });
      });
      el.domainContent.querySelectorAll("[data-open-win]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.activeWindowId = Number(btn.dataset.openWin);
          switchTab("controls");
          renderWindowList();
          renderCanvas(true);
          renderInspector();
        });
      });
      return;
    }

    if (tab === "pictures") {
      const items = sc.pictures_index?.items || [];
      const q = state.picFilter.trim().toLowerCase();
      const shown = items.filter((it) => !q || it.guid.includes(q) || `${it.width}x${it.height}`.includes(q));
      const tiles = shown
        .slice(0, 120)
        .map(
          (it) => `
          <div class="pic-tile${state.selectedPicGuid === it.guid ? " active" : ""}" data-pic-guid="${esc(it.guid)}">
            <div class="pic-tile-img"><img src="${picUrl(it.guid)}" alt="${esc(it.guid)}" loading="lazy" /></div>
            <div class="pic-tile-meta"><span>${it.width}×${it.height}</span><span>${esc(it.raw_format)}</span></div>
          </div>`
        )
        .join("");
      let refCard = "";
      if (state.selectedPicGuid) {
        const g = state.selectedPicGuid;
        const refs = [];
        for (const w of sc.windows || []) {
          for (const o of w.objects || []) {
            const pk = o.preview_image || "";
            const pks = o.preview_images || [];
            if (pk.includes(g) || pks.some((k) => k.includes(g))) {
              refs.push({ winId: w.id, objId: o.id, kind: o.kind });
            }
          }
        }
        refCard = `
          <div class="dom-card">
            <div class="dom-head">
              <h3>选中原图引用反查：<span class="insp-mono">${esc(g)}</span></h3>
              <a class="wb-btn" href="${picUrl(g)}" download="${esc(g)}.png" style="text-decoration:none">下载 PNG</a>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${refs.map((r) => `<button class="dom-link-btn" data-jump-win="${r.winId}" data-jump-obj="${esc(r.objId)}" type="button">W${r.winId} · ${esc(r.objId)} (${esc(r.kind)})</button>`).join("") || `<span class="insp-muted">该原图可能被多状态图组引用或未在当前业务窗直接命中</span>`}
            </div>
          </div>`;
      }
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>内嵌图库浏览器（共 ${items.length} 张 PNG · 展示 ${Math.min(shown.length, 120)} 张）</h3>
            <input id="pic-filter-input" class="wb-input" style="width:220px" type="search" placeholder="筛选 GUID 或尺寸…" value="${esc(state.picFilter)}" />
          </div>
          <div class="pic-grid">${tiles || `<p class="insp-muted">当前工程无已提取原图。</p>`}</div>
        </div>
        ${refCard}`;
      $("pic-filter-input")?.addEventListener("input", (ev) => {
        state.picFilter = ev.target.value;
        renderDomainView();
      });
      el.domainContent.querySelectorAll("[data-pic-guid]").forEach((tile) => {
        tile.addEventListener("click", () => {
          state.selectedPicGuid = tile.dataset.picGuid;
          renderDomainView();
        });
      });
      el.domainContent.querySelectorAll("[data-jump-win]").forEach((btn) => {
        btn.addEventListener("click", () => jumpToWindowControl(Number(btn.dataset.jumpWin), btn.dataset.jumpObj));
      });
      return;
    }

    if (tab === "jsobj") {
      const realJs = [];
      for (const w of sc.windows || []) {
        for (const o of w.objects || []) {
          if (o.part_type === 0x68 || o.kind === "jsObject") {
            realJs.push({ key: `real:${w.id}:${o.id}`, winId: w.id, winName: w.name || `W${w.id}`, obj: o });
          }
        }
      }
      const tplItems = JS_TEMPLATES.map((t, idx) => ({ key: `tpl:${idx}`, idx, tpl: t }));
      const allKeys = [...realJs.map((x) => x.key), ...tplItems.map((x) => x.key)];
      if (!state.selectedJsKey || !allKeys.includes(state.selectedJsKey)) {
        state.selectedJsKey = allKeys[0] || null;
      }
      const activeReal = realJs.find((x) => x.key === state.selectedJsKey) || null;
      const activeTpl = tplItems.find((x) => x.key === state.selectedJsKey) || null;

      const realListHtml = realJs.length
        ? realJs
            .map(
              (item) => `
              <button class="md-list-item${item.key === state.selectedJsKey ? " active" : ""}" data-js-key="${esc(item.key)}" type="button">
                <span class="md-item-id">W${item.winId}</span>
                <span class="md-item-name">${esc(item.obj.text || item.obj.id)}</span>
                <span class="md-item-meta">0x68</span>
              </button>`
            )
            .join("")
        : `<div class="md-empty-hint">工程暂未检出原生 0x68 元件</div>`;

      const tplListHtml = tplItems
        .map(
          (item) => `
          <button class="md-list-item${item.key === state.selectedJsKey ? " active" : ""}" data-js-key="${esc(item.key)}" type="button">
            <span class="md-item-id">T${item.idx + 1}</span>
            <span class="md-item-name">${esc(item.tpl.name)}</span>
            <span class="md-item-meta">模板</span>
          </button>`
        )
        .join("");

      const activeCode = activeReal
        ? (activeReal.obj.js_code || "// JS Object (part_type=0x68)")
        : activeTpl
          ? activeTpl.tpl.code
          : "";
      const activeLines = String(activeCode).split(/\r?\n/);
      const numberedCode = activeLines
        .map((line, i) => `<div class="md-code-line"><span class="md-ln">${i + 1}</span><span class="md-lc">${esc(line || " ")}</span></div>`)
        .join("");

      const detailHead = activeReal
        ? `<div><div class="md-detail-title">W${activeReal.winId} · ${esc(activeReal.obj.id)} (${esc(activeReal.obj.text || "JS Object")})</div><div class="md-detail-sub">原生 JS 元件（part_type=0x68）· 所在窗口：${esc(activeReal.winName)} · ${activeLines.length} 行</div></div>
           <div class="md-detail-actions">
             <button class="wb-btn" id="btn-js-jump-win" data-jump-win="${activeReal.winId}" data-jump-obj="${esc(activeReal.obj.id)}" type="button">跳转画布</button>
             <button class="wb-btn wb-btn-primary" id="btn-js-copy-code" type="button">复制源码</button>
           </div>`
        : activeTpl
          ? `<div><div class="md-detail-title">${esc(activeTpl.tpl.name)}</div><div class="md-detail-sub">${esc(activeTpl.tpl.desc)} · ${activeLines.length} 行</div></div>
             <div class="md-detail-actions">
               <span class="wb-pill">离线 Canvas 模板</span>
               <button class="wb-btn wb-btn-primary" id="btn-js-copy-code" type="button">复制模板代码</button>
             </div>`
          : `<div class="md-detail-title">请选择左侧 JS 元件或模板</div>`;

      el.domainContent.innerHTML = `
        <div class="md-split">
          <aside class="md-left">
            <div class="md-group-label">工程内真实 JS 元件 (${realJs.length})</div>
            <div class="md-list-part">${realListHtml}</div>
            <div class="md-group-label">离线 Canvas 模板 (${tplItems.length})</div>
            <div class="md-list-part">${tplListHtml}</div>
          </aside>
          <section class="md-right">
            <div class="md-detail-head">${detailHead}</div>
            <div class="md-code-wrap">${numberedCode}</div>
          </section>
        </div>`;

      el.domainContent.querySelectorAll("[data-js-key]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedJsKey = btn.dataset.jsKey;
          renderDomainView();
        });
      });
      $("btn-js-jump-win")?.addEventListener("click", (ev) => {
        const b = ev.currentTarget;
        jumpToWindowControl(Number(b.dataset.jumpWin), b.dataset.jumpObj);
      });
      $("btn-js-copy-code")?.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(activeCode);
          showToast("已复制 JS 源码");
        } catch {
          showToast("剪贴板不可用");
        }
      });
      return;
    }

    if (tab === "devices") {
      const rows = (sc.devices || [])
        .map((d, i) => `<tr><td class="insp-mono">${i + 1}</td><td>${esc(d.name || d.driver || "-")}</td><td>${esc(d.driver || d.kind || "-")}</td><td class="insp-mono">${esc(d.station ?? "-")}</td><td class="insp-mono">${esc(d.protocol || "内置/未标定")}</td></tr>`)
        .join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head"><h3>设备清单（${(sc.devices || []).length}）</h3><span class="wb-pill">${sc.operation_log_enabled ? "操作记录：开" : "操作记录：关/未定位"}</span></div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>设备名称</th><th>类型/驱动</th><th>站号</th><th>协议线索</th></tr></thead><tbody>${rows || `<tr><td colspan="5" class="insp-muted">暂无设备记录</td></tr>`}</tbody></table></div>
        </div>`;
      return;
    }

    if (tab === "tags") {
      const q = state.tagFilter.trim().toLowerCase();
      const symTags = sc.symbolic_tags || [];
      const ctrlBindings = [];
      for (const w of sc.windows || []) {
        for (const o of w.objects || []) {
          if (o.address) {
            ctrlBindings.push({ winId: w.id, winName: w.name || "", objId: o.id, kind: o.kind, address: o.address, text: o.text || "" });
          }
        }
      }
      const matchFn = (txt, query) => (window.WVS_PINYIN ? window.WVS_PINYIN.matches(txt, query) : String(txt || "").toLowerCase().includes(query));
      const symShown = symTags.filter((t) => !q || matchFn(t.name || "", q) || String(t.data_type || "").toLowerCase().includes(q));
      const ctrlShown = ctrlBindings.filter((b) => !q || b.address.toLowerCase().includes(q) || matchFn(b.winName, q) || matchFn(b.text, q) || `w${b.winId}`.includes(q));

      const symRows = symShown
        .slice(0, 300)
        .map((t, i) => `<tr><td class="insp-mono">${i + 1}</td><td class="insp-mono">${esc(t.name || "-")}</td><td class="insp-mono">${esc(t.data_type || "-")}</td></tr>`)
        .join("");
      const ctrlRows = ctrlShown
        .slice(0, 300)
        .map((b, i) => `<tr><td class="insp-mono">${i + 1}</td><td><button class="dom-link-btn" data-jump-win="${b.winId}" data-jump-obj="${esc(b.objId)}" type="button">W${b.winId} · ${esc(b.objId)}</button></td><td>${esc(b.kind)}</td><td class="insp-mono">${esc(b.address)}</td><td>${esc(b.text || "-")}</td></tr>`)
        .join("");

      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>符号标签（${symShown.length} / ${symTags.length}）</h3>
            <div style="display:flex;gap:8px;align-items:center">
              <input id="tag-filter-input" class="wb-input" style="width:220px" type="search" placeholder="筛选窗口/地址/符号名…" value="${esc(state.tagFilter)}" />
              <input id="missing-ref-input" type="file" accept=".xml,.csv,.xlsx" hidden />
              <button id="btn-missing-tag-scan" class="wb-btn wb-btn-accent" type="button">缺失标签 Top-3 修复</button>
              <button id="btn-export-tags-csv" class="wb-btn" type="button">导出符号 CSV</button>
              <button id="btn-export-bind-csv" class="wb-btn" type="button">导出绑定 CSV</button>
            </div>
          </div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>符号名称</th><th>数据类型</th></tr></thead><tbody>${symRows || `<tr><td colspan="3" class="insp-muted">当前工程无 CODESYS 符号标签</td></tr>`}</tbody></table></div>
        </div>
        ${
          state.missingTagResult
            ? `<div class="dom-card">
                 <div class="dom-head">
                   <h3>缺失符号标签模糊修复推荐（共 ${state.missingTagResult.missing_count} 项缺失 / 参考库 ${state.missingTagResult.reference_count} 条）</h3>
                   <button id="btn-apply-missing-fixes" class="wb-btn wb-btn-primary" type="button">装入已选推荐至修改清单</button>
                 </div>
                 <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>缺失标签</th><th>Top-3 相似度候选（点击选择）</th></tr></thead><tbody>${(state.missingTagResult.items || []).map((it, idx) => `<tr><td class="insp-mono" style="color:var(--red)">${esc(it.missing_tag)}</td><td>${(it.candidates || []).map((c, ci) => `<label style="display:inline-flex;align-items:center;gap:4px;margin-right:12px;font-family:var(--font-mono);font-size:11.5px"><input type="radio" name="fix_${idx}" value="${esc(c.tag)}" data-orig="${esc(it.missing_tag)}"${ci === 0 ? " checked" : ""} />${esc(c.tag)} <span class="wb-pill">${Math.round(c.score * 100)}%</span></label>`).join("") || `<span class="insp-muted">无高相似候选</span>`}</td></tr>`).join("")}</tbody></table></div>
               </div>`
            : ""
        }
        <div class="dom-card">
          <div class="dom-head"><h3>画面控件地址绑定清单（${ctrlShown.length} / ${ctrlBindings.length} · 点击跨页跳转）</h3></div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>位置（点击跳转）</th><th>控件类型</th><th>地址</th><th>文本</th></tr></thead><tbody>${ctrlRows || `<tr><td colspan="5" class="insp-muted">无匹配地址绑定</td></tr>`}</tbody></table></div>
        </div>
        <div class="dom-card">
          <div class="dom-head">
            <h3>多语言二维矩阵表（L1 ~ L4）</h3>
            <button id="btn-export-lang-csv" class="wb-btn" type="button">导出多语言 CSV</button>
          </div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>L1 (中文原文)</th><th>L2 (EN)</th><th>L3 (JP)</th><th>L4 (DE)</th></tr></thead><tbody>${Object.entries(LANG_PREVIEW_MAP).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v.L2)}</td><td>${esc(v.L3)}</td><td>${esc(v.L4)}</td></tr>`).join("")}</tbody></table></div>
        </div>`;
      $("btn-export-lang-csv")?.addEventListener("click", () => {
        downloadCsv("multilang_matrix_l1_l4.csv", ["L1", "L2", "L3", "L4"], Object.entries(LANG_PREVIEW_MAP).map(([k, v]) => [k, v.L2, v.L3, v.L4]));
      });

      $("btn-missing-tag-scan")?.addEventListener("click", () => $("missing-ref-input")?.click());
      $("missing-ref-input")?.addEventListener("change", async (ev) => {
        const f = ev.target.files?.[0];
        if (!f || !state.archive) return;
        const fd = new FormData();
        fd.append("file", f);
        try {
          const r1 = await fetch("/api/udt/cluster-upload?page_size=200", { method: "POST", body: fd });
          const b1 = await r1.json();
          const refs = (b1.rows_sample || []).map((x) => x.name).filter(Boolean);
          const r2 = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/missing-tags-suggest`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ reference_tags: refs, top_k: 3 }),
          });
          state.missingTagResult = await r2.json();
          renderDomainView();
          showToast(`扫描完成：检出 ${state.missingTagResult.missing_count} 项缺失标签`);
        } catch (err) {
          showToast(`扫描失败：${err.message}`, 3600);
        }
      });
      $("btn-apply-missing-fixes")?.addEventListener("click", () => {
        const checked = el.domainContent.querySelectorAll('input[type="radio"]:checked');
        let cnt = 0;
        checked.forEach((inp) => {
          recordChange(0, "symbolic_tag", "tag_rename", inp.dataset.orig || "", inp.value || "", "project");
          cnt += 1;
        });
        if (cnt) {
          toggleDrawer(true);
          showToast(`已装入 ${cnt} 条缺失标签修复建议至修改清单`);
        }
      });

      const tf = $("tag-filter-input");
      if (tf) {
        tf.addEventListener("input", () => {
          state.tagFilter = tf.value;
          renderDomainView();
          const nf = $("tag-filter-input");
          if (nf) {
            nf.focus();
            nf.setSelectionRange(nf.value.length, nf.value.length);
          }
        });
      }
      $("btn-export-tags-csv")?.addEventListener("click", () => {
        downloadCsv("symbolic_tags.csv", ["name", "data_type"], symTags.map((t) => [t.name || "", t.data_type || ""]));
      });
      $("btn-export-bind-csv")?.addEventListener("click", () => {
        downloadCsv("control_bindings.csv", ["window_id", "window_name", "obj_id", "kind", "address", "text"], ctrlBindings.map((b) => [b.winId, b.winName, b.objId, b.kind, b.address, b.text]));
      });
      el.domainContent.querySelectorAll("[data-jump-win]").forEach((btn) => {
        btn.addEventListener("click", () => jumpToWindowControl(Number(btn.dataset.jumpWin), btn.dataset.jumpObj));
      });
      return;
    }

    if (tab === "alarms") {
      const q = state.alarmFilter.trim().toLowerCase();
      const all = sc.alarms || [];
      const matchFn = (txt, query) => (window.WVS_PINYIN ? window.WVS_PINYIN.matches(txt, query) : String(txt || "").toLowerCase().includes(query));
      const shown = all.filter((a) => !q || matchFn(a.message || a.content || "", q) || String(a.event_id ?? "").includes(q));
      const rows = shown
        .map((a, i) => `<tr><td class="insp-mono">${i + 1}</td><td class="insp-mono">${esc(a.event_id ?? a.id ?? "-")}</td><td>${esc(a.message || a.content || "-")}</td><td class="insp-mono">${esc(a.trigger_type || "-")}</td><td class="insp-mono">${esc(a.address || "-")}</td></tr>`)
        .join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>报警清单（${shown.length} / ${all.length}）</h3>
            <div style="display:flex;gap:8px">
              <input id="alarm-filter-input" class="wb-input" style="width:220px" type="search" placeholder="筛选报警文案或ID…" value="${esc(state.alarmFilter)}" />
              <button id="btn-export-alarms-csv" class="wb-btn" type="button">导出 CSV</button>
            </div>
          </div>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>ID</th><th>报警文本</th><th>触发方式</th><th>地址线索</th></tr></thead><tbody>${rows || `<tr><td colspan="5" class="insp-muted">当前工程未配置报警条目</td></tr>`}</tbody></table></div>
        </div>`;
      const af = $("alarm-filter-input");
      if (af) {
        af.addEventListener("input", () => {
          state.alarmFilter = af.value;
          renderDomainView();
          const nf = $("alarm-filter-input");
          if (nf) {
            nf.focus();
            nf.setSelectionRange(nf.value.length, nf.value.length);
          }
        });
      }
      $("btn-export-alarms-csv")?.addEventListener("click", () => {
        downloadCsv("alarms.csv", ["event_id", "message", "trigger_type", "address"], all.map((a) => [a.event_id ?? a.id ?? "", a.message || a.content || "", a.trigger_type || "", a.address || ""]));
      });
      return;
    }

    if (tab === "macros") {
      const allMacros = sc.macros || [];
      if (!allMacros.length) {
        el.domainContent.innerHTML = `<div class="dom-card"><p class="insp-muted">当前工程未包含宏指令。</p></div>`;
        return;
      }
      const q = (state.macroFilter || "").trim().toLowerCase();
      const matchFn = (txt, query) => (window.WVS_PINYIN ? window.WVS_PINYIN.matches(txt, query) : String(txt || "").toLowerCase().includes(query));
      const filtered = allMacros
        .map((m, idx) => ({ m, idx }))
        .filter(({ m }) => !q || String(m.sequence ?? "").includes(q) || matchFn(m.name || "", q));
      if (filtered.length && !filtered.some((x) => x.idx === state.selectedMacroIdx)) {
        state.selectedMacroIdx = filtered[0].idx;
      }
      const activeMacro = allMacros[state.selectedMacroIdx] || allMacros[0];
      const src = String(activeMacro.source || "");
      const lines = src.split(/\r?\n/);
      const cq = (state.macroCodeFilter || "").trim().toLowerCase();
      const hitCount = cq ? lines.filter((l) => l.toLowerCase().includes(cq)).length : 0;

      const listHtml = filtered
        .map(({ m, idx }) => {
          const lnCnt = String(m.source || "").split(/\r?\n/).length;
          return `
            <button class="md-list-item${idx === state.selectedMacroIdx ? " active" : ""}" data-macro-idx="${idx}" type="button">
              <span class="md-item-id">#${esc(m.sequence)}</span>
              <span class="md-item-name">${esc(m.name || "未命名宏")}</span>
              <span class="md-item-meta">${lnCnt}行</span>
            </button>`;
        })
        .join("");

      const numberedCode = lines
        .map((line, i) => {
          const hit = cq && line.toLowerCase().includes(cq);
          return `<div class="md-code-line${hit ? " hit" : ""}"><span class="md-ln">${i + 1}</span><span class="md-lc">${esc(line || " ")}</span></div>`;
        })
        .join("");

      el.domainContent.innerHTML = `
        <div class="md-split" id="macro-split" tabindex="0">
          <aside class="md-left">
            <div class="md-search-box">
              <input id="macro-search-input" class="wb-input" type="search" placeholder="搜宏名 / #ID / 拼音如 qx…" value="${esc(state.macroFilter)}" />
            </div>
            <div class="md-list-scroll" id="macro-list">${listHtml || `<div class="md-empty-hint">无匹配宏指令</div>`}</div>
            <div class="md-left-foot">${filtered.length} / ${allMacros.length} 个宏 · 支持 ↑/↓ 键秒切</div>
          </aside>
          <section class="md-right">
            <div class="md-detail-head">
              <div>
                <div class="md-detail-title">#${esc(activeMacro.sequence)} · ${esc(activeMacro.name || "未命名宏")}</div>
                <div class="md-detail-sub">${activeMacro.periodic_ms ? `周期 ${activeMacro.periodic_ms} ms` : (activeMacro.schedule ? esc(activeMacro.schedule) : "按触发/调度未标定")} · 共 ${lines.length} 行${cq ? ` · 命中 ${hitCount} 行` : ""}</div>
              </div>
              <div class="md-detail-actions">
                <input id="macro-code-search" class="wb-input" style="width:160px;height:26px" type="search" placeholder="代码内搜索…" value="${esc(state.macroCodeFilter)}" />
                <button class="wb-btn wb-btn-primary" id="btn-copy-active-macro" type="button">复制源码</button>
              </div>
            </div>
            <div class="md-code-wrap" id="macro-code-view">${numberedCode}</div>
          </section>
        </div>`;

      const macroSearch = $("macro-search-input");
      if (macroSearch) {
        macroSearch.addEventListener("input", () => {
          const pos = macroSearch.selectionStart;
          state.macroFilter = macroSearch.value;
          renderDomainView();
          const ni = $("macro-search-input");
          if (ni) { ni.focus(); ni.setSelectionRange(pos, pos); }
        });
      }
      const codeSearch = $("macro-code-search");
      if (codeSearch) {
        codeSearch.addEventListener("input", () => {
          const pos = codeSearch.selectionStart;
          state.macroCodeFilter = codeSearch.value;
          renderDomainView();
          const ni = $("macro-code-search");
          if (ni) { ni.focus(); ni.setSelectionRange(pos, pos); }
        });
      }
      el.domainContent.querySelectorAll("[data-macro-idx]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedMacroIdx = Number(btn.dataset.macroIdx);
          renderDomainView();
        });
      });
      $("macro-split")?.addEventListener("keydown", (ev) => {
        if (ev.target.tagName === "INPUT") return;
        if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
        ev.preventDefault();
        const pos = filtered.findIndex((x) => x.idx === state.selectedMacroIdx);
        if (pos < 0) return;
        const nextPos = ev.key === "ArrowDown"
          ? Math.min(filtered.length - 1, pos + 1)
          : Math.max(0, pos - 1);
        state.selectedMacroIdx = filtered[nextPos].idx;
        renderDomainView();
      });
      $("btn-copy-active-macro")?.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(src);
          showToast(`已复制宏 ${activeMacro.name || activeMacro.sequence}`);
        } catch {
          showToast("剪贴板不可用");
        }
      });
      return;
    }

    if (tab === "others") {
      if (state.otherSubTab === "jsobj") state.otherSubTab = "datalogs";
      const subBar = `
        <div class="dom-subtabs">
          <button class="dom-subtab${state.otherSubTab === "datalogs" ? " active" : ""}" data-sub="datalogs" type="button">资料取样 (${(sc.datalogs || []).length})</button>
          <button class="dom-subtab${state.otherSubTab === "recipes" ? " active" : ""}" data-sub="recipes" type="button">配方数据库 (${(sc.recipes || []).length})</button>
          <button class="dom-subtab${state.otherSubTab === "oplog" ? " active" : ""}" data-sub="oplog" type="button">操作记录总开关</button>
          <button class="dom-subtab${state.otherSubTab === "syswins" ? " active" : ""}" data-sub="syswins" type="button">系统窗口 (${(sc.system_windows || []).length})</button>
        </div>`;
      let body = "";
      if (state.otherSubTab === "datalogs") {
        const rows = (sc.datalogs || [])
          .map((d, i) => `<tr><td class="insp-mono">${i + 1}</td><td>${esc(d.name || "-")}</td><td class="insp-mono">${(d.channels || []).length}</td><td class="insp-mono">${esc(d.mode || "uncalibrated")}</td></tr>`)
          .join("");
        body = `<div class="dom-card"><div class="dom-head"><h3>资料取样组</h3><button id="btn-export-dl-csv" class="wb-btn" type="button">导出 CSV</button></div><div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>取样组名</th><th>通道数</th><th>模式</th></tr></thead><tbody>${rows || `<tr><td colspan="4" class="insp-muted">无资料取样</td></tr>`}</tbody></table></div></div>`;
      } else if (state.otherSubTab === "recipes") {
        const rows = (sc.recipes || [])
          .map((r, i) => `<tr><td class="insp-mono">${i + 1}</td><td>${esc(r.name || "-")}</td><td class="insp-mono">${(r.fields || []).map((f) => f.name || f).join(", ") || "-"}</td><td class="insp-mono">${(r.rows || []).length}</td></tr>`)
          .join("");
        body = `<div class="dom-card"><div class="dom-head"><h3>配方数据库</h3><button id="btn-export-rcp-csv" class="wb-btn" type="button">导出 CSV</button></div><div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>配方表名</th><th>字段</th><th>记录行数</th></tr></thead><tbody>${rows || `<tr><td colspan="4" class="insp-muted">无配方表</td></tr>`}</tbody></table></div></div>`;
      } else if (state.otherSubTab === "oplog") {
        body = `<div class="dom-card"><div class="dom-head"><h3>全局操作记录总开关</h3></div><div class="insp-kv"><span class="insp-k">当前状态</span><span class="wb-pill">${sc.operation_log_enabled === null ? "未定位" : sc.operation_log_enabled ? "已开启" : "已关闭"}</span></div><p class="insp-muted" style="margin-top:8px">通过已实证跨版本唯一签名只读解析（兼容 0x1D7 / 0x1EC）。</p></div>`;
      } else {
        const sysList = sc.system_windows || [];
        const sq = (state.sysWinFilter || "").trim().toLowerCase();
        const matchFn = (txt, query) => (window.WVS_PINYIN ? window.WVS_PINYIN.matches(txt, query) : String(txt || "").toLowerCase().includes(query));
        const filteredSys = sysList.filter((sw) => !sq || String(sw.id).includes(sq) || matchFn(sw.name || "", sq));
        if (filteredSys.length && !filteredSys.some((sw) => sw.id === state.selectedSysWinId)) {
          const prefer = filteredSys.find((sw) => /keypad/i.test(sw.name || "")) || filteredSys[0];
          state.selectedSysWinId = prefer.id;
        }
        const activeSys = sysList.find((sw) => sw.id === state.selectedSysWinId) || sysList[0] || null;
        const sysListHtml = filteredSys
          .map(
            (sw) => `
            <button class="md-list-item${activeSys && sw.id === activeSys.id ? " active" : ""}" data-syswin-id="${sw.id}" type="button">
              <span class="md-item-id">${sw.id}</span>
              <span class="md-item-name">${esc(sw.name || `系统窗 ${sw.id}`)}</span>
              <span class="md-item-meta">${(sw.objects || []).length || sw.widget_count || 0}</span>
            </button>`
          )
          .join("");
        const swW = activeSys ? (activeSys.width || sc.width || 800) : 800;
        const swH = activeSys ? (activeSys.height || sc.height || 480) : 480;
        body = `
          <div class="md-split" id="syswin-split">
            <aside class="md-left">
              <div class="md-search-box">
                <input id="syswin-search-input" class="wb-input" type="search" placeholder="筛选系统窗 / ID / Keypad…" value="${esc(state.sysWinFilter)}" />
              </div>
              <div class="md-list-scroll">${sysListHtml || `<div class="md-empty-hint">无匹配系统窗口</div>`}</div>
              <div class="md-left-foot">${filteredSys.length} / ${sysList.length} 个系统窗口</div>
            </aside>
            <section class="md-right">
              <div class="md-detail-head">
                <div>
                  <div class="md-detail-title">${activeSys ? `${activeSys.id} · ${esc(activeSys.name || "系统窗口")}` : "无系统窗口"}</div>
                  <div class="md-detail-sub">${activeSys ? `${swW} × ${swH} · ${(activeSys.objects || []).length} 个已解析控件` : ""}</div>
                </div>
                <div class="md-detail-actions">
                  <span class="wb-pill wb-pill-warn">系统窗口 · 只读</span>
                  <button class="wb-btn" id="btn-back-biz-win" type="button">返回上次业务窗口</button>
                </div>
              </div>
              <div class="syswin-preview-viewport" id="syswin-preview-viewport">
                <div class="wb-stage syswin-stage" id="syswin-preview-stage" style="width:${swW}px;height:${swH}px;background:${activeSys?.bg_color || "#E2E8F0"}"></div>
              </div>
            </section>
          </div>`;
      }
      el.domainContent.innerHTML = subBar + body;
      if (state.otherSubTab === "syswins") {
        const activeSys = (sc.system_windows || []).find((sw) => sw.id === state.selectedSysWinId) || (sc.system_windows || [])[0] || null;
        const stage = $("syswin-preview-stage");
        const vp = $("syswin-preview-viewport");
        if (activeSys && stage && vp) {
          const frag = document.createDocumentFragment();
          for (const o of activeSys.objects || []) {
            if (o.kind === "background" || isNonVisualObject(o)) continue;
            frag.appendChild(createObjectNode(o, `sys:${activeSys.id}:${o.id}`, true, ""));
          }
          stage.replaceChildren(frag);
          const swW = activeSys.width || sc.width || 800;
          const swH = activeSys.height || sc.height || 480;
          const availW = Math.max(320, vp.clientWidth - 40);
          const availH = Math.max(220, vp.clientHeight - 40);
          const scale = Math.min(1.4, availW / swW, availH / swH);
          stage.style.transform = `scale(${scale.toFixed(3)})`;
          stage.style.transformOrigin = "center center";
        }
        const swSearch = $("syswin-search-input");
        if (swSearch) {
          swSearch.addEventListener("input", () => {
            const pos = swSearch.selectionStart;
            state.sysWinFilter = swSearch.value;
            renderDomainView();
            const ni = $("syswin-search-input");
            if (ni) { ni.focus(); ni.setSelectionRange(pos, pos); }
          });
        }
        el.domainContent.querySelectorAll("[data-syswin-id]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.selectedSysWinId = Number(btn.dataset.syswinId);
            renderDomainView();
          });
        });
        $("btn-back-biz-win")?.addEventListener("click", () => {
          if (state.lastBusinessWinId != null) state.activeWindowId = state.lastBusinessWinId;
          state.winGroup = "business";
          if (el.winGroup) el.winGroup.value = "business";
          switchTab("controls");
          renderWindowList();
          renderCanvas(true);
        });
      }
      el.domainContent.querySelectorAll("[data-sub]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.otherSubTab = btn.dataset.sub;
          renderDomainView();
        });
      });
      $("btn-export-dl-csv")?.addEventListener("click", () => {
        downloadCsv("datalogs.csv", ["name", "channel_count"], (sc.datalogs || []).map((d) => [d.name || "", (d.channels || []).length]));
      });
      $("btn-export-rcp-csv")?.addEventListener("click", () => {
        downloadCsv("recipes.csv", ["name", "field_count", "row_count"], (sc.recipes || []).map((r) => [r.name || "", (r.fields || []).length, (r.rows || []).length]));
      });
      return;
    }

    if (tab === "remap") {
      const rr = state.remapResult;
      const sum = rr?.summary || { total: 0, green: 0, yellow: 0, red: 0, ops_count: 0 };
      const rowsHtml = (rr?.items || [])
        .map(
          (it) => `
          <tr>
            <td class="insp-mono">${it.rowIndex}</td>
            <td><span class="tl-pill tl-${esc(it.status)}">${it.status === "green" ? "自动匹配" : it.status === "yellow" ? "待确认" : "冲突拦截"}</span></td>
            <td>${esc(it.name || "-")}</td>
            <td class="insp-mono">${esc(it.oldAddress || "-")} → ${esc(it.newAddress || "-")}</td>
            <td>${esc(it.reason || "")}</td>
          </tr>`
        )
        .join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>跨品牌 PLC 点表导入与换型搬家预演（Dry-Run · 内置 ${state.drivers.length || 20} 款驱动规则）</h3>
            <div style="display:flex;gap:8px;align-items:center">
              <input id="remap-file-input" type="file" accept=".csv,.tsv,.xlsx,.xml,.txt" hidden />
              <input id="udt-file-input" type="file" accept=".xml,.csv,.xlsx" hidden />
              <button id="btn-udt-upload" class="wb-btn" type="button">UDT 聚类预览</button>
              <button id="btn-remap-upload" class="wb-btn wb-btn-primary" type="button">导入点表 (CSV/XLSX/XML)</button>
              <button id="btn-remap-load-ops" class="wb-btn" type="button"${sum.ops_count ? "" : " disabled"}>一键装入修改清单 (${sum.ops_count})</button>
            </div>
          </div>
          <p class="insp-muted" style="margin:0 0 10px">自动兼容 UTF-8 / GBK / GB18030 编码及西门子 TIA / 三菱 GX（含 X/Y 八进制）/ 汇川 AutoShop / CODESYS XML 表头。导入后先执行红黄绿冲突预演，确认后装入修改清单即可原位回写。</p>
          ${
            rr
              ? `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
                   <span class="wb-pill">格式：${esc(rr.format)} (${esc(rr.encoding)})</span>
                   <span class="tl-pill tl-green">自动匹配 ${sum.green}</span>
                   <span class="tl-pill tl-yellow">待确认 ${sum.yellow}</span>
                   <span class="tl-pill tl-red">冲突拦截 ${sum.red}</span>
                 </div>`
              : ""
          }
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>#</th><th>状态</th><th>变量名</th><th>地址映射</th><th>预演说明</th></tr></thead><tbody>${rowsHtml || `<tr><td colspan="5" class="insp-muted">请点击右上角导入点表文件开始预演</td></tr>`}</tbody></table></div>
        </div>
        ${
          state.udtResult
            ? `<div class="dom-card">
                 <div class="dom-head">
                   <h3>CODESYS UDT 二级语义分页聚类预览（共 ${state.udtResult.total_tags} 标签 / ${state.udtResult.total_groups} 页 · 每页 ≤24 点）</h3>
                   <div style="display:flex;gap:8px;align-items:center">
                     <span class="wb-pill">目标机型：cMT3169X (1920×1080)</span>
                     <button id="btn-udt-build-preview" class="wb-btn wb-btn-primary" type="button">一键建屏并预览</button>
                   </div>
                 </div>
                 <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>语义分组/页码</th><th>点数</th><th>位(BOOL)</th><th>字(Word)</th><th>字段样例</th></tr></thead><tbody>${(state.udtResult.groups || []).map((g) => `<tr><td class="insp-mono">${esc(g.group)}</td><td class="insp-mono">${g.count}</td><td class="insp-mono">${g.bit_count}</td><td class="insp-mono">${g.word_count}</td><td class="insp-mono">${esc((g.samples || []).map((s) => s.name.split(".").pop()).join(", "))}</td></tr>`).join("")}</tbody></table></div>
                 ${
                   state.udtBuildPreview
                     ? `<div style="margin-top:12px;padding-top:12px;border-top:1px solid var(--line)">
                          <div class="insp-title"><span>已生成 ${esc(state.udtBuildPreview.model)} 预览工程</span><span class="insp-mono">${state.udtBuildPreview.window_count} 页 · ${state.udtBuildPreview.resolution.width}×${state.udtBuildPreview.resolution.height}</span></div>
                          <div style="display:flex;gap:8px;flex-wrap:wrap">${(state.udtBuildPreview.ir?.windows || []).map((w) => `<span class="wb-pill">W${w.id} ${esc(w.title)}（${(w.widgets || []).length} 点）</span>`).join("")}</div>
                        </div>`
                     : ""
                 }
               </div>`
            : ""
        }`;
      $("btn-udt-build-preview")?.addEventListener("click", async () => {
        const rows = state.udtResult?.rows_sample || (state.udtResult?.groups || []).flatMap((g) => g.items || g.samples || []);
        if (!rows.length) return;
        const resp = await fetch("/api/udt/build-cmt3169x", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ rows, project_name: "UDT_cMT3169X_Preview" }),
        });
        state.udtBuildPreview = await resp.json();
        renderDomainView();
        showToast(`已生成 ${state.udtBuildPreview.window_count} 页 cMT3169X 工程预览`);
      });
      $("btn-udt-upload")?.addEventListener("click", () => $("udt-file-input")?.click());
      $("udt-file-input")?.addEventListener("change", async (ev) => {
        const f = ev.target.files?.[0];
        if (!f) return;
        const fd = new FormData();
        fd.append("file", f);
        try {
          const resp = await fetch("/api/udt/cluster-upload", { method: "POST", body: fd });
          const body = await resp.json();
          if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
          state.udtResult = body;
          renderDomainView();
          showToast(`已完成 UDT 聚类：${body.total_tags} 标签 / ${body.total_groups} 组`);
        } catch (err) {
          showToast(`UDT 聚类失败：${err.message}`, 3600);
        }
      });
      $("btn-remap-upload")?.addEventListener("click", () => $("remap-file-input")?.click());
      $("remap-file-input")?.addEventListener("change", async (ev) => {
        const f = ev.target.files?.[0];
        if (!f || !state.archive) return;
        const fd = new FormData();
        fd.append("file", f);
        try {
          const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/remap-dry-run`, { method: "POST", body: fd });
          const body = await resp.json();
          if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
          state.remapResult = body;
          renderDomainView();
          showToast(`预演完成：绿 ${body.summary.green} / 黄 ${body.summary.yellow} / 红 ${body.summary.red}`);
        } catch (err) {
          showToast(`点表预演失败：${err.message}`, 3600);
        }
      });
      $("btn-remap-load-ops")?.addEventListener("click", () => {
        const ops = state.remapResult?.ops || [];
        if (!ops.length) return;
        for (const op of ops) {
          recordChange(op.winId, op.objId, op.field, op.oldVal, op.newVal, "obj");
        }
        toggleDrawer(true);
        showToast(`已装入 ${ops.length} 条白名单映射至修改清单`);
      });
      return;
    }

    if (tab === "safety") {
      const dr = state.doctorResult;
      const defects = dr?.defects || [];
      const advisories = dr?.advisories || [];
      const score = dr ? dr.score : 100;
      const grade = dr ? dr.grade : "A";
      const scanned = dr?.scanned_widget_count ?? 0;
      const pass = dr ? (dr.summary?.pass ?? defects.length === 0) : true;

      const renderDoctorRows = (list, tier) =>
        list
          .slice(0, 80)
          .map((item) => {
            const locHtml =
              item.winId != null && item.objId
                ? `<button class="dom-link-btn" data-sa-win="${item.winId}" data-sa-obj="${esc(item.objId)}" type="button">W${item.winId} · ${esc(item.objId)}</button>`
                : `<span class="insp-muted">${esc(item.source || "-")}</span>`;
            const faqHtml = item.source_faq_file
              ? `<div class="insp-mono" style="font-size:10.5px;color:var(--brand);margin-top:2px">官方 FAQ：${esc(item.source_faq_file)}</div>`
              : "";
            const badgeCls = tier === "defect" ? "sev-critical" : "sev-info";
            const badgeTxt = tier === "defect" ? `硬缺陷 · ${item.severity}` : `工程提醒 · ${item.severity}`;
            return `
              <tr>
                <td class="insp-mono">${esc(item.code)}</td>
                <td><span class="tl-pill ${badgeCls}">${esc(badgeTxt)}</span></td>
                <td>${locHtml}</td>
                <td class="insp-mono">${esc(item.address || "-")}</td>
                <td>${esc(item.title)}${item.detail ? `<div class="insp-muted" style="font-size:11px;margin-top:2px">${esc(item.detail)}</div>` : ""}${faqHtml}</td>
              </tr>`;
          })
          .join("");

      const defectRows = renderDoctorRows(defects, "defect");
      const advisoryRows = renderDoctorRows(advisories, "advisory");

      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>统一工控体检（硬缺陷 vs 工程提醒 · 已扫 ${scanned} 个控件）</h3>
            <div style="display:flex;gap:8px">
              <button id="btn-export-report" class="wb-btn wb-btn-primary" type="button">导出离线竣工报告</button>
              <button id="btn-rerun-safety" class="wb-btn" type="button">重新体检</button>
            </div>
          </div>
          <div class="dom-kpi-grid" style="margin-bottom:12px">
            <div class="dom-kpi"><div class="dom-kpi-label">健康评分 / 评级</div><div class="dom-kpi-val" style="color:${grade === "A" ? "var(--green)" : "var(--red)"}">${score} (${esc(grade)})</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">硬缺陷（阻断/高危）</div><div class="dom-kpi-val" style="color:${defects.length ? "var(--red)" : "var(--green)"}">${defects.length}</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">工程提醒 / FAQ 建议</div><div class="dom-kpi-val" style="color:var(--brand)">${advisories.length}</div></div>
            <div class="dom-kpi"><div class="dom-kpi-label">预调试结论</div><div class="dom-kpi-val" style="color:${pass ? "var(--green)" : "var(--red)"}">${pass ? "放行（可调试）" : "拦截（需整改）"}</div></div>
          </div>

          <h4 class="kb-tier-title kb-tier-defect">一、硬缺陷（共 ${defects.length} 项）</h4>
          <div class="dom-table-wrap" style="margin-bottom:14px"><table class="dom-table"><thead><tr><th>真实错误码</th><th>级别</th><th>位置 / 引擎</th><th>地址</th><th>缺陷说明与官方 FAQ 来源</th></tr></thead><tbody>${defectRows || `<tr><td colspan="5" class="insp-muted">未检出硬缺陷。</td></tr>`}</tbody></table></div>

          <h4 class="kb-tier-title kb-tier-advisory">二、工程提醒与官方 FAQ 建议（共 ${advisories.length} 项${advisories.length > 80 ? "，展示前 80 项" : ""}）</h4>
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>规则码</th><th>级别</th><th>位置 / 引擎</th><th>地址</th><th>建议说明与官方 FAQ 来源</th></tr></thead><tbody>${advisoryRows || `<tr><td colspan="5" class="insp-muted">无额外工程提醒。</td></tr>`}</tbody></table></div>
        </div>`;
      $("btn-export-report")?.addEventListener("click", async () => {
        if (!state.archive) return;
        try {
          const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/completion-report`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ changes: state.changes }),
          });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `HMI_completion_report_${state.archive.archive_id}.html`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          showToast("已导出 100% 离线可打印竣工报告 HTML");
        } catch (err) {
          showToast(`导出报告失败：${err.message}`, 3600);
        }
      });
      $("btn-rerun-safety")?.addEventListener("click", async () => {
        await fetchSafetyAudit();
        renderDomainView();
      });
      el.domainContent.querySelectorAll("[data-sa-win]").forEach((btn) => {
        btn.addEventListener("click", () => jumpToWindowControl(Number(btn.dataset.saWin), btn.dataset.saObj));
      });
      return;
    }

    if (tab === "diff") {
      const dr = state.diffResult;
      const sum = dr?.summary || null;
      const ctrlRows = (dr?.controls || [])
        .slice(0, 200)
        .map(
          (c) => `
          <tr>
            <td><button class="dom-link-btn" data-diff-win="${c.winId}" data-diff-obj="${esc(c.objId)}" type="button">W${c.winId} · ${esc(c.objId)}</button></td>
            <td>${esc(c.kind)}</td>
            <td><span class="tl-pill ${c.status === "added" ? "tl-green" : c.status === "removed" ? "tl-red" : "tl-yellow"}">${esc(c.status)}</span></td>
            <td class="insp-mono">${esc((c.fields || []).join(", "))}</td>
            <td class="insp-mono" style="color:var(--red)">${esc(c.old ? JSON.stringify(c.old.text || c.old.address || [c.old.x, c.old.y]) : "-")}</td>
            <td class="insp-mono" style="color:var(--green)">${esc(c.new ? JSON.stringify(c.new.text || c.new.address || [c.new.x, c.new.y]) : "-")}</td>
          </tr>`
        )
        .join("");
      const macHtml = (dr?.macros || [])
        .map((m) => `<div class="dom-card"><h3>宏 #${esc(m.sequence)} ${esc(m.name)} (${esc(m.status)})</h3><pre class="dom-code">${esc(m.unified || "")}</pre></div>`)
        .join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head">
            <h3>双工程视觉 + 逻辑全量 Diff（Git Diff for HMI）</h3>
            <div style="display:flex;gap:8px;align-items:center">
              <input id="diff-file-input" type="file" accept=".cmtp,.emtp" hidden />
              <button id="btn-export-diff-html" class="wb-btn" type="button"${dr ? "" : " disabled"}>导出离线比对报告 HTML</button>
              <button id="btn-diff-upload" class="wb-btn wb-btn-primary" type="button">上传目标版本对比</button>
            </div>
          </div>
          ${
            sum
              ? `<div class="dom-kpi-grid" style="margin-bottom:12px">
                   <div class="dom-kpi"><div class="dom-kpi-label">总变更项</div><div class="dom-kpi-val">${sum.total_changes}</div></div>
                   <div class="dom-kpi"><div class="dom-kpi-label">控件差异</div><div class="dom-kpi-val">${sum.control_changes}</div></div>
                   <div class="dom-kpi"><div class="dom-kpi-label">报警 / 宏差异</div><div class="dom-kpi-val">${sum.alarm_changes} / ${sum.macro_changes}</div></div>
                   <div class="dom-kpi"><div class="dom-kpi-label">PNG 零变化</div><div class="dom-kpi-val" style="color:var(--green)">${sum.png_identical} / ${sum.png_total_base}</div></div>
                 </div>`
              : `<p class="insp-muted" style="margin:0 0 8px">以当前工程为 Base，上传另一份 .cmtp/.emtp 为 Target，1 秒输出 6 维全量 Diff（窗口/控件/报警/宏逐行/PNG SHA-256）。</p>`
          }
          <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>位置（红绿叠图定位）</th><th>类型</th><th>状态</th><th>变更字段</th><th>旧值 (Base)</th><th>新值 (Target)</th></tr></thead><tbody>${ctrlRows || `<tr><td colspan="6" class="insp-muted">${dr ? "两工程无控件差异" : "尚未执行双版本比对"}</td></tr>`}</tbody></table></div>
        </div>
        ${macHtml}`;
      $("btn-diff-upload")?.addEventListener("click", () => $("diff-file-input")?.click());
      $("btn-export-diff-html")?.addEventListener("click", async () => {
        if (!state.archive || !state.diffResult) return;
        try {
          const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/diff-report-json`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(state.diffResult),
          });
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `HMI_diff_report_${state.archive.archive_id}.html`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          showToast("已导出 100% 离线双版本比对报告 HTML");
        } catch (err) {
          showToast(`导出失败：${err.message}`, 3600);
        }
      });
      $("diff-file-input")?.addEventListener("change", async (ev) => {
        const f = ev.target.files?.[0];
        if (!f || !state.archive) return;
        const fd = new FormData();
        fd.append("file", f);
        try {
          const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/diff-upload`, { method: "POST", body: fd });
          const body = await resp.json();
          if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
          state.diffResult = body;
          state.diffOverlayIds = new Set((body.controls || []).map((c) => c.objId).filter(Boolean));
          renderDomainView();
          showToast(`比对完成：共 ${body.summary.total_changes} 处差异`);
        } catch (err) {
          showToast(`比对失败：${err.message}`, 3600);
        }
      });
      el.domainContent.querySelectorAll("[data-diff-win]").forEach((btn) => {
        btn.addEventListener("click", () => jumpToWindowControl(Number(btn.dataset.diffWin), btn.dataset.diffObj));
      });
      return;
    }

    if (tab === "notes") {
      const items = (sc.warnings || []).map((w) => `<li>${esc(w)}</li>`).join("");
      el.domainContent.innerHTML = `
        <div class="dom-card">
          <div class="dom-head"><h3>识别说明与告警（${(sc.warnings || []).length}）</h3></div>
          ${items ? `<ul style="margin:0;padding-left:18px;line-height:1.75">${items}</ul>` : `<p class="insp-muted">解析完成，无异常告警。</p>`}
        </div>`;
    }
  }

  function switchTab(tab) {
    state.activeTab = tab;
    el.tabs.querySelectorAll(".wb-tab[data-tab]").forEach((btn) => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    const isControls = tab === "controls";
    el.viewControls.hidden = !isControls;
    el.viewDomain.hidden = isControls;
    if (isControls) renderCanvas(false);
    else renderDomainView();
  }

  function buildCurrentArchiveDoctorPayload() {
    const sc = state.archive?.scene || {};
    return {
      ir: {
        project: {
          model_id: sc.model_id || 158,
          resolution: { width: sc.width || 1920, height: sc.height || 1080 },
        },
        windows: sc.windows || [],
        symbolic_tags: sc.symbolic_tags || [],
        operation_log_enabled: Boolean(sc.operation_log_enabled),
        subsystems: {
          devices: sc.devices || [],
          tags: sc.symbolic_tags || [],
          macros: sc.macros || [],
          alarms: sc.alarms || [],
          datalogs: sc.datalogs || [],
          recipes: sc.recipes || [],
          operation_log: { enabled: Boolean(sc.operation_log_enabled) },
        },
      },
    };
  }

  async function fetchSafetyAudit() {
    if (!state.archive) return null;
    try {
      const resp = await fetch("/api/project/doctor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildCurrentArchiveDoctorPayload()),
      });
      if (resp.ok) {
        const doc = await resp.json();
        state.doctorResult = doc;
        state.safetyResult = doc.safety_audit || null;
        updateHeaderBadgesAndCounts();
        if (typeof window._renderKbDoctorBox === "function") window._renderKbDoctorBox(doc);
      }
    } catch {
      // 忽略静默体检异常
    }
    return state.doctorResult;
  }

  function applyLoadedArchive(data) {
    state.archive = data;
    state.selectedObjKey = null;
    state.changes = [];
    state.remapResult = null;
    state.safetyResult = null;
    state.doctorResult = null;
    state.kbRecall = null;
    state.simBits.clear();
    const sc = data.scene || {};
    const wins = sc.windows || [];
    state.activeWindowId = wins.some((w) => w.id === sc.startup_window_id) ? sc.startup_window_id : (wins[0]?.id ?? null);
    updateHeaderBadgesAndCounts();
    renderChangesDrawer();
    renderWindowList();
    switchTab("controls");
    renderCanvas(true);
    renderInspector();
    fetchSafetyAudit();
    if (typeof window._fetchKbAutoRecall === "function") window._fetchKbAutoRecall(data);
    const modeBadge = $("mode-badge");
    if (modeBadge) {
      modeBadge.textContent = "whmi/2 保真";
      modeBadge.className = "wb-badge";
    }
    const btnExportWhmi2 = $("btn-export-whmi2");
    if (btnExportWhmi2) btnExportWhmi2.disabled = false;
    showToast(`已加载 ${data.file_name} · ${data.picture_count || 0} 张原图`);
  }

  async function importByPath(pathStr) {
    const resp = await fetch("/api/archive/import-path", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: pathStr }),
    });
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
    applyLoadedArchive(body);
  }

  async function importByUpload(file) {
    const fd = new FormData();
    fd.append("file", file);
    const resp = await fetch("/api/archive/import-upload", { method: "POST", body: fd });
    const body = await resp.json();
    if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
    applyLoadedArchive(body);
  }

  function toggleTryRun() {
    state.tryRun = !state.tryRun;
    el.btnTryRun.classList.toggle("active", state.tryRun);
    el.btnTryRun.textContent = state.tryRun ? "■ 退出试跑" : "▷ 0秒试跑";
    if (state.simTimer) {
      clearInterval(state.simTimer);
      state.simTimer = null;
    }
    if (state.tryRun) {
      state.simTimer = setInterval(() => {
        state.simTick += 1;
        if (state.activeTab === "controls") renderCanvas(false);
      }, 900);
      showToast("已开启 0 秒轻量试跑：数值实时刷新，点击开关切换状态");
    }
    renderCanvas(false);
  }

  // 事件绑定
  el.btnImport.addEventListener("click", () => el.fileInput.click());
  el.btnEmptyImport.addEventListener("click", () => el.fileInput.click());
  el.fileInput.addEventListener("change", async () => {
    const f = el.fileInput.files?.[0];
    if (!f) return;
    try {
      await importByUpload(f);
    } catch (err) {
      showToast(`导入失败：${err.message}`, 3600);
    } finally {
      el.fileInput.value = "";
    }
  });

  const loadCoater = async () => {
    try {
      await importByPath(COATER_DEMO_REL);
    } catch (err) {
      showToast(`示例加载失败：${err.message}`, 3600);
    }
  };
  el.btnCoater.addEventListener("click", loadCoater);
  el.btnEmptyCoater.addEventListener("click", loadCoater);

  el.btnTryRun.addEventListener("click", toggleTryRun);
  el.btnZoomOut.addEventListener("click", () => applyZoom(state.zoom - 0.1));
  el.btnZoomIn.addEventListener("click", () => applyZoom(state.zoom + 0.1));
  el.btnZoomFit.addEventListener("click", () => {
    const w = getActiveWindow();
    if (w) applyZoom(computeFitZoom(w.width, w.height));
  });

  el.viewport.addEventListener("click", () => {
    if (state.selectedObjKey) {
      state.selectedObjKey = null;
      renderCanvas(false);
      renderInspector();
    }
  });

  el.winGroup.addEventListener("change", () => {
    state.winGroup = el.winGroup.value;
    renderWindowList();
  });
  el.winSearch.addEventListener("input", () => {
    state.winFilter = el.winSearch.value;
    renderWindowList();
  });

  el.tabs.querySelectorAll(".wb-tab[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // V2: L1..L4 多语言、S0..S5 多状态、显示地址与底层窗显隐开关
  document.querySelectorAll("#lang-switch-bar .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeLang = btn.dataset.lang;
      document.querySelectorAll("#lang-switch-bar .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      if (state.activeTab === "controls") renderCanvas(false);
    });
  });
  document.querySelectorAll("#state-switch-bar .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeState = Number(btn.dataset.state || 0);
      document.querySelectorAll("#state-switch-bar .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      if (state.activeTab === "controls") renderCanvas(false);
    });
  });
  $("btn-toggle-addr-overlay")?.addEventListener("click", (ev) => {
    state.showAddrOverlay = !state.showAddrOverlay;
    ev.currentTarget.classList.toggle("active", state.showAddrOverlay);
    if (state.activeTab === "controls") renderCanvas(false);
  });
  $("btn-toggle-underlay")?.addEventListener("click", (ev) => {
    state.showUnderlay = !state.showUnderlay;
    ev.currentTarget.classList.toggle("active", state.showUnderlay);
    if (state.activeTab === "controls") renderCanvas(false);
  });

  const toggleDrawer = (open) => {
    state.drawerOpen = open;
    el.drawer.hidden = !open;
    if (open) renderChangesDrawer();
  };
  el.btnOpenChanges.addEventListener("click", () => toggleDrawer(!state.drawerOpen));
  const btnExportWhmi2Top = $("btn-export-whmi2");
  if (btnExportWhmi2Top) {
    btnExportWhmi2Top.disabled = !state.archive;
    btnExportWhmi2Top.addEventListener("click", () => {
      if (!state.archive) {
        showToast("请先打开 .cmtp / .emtp 工程");
        return;
      }
      if (!state.changes.length) {
        toggleDrawer(true);
        showToast("当前无待回写修改，请在右侧检查器调整属性后再导出");
        return;
      }
      toggleDrawer(true);
      exportPatchedArchive();
    });
  }
  el.btnCloseChanges.addEventListener("click", () => toggleDrawer(false));
  el.btnClearChanges.addEventListener("click", () => {
    state.changes = [];
    el.patchAuditBox.hidden = true;
    el.btnPatchDownload.hidden = true;
    el.btnPatchReload.hidden = true;
    updateHeaderBadgesAndCounts();
    renderChangesDrawer();
  });

  let lastPatchedPath = "";
  async function exportPatchedArchive() {
    if (!state.archive) {
      showToast("请先打开工程");
      return;
    }
    if (!state.changes.length) {
      showToast("修改清单为空，请先调整控件坐标/文本或地址");
      return;
    }
    el.btnPatchExport.disabled = true;
    el.btnPatchExport.textContent = "回写校验中…";
    try {
      const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/patch-export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ changes: state.changes, strict_address_guard: true }),
      });
      const body = await resp.json();
      if (!resp.ok) throw new Error(body.detail || `HTTP ${resp.status}`);
      const aud = body.audit || {};
      lastPatchedPath = body.patched_path || "";
      const blockedHtml = (aud.blocked || []).length
        ? `<br><strong>拦截 ${aud.blocked_count} 项：</strong>${(aud.blocked || []).map((b) => esc(b.reason)).join("；")}`
        : "";
      el.patchAuditBox.className = `patch-audit-box${aud.png_hash_match && aud.blocked_count === 0 ? "" : " warn"}`;
      el.patchAuditBox.innerHTML =
        `<strong>${body.ok ? "✓ 原位回写成功" : "⚠ 部分拦截/告警"}</strong> · 已应用 ${aud.applied_count || 0} 项<br>` +
        `原 SHA: ${esc((aud.source_sha256 || "").slice(0, 12))} → 新 SHA: ${esc((aud.patched_sha256 || "").slice(0, 12))}<br>` +
        `PNG 守恒: ${aud.png_count_after}/${aud.png_count_before}（${aud.png_hash_match ? "哈希 100% 一致" : "存在差异"}）· 业务窗 ${aud.window_count_after}/${aud.window_count_before}` +
        blockedHtml;
      el.patchAuditBox.hidden = false;
      el.btnPatchDownload.href = body.download_url || "#";
      el.btnPatchDownload.hidden = false;
      el.btnPatchReload.hidden = !lastPatchedPath;
      showToast(`已生成 ${body.file_name}`);
      return body;
    } catch (err) {
      el.patchAuditBox.className = "patch-audit-box warn";
      el.patchAuditBox.textContent = `回写失败：${err.message}`;
      el.patchAuditBox.hidden = false;
      showToast(`回写失败：${err.message}`, 3600);
      return null;
    } finally {
      el.btnPatchExport.disabled = false;
      el.btnPatchExport.textContent = "一键原位回写导出";
    }
  }
  el.btnPatchExport.addEventListener("click", exportPatchedArchive);
  el.btnPatchReload.addEventListener("click", async () => {
    if (!lastPatchedPath) return;
    try {
      await importByPath(lastPatchedPath);
      toggleDrawer(false);
      showToast("已重新导入新工程，验证改动已生效");
    } catch (err) {
      showToast(`重读失败：${err.message}`, 3600);
    }
  });

  const closePathModal = () => {
    el.pathModal.hidden = true;
    el.pathError.hidden = true;
  };
  el.btnToolbox.addEventListener("click", () => {
    el.pathModal.hidden = false;
    el.pathInput.focus();
  });
  el.btnClosePath.addEventListener("click", closePathModal);
  el.btnCancelPath.addEventListener("click", closePathModal);
  el.btnConfirmPath.addEventListener("click", async () => {
    const p = el.pathInput.value.trim();
    if (!p) {
      el.pathError.textContent = "请输入工程文件路径";
      el.pathError.hidden = false;
      return;
    }
    try {
      await importByPath(p);
      closePathModal();
    } catch (err) {
      el.pathError.textContent = err.message;
      el.pathError.hidden = false;
    }
  });

  // V3: Ctrl+K 离线外科手术指令栏
  const surgModal = $("surgical-modal");
  const surgInput = $("surgical-input");
  const surgBox = $("surgical-result-box");
  const surgLoadBtn = $("btn-surgical-load-ops");
  const openSurgical = () => {
    if (!surgModal) return;
    surgModal.hidden = false;
    surgInput?.focus();
  };
  const closeSurgical = () => {
    if (surgModal) surgModal.hidden = true;
  };
  async function runSurgicalPreview(cmdText) {
    if (!state.archive) {
      showToast("请先打开工程");
      return null;
    }
    const resp = await fetch(`/api/archive/${encodeURIComponent(state.archive.archive_id)}/surgical-preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command: cmdText }),
    });
    const body = await resp.json();
    state.surgicalResult = body;
    if (body.error) {
      surgBox.innerHTML = `<div class="wb-error-msg">${esc(body.error)}</div>`;
      surgLoadBtn.disabled = true;
      return body;
    }
    const sum = body.summary || {};
    const rows = (body.preview || [])
      .slice(0, 60)
      .map(
        (p) => `<tr><td><span class="tl-pill tl-${esc(p.status)}">${p.status === "green" ? "放行" : "拦截"}</span></td><td class="insp-mono">W${p.winId} · ${esc(p.objId)}</td><td class="insp-mono">${esc(p.field)}</td><td class="insp-mono">${esc(p.oldVal)} → ${esc(p.newVal)}</td><td>${esc(p.reason)}</td></tr>`
      )
      .join("");
    surgBox.innerHTML = `
      <div style="display:flex;gap:8px;margin-bottom:8px">
        <span class="wb-pill">匹配 ${sum.matched || 0}</span>
        <span class="tl-pill tl-green">放行 ${sum.valid || 0}</span>
        <span class="tl-pill tl-red">拦截 ${sum.blocked || 0}</span>
      </div>
      <div class="dom-table-wrap"><table class="dom-table"><thead><tr><th>状态</th><th>位置</th><th>字段</th><th>变更</th><th>说明</th></tr></thead><tbody>${rows || `<tr><td colspan="5" class="insp-muted">未命中任何控件</td></tr>`}</tbody></table></div>`;
    surgLoadBtn.disabled = !(body.ops || []).length;
    surgLoadBtn.textContent = `一键装入修改清单 (${(body.ops || []).length})`;
    return body;
  }
  $("btn-open-surgical")?.addEventListener("click", openSurgical);
  $("btn-close-surgical")?.addEventListener("click", closeSurgical);
  $("btn-cancel-surgical")?.addEventListener("click", closeSurgical);
  $("btn-surgical-preview")?.addEventListener("click", () => runSurgicalPreview(surgInput?.value || ""));
  surgInput?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") runSurgicalPreview(surgInput.value);
  });
  document.querySelectorAll("[data-surg-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (surgInput) surgInput.value = btn.dataset.surgPreset || "";
      runSurgicalPreview(surgInput?.value || "");
    });
  });
  surgLoadBtn?.addEventListener("click", () => {
    const ops = state.surgicalResult?.ops || [];
    if (!ops.length) return;
    for (const op of ops) recordChange(op.winId, op.objId, op.field, op.oldVal, op.newVal, "obj");
    closeSurgical();
    toggleDrawer(true);
    showToast(`已装入 ${ops.length} 条外科手术修改至清单`);
  });
  window.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      openSurgical();
    } else if (ev.key === "Escape" && surgModal && !surgModal.hidden) {
      closeSurgical();
    }
  });

  // V4: 零侵入只读 Modbus TCP 旁路在线监控（FC01 / FC03）
  const liveBar = $("live-modbus-bar");
  const liveDot = $("live-dot");
  const mbStatus = $("mb-status");
  const btnMbConnect = $("btn-mb-connect");
  const btnMbStop = $("btn-mb-stop");

  async function pollModbusOnce() {
    const host = ($("mb-host")?.value || "127.0.0.1").trim();
    const port = Number($("mb-port")?.value || 502);
    const unit_id = Number($("mb-unit")?.value || 1);
    try {
      const resp = await fetch("/api/live/modbus/poll", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ host, port, unit_id, coil_start: 0, coil_count: 32, reg_start: 0, reg_count: 48, timeout_s: 0.6 }),
      });
      const data = await resp.json();
      if (!data.ok) throw new Error(data.error || "连接失败");
      state.liveOnline = true;
      if (liveDot) liveDot.className = "live-dot online";
      if (!state.tryRun) {
        state.tryRun = true;
        el.btnTryRun.classList.add("active");
        el.btnTryRun.textContent = "■ 退出试跑";
      }
      for (const [k, v] of Object.entries(data.values || {})) {
        state.simBus.set(String(k).toUpperCase(), v);
      }
      if (mbStatus) mbStatus.textContent = `在线 · ${data.elapsed_ms}ms · ${Object.keys(data.values || {}).length} 点`;
      if (state.activeTab === "controls") renderCanvas(false);
      return data;
    } catch (err) {
      state.liveOnline = false;
      if (liveDot) liveDot.className = "live-dot error";
      if (mbStatus) mbStatus.textContent = `离线/超时：${err.message}`;
      return { ok: false, error: err.message };
    }
  }
  function stopLiveModbus() {
    if (state.liveTimer) {
      clearInterval(state.liveTimer);
      state.liveTimer = null;
    }
    state.liveOnline = false;
    if (liveDot) liveDot.className = "live-dot";
    if (btnMbConnect) btnMbConnect.hidden = false;
    if (btnMbStop) btnMbStop.hidden = true;
    if (mbStatus) mbStatus.textContent = "已停止";
  }
  $("btn-live-modbus-toggle")?.addEventListener("click", () => {
    if (liveBar) liveBar.hidden = !liveBar.hidden;
  });
  btnMbConnect?.addEventListener("click", async () => {
    stopLiveModbus();
    const interval = Math.max(200, Number($("mb-interval")?.value || 800));
    if (btnMbConnect) btnMbConnect.hidden = true;
    if (btnMbStop) btnMbStop.hidden = false;
    await pollModbusOnce();
    state.liveTimer = setInterval(pollModbusOnce, interval);
  });
  btnMbStop?.addEventListener("click", stopLiveModbus);

  window.addEventListener("resize", () => {
    if (state.activeTab === "controls" && getActiveWindow()) {
      applyZoom(computeFitZoom(getActiveWindow().width, getActiveWindow().height));
    }
  });

  window.__WEINVIEW_WORKBENCH__ = {
    getState: () => ({
      archive_id: state.archive?.archive_id || null,
      activeWindowId: state.activeWindowId,
      activeTab: state.activeTab,
      selectedObjKey: state.selectedObjKey,
      tryRun: state.tryRun,
      zoom: state.zoom,
      changesCount: state.changes.length,
    }),
    importByPath,
    switchTab,
    exportPatchedArchive,
    setRemapResult: (r) => { state.remapResult = r; if (state.activeTab === "remap") renderDomainView(); },
    setUdtResult: (r) => { state.udtResult = r; if (state.activeTab === "remap") renderDomainView(); },
    setUdtBuildPreview: (r) => { state.udtBuildPreview = r; if (state.activeTab === "remap") renderDomainView(); },
    setMissingTagResult: (r) => { state.missingTagResult = r; if (state.activeTab === "tags") renderDomainView(); },
    setSimBusValue: (addr, val) => { state.simBus.set(String(addr).trim().toUpperCase(), val); if (state.activeTab === "controls") renderCanvas(false); },
    setLang: (l) => {
      state.activeLang = l;
      document.querySelectorAll("#lang-switch-bar .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.lang === l));
      if (state.activeTab === "controls") renderCanvas(false);
    },
    setStateIdx: (s) => {
      state.activeState = Number(s);
      document.querySelectorAll("#state-switch-bar .seg-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.state) === Number(s)));
      if (state.activeTab === "controls") renderCanvas(false);
    },
    toggleAddrOverlay: () => {
      state.showAddrOverlay = !state.showAddrOverlay;
      $("btn-toggle-addr-overlay")?.classList.toggle("active", state.showAddrOverlay);
      if (state.activeTab === "controls") renderCanvas(false);
    },
    toggleTryRun,
    setDiffResult: (r) => {
      state.diffResult = r;
      state.diffOverlayIds = new Set((r.controls || []).map((c) => c.objId).filter(Boolean));
      if (state.activeTab === "diff") renderDomainView();
    },
    openSurgical,
    runSurgicalPreview,
    pollModbusOnce,
    setPlcAnnotation: (addr, info) => {
      state.plcAnnotations.set(String(addr).trim().toUpperCase(), info);
      if (state.activeTab === "controls") renderInspector();
    },
    // V4.5 IDE UX 桥接接口
    showToast,
    setZoom: (z) => applyZoom(Math.max(0.01, Math.min(3, Number(z) || 1))),
    getSelectedObj: () => {
      const sel = resolveSelectedEntry();
      if (!sel) return null;
      return { key: state.selectedObjKey, x: sel.obj.x, y: sel.obj.y, w: sel.obj.w, h: sel.obj.h, obj: sel.obj };
    },
    getActiveWindowObjects: () => {
      const w = getActiveWindow();
      if (!w) return [];
      return (w.objects || []).filter((o) => o.kind !== "background" && !isNonVisualObject(o)).map((o) => ({ key: `main:${o.id}`, obj: o }));
    },
    patchObjectGeometry: (key, patch) => {
      const w = getActiveWindow();
      if (!w) return false;
      const objId = String(key).replace(/^main:/, "");
      const target = (w.objects || []).find((o) => String(o.id) === objId);
      if (!target) return false;
      for (const [k, v] of Object.entries(patch)) {
        if (["x", "y", "w", "h"].includes(k)) {
          recordChange(w.id, target.id, k, target[k], v, "obj");
          target[k] = v;
        }
      }
      return true;
    },
    patchObjectStyle: (key, stylePatch) => {
      const w = getActiveWindow();
      if (!w) return false;
      const objId = String(key).replace(/^main:/, "");
      const target = (w.objects || []).find((o) => String(o.id) === objId);
      if (!target) return false;
      for (const [k, v] of Object.entries(stylePatch)) {
        if (v !== undefined && v !== null) {
          recordChange(w.id, target.id, k, target[k], v, "obj");
          target[k] = v;
        }
      }
      renderCanvas(false);
      renderInspector();
      return true;
    },
    replaceFont: (fontName, scope) => {
      const sc = state.archive?.scene;
      if (!sc) return 0;
      const wins = scope === "project" ? (sc.windows || []) : [getActiveWindow()].filter(Boolean);
      let count = 0;
      for (const w of wins) {
        for (const o of w.objects || []) {
          if (o.font_name !== fontName) {
            o.font_name = fontName;
            count += 1;
          }
        }
      }
      renderCanvas(false);
      renderInspector();
      return count;
    },
    rerenderCanvas: () => { renderCanvas(false); renderInspector(); },
    buildDoctorPayload: buildCurrentArchiveDoctorPayload,
    applyDoctorResult: (doc) => {
      state.doctorResult = doc;
      state.safetyResult = doc?.safety_audit || null;
      updateHeaderBadgesAndCounts();
      if (state.activeTab === "safety") renderDomainView();
    },
  };

  // P6: 零硬件交互联调台（Virtual PLC + 宏沙盒 + 竞态雷达一键点检）
  const commDrawer = $("commissioning-drawer");
  const btnOpenComm = $("btn-open-commissioning");
  const btnCloseComm = $("btn-close-commissioning");
  const commResult = $("comm-result-box");
  const vplcStatus = $("vplc-status");
  if (btnOpenComm && commDrawer) {
    btnOpenComm.addEventListener("click", () => {
      commDrawer.hidden = !commDrawer.hidden;
    });
  }
  if (btnCloseComm && commDrawer) {
    btnCloseComm.addEventListener("click", () => {
      commDrawer.hidden = true;
    });
  }
  const btnVplcStart = $("btn-vplc-start");
  if (btnVplcStart) {
    btnVplcStart.addEventListener("click", async () => {
      const r = await fetch("/api/virtual-plc/start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const d = await r.json();
      if (vplcStatus) vplcStatus.textContent = d.running ? `运行中 :${d.port}` : "启动失败";
    });
  }
  const btnVplcStop = $("btn-vplc-stop");
  if (btnVplcStop) {
    btnVplcStop.addEventListener("click", async () => {
      await fetch("/api/virtual-plc/stop", { method: "POST" });
      if (vplcStatus) vplcStatus.textContent = "已停止";
    });
  }
  const btnVplcSet = $("btn-vplc-set");
  if (btnVplcSet) {
    btnVplcSet.addEventListener("click", async () => {
      const bank = ($("vplc-bank") && $("vplc-bank").value) || "holdings";
      const addr = String(($("vplc-addr") && $("vplc-addr").value) || 0);
      const val = Number(($("vplc-val") && $("vplc-val").value) || 0);
      const body = {};
      body[bank] = { [addr]: val };
      const r = await fetch("/api/virtual-plc/set", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json();
      if (commResult) commResult.textContent = `已写入 ${bank}[${addr}] = ${val} (请求数 ${d.request_count || 0})`;
    });
  }
  const btnRunMacro = $("btn-comm-run-macro");
  if (btnRunMacro) {
    btnRunMacro.addEventListener("click", async () => {
      const code = ($("comm-macro-input") && $("comm-macro-input").value) || "";
      let liveRegs = {};
      try {
        const sr = await fetch("/api/virtual-plc/state");
        const sd = await sr.json();
        const st = sd.state || sd || {};
        for (const [k, v] of Object.entries(st.inputs || {})) liveRegs[`PLC:3X${Number(k) + 1}`] = v;
        for (const [k, v] of Object.entries(st.holdings || {})) liveRegs[`PLC:4X${Number(k) + 1}`] = v;
        for (const [k, v] of Object.entries(st.coils || {})) liveRegs[`PLC:0X${Number(k) + 1}`] = v;
      } catch (_e) { /* Virtual PLC 未启动时传空表 */ }
      const r = await fetch("/api/macro/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code,
          cases: [
            { name: "实时VirtualPLC工况", initial_regs: liveRegs, expected_regs: {} },
          ],
        }),
      });
      const d = await r.json();
      if (commResult) {
        const snap = d.results && d.results[0] && d.results[0].after_regs ? JSON.stringify(d.results[0].after_regs) : "{}";
        commResult.textContent = `宏沙盒：${d.passed}/${d.total} 通过 · 耗时 ${d.elapsed_ms} ms · 变更快照 ${snap.slice(0, 120)}`;
      }
    });
  }
  const btnFactory = $("btn-comm-factory-check");
  if (btnFactory) {
    btnFactory.addEventListener("click", async () => {
      const code = ($("comm-macro-input") && $("comm-macro-input").value) || "";
      const sc = state.archive?.scene || {};
      const mid = sc.model_id || 158;
      const mw = sc.width || 1920;
      const mh = sc.height || 1080;
      const mname = mid === 158 ? "cMT3169X" : (sc.model_name || `Model-${mid}`);
      const r = await fetch("/api/commissioning/report", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ir: {
            project: { model: mname, model_id: mid, resolution: { width: mw, height: mh } },
            windows: sc.windows || [],
            subsystems: { macros: sc.macros || [], devices: sc.devices || [] },
          },
          macro_source: code,
        }),
      });
      const d = await r.json();
      if (commResult) {
        const issueLines = (d.issues || []).map((it) => `[${it.level}] ${it.title}`).join("；") || "无风险项";
        commResult.textContent = `出厂点检：${d.ok ? "PASS" : "FAIL"} · 机型 ${d.model_check.model_name} (${d.model_check.resolution}) · 打点 ${d.commissioning.passed}/${d.commissioning.total} · 竞态 ${d.race_audit.issue_count} · ${issueLines}`;
      }
    });
  }
})();

/* ==================== V2-Phase2.5：知识伴随 & 统一体检 & 交叉核验 ==================== */
(() => {
  const escHtml = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const renderSnippetHtml = (snip) =>
    escHtml(snip || "").replace(/【([^】]+)】/g, '<mark class="kb-mark">$1</mark>');

  const drawer = document.getElementById("kb-drawer");
  const btnOpen = document.getElementById("btn-open-kb");
  const btnClose = document.getElementById("btn-close-kb");
  const autoBox = document.getElementById("kb-auto-recall-box");
  const btnSearch = document.getElementById("btn-kb-search");
  const qInput = document.getElementById("kb-query-input");
  const qBox = document.getElementById("kb-result-box");
  const docViewer = document.getElementById("kb-doc-viewer");
  const btnDoc = document.getElementById("btn-kb-run-doctor");
  const docBox = document.getElementById("kb-doctor-box");
  const ccInput = document.getElementById("kb-cc-plc-input");
  const btnCc = document.getElementById("btn-kb-cross-check");
  const ccBox = document.getElementById("kb-cc-result-box");
  if (!drawer) return;

  async function openKbDoc(docId) {
    if (!docViewer || !docId) return;
    docViewer.hidden = false;
    docViewer.innerHTML = `<div class="insp-muted">正在加载文档 #${docId} 正文…</div>`;
    try {
      const r = await fetch(`/api/kb/doc?id=${encodeURIComponent(docId)}`);
      const d = await r.json();
      if (!r.ok || !d.ok) {
        docViewer.innerHTML = `<div style="color:var(--red)">加载失败：${escHtml(d.detail || d.error || r.status)}</div>`;
        return;
      }
      docViewer.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <strong style="font-size:12px">[${escHtml(d.source)}] ${escHtml(d.title)}</strong>
          <button id="btn-close-kb-doc" class="wb-btn" type="button" style="height:22px;padding:0 8px;font-size:11px">收起正文</button>
        </div>
        <pre class="kb-doc-pre">${escHtml((d.content || "").slice(0, 6000))}</pre>`;
      document.getElementById("btn-close-kb-doc")?.addEventListener("click", () => {
        docViewer.hidden = true;
      });
    } catch (err) {
      docViewer.innerHTML = `<div style="color:var(--red)">请求异常：${escHtml(err.message)}</div>`;
    }
  }

  function renderHitCards(container, hits, metaLine) {
    if (!container) return;
    if (!hits || !hits.length) {
      container.innerHTML = `${metaLine ? `<div class="insp-muted">${escHtml(metaLine)}</div>` : ""}<div class="insp-muted">未命中相关条目。</div>`;
      return;
    }
    const cards = hits
      .map(
        (h) => `
        <div class="kb-hit" data-kb-doc-id="${Number(h.id || 0)}" role="button" tabindex="0">
          <div class="kb-hit-head">
            <span>${escHtml(h.title)}</span>
            <span class="kb-src-tag">${escHtml(h.source)}</span>
          </div>
          <div class="kb-snippet">${renderSnippetHtml(h.snippet || "")}</div>
        </div>`
      )
      .join("");
    container.innerHTML = `${metaLine ? `<div class="insp-muted" style="font-size:11px">${escHtml(metaLine)}</div>` : ""}${cards}`;
    container.querySelectorAll("[data-kb-doc-id]").forEach((node) => {
      const id = Number(node.dataset.kbDocId || 0);
      if (id > 0) {
        node.addEventListener("click", () => openKbDoc(id));
      }
    });
  }

  function renderDoctorBox(d) {
    if (!docBox || !d) return;
    const defects = d.defects || [];
    const advisories = d.advisories || [];
    const defHtml = defects.length
      ? defects
          .slice(0, 12)
          .map(
            (x) => `
            <div class="kb-item-defect">
              <strong>[${escHtml(x.code)}]</strong> ${escHtml(x.title)}
              ${x.source_faq_file ? `<div class="insp-mono" style="font-size:10.5px;color:#991B1B">FAQ: ${escHtml(x.source_faq_file)}</div>` : ""}
            </div>`
          )
          .join("")
      : `<div class="insp-muted" style="color:var(--green)">无硬缺陷</div>`;
    const advHtml = advisories.length
      ? advisories
          .slice(0, 10)
          .map(
            (x) => `
            <div class="kb-item-advisory">
              <strong>[${escHtml(x.code)}]</strong> ${escHtml(x.title)}
              ${x.source_faq_file ? `<div class="insp-mono" style="font-size:10.5px;color:var(--brand)">FAQ: ${escHtml(x.source_faq_file)}</div>` : ""}
            </div>`
          )
          .join("")
      : `<div class="insp-muted">无额外工程提醒</div>`;
    docBox.innerHTML = `
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px">
        <span class="wb-badge" style="background:${d.grade === "A" ? "#DCFCE7" : "#FEE2E2"};color:${d.grade === "A" ? "#166534" : "#991B1B"}">评分 ${Number(d.score)} (${escHtml(d.grade)})</span>
        <span class="insp-mono" style="font-size:11.5px">已扫 ${Number(d.scanned_widget_count || 0)} 控件 · 硬缺陷 ${defects.length} · 提醒 ${advisories.length} · 竞态 ${Number(d.race_issue_count || 0)}</span>
      </div>
      <div class="kb-tier-title kb-tier-defect">硬缺陷（${defects.length}）</div>
      ${defHtml}
      <div class="kb-tier-title kb-tier-advisory">工程提醒 &amp; FAQ 建议（${advisories.length}${advisories.length > 10 ? "，示前10" : ""}）</div>
      ${advHtml}`;
  }

  window._renderKbDoctorBox = renderDoctorBox;

  window._fetchKbAutoRecall = async (archiveData) => {
    if (!autoBox || !archiveData) return;
    const sc = archiveData.scene || {};
    const dids = (sc.devices || [])
      .map((d) => Number(d.driver_id))
      .filter((n) => Number.isFinite(n) && n !== 255);
    const feats = [];
    if ((sc.macros || []).length > 0) feats.push("宏指令 除错");
    if ((sc.alarms || []).length > 0) feats.push("报警");
    if ((sc.datalogs || []).length > 0) feats.push("资料取样");
    if ((sc.recipes || []).length > 0) feats.push("配方");
    const qs = new URLSearchParams();
    if (sc.model_id) qs.set("model_id", String(sc.model_id));
    if (dids.length) qs.set("driver_ids", dids.join(","));
    if (feats.length) qs.set("features", feats.slice(0, 3).join(","));
    qs.set("limit", "2");
    try {
      const r = await fetch(`/api/kb/recall?${qs.toString()}`);
      const d = await r.json();
      const flat = [];
      const seen = new Set();
      for (const list of Object.values(d.recalled || {})) {
        for (const h of list || []) {
          if (!seen.has(h.id)) {
            seen.add(h.id);
            flat.push(h);
          }
        }
      }
      renderHitCards(autoBox, flat.slice(0, 4), `按当前工程指纹（model=${sc.model_id || "-"}, drivers=[${dids.join(",") || "Local"}]）自动召回`);
    } catch (err) {
      autoBox.textContent = `自动召回失败：${err.message}`;
    }
  };

  if (btnOpen) {
    btnOpen.addEventListener("click", () => {
      drawer.hidden = !drawer.hidden;
    });
  }
  if (btnClose) {
    btnClose.addEventListener("click", () => {
      drawer.hidden = true;
    });
  }

  async function runKbSearch() {
    const q = (qInput && qInput.value.trim()) || "西门子标签通讯可读不可写";
    try {
      const r = await fetch(`/api/kb/query?q=${encodeURIComponent(q)}&limit=5`);
      const d = await r.json();
      renderHitCards(qBox, d.hits || [], `检索模式：${d.mode} · 耗时 ${d.elapsed_ms} ms · 命中 ${(d.hits || []).length} 条`);
    } catch (err) {
      if (qBox) qBox.textContent = `检索失败：${err.message}`;
    }
  }
  if (btnSearch) btnSearch.addEventListener("click", runKbSearch);
  if (qInput) {
    qInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        runKbSearch();
      }
    });
  }

  if (btnDoc) {
    btnDoc.addEventListener("click", async () => {
      const wb = window.__WEINVIEW_WORKBENCH__;
      const payload =
        wb && typeof wb.buildDoctorPayload === "function"
          ? wb.buildDoctorPayload()
          : { ir: { project: { model_id: 158, resolution: { width: 1920, height: 1080 } }, windows: [], subsystems: {} } };
      try {
        const r = await fetch("/api/project/doctor", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const d = await r.json();
        renderDoctorBox(d);
        if (wb && typeof wb.applyDoctorResult === "function") {
          wb.applyDoctorResult(d);
        }
      } catch (err) {
        if (docBox) docBox.textContent = `体检请求失败：${err.message}`;
      }
    });
  }

  if (btnCc) {
    btnCc.addEventListener("click", async () => {
      const plcPath = (ccInput && ccInput.value.trim()) || "";
      const wb = window.__WEINVIEW_WORKBENCH__;
      const archiveId = wb && typeof wb.getState === "function" ? wb.getState().archive_id : null;
      if (!archiveId) {
        if (ccBox) ccBox.textContent = "请先打开一份 .cmtp / .emtp 工程，再执行 PLC↔HMI 交叉核验。";
        return;
      }
      if (!plcPath) {
        if (ccBox) ccBox.textContent = "请输入本机 PLC 标签工程文件路径（.ap* / .smc2 / .L5X / .xml / .csv）。";
        return;
      }
      if (ccBox) ccBox.textContent = "正在正向提取 HMI 端口符号并与 PLC 点表双向核验…";
      try {
        const r = await fetch("/api/project/cross-check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ archive_id: archiveId, plc_path: plcPath }),
        });
        const d = await r.json();
        if (!r.ok) {
          if (ccBox) ccBox.innerHTML = `<div style="color:var(--red)">核验失败：${escHtml(d.detail || r.status)}</div>`;
          return;
        }
        const deadHtml = (d.dead_in_hmi_sample || []).length
          ? `<div class="kb-tier-title kb-tier-defect">HMI 死标签样本（需立刻整改）</div><div class="kb-item-defect insp-mono">${escHtml(d.dead_in_hmi_sample.join(", "))}</div>`
          : `<div class="insp-muted" style="color:var(--green)">无死标签</div>`;
        const matchHtml = (d.matched_sample || []).length
          ? `<div class="kb-tier-title kb-tier-advisory">匹配标签样本</div><div class="kb-item-advisory insp-mono">${escHtml(d.matched_sample.join(", "))}</div>`
          : "";
        if (ccBox) {
          ccBox.innerHTML = `
            <div class="kb-cc-grid">
              <div class="kb-cc-chip"><strong style="color:var(--green)">${Number(d.matched_count)}</strong><span>matched</span></div>
              <div class="kb-cc-chip"><strong style="color:${d.dead_in_hmi_count ? "var(--red)" : "var(--green)"}">${Number(d.dead_in_hmi_count)}</strong><span>dead_in_hmi</span></div>
              <div class="kb-cc-chip"><strong style="color:var(--brand)">${Number(d.unbound_in_plc_count)}</strong><span>unbound_in_plc</span></div>
            </div>
            <div class="insp-muted" style="font-size:11px">HMI 正向符号 ${Number(d.hmi_symbol_count)} · PLC 标签 ${Number(d.plc_symbol_count)} · ${Number(d.elapsed_ms)} ms</div>
            ${deadHtml}
            ${matchHtml}`;
        }
      } catch (err) {
        if (ccBox) ccBox.textContent = `交叉核验请求失败：${err.message}`;
      }
    });
  }
})();

/* ============================================================================
 * P1 (V3-R4): 桌面端「一键新建向导」4 步零代码工作台（全真实后端 API）
 * ========================================================================== */
(() => {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const modal = byId("wizard-modal");
  const btnOpen = byId("btn-open-wizard");
  if (!modal || !btnOpen) return;

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const wiz = {
    step: 1,
    models: [],
    selectedModel: null,
    selectedCaps: null,
    skin: "weintek_blue",
    catalog: null,
    plcMode: "symbolic",
    ports: [],
    controls: [],
    parsedTags: [],
    selectedTagNames: new Set(),
    lastValidateOk: null,
    lastBuiltPath: null,
    semanticPlan: null,
  };

  function setStep(n) {
    wiz.step = Math.max(1, Math.min(4, Number(n) || 1));
    modal.querySelectorAll(".wiz-step").forEach((b) => b.classList.toggle("active", Number(b.dataset.step) === wiz.step));
    modal.querySelectorAll(".wiz-pane").forEach((p) => {
      const act = Number(p.dataset.step) === wiz.step;
      p.classList.toggle("active", act);
      p.hidden = !act;
    });
    const prev = byId("wiz-btn-prev");
    const next = byId("wiz-btn-next");
    const hint = byId("wiz-foot-hint");
    if (prev) prev.disabled = wiz.step === 1;
    if (next) next.hidden = wiz.step === 4;
    if (hint) hint.textContent = `第 ${wiz.step} / 4 步`;
    if (wiz.step === 3) applySubsystemGates();
    if (wiz.step === 4) renderSummary();
  }

  function openWizard() {
    modal.hidden = false;
    setStep(1);
    if (!wiz.models.length) loadModels();
    if (!wiz.catalog) loadCatalog();
  }

  function closeWizard() {
    modal.hidden = true;
  }

  async function loadModels() {
    const sel = byId("wiz-model-select");
    const cnt = byId("wiz-model-count");
    try {
      const r = await fetch("/api/brands/weintek_ebpro/models");
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
      wiz.models = d.models || [];
      if (cnt) cnt.textContent = String(d.total_models || wiz.models.length);
      renderModelOptions("");
      const def = wiz.models.find((m) => Number(m.model_id) === 158) || wiz.models[0];
      if (def) {
        if (sel) sel.value = String(def.model_id);
        selectModel(def.model_id);
      }
    } catch (err) {
      const box = byId("wiz-model-caps");
      if (box) box.innerHTML = `<div class="wiz-msg err">加载机型失败：${esc(err.message)}</div>`;
    }
  }

  function renderModelOptions(q) {
    const sel = byId("wiz-model-select");
    if (!sel) return;
    const kw = String(q || "").trim().toLowerCase();
    const list = kw
      ? wiz.models.filter((m) => `${m.name} ${m.series} ${m.model_id} ${m.ebpro_name}`.toLowerCase().includes(kw))
      : wiz.models;
    sel.innerHTML = list
      .map((m) => {
        const res = (m.resolutions && m.resolutions[0]) ? `${m.resolutions[0][0]}×${m.resolutions[0][1]}` : "headless";
        return `<option value="${m.model_id}">${esc(m.name)} (mid=${m.model_id}) · ${esc(res)} · ${esc(m.container_ext)} · ${esc(m.tier || "-")}</option>`;
      })
      .join("");
  }

  async function selectModel(mid) {
    const m = wiz.models.find((x) => Number(x.model_id) === Number(mid));
    if (!m) return;
    wiz.selectedModel = m;
    const box = byId("wiz-model-caps");
    const cs = m.capabilities_summary || {};
    let fullCaps = null;
    try {
      const r = await fetch(`/api/models/${m.model_id}/capabilities`);
      if (r.ok) fullCaps = await r.json();
    } catch (_) {
      fullCaps = null;
    }
    wiz.selectedCaps = (fullCaps && fullCaps.capabilities) || cs;
    const res = (m.resolutions && m.resolutions[0]) ? `${m.resolutions[0][0]}×${m.resolutions[0][1]}` : "无屏/网关";
    const chip = (label, ok, extra) => `<div class="wiz-cap-chip ${ok ? "ok" : "no"}"><span>${esc(label)}</span><strong>${esc(extra != null ? extra : (ok ? "支持" : "不支持"))}</strong></div>`;
    if (box) {
      box.innerHTML = [
        chip("能力档位", true, m.tier || "-"),
        chip("容器 / 分辨率", true, `${m.container_ext} · ${res}`),
        chip("配方库 (recipes)", !!wiz.selectedCaps.recipes),
        chip("操作日志 (oplog)", !!wiz.selectedCaps.operation_log),
        chip("JS 元件", !!wiz.selectedCaps.js_object),
        chip("64-bit 数据", !!wiz.selectedCaps.data_64bit),
        chip("CODESYS", !!wiz.selectedCaps.codesys),
        chip("体积上限", true, m.max_project_mb ? `${m.max_project_mb} MB` : "-"),
      ].join("");
    }
    const btnBuild = byId("wiz-btn-build");
    if (btnBuild) btnBuild.textContent = `生成 ${m.container_ext} 并立即在画布打开`;
    applySubsystemGates();
  }

  function applySubsystemGates() {
    const caps = wiz.selectedCaps || {};
    const m = wiz.selectedModel;
    const gate = (idCheck, idCard, idNote, supported, reason) => {
      const chk = byId(idCheck);
      const card = byId(idCard);
      const note = byId(idNote);
      if (chk) {
        chk.disabled = !supported;
        if (!supported) chk.checked = false;
      }
      if (card) card.classList.toggle("gated", !supported);
      if (note) note.textContent = supported ? "" : `已拦截：${reason}`;
    };
    const isGw = !!(m && m.is_gateway);
    gate("wiz-sub-recipe", "wiz-sub-recipe-card", "wiz-gate-recipe", caps.recipes !== false && !isGw, "当前机型不支持配方库界面");
    gate("wiz-sub-oplog", "wiz-sub-oplog-card", "wiz-gate-oplog", caps.operation_log !== false && !isGw, "当前机型不支持操作日志");
    gate("wiz-sub-alarm", "wiz-sub-alarm-card", "wiz-gate-alarm", true, "");
    gate("wiz-sub-datalog", "wiz-sub-datalog-card", "wiz-gate-datalog", true, "");
  }

  async function loadCatalog() {
    const sum = byId("wiz-driver-summary");
    const secSel = byId("wiz-sec-class");
    try {
      const r = await fetch("/api/plc/builder/catalog");
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
      wiz.catalog = d;
      if (sum) sum.textContent = `精标 ${d.curated_count} 驱动 · 收割 ${d.harvested_count} 驱动 · ${(d.serial_baud_rates || []).length} 档波特率`;
      if (secSel) {
        const classes = d.security_classes || ["A", "B", "C", "D", "E", "F"];
        secSel.innerHTML = `<option value="">不启用权限互锁</option>` + classes.map((c) => `<option value="${esc(c)}">Class ${esc(c)}</option>`).join("");
      }
      if (!wiz.ports.length && d.drivers && d.drivers.length) {
        const first = d.drivers.find((x) => x.key === "modbus_tcp") || d.drivers[0];
        wiz.ports.push({
          driver: first.key,
          name: "PLC1",
          interface: first.interface || "ethernet",
          host: "192.168.1.10",
          port: first.default_port || 502,
          com_port: "COM1",
          baud_rate: 9600,
          station: first.default_station || 1,
        });
      }
      if (!wiz.controls.length) {
        wiz.controls.push({ kind: "numeric", label: "主轴转速", plc: "PLC1", addr: "4x 1", data_format: "uint16", x: 60, y: 120, w: 180, h: 48 });
      }
      renderPorts();
      renderControls();
    } catch (err) {
      if (sum) sum.textContent = `驱动目录加载失败：${err.message}`;
    }
  }

  function renderPorts() {
    const box = byId("wiz-ports-list");
    if (!box || !wiz.catalog) return;
    const drivers = wiz.catalog.drivers || [];
    const bauds = wiz.catalog.serial_baud_rates || [9600, 19200, 38400, 57600, 115200];
    box.innerHTML = wiz.ports
      .map((p, idx) => {
        const isSerial = String(p.interface || "").toLowerCase().includes("serial") || String(p.driver || "").includes("rtu");
        const drvOpts = drivers.map((d) => `<option value="${esc(d.key)}" ${d.key === p.driver ? "selected" : ""}>${esc(d.display_name)} (${d.driver_id})</option>`).join("");
        const baudOpts = bauds.map((b) => `<option value="${b}" ${Number(b) === Number(p.baud_rate) ? "selected" : ""}>${b}</option>`).join("");
        return `<div class="wiz-row" data-pidx="${idx}">
          <select class="wb-select-mini wiz-p-drv" style="max-width:210px">${drvOpts}</select>
          <input class="wb-input insp-mono wiz-p-name" style="width:74px" value="${esc(p.name)}" placeholder="名称" />
          ${isSerial
            ? `<select class="wb-select-mini wiz-p-com"><option value="COM1" ${p.com_port === "COM1" ? "selected" : ""}>COM1</option><option value="COM2" ${p.com_port === "COM2" ? "selected" : ""}>COM2</option><option value="COM3" ${p.com_port === "COM3" ? "selected" : ""}>COM3</option></select>
               <select class="wb-select-mini wiz-p-baud">${baudOpts}</select>`
            : `<input class="wb-input insp-mono wiz-p-host" style="width:118px" value="${esc(p.host || "192.168.1.10")}" placeholder="IP" />
               <input class="wb-input insp-mono wiz-p-port" style="width:62px" type="number" value="${Number(p.port || 502)}" />`}
          <input class="wb-input insp-mono wiz-p-stn" style="width:52px" type="number" value="${Number(p.station || 1)}" title="站号" />
          <button type="button" class="wb-btn wiz-p-del" title="移除">✕</button>
        </div>`;
      })
      .join("");
    box.querySelectorAll(".wiz-row").forEach((row) => {
      const idx = Number(row.dataset.pidx);
      const p = wiz.ports[idx];
      row.querySelector(".wiz-p-drv").addEventListener("change", (e) => {
        const d = (wiz.catalog.drivers || []).find((x) => x.key === e.target.value);
        p.driver = e.target.value;
        if (d) {
          p.interface = d.interface || "ethernet";
          p.port = d.default_port || p.port || 502;
          p.station = d.default_station || p.station || 1;
        }
        renderPorts();
      });
      row.querySelector(".wiz-p-name").addEventListener("input", (e) => { p.name = e.target.value; });
      const host = row.querySelector(".wiz-p-host");
      if (host) host.addEventListener("input", (e) => { p.host = e.target.value; });
      const port = row.querySelector(".wiz-p-port");
      if (port) port.addEventListener("input", (e) => { p.port = Number(e.target.value) || 502; });
      const com = row.querySelector(".wiz-p-com");
      if (com) com.addEventListener("change", (e) => { p.com_port = e.target.value; });
      const baud = row.querySelector(".wiz-p-baud");
      if (baud) baud.addEventListener("change", (e) => { p.baud_rate = Number(e.target.value) || 9600; });
      row.querySelector(".wiz-p-stn").addEventListener("input", (e) => { p.station = Number(e.target.value) || 1; });
      row.querySelector(".wiz-p-del").addEventListener("click", () => { wiz.ports.splice(idx, 1); renderPorts(); });
    });
  }

  function renderControls() {
    const box = byId("wiz-ctrls-list");
    if (!box) return;
    const fmts = (wiz.catalog && wiz.catalog.numeric_data_formats) || ["uint16", "int16", "uint32", "int32", "float32"];
    box.innerHTML = wiz.controls
      .map((c, idx) => `<div class="wiz-row" data-cidx="${idx}">
        <select class="wb-select-mini wiz-c-kind">
          <option value="numeric" ${c.kind === "numeric" ? "selected" : ""}>数值显示</option>
          <option value="toggle" ${c.kind === "toggle" ? "selected" : ""}>开关按钮</option>
          <option value="lamp" ${c.kind === "lamp" ? "selected" : ""}>指示灯</option>
        </select>
        <input class="wb-input wiz-c-label" style="width:92px" value="${esc(c.label)}" placeholder="标签" />
        <input class="wb-input insp-mono wiz-c-plc" style="width:60px" value="${esc(c.plc)}" placeholder="PLC" />
        <input class="wb-input insp-mono wiz-c-addr" style="width:74px" value="${esc(c.addr)}" placeholder="4x 1" />
        <select class="wb-select-mini wiz-c-fmt">${fmts.map((f) => `<option value="${esc(f)}" ${f === c.data_format ? "selected" : ""}>${esc(f)}</option>`).join("")}</select>
        <button type="button" class="wb-btn wiz-c-del">✕</button>
      </div>`)
      .join("");
    box.querySelectorAll(".wiz-row").forEach((row) => {
      const idx = Number(row.dataset.cidx);
      const c = wiz.controls[idx];
      row.querySelector(".wiz-c-kind").addEventListener("change", (e) => { c.kind = e.target.value; });
      row.querySelector(".wiz-c-label").addEventListener("input", (e) => { c.label = e.target.value; });
      row.querySelector(".wiz-c-plc").addEventListener("input", (e) => { c.plc = e.target.value; });
      row.querySelector(".wiz-c-addr").addEventListener("input", (e) => { c.addr = e.target.value; });
      row.querySelector(".wiz-c-fmt").addEventListener("change", (e) => { c.data_format = e.target.value; });
      row.querySelector(".wiz-c-del").addEventListener("click", () => { wiz.controls.splice(idx, 1); renderControls(); });
    });
  }

  function buildSpecPayload() {
    const sec = byId("wiz-sec-class")?.value || "";
    const ports = wiz.ports.map((p) => {
      const isSerial = String(p.interface || "").toLowerCase().includes("serial") || String(p.driver || "").includes("rtu");
      const out = { driver: p.driver, name: p.name, station: Number(p.station || 1) };
      if (isSerial) {
        out.com_port = p.com_port || "COM1";
        out.baud_rate = Number(p.baud_rate || 9600);
      } else {
        out.host = p.host || "192.168.1.10";
        out.port = Number(p.port || 502);
      }
      return out;
    });
    const controls = wiz.controls.map((c, i) => {
      const obj = {
        kind: c.kind,
        label: c.label || `Tag_${i + 1}`,
        device: c.plc || (ports[0] && ports[0].name) || "PLC1",
        addr: c.addr || "4x 1",
        x: 60 + (i % 4) * 210,
        y: 120 + Math.floor(i / 4) * 76,
        w: 180,
        h: 48,
      };
      if (c.kind === "numeric") obj.data_format = c.data_format || "uint16";
      if (sec) obj.security_class = sec;
      return obj;
    });
    return {
      container_ext: (wiz.selectedModel && wiz.selectedModel.container_ext) || ".cmtp",
      model_id: (wiz.selectedModel && wiz.selectedModel.model_id) || 158,
      theme_id: wiz.skin,
      ports,
      controls,
    };
  }

  async function validateSpec() {
    const msg = byId("wiz-validate-msg");
    if (!msg) return;
    msg.className = "wiz-msg";
    msg.textContent = "校验中…";
    try {
      const spec = buildSpecPayload();
      const r = await fetch("/api/plc/builder/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ spec, target_ext: spec.container_ext }),
      });
      const d = await r.json();
      if (!r.ok) {
        wiz.lastValidateOk = false;
        msg.className = "wiz-msg err";
        msg.textContent = `校验拦截：${d.detail || r.status}`;
        return;
      }
      wiz.lastValidateOk = true;
      msg.className = "wiz-msg ok";
      msg.textContent = `校验通过（${spec.ports.length} 台 PLC / ${spec.controls.length} 个控件）`;
    } catch (err) {
      wiz.lastValidateOk = false;
      msg.className = "wiz-msg err";
      msg.textContent = `请求失败：${err.message}`;
    }
  }

  async function validateMacro() {
    const msg = byId("wiz-macro-msg");
    const src = byId("wiz-macro-src")?.value || "";
    if (!msg) return;
    msg.className = "wiz-msg";
    msg.textContent = "宏校验中…";
    try {
      const spec = buildSpecPayload();
      const r = await fetch("/api/plc/builder/validate-macro", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ macro_source: src, ports: spec.ports, macro_name: "main" }),
      });
      const d = await r.json();
      if (d.ok) {
        msg.className = "wiz-msg ok";
        msg.textContent = `宏校验通过（引用 ${(d.bindings || []).length} 条）`;
      } else {
        msg.className = "wiz-msg err";
        msg.textContent = `宏校验拦截：${(d.errors || []).join("；") || "未知错误"}`;
      }
    } catch (err) {
      msg.className = "wiz-msg err";
      msg.textContent = `宏校验失败：${err.message}`;
    }
  }

  async function parseSymbolicTags() {
    const fileInput = byId("wiz-tag-file");
    const pathInput = byId("wiz-tag-path");
    const sum = byId("wiz-tag-summary");
    const tbody = byId("wiz-tag-tbody");
    if (sum) sum.textContent = "正在解析点表…";
    try {
      let r;
      if (fileInput && fileInput.files && fileInput.files[0]) {
        const fd = new FormData();
        fd.append("file", fileInput.files[0]);
        r = await fetch("/api/plc-tags/import?preview_limit=500&include_csv=false", { method: "POST", body: fd });
      } else if (pathInput && pathInput.value.trim()) {
        r = await fetch("/api/plc-tags/import", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: pathInput.value.trim(), preview_limit: 500, include_csv: false }),
        });
      } else {
        if (sum) sum.innerHTML = `<span style="color:var(--red)">请先选择文件或输入本机点表路径。</span>`;
        return;
      }
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
      wiz.parsedTags = d.tags_preview || [];
      wiz.selectedTagNames = new Set(wiz.parsedTags.map((t) => t.tag_name));
      // 调用正式「点表语义装配引擎 + 主动式工控副驾驶」
      let semantic = null;
      try {
        const sr = await fetch("/api/plc/builder/semantic-compose", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            tags: wiz.parsedTags,
            model_id_or_name: (wiz.selectedModel && wiz.selectedModel.model_id) || 158,
            theme_id: wiz.skin,
          }),
        });
        if (sr.ok) semantic = await sr.json();
      } catch (_) {
        semantic = null;
      }
      wiz.semanticPlan = semantic;
      const semByName = {};
      if (semantic && semantic.groups) {
        Object.entries(semantic.groups).forEach(([grp, arr]) => {
          (arr || []).forEach((item) => { semByName[item.tag_name] = grp; });
        });
      }
      if (sum) {
        const savedTxt = (semantic && semantic.saved_widgets > 0) ? ` · <strong style="color:var(--green)">节省 ${semantic.saved_widgets} 个传统控件</strong>` : "";
        sum.innerHTML = `已解析 <strong>${esc(d.source_file)}</strong>（${esc(d.brand)} · driver_id=${esc(d.ebpro_driver_id)}）· 共 <strong>${d.tag_count}</strong> 条（嵌套/数组 ${d.nested_count} 条）${savedTxt}`;
      }
      const copilotBox = byId("wiz-copilot-box");
      if (copilotBox) {
        const cards = (semantic && semantic.copilot_cards) || [];
        copilotBox.innerHTML = cards.map((c) => {
          const cls = c.severity === "recommend" ? "wiz-msg ok" : (c.severity === "advisory" ? "wiz-msg err" : "wiz-msg");
          return `<div class="${cls}"><strong>${esc(c.title)}</strong><div style="font-size:11px;margin-top:2px">${esc(c.detail)}</div><div class="insp-muted" style="font-size:10.5px;margin-top:2px">依据：${esc(c.manual_ref || "")}</div></div>`;
        }).join("");
      }
      if (tbody) {
        tbody.innerHTML = wiz.parsedTags
          .map((t) => `<tr>
            <td><input type="checkbox" class="wiz-tag-chk" data-tag="${esc(t.tag_name)}" checked /></td>
            <td class="insp-mono">${esc(t.tag_name)}</td>
            <td>${esc(t.data_type)}</td>
            <td>${esc(semByName[t.tag_name] || "-")}</td>
            <td class="insp-mono">${esc((t.array_dims || []).join(",") || "-")}</td>
            <td>${esc(t.comment || "")}</td>
          </tr>`)
          .join("") || `<tr><td colspan="6" class="insp-muted">无标签</td></tr>`;
        tbody.querySelectorAll(".wiz-tag-chk").forEach((chk) => {
          chk.addEventListener("change", () => {
            if (chk.checked) wiz.selectedTagNames.add(chk.dataset.tag);
            else wiz.selectedTagNames.delete(chk.dataset.tag);
          });
        });
      }
    } catch (err) {
      if (sum) sum.innerHTML = `<span style="color:var(--red)">解析失败：${esc(err.message)}</span>`;
    }
  }

  function renderSummary() {
    const box = byId("wiz-summary-box");
    const m = wiz.selectedModel;
    if (!box) return;
    const engine = byId("wiz-build-engine")?.value || "plc";
    const subs = [
      byId("wiz-sub-recipe")?.checked ? "配方库" : null,
      byId("wiz-sub-alarm")?.checked ? "报警列表" : null,
      byId("wiz-sub-datalog")?.checked ? "资料取样" : null,
      byId("wiz-sub-oplog")?.checked ? `操作日志(${byId("wiz-oplog-medium")?.value || "hmi_memory"})` : null,
    ].filter(Boolean);
    box.innerHTML = [
      `机型：${esc(m ? `${m.name} (mid=${m.model_id}, ${m.container_ext}, ${m.tier || "-"})` : "未选择")}`,
      `皮肤：${esc(wiz.skin)}`,
      `模式：${wiz.plcMode === "symbolic" ? `符号点表（已选 ${wiz.selectedTagNames.size} 条）` : `绝对地址/串口（${wiz.ports.length} 台 PLC, ${wiz.controls.length} 控件）`}`,
      `子系统：${subs.length ? esc(subs.join(" · ")) : "无"}`,
      `构建接口：${engine === "subsystems" ? "POST /api/plc/builder/build-subsystems" : "POST /api/plc/builder/build"}`,
    ].join("<br/>");
  }

  async function runBuild() {
    const status = byId("wiz-build-status");
    const resCard = byId("wiz-result-card");
    const resBox = byId("wiz-result-box");
    const btn = byId("wiz-btn-build");
    const engine = byId("wiz-build-engine")?.value || "plc";
    const outPathRaw = (byId("wiz-out-path")?.value || "").trim() || null;
    if (btn) btn.disabled = true;
    if (status) status.textContent = "正在调用后端生成工程并回读验真…";
    try {
      let resp;
      if (engine === "subsystems") {
        const opOn = !!byId("wiz-sub-oplog")?.checked;
        const payload = {
          out_path: outPathRaw,
          model_id_or_name: (wiz.selectedModel && wiz.selectedModel.model_id) || 158,
          theme_id: wiz.skin,
          recipes: byId("wiz-sub-recipe")?.checked ? [{ name: "默认配方", fields: [{ name: "参数1", addr: "LW 10", data_type: "INT" }] }] : [],
          alarms: byId("wiz-sub-alarm")?.checked ? [{ text: "急停报警", addr: "LB 10", mode: "bit" }] : [],
          datalogs: byId("wiz-sub-datalog")?.checked ? [{ name: "采样1", period_ms: 1000, channels: [{ name: "CH1", addr: "LW 20", data_type: "INT" }] }] : [],
          operation_log: opOn ? { enabled: true, storage_medium: byId("wiz-oplog-medium")?.value || "hmi_memory" } : null,
        };
        resp = await fetch("/api/plc/builder/build-subsystems", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } else {
        const spec = buildSpecPayload();
        resp = await fetch("/api/plc/builder/build", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ out_path: outPathRaw, spec, verify_readback: true }),
        });
      }
      const d = await resp.json();
      if (!resp.ok) throw new Error(d.detail || `HTTP ${resp.status}`);
      const genPath = d.out_path || d.path || "";
      wiz.lastBuiltPath = genPath || null;
      const btnPrev = byId("wiz-btn-preview-capture");
      if (btnPrev) btnPrev.disabled = !wiz.lastBuiltPath;
      let loadedMsg = "";
      let doctorMsg = "";
      if (genPath && window.__WEINVIEW_WORKBENCH__ && typeof window.__WEINVIEW_WORKBENCH__.importByPath === "function") {
        try {
          await window.__WEINVIEW_WORKBENCH__.importByPath(genPath);
          loadedMsg = `<span style="color:var(--green)">✓ 已自动加载至中央画布</span>`;
          const docResp = await fetch("/api/project/doctor", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              model_id: (wiz.selectedModel && wiz.selectedModel.model_id) || 158,
              devices: (buildSpecPayload().ports || []).map((p) => ({ name: p.name, driver: p.driver })),
            }),
          });
          if (docResp.ok) {
            const doc = await docResp.json();
            const score = doc.score != null ? `${doc.score} 分` : (doc.ok ? "通过" : "有告警");
            doctorMsg = `Doctor 体检：<strong>${esc(score)}</strong>（缺陷 ${Number((doc.defects || []).length)} · 提醒 ${Number((doc.advisories || []).length)}）`;
          }
        } catch (loadErr) {
          loadedMsg = `<span style="color:var(--amber)">自动加载画布提示：${esc(loadErr.message)}</span>`;
        }
      }
      if (resCard) resCard.hidden = false;
      if (resBox) {
        resBox.innerHTML = [
          `<div style="color:var(--green);font-weight:700">✓ 工程生成成功</div>`,
          `输出路径：<code class="insp-mono">${esc(genPath)}</code>`,
          loadedMsg ? `<div>${loadedMsg}</div>` : "",
          doctorMsg ? `<div>${doctorMsg}</div>` : "",
        ].filter(Boolean).join("");
      }
      if (status) status.textContent = "完成";
    } catch (err) {
      if (resCard) resCard.hidden = false;
      if (resBox) resBox.innerHTML = `<div class="wiz-msg err">生成失败：${esc(err.message)}</div>`;
      if (status) status.textContent = "失败";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  btnOpen.addEventListener("click", openWizard);
  byId("btn-close-wizard")?.addEventListener("click", closeWizard);
  byId("wizard-backdrop")?.addEventListener("click", closeWizard);
  byId("wiz-btn-prev")?.addEventListener("click", () => setStep(wiz.step - 1));
  byId("wiz-btn-next")?.addEventListener("click", () => setStep(wiz.step + 1));
  modal.querySelectorAll(".wiz-step").forEach((b) => b.addEventListener("click", () => setStep(b.dataset.step)));
  byId("wiz-model-search")?.addEventListener("input", (e) => renderModelOptions(e.target.value));
  byId("wiz-model-select")?.addEventListener("change", (e) => selectModel(e.target.value));
  modal.querySelectorAll(".wiz-skin-btn").forEach((b) => {
    b.addEventListener("click", () => {
      wiz.skin = b.dataset.skin;
      modal.querySelectorAll(".wiz-skin-btn").forEach((x) => x.classList.toggle("active", x === b));
    });
  });
  modal.querySelectorAll("#wiz-plc-mode-bar .seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      wiz.plcMode = b.dataset.mode;
      modal.querySelectorAll("#wiz-plc-mode-bar .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      byId("wiz-plc-address-pane").hidden = wiz.plcMode !== "address";
      byId("wiz-plc-symbolic-pane").hidden = wiz.plcMode !== "symbolic";
    });
  });
  byId("wiz-btn-add-port")?.addEventListener("click", () => {
    const first = (wiz.catalog && wiz.catalog.drivers && wiz.catalog.drivers[0]) || { key: "modbus_tcp", interface: "ethernet", default_port: 502, default_station: 1 };
    wiz.ports.push({ driver: first.key, name: `PLC${wiz.ports.length + 1}`, interface: first.interface || "ethernet", host: `192.168.1.${10 + wiz.ports.length}`, port: first.default_port || 502, com_port: "COM1", baud_rate: 9600, station: first.default_station || 1 });
    renderPorts();
  });
  byId("wiz-btn-add-ctrl")?.addEventListener("click", () => {
    const p = wiz.ports[0]?.name || "PLC1";
    wiz.controls.push({ kind: "numeric", label: `测点${wiz.controls.length + 1}`, plc: p, addr: `4x ${wiz.controls.length + 1}`, data_format: "uint16" });
    renderControls();
  });
  byId("wiz-btn-validate-spec")?.addEventListener("click", validateSpec);
  byId("wiz-btn-validate-macro")?.addEventListener("click", validateMacro);
  byId("wiz-btn-parse-tags")?.addEventListener("click", parseSymbolicTags);
  byId("wiz-tag-check-all")?.addEventListener("change", (e) => {
    const on = !!e.target.checked;
    modal.querySelectorAll(".wiz-tag-chk").forEach((c) => {
      c.checked = on;
      if (on) wiz.selectedTagNames.add(c.dataset.tag);
      else wiz.selectedTagNames.delete(c.dataset.tag);
    });
  });
  byId("wiz-btn-build")?.addEventListener("click", runBuild);
  byId("wiz-btn-preview-capture")?.addEventListener("click", async () => {
    const gal = byId("wiz-preview-gallery");
    const status = byId("wiz-build-status");
    if (!wiz.lastBuiltPath) return;
    if (status) status.textContent = "正在调用本机 EBPro 497 编译并回传预览…";
    try {
      const r = await fetch("/api/plc/builder/preview-capture", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cmtp_path: wiz.lastBuiltPath }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
      if (status) status.textContent = `编译完成：${d.errors} 错误, ${d.warnings} 警告`;
      if (gal) {
        const imgs = (d.previews || []).map((p) => `<figure style="margin:0;max-width:280px"><img src="${esc(p.data_url)}" style="width:100%;border:1px solid var(--line);border-radius:4px" /><figcaption class="insp-muted" style="font-size:10.5px">${esc(p.name)}</figcaption></figure>`).join("");
        gal.innerHTML = imgs || `<div class="insp-muted" style="font-size:11.5px">编译通过（${Number(d.errors || 0)} 错误 / ${Number(d.warnings || 0)} 警告），日志：<code class="insp-mono">${esc(d.log_path || "")}</code></div>`;
      }
    } catch (err) {
      if (status) status.textContent = `预览回传失败：${err.message}`;
    }
  });
})();
