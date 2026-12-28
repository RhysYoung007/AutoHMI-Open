/* WeinviewStudio V4.5 · 桌面 IDE 质感增强：拼音首字母检索 / Dock 折叠 / 状态栏 / 排列 / 格式刷 / 锁定显隐 / 全局字体 / 空闲 LB·LW 分配（100% Clean-Room，离线零 CDN） */
(() => {
  "use strict";

  // ---------------------------------------------------------------------------
  // 1. 离线轻量拼音首字母映射表（覆盖高频工控 HMI 汉字，纯内存零依赖）
  // ---------------------------------------------------------------------------
  const PY_MAP = {
    a: "安按凹",
    b: "报备北闭比变编标表别并波拨玻薄补不步部布泵板版班搬包绑倍本",
    c: "操测层差查产长常超车彻称成程持池充重出初除处传窗吹垂春纯词次从凑粗催脆存错槽采材参残",
    d: "大带待单挡刀导倒到道得灯低底抵地第点电掉调叠定东动冻洞抖斗读堵度短断对吨多惰端档达打",
    e: "二额定额",
    f: "发阀翻反返范方防房放飞废分丰封峰风缝浮符幅服辐辅复副覆负附附府付",
    g: "改盖干感刚钢高膏稿告格隔个各给根跟更工功供公攻关观管光广归轨规滚过锅滤辊",
    h: "海含焊行耗号合何和核盒黑横衡恒红洪烘后厚呼糊互护滑化画话划坏换黄回毁会汇混或货获霍",
    j: "机基积激急集级挤计记技继加夹家价架间监减检简件见健建键江浆交浇角绞脚较焦教接节洁结解界借介金紧进近禁精经景警径镜净静纠就居局矩具锯卷决绝均",
    k: "开刊看靠考科颗可克刻空控口扣库跨块快宽矿况框扩",
    l: "拉喇来栏蓝篮览懒烂朗浪劳老烙乐雷类累冷离理里力立励利例粒连联帘廉练炼量两亮辆料裂烈林临邻淋灵铃领另留流六龙隆楼漏露录路陆虑铝绿率",
    m: "麻马码满慢忙毛毛矛冒帽每美门蒙猛梦米密免面描秒苗灭民敏名明铭模磨抹末莫膜母目",
    n: "拿哪纳内能泥拟你逆年黏粘念娘酿鸟捏柠凝牛纽农浓弄努暖挪",
    o: "偶",
    p: "爬怕拍排牌盘判盼旁胖抛跑泡胚陪培赔配喷盆棚膨碰批皮偏片飘拼频品平评瓶屏破扑铺普谱",
    q: "七漆齐其奇启起气弃汽器恰千牵签前潜浅欠枪强墙抢切且亲侵轻倾清晴情请穷求球区驱屈取去全权泉",
    r: "然燃染让扰绕热人认任仍日融容溶柔肉如入软锐润若",
    s: "塞三散扫色森杀沙筛山闪善伤上烧少绍设社射摄涉申伸深身神升生绳省圣盛失师湿十石时实拾识食使始世市事视试势室收手守首受授输书舒疏熟数术束竖双水顺说丝司私死四送松速算岁所索锁",
    t: "它塔台太态抬泰炭碳探烫掏涛逃套特腾梯提题体替天添田填条跳贴铁厅听停通同铜筒统痛头投透突图涂土兔团推腿退托拖",
    w: "挖外弯完玩晚万网往望危威微围唯维伟伪尾纬未位味温稳问翁我握污无五午舞武物误",
    x: "西吸锡稀息悉稀希习席洗喜系细隙下吓夏先纤掀鲜闲显险现线限相箱香详响想向象项橡削销小晓校效歇协斜谐写泄卸谢心新信星行形型醒兴修锈虚须需许序续旋悬选削学雪巡寻训迅",
    y: "压押哑牙芽哑亚严研盐颜延眼演厌验艳阳扬杨洋仰养氧样腰摇咬药要页液一移遗已以易异亿义意议益翼因阴音银引印应硬映拥永用优由油游友有右又于余鱼娱予雨语羽玉域欲浴遇预愈元原圆园源远院愿约月悦越云匀允运晕",
    z: "杂载再在赞脏早造噪燥则责择增扎闸渣轧粘展占站张章涨掌账仗照罩折者这真针侦振镇阵争整正证政支织汁知值止指纸只置制治质中终钟种重周轴逐主煮助住注驻抓专砖转桩装撞状追准捉桌着姿资紫字自总纵走租足组阻钻最左作坐做座",
  };
  const CHAR_TO_PY = new Map();
  for (const [py, chars] of Object.entries(PY_MAP)) {
    for (const ch of chars) {
      if (!CHAR_TO_PY.has(ch)) CHAR_TO_PY.set(ch, py);
    }
  }

  function toPinyinInitials(str) {
    let out = "";
    const s = String(str || "");
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      out += CHAR_TO_PY.get(ch) || ch.toLowerCase();
    }
    return out;
  }

  function matchesQuery(text, rawQuery) {
    const q = String(rawQuery || "").trim().toLowerCase();
    if (!q) return true;
    const src = String(text || "").toLowerCase();
    if (src.includes(q)) return true;
    // 纯 ASCII 字母或数字查询走拼音首字母匹配
    if (/^[a-z0-9]+$/.test(q)) {
      const ini = toPinyinInitials(text);
      if (ini.includes(q)) return true;
    }
    return false;
  }

  window.WVS_PINYIN = { toPinyinInitials, matches: matchesQuery };

  // ---------------------------------------------------------------------------
  // 2. 初始化 V4.5 IDE 增强
  // ---------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);
  const v45 = {
    snapEnabled: true,
    gridSize: 8,
    formatBrush: null, // { font_size, color, bg_color, font_name, align }
    formatBrushActive: false,
    multiKeys: new Set(),
    lockedKeys: new Set(),
    hiddenKeys: new Set(),
    dockLeftCollapsed: false,
    dockRightCollapsed: false,
    revision: 1,
  };

  function getApi() {
    return window.__WEINVIEW_WORKBENCH__ || null;
  }

  function showToast(msg) {
    const api = getApi();
    if (api && typeof api.showToast === "function") {
      api.showToast(msg);
      return;
    }
    const t = $("wb-toast");
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    setTimeout(() => { t.hidden = true; }, 2200);
  }

  // ---- 左右可折叠 Dock ----
  function applyDockState() {
    const wb = $("view-controls");
    if (!wb) return;
    wb.classList.toggle("dock-left-collapsed", v45.dockLeftCollapsed);
    wb.classList.toggle("dock-right-collapsed", v45.dockRightCollapsed);
    const bl = $("btn-dock-left");
    const br = $("btn-dock-right");
    const elL = $("dock-edge-left");
    const elR = $("dock-edge-right");
    if (bl) bl.setAttribute("aria-pressed", String(v45.dockLeftCollapsed));
    if (br) br.setAttribute("aria-pressed", String(v45.dockRightCollapsed));
    if (elL) elL.hidden = !v45.dockLeftCollapsed;
    if (elR) elR.hidden = !v45.dockRightCollapsed;
    try {
      localStorage.setItem("wvs_dock_left", v45.dockLeftCollapsed ? "1" : "0");
      localStorage.setItem("wvs_dock_right", v45.dockRightCollapsed ? "1" : "0");
    } catch (_) {}
    setTimeout(() => window.dispatchEvent(new Event("resize")), 210);
  }

  function initDock() {
    try {
      v45.dockLeftCollapsed = localStorage.getItem("wvs_dock_left") === "1";
      v45.dockRightCollapsed = localStorage.getItem("wvs_dock_right") === "1";
    } catch (_) {}
    $("btn-dock-left")?.addEventListener("click", () => { v45.dockLeftCollapsed = !v45.dockLeftCollapsed; applyDockState(); });
    $("btn-dock-right")?.addEventListener("click", () => { v45.dockRightCollapsed = !v45.dockRightCollapsed; applyDockState(); });
    $("dock-edge-left")?.addEventListener("click", () => { v45.dockLeftCollapsed = false; applyDockState(); });
    $("dock-edge-right")?.addEventListener("click", () => { v45.dockRightCollapsed = false; applyDockState(); });
    applyDockState();
  }

  // ---- 底部极简 IDE 状态栏 ----
  function syncStatusBar() {
    const api = getApi();
    if (!api) return;
    const st = api.getState();
    const modeEl = $("sb-mode-capsule");
    if (modeEl) {
      if (st.liveOnline) {
        modeEl.textContent = "在线监看";
        modeEl.className = "sb-capsule sb-live";
      } else if (st.tryRun) {
        modeEl.textContent = "0秒试跑";
        modeEl.className = "sb-capsule sb-try";
      } else {
        modeEl.textContent = "设计模式";
        modeEl.className = "sb-capsule";
      }
    }
    const revEl = $("sb-rev");
    if (revEl) revEl.textContent = `Rev #${v45.revision}`;

    const zoomSlider = $("zoom-slider");
    const pct = Math.max(1, Math.min(300, Math.round((st.zoom || 1) * 100)));
    if (zoomSlider && document.activeElement !== zoomSlider) zoomSlider.value = String(pct);

    const coordsEl = $("sb-coords");
    const selCountEl = $("sb-sel-count");
    const activeSel = api.getSelectedObj ? api.getSelectedObj() : null;
    const nMulti = v45.multiKeys.size;
    if (selCountEl) {
      selCountEl.textContent = nMulti > 1 ? `已选 ${nMulti} 项` : activeSel ? "已选 1 项" : "未选中";
    }
    if (coordsEl) {
      if (activeSel) {
        const lockTag = v45.lockedKeys.has(activeSel.key) ? " · 已锁定" : "";
        coordsEl.textContent = `X:${activeSel.x ?? 0}  Y:${activeSel.y ?? 0}  W:${activeSel.w ?? 0}  H:${activeSel.h ?? 0}${lockTag}`;
      } else {
        coordsEl.textContent = "X:—  Y:—  W:—  H:—";
      }
    }

    // 同步按钮高亮
    const lockBtn = $("btn-lock-obj");
    const hideBtn = $("btn-hide-obj");
    const selKey = st.selectedObjKey;
    if (lockBtn) lockBtn.classList.toggle("active", !!(selKey && v45.lockedKeys.has(selKey)));
    if (hideBtn) hideBtn.classList.toggle("active", !!(selKey && v45.hiddenKeys.has(selKey)));
  }

  function applyVisualFlagsToStage() {
    const layer = $("layer-objects");
    if (!layer) return;
    layer.querySelectorAll(".hmi-obj").forEach((node) => {
      const k = node.dataset.key || "";
      node.classList.toggle("v45-multi-sel", v45.multiKeys.has(k));
      node.classList.toggle("v45-locked", v45.lockedKeys.has(k));
      node.classList.toggle("v45-hidden-edit", v45.hiddenKeys.has(k));
    });
  }

  // ---- 选中目标列表（支持多选） ----
  function getTargetEntries() {
    const api = getApi();
    if (!api || !api.getActiveWindowObjects) return [];
    const all = api.getActiveWindowObjects();
    const keys = v45.multiKeys.size > 0 ? v45.multiKeys : new Set([api.getState().selectedObjKey].filter(Boolean));
    return all.filter((e) => keys.has(e.key) && !v45.lockedKeys.has(e.key));
  }

  // ---- 排列：对齐 / 等距分布 / 等宽等高 ----
  function runArrange(mode) {
    const api = getApi();
    if (!api || !api.patchObjectGeometry) return;
    const targets = getTargetEntries();
    if (targets.length < 2) {
      showToast("请先 Ctrl+点选至少 2 个未锁定控件再执行排列");
      return;
    }
    const xs = targets.map((t) => Number(t.obj.x || 0));
    const ys = targets.map((t) => Number(t.obj.y || 0));
    const rs = targets.map((t) => Number(t.obj.x || 0) + Number(t.obj.w || 0));
    const bs = targets.map((t) => Number(t.obj.y || 0) + Number(t.obj.h || 0));
    const ref = targets[0].obj;

    if (mode === "align-left") {
      const minX = Math.min(...xs);
      targets.forEach((t) => api.patchObjectGeometry(t.key, { x: minX }));
    } else if (mode === "align-right") {
      const maxR = Math.max(...rs);
      targets.forEach((t) => api.patchObjectGeometry(t.key, { x: maxR - Number(t.obj.w || 0) }));
    } else if (mode === "align-top") {
      const minY = Math.min(...ys);
      targets.forEach((t) => api.patchObjectGeometry(t.key, { y: minY }));
    } else if (mode === "align-bottom") {
      const maxB = Math.max(...bs);
      targets.forEach((t) => api.patchObjectGeometry(t.key, { y: maxB - Number(t.obj.h || 0) }));
    } else if (mode === "match-width") {
      const w = Number(ref.w || 0);
      targets.slice(1).forEach((t) => api.patchObjectGeometry(t.key, { w }));
    } else if (mode === "match-height") {
      const h = Number(ref.h || 0);
      targets.slice(1).forEach((t) => api.patchObjectGeometry(t.key, { h }));
    } else if (mode === "dist-h" && targets.length >= 3) {
      const sorted = [...targets].sort((a, b) => Number(a.obj.x || 0) - Number(b.obj.x || 0));
      const totalW = sorted.reduce((acc, t) => acc + Number(t.obj.w || 0), 0);
      const span = (Number(sorted[sorted.length - 1].obj.x || 0) + Number(sorted[sorted.length - 1].obj.w || 0)) - Number(sorted[0].obj.x || 0);
      const gap = (span - totalW) / (sorted.length - 1);
      let cx = Number(sorted[0].obj.x || 0);
      sorted.forEach((t) => {
        api.patchObjectGeometry(t.key, { x: Math.round(cx) });
        cx += Number(t.obj.w || 0) + gap;
      });
    } else if (mode === "dist-v" && targets.length >= 3) {
      const sorted = [...targets].sort((a, b) => Number(a.obj.y || 0) - Number(b.obj.y || 0));
      const totalH = sorted.reduce((acc, t) => acc + Number(t.obj.h || 0), 0);
      const span = (Number(sorted[sorted.length - 1].obj.y || 0) + Number(sorted[sorted.length - 1].obj.h || 0)) - Number(sorted[0].obj.y || 0);
      const gap = (span - totalH) / (sorted.length - 1);
      let cy = Number(sorted[0].obj.y || 0);
      sorted.forEach((t) => {
        api.patchObjectGeometry(t.key, { y: Math.round(cy) });
        cy += Number(t.obj.h || 0) + gap;
      });
    } else if (mode === "dist-h" || mode === "dist-v") {
      showToast("等距分布需至少选中 3 个未锁定控件");
      return;
    }

    v45.revision += 1;
    api.rerenderCanvas && api.rerenderCanvas();
    applyVisualFlagsToStage();
    syncStatusBar();
    showToast(`已执行排列：${mode}（${targets.length} 个控件）`);
  }

  // ---- 格式刷 ----
  function toggleFormatBrush() {
    const api = getApi();
    const btn = $("btn-format-painter");
    if (v45.formatBrushActive) {
      v45.formatBrushActive = false;
      v45.formatBrush = null;
      btn?.classList.remove("active");
      $("canvas-stage")?.classList.remove("v45-brush-cursor");
      showToast("已退出格式刷");
      return;
    }
    const sel = api?.getSelectedObj?.();
    if (!sel) {
      showToast("请先选中一个源控件再点击格式刷");
      return;
    }
    v45.formatBrush = {
      font_size: sel.obj.font_size,
      font_name: sel.obj.font_name || sel.obj.font_family,
      color: sel.obj.color || sel.obj.fg_color,
      bg_color: sel.obj.bg_color,
      align: sel.obj.align,
    };
    v45.formatBrushActive = true;
    btn?.classList.add("active");
    $("canvas-stage")?.classList.add("v45-brush-cursor");
    showToast("格式刷已取样：点击目标控件即可粘贴样式");
  }

  function initCanvasInteractions() {
    const layer = $("layer-objects");
    if (layer) {
      layer.addEventListener("click", (ev) => {
        const node = ev.target.closest(".hmi-obj");
        if (!node) return;
        const key = node.dataset.key || "";
        const api = getApi();
        if (!key || !api) return;

        // 格式刷粘贴
        if (v45.formatBrushActive && v45.formatBrush) {
          ev.stopPropagation();
          if (v45.lockedKeys.has(key)) {
            showToast("目标控件已锁定，请先解锁再应用格式刷");
            return;
          }
          api.patchObjectStyle && api.patchObjectStyle(key, v45.formatBrush);
          v45.revision += 1;
          v45.formatBrushActive = false;
          v45.formatBrush = null;
          $("btn-format-painter")?.classList.remove("active");
          $("canvas-stage")?.classList.remove("v45-brush-cursor");
          showToast("已粘贴样式到目标控件");
          syncStatusBar();
          return;
        }

        // Ctrl+Click 多选
        if (ev.ctrlKey || ev.metaKey) {
          const prev = api.getState().selectedObjKey;
          if (prev && v45.multiKeys.size === 0) v45.multiKeys.add(prev);
          if (v45.multiKeys.has(key)) v45.multiKeys.delete(key);
          else v45.multiKeys.add(key);
        } else {
          v45.multiKeys.clear();
          v45.multiKeys.add(key);
        }
        setTimeout(() => { applyVisualFlagsToStage(); syncStatusBar(); }, 0);
      }, true);
    }

    // 排列下拉菜单
    const arrBtn = $("btn-arrange-menu");
    const arrPop = $("arrange-popover");
    if (arrBtn && arrPop) {
      arrBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        arrPop.hidden = !arrPop.hidden;
      });
      arrPop.querySelectorAll("[data-arrange]").forEach((b) => {
        b.addEventListener("click", () => {
          arrPop.hidden = true;
          runArrange(b.dataset.arrange);
        });
      });
      document.addEventListener("click", (ev) => {
        if (!arrPop.hidden && !arrPop.contains(ev.target) && ev.target !== arrBtn) {
          arrPop.hidden = true;
        }
      });
    }

    // 格式刷
    $("btn-format-painter")?.addEventListener("click", toggleFormatBrush);

    // 锁定 / 解锁
    $("btn-lock-obj")?.addEventListener("click", () => {
      const api = getApi();
      const key = api?.getState().selectedObjKey;
      if (!key) { showToast("请先选中控件"); return; }
      if (v45.lockedKeys.has(key)) {
        v45.lockedKeys.delete(key);
        showToast("已解锁控件");
      } else {
        v45.lockedKeys.add(key);
        showToast("已锁定控件（防误拖、防误改）");
      }
      applyVisualFlagsToStage();
      syncStatusBar();
    });

    // 显隐切换
    $("btn-hide-obj")?.addEventListener("click", () => {
      const api = getApi();
      const key = api?.getState().selectedObjKey;
      if (!key) { showToast("请先选中控件"); return; }
      if (v45.hiddenKeys.has(key)) {
        v45.hiddenKeys.delete(key);
        showToast("已恢复显示控件");
      } else {
        v45.hiddenKeys.add(key);
        showToast("已在编辑态半透明隐藏控件");
      }
      applyVisualFlagsToStage();
      syncStatusBar();
    });

    // 全局字体替换弹窗
    const fontBtn = $("btn-font-replace");
    const fontModal = $("font-replace-modal");
    fontBtn?.addEventListener("click", () => {
      if (fontModal) fontModal.hidden = false;
    });
    $("btn-close-font-modal")?.addEventListener("click", () => { if (fontModal) fontModal.hidden = true; });
    $("btn-cancel-font-modal")?.addEventListener("click", () => { if (fontModal) fontModal.hidden = true; });
    $("btn-apply-font-replace")?.addEventListener("click", () => {
      const api = getApi();
      const targetFont = ($("font-replace-select")?.value || "").trim();
      const scope = $("font-replace-scope")?.value || "window";
      if (!targetFont || !api?.replaceFont) return;
      const cnt = api.replaceFont(targetFont, scope);
      v45.revision += 1;
      if (fontModal) fontModal.hidden = true;
      showToast(`已将 ${cnt} 个控件字体替换为「${targetFont}」`);
      syncStatusBar();
    });

    // 一键分配空闲 LB / LW
    $("btn-alloc-local-addr")?.addEventListener("click", async () => {
      const api = getApi();
      const aid = api?.getState().archive_id;
      if (!aid) { showToast("请先打开工程"); return; }
      const bank = $("alloc-bank-select")?.value || "LW";
      try {
        const res = await fetch(`/api/archive/${encodeURIComponent(aid)}/allocate-local-addr`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ bank, count: 1 }),
        });
        const data = await res.json();
        if (data.ok && data.allocated?.length) {
          showToast(`已分配空闲无冲突地址：${data.allocated[0]}（已占用 ${data.occupied_in_range} 个）`);
        } else {
          showToast(data.detail || "未找到可用空闲槽位");
        }
      } catch (err) {
        showToast("分配空闲地址失败：" + String(err));
      }
    });

    // 缩放滑块 & 吸附开关
    $("zoom-slider")?.addEventListener("input", (ev) => {
      const api = getApi();
      const pct = Math.max(1, Math.min(300, Number(ev.target.value) || 100));
      api?.setZoom && api.setZoom(pct / 100);
      syncStatusBar();
    });
    $("snap-toggle")?.addEventListener("change", (ev) => {
      v45.snapEnabled = Boolean(ev.target.checked);
      showToast(v45.snapEnabled ? "已开启 8px 网格吸附" : "已关闭网格吸附");
    });

    // 监听 DOM 变化自动刷新选中旗标与状态栏
    const stageObs = new MutationObserver(() => applyVisualFlagsToStage());
    if (layer) stageObs.observe(layer, { childList: true });
    setInterval(syncStatusBar, 450);
  }

  window.__V45_IDE__ = {
    getState: () => ({
      dockLeftCollapsed: v45.dockLeftCollapsed,
      dockRightCollapsed: v45.dockRightCollapsed,
      snapEnabled: v45.snapEnabled,
      formatBrushActive: v45.formatBrushActive,
      lockedCount: v45.lockedKeys.size,
      hiddenCount: v45.hiddenKeys.size,
      multiCount: v45.multiKeys.size,
      revision: v45.revision,
    }),
    isLocked: (k) => v45.lockedKeys.has(k),
    isHidden: (k) => v45.hiddenKeys.has(k),
    toggleLeftDock: () => { v45.dockLeftCollapsed = !v45.dockLeftCollapsed; applyDockState(); },
    toggleRightDock: () => { v45.dockRightCollapsed = !v45.dockRightCollapsed; applyDockState(); },
    runArrange,
    syncStatusBar,
    matchesPinyin: matchesQuery,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => { initDock(); initCanvasInteractions(); syncStatusBar(); });
  } else {
    initDock();
    initCanvasInteractions();
    syncStatusBar();
  }
})();
