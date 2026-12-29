(() => {
  const STORAGE_KEY = "afda_threads_v2";
  const ACTIVE_THREAD_KEY = "afda_active_thread_v2";
  const MAX_SAVED_THREADS = 40;

  const DEFAULT_MODES = [
    {
      id: "hybrid",
      nhan: "Hybrid",
      nhan_ngan: "Hybrid · Tự động",
      badge: "Mặc định",
      mo_ta: "Tự động chọn Rule nhanh (<5ms) cho câu chuẩn, QLoRA 3B / LLM cho câu phức tạp & đa bước.",
    },
    {
      id: "qlora_local",
      nhan: "QLoRA 3B Local",
      nhan_ngan: "QLoRA 3B · Offline",
      badge: "Offline",
      mo_ta: "Chạy 100% nội bộ qua Ollama (vnfin-3b), bảo mật dữ liệu doanh nghiệp.",
    },
    {
      id: "llm_api",
      nhan: "LLM Text-to-Pandas",
      nhan_ngan: "LLM API · Pandas",
      badge: "Cloud API",
      mo_ta: "Sinh mã Pandas nâng cao qua Gemini / OpenAI API kết hợp AST Sandbox.",
    },
    {
      id: "rule",
      nhan: "Rule-based Baseline (M0)",
      nhan_ngan: "Rule M0 · <5ms",
      badge: "Baseline",
      mo_ta: "Bộ phân tích từ khóa v1 siêu nhẹ, ổn định cho các mẫu câu tra cứu & lọc cơ bản.",
    },
  ];

  const COL_LABELS = {
    ma: "Mã",
    ma_ck: "Mã",
    nam: "Năm",
    nam_goc: "Năm gốc",
    hang: "Hạng",
    chi_tieu: "Chỉ tiêu",
    gia_tri_dong: "Giá trị",
    doanh_thu_thuan: "Doanh thu thuần",
    doanh_thu_thuan_dong: "Doanh thu thuần",
    loi_nhuan_gop: "Lợi nhuận gộp",
    loi_nhuan_gop_dong: "Lợi nhuận gộp",
    loi_nhuan_sau_thue: "Lãi sau thuế",
    loi_nhuan_sau_thue_dong: "Lãi sau thuế",
    tien_thuan_hdkd: "Tiền thuần HĐKD",
    tien_thuan_hdkd_dong: "Tiền thuần HĐKD",
    tong_tai_san: "Tổng tài sản",
    tong_tai_san_dong: "Tổng tài sản",
    no_phai_tra: "Nợ phải trả",
    no_phai_tra_dong: "Nợ phải trả",
    von_chu_so_huu: "Vốn chủ sở hữu",
    von_chu_so_huu_dong: "Vốn chủ sở hữu",
    hang_ton_kho: "Hàng tồn kho",
    hang_ton_kho_dong: "Hàng tồn kho",
    roe_pct: "ROE",
    roa_pct: "ROA",
    bien_lai_gop_pct: "Biên lãi gộp",
    bien_gop_pct: "Biên lãi gộp",
    bien_rong_pct: "Biên LNST",
    bien_loi_nhuan_rong_pct: "Biên LNST",
    no_tren_vcsh_lan: "Nợ / VCSH",
    de_lan: "D/E",
    no_tren_tai_san_pct: "Nợ / Tổng TS",
    cfo_tren_lnst_lan: "CFO / LNST",
    vong_quay_ton_kho_lan: "Vòng quay HTK",
    ton_kho_tren_tts_pct: "HTK / Tổng TS",
    tang_truong_pct: "Tăng trưởng",
    chenh_lech_dong: "Chênh lệch",
    chenh_bien_diem_pct: "Chênh biên",
    trang_pdf: "Trang PDF",
    noi_dung_trich_xuat: "Nội dung trích xuất từ tài liệu",
    gia_tri_goc: "Giá trị / Ghi chú",
  };

  const STARTER_TAGS_THAT = [
    "Sàng lọc dòng tiền",
    "Chỉ số tài chính v2",
    "So sánh doanh nghiệp",
    "Biên lợi nhuận",
  ];

  const STARTER_TAGS_MINH_HOA = [
    "Sàng lọc điều kiện",
    "Tăng trưởng YoY",
    "Biên lãi gộp",
    "Tra cứu nhanh",
  ];

  const state = {
    initData: null,
    initCache: {},
    threads: [],
    activeThreadId: null,
    isSending: false,
    isUploading: false,
    pendingUploadFile: null,
    activeInspectDocId: null,
    inspectorTurnIndex: null,
    inspectorCode: null,
    hydratedSessions: new Set(),
  };

  // DOM Elements
  const appShell = document.getElementById("appShell");
  const drawerBackdrop = document.getElementById("drawerBackdrop");
  const collapseSidebarBtn = document.getElementById("collapseSidebarBtn");
  const openSidebarBtn = document.getElementById("openSidebarBtn");
  const newChatBtn = document.getElementById("newChatBtn");
  const threadList = document.getElementById("threadList");
  const threadCountPill = document.getElementById("threadCountPill");
  const clearHistoryBtn = document.getElementById("clearHistoryBtn");
  const versionSelect = document.getElementById("versionSelect");
  const versionMeta = document.getElementById("versionMeta");

  const activeThreadTitle = document.getElementById("activeThreadTitle");
  const contextBadge = document.getElementById("contextBadge");
  const contextBadgeText = document.getElementById("contextBadgeText");
  const resetContextBtn = document.getElementById("resetContextBtn");

  const modePicker = document.getElementById("modePicker");
  const modeTrigger = document.getElementById("modeTrigger");
  const modeTriggerDot = document.getElementById("modeTriggerDot");
  const modeTriggerLabel = document.getElementById("modeTriggerLabel");
  const modeTriggerBadge = document.getElementById("modeTriggerBadge");
  const modeOptions = document.getElementById("modeOptions");
  const footnoteMode = document.getElementById("footnoteMode");

  const inspectorToggleBtn = document.getElementById("inspectorToggleBtn");
  const inspectorCount = document.getElementById("inspectorCount");
  const closeInspectorBtn = document.getElementById("closeInspectorBtn");
  const sourcePanelTitle = document.getElementById("sourcePanelTitle");
  const inspectorFilterBar = document.getElementById("inspectorFilterBar");
  const sourcePanelBody = document.getElementById("sourcePanelBody");

  const chatScroll = document.getElementById("chatScroll");
  const welcomeScreen = document.getElementById("welcomeScreen");
  const starterGrid = document.getElementById("starterGrid");
  const messageList = document.getElementById("messageList");

  const watchlistRow = document.getElementById("watchlistRow");
  const selectAllBtn = document.getElementById("selectAllBtn");
  const queryForm = document.getElementById("queryForm");
  const questionInput = document.getElementById("questionInput");
  const askBtn = document.getElementById("askBtn");

  // Upload Document DOM Elements
  const uploadedDocsBox = document.getElementById("uploadedDocsBox");
  const uploadedDocsCount = document.getElementById("uploadedDocsCount");
  const uploadedDocsList = document.getElementById("uploadedDocsList");
  const openUploadTopBtn = document.getElementById("openUploadTopBtn");
  const welcomeUploadDropzone = document.getElementById("welcomeUploadDropzone");
  const welcomeUploadBtn = document.getElementById("welcomeUploadBtn");
  const attachDocBtn = document.getElementById("attachDocBtn");

  const uploadModal = document.getElementById("uploadModal");
  const uploadModalTitle = document.getElementById("uploadModalTitle");
  const closeUploadModalBtn = document.getElementById("closeUploadModalBtn");
  const uploadDocForm = document.getElementById("uploadDocForm");
  const uploadFileInput = document.getElementById("uploadFileInput");
  const modalDropzone = document.getElementById("modalDropzone");
  const dropzoneFileName = document.getElementById("dropzoneFileName");
  const uploadMaInput = document.getElementById("uploadMaInput");
  const uploadNamInput = document.getElementById("uploadNamInput");
  const uploadTenInput = document.getElementById("uploadTenInput");
  const uploadTrangInput = document.getElementById("uploadTrangInput");
  const uploadStatusMsg = document.getElementById("uploadStatusMsg");
  const submitUploadBtn = document.getElementById("submitUploadBtn");
  const uploadResultSection = document.getElementById("uploadResultSection");

  // Utilities
  function uid(prefix = "t") {
    if (crypto?.randomUUID) return `${prefix}_${crypto.randomUUID()}`;
    return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`;
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtTimeShort(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      const now = new Date();
      const sameDay = d.toDateString() === now.toDateString();
      if (sameDay) {
        return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
      }
      return d.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
    } catch {
      return "";
    }
  }

  function unitInfo(ketQua, hieuCau = null) {
    const code = ketQua?.yeu_cau?.don_vi_hien_thi || hieuCau?.don_vi_hien_thi || "ty_dong";
    if (code === "dong") return { code, factor: 1, label: "đồng", short: "đ" };
    if (code === "trieu_dong") return { code, factor: 1e6, label: "triệu đồng", short: "tr.đ" };
    return { code, factor: 1e9, label: "tỷ đồng", short: "tỷ" };
  }

  function normalizeColKey(col) {
    const key = String(col || "");
    if (key.endsWith("_pct_dong") || key.endsWith("_diem_pct_dong") || key.endsWith("_lan_dong")) {
      return key.slice(0, -5);
    }
    return key;
  }

  function isMoneyColumn(col) {
    const key = normalizeColKey(col);
    return key.endsWith("_dong") || Boolean(state.initData?.ten_chi_tieu?.[key]);
  }

  function fmtMoney(dong, factor) {
    if (dong === null || dong === undefined || Number.isNaN(Number(dong))) return "—";
    const v = Number(dong) / factor;
    const absStr = Math.abs(v).toLocaleString("vi-VN", {
      minimumFractionDigits: factor === 1 ? 0 : 2,
      maximumFractionDigits: factor === 1 ? 0 : 2,
    });
    return v < 0 ? `−${absStr}` : absStr;
  }

  function fmtPct(pct, signed = false, suffix = "%") {
    if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "—";
    const num = Number(pct);
    const absStr = Math.abs(num).toLocaleString("vi-VN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    if (num < 0) return `−${absStr}${suffix}`;
    if (signed && num > 0) return `+${absStr}${suffix}`;
    return `${absStr}${suffix}`;
  }

  function metricName(key) {
    return state.initData?.ten_chi_tieu?.[key] || COL_LABELS[key] || key || "";
  }

  function opName(key) {
    return state.initData?.ten_phep_tinh?.[key] || key || "";
  }

  function colLabel(col, unitShort) {
    const key = normalizeColKey(col);
    if (COL_LABELS[key]) {
      if (isMoneyColumn(key) && unitShort) return `${COL_LABELS[key]} (${unitShort})`;
      if (key.endsWith("_pct")) return `${COL_LABELS[key]} (%)`;
      if (key.endsWith("_diem_pct")) return `${COL_LABELS[key]} (đpt)`;
      if (key.endsWith("_lan")) return `${COL_LABELS[key]} (lần)`;
      return COL_LABELS[key];
    }
    if (key.endsWith("_dong")) {
      const base = metricName(key.slice(0, -5));
      return unitShort ? `${base} (${unitShort})` : base;
    }
    if (isMoneyColumn(key)) {
      const base = metricName(key);
      return unitShort ? `${base} (${unitShort})` : base;
    }
    if (key.endsWith("_diem_pct")) return `${key.slice(0, -9).replace(/_/g, " ")} (đpt)`;
    if (key.endsWith("_pct")) return `${key.slice(0, -4).replace(/_/g, " ")} (%)`;
    if (key.endsWith("_lan")) return `${key.slice(0, -4).replace(/_/g, " ")} (lần)`;
    return key.replace(/_/g, " ");
  }

  function modesList() {
    return state.initData?.cac_che_do || DEFAULT_MODES;
  }

  function findModeInfo(modeId) {
    return modesList().find((m) => m.id === modeId) || modesList()[0];
  }

  // Storage Persistence
  function saveThreads() {
    try {
      const trimmed = state.threads.slice(0, MAX_SAVED_THREADS);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
      if (state.activeThreadId) {
        localStorage.setItem(ACTIVE_THREAD_KEY, state.activeThreadId);
      }
    } catch {
      // Ignore quota errors gracefully
    }
  }

  function loadThreadsFromStorage() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) {
        state.threads = parsed
          .filter((t) => t && typeof t.id === "string" && Array.isArray(t.messages))
          .map((t) => ({
            ...t,
            messages: t.messages.filter((m) => m && (m.turn || m.error)),
          }));
      }
      state.activeThreadId = localStorage.getItem(ACTIVE_THREAD_KEY);
    } catch {
      state.threads = [];
      state.activeThreadId = null;
    }
  }

  function getActiveThread() {
    return state.threads.find((t) => t.id === state.activeThreadId) || null;
  }

  function createThreadObj(banId = null, cheDo = "hybrid") {
    const defaultBan = banId || state.initData?.ban_dang_chon || "v2";
    const defaultCodes = (state.initData?.cac_ma || []).map((m) => m.ma);
    return {
      id: uid("chat"),
      title: "Đoạn chat mới",
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
      banDuLieu: defaultBan,
      cheDo,
      selectedCodes: defaultCodes,
      messages: [],
      coNguCanh: false,
      soLuotNguCanh: 0,
      lichSuNguCanh: [],
      yeuCauTruoc: null,
    };
  }

  function sortThreadsByUpdated() {
    state.threads.sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime());
  }

  // API Helpers
  async function fetchInitForDataset(sessionId, banId = null) {
    const url = banId ? `/api/init?ban=${encodeURIComponent(banId)}` : "/api/init";
    const res = await fetch(url, { headers: { "X-Session-Id": sessionId } });
    const data = await res.json();
    if (!res.ok) throw new Error(data.loi || "Không nạp được dữ liệu khởi tạo.");
    state.initCache[data.ban_dang_chon] = data;
    return data;
  }

  async function ensureSessionHydrated(thread) {
    if (!thread || state.hydratedSessions.has(thread.id)) return;
    if (!thread.coNguCanh && (!thread.lichSuNguCanh || !thread.lichSuNguCanh.length)) {
      state.hydratedSessions.add(thread.id);
      return;
    }
    try {
      await fetch("/api/khoi-phuc-phien", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Session-Id": thread.id },
        body: JSON.stringify({
          ban_du_lieu: thread.banDuLieu,
          lich_su_hoi_thoai: thread.lichSuNguCanh || [],
          yeu_cau_truoc: thread.yeuCauTruoc || null,
        }),
      });
    } catch {
      // Non-fatal
    }
    state.hydratedSessions.add(thread.id);
  }

  // Renderers
  function renderSidebar() {
    const savedThreads = state.threads.filter((t) => t.messages.length > 0);
    threadCountPill.textContent = String(savedThreads.length);
    clearHistoryBtn.style.display = savedThreads.length > 0 ? "inline-flex" : "none";

    if (!savedThreads.length) {
      threadList.innerHTML = `<div class="thread-empty">Chưa có lịch sử trò chuyện. Hãy đặt câu hỏi đầu tiên.</div>`;
      return;
    }

    threadList.innerHTML = savedThreads
      .map((t) => {
        const active = t.id === state.activeThreadId;
        const turns = t.messages.length;
        const meta = `${esc(t.banDuLieu)} · ${turns} lượt · ${fmtTimeShort(t.updatedAt)}`;
        return `
          <div class="thread-item ${active ? "active" : ""}" data-thread-id="${esc(t.id)}" aria-label="${esc(t.title)}" tabindex="0">
            <div class="thread-item-body">
              <div class="thread-item-title" title="${esc(t.title)}">${esc(t.title)}</div>
              <div class="thread-item-meta">${meta}</div>
            </div>
            <div class="thread-item-actions">
              <button type="button" class="thread-action-btn rename" data-rename-thread="${esc(t.id)}" title="Đổi tên">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 20h9" />
                  <path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
                </svg>
              </button>
              <button type="button" class="thread-action-btn delete" data-delete-thread="${esc(t.id)}" title="Xóa đoạn chat">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="3 6 5 6 21 6" />
                  <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                </svg>
              </button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderDatasetSelector(thread) {
    const data = state.initData;
    if (!data) return;
    versionSelect.innerHTML = data.cac_ban_du_lieu
      .map((b) => `<option value="${esc(b.id)}" ${b.id === thread.banDuLieu ? "selected" : ""}>${esc(b.nhan)}</option>`)
      .join("");
    versionMeta.textContent = `${data.ban_dang_chon} · ${data.so_dong_du_lieu} ô`;
  }

  function renderModePicker(thread) {
    const activeId = thread?.cheDo || "hybrid";
    const info = findModeInfo(activeId);
    modeTriggerDot.setAttribute("data-mode", info.id);
    modeTriggerLabel.textContent = info.nhan_ngan || info.nhan;
    modeTriggerBadge.textContent = info.badge;
    footnoteMode.textContent = `Chế độ: ${info.nhan}`;

    modeOptions.innerHTML = modesList()
      .map((m) => {
        const selected = m.id === activeId;
        return `
          <button type="button" class="mode-option ${selected ? "selected" : ""}" data-mode-id="${esc(m.id)}" role="option" aria-selected="${selected}">
            <div>
              <div class="mode-option-title-row">
                <span class="mode-option-name">${esc(m.nhan)}</span>
                <span class="mode-option-badge">${esc(m.badge)}</span>
              </div>
              <div class="mode-option-desc">${esc(m.mo_ta)}</div>
            </div>
            <svg class="mode-check" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="20 6 9 17 4 12" />
            </svg>
          </button>
        `;
      })
      .join("");
  }

  function renderWatchlist(thread) {
    const items = state.initData?.cac_ma || [];
    const selectedSet = new Set(thread?.selectedCodes || []);
    watchlistRow.innerHTML = items
      .map((item) => {
        const selected = selectedSet.has(item.ma);
        const upCls = item.la_tai_lieu_tai_len ? " uploaded-ticker" : "";
        const docIcon = item.la_tai_lieu_tai_len ? `<span class="up-tag" title="Tài liệu đã tải lên">📄</span>` : "";
        return `
          <button type="button" class="ticker-pill ${selected ? "selected" : ""}${upCls}" data-code="${esc(item.ma)}" title="${esc(item.ten)}">
            ${selected ? "<span>✓</span>" : ""}${docIcon}<span>${esc(item.ma)}</span>
          </button>
        `;
      })
      .join("");
  }

  function renderUploadedDocsSidebar() {
    const docs = state.initData?.tai_lieu_da_tai || [];
    if (!uploadedDocsBox) return;
    if (!docs.length) {
      uploadedDocsBox.style.display = "none";
      uploadedDocsList.innerHTML = "";
      return;
    }
    uploadedDocsBox.style.display = "block";
    uploadedDocsCount.textContent = `${docs.length} tệp`;
    uploadedDocsList.innerHTML = docs
      .map((d) => {
        const metricBadge = d.so_chi_tieu_nam_chinh > 0
          ? `${d.so_chi_tieu_nam_chinh}/8 chỉ tiêu`
          : `${d.so_trang_co_chu} trang văn bản`;
        return `
          <div class="uploaded-doc-item">
            <button type="button" class="uploaded-doc-main" data-inspect-doc="${esc(d.doc_id)}" title="Xem & chỉnh sửa số liệu trích xuất">
              <span class="uploaded-doc-code">${esc(d.ma_ck)}</span>
              <span class="uploaded-doc-info">
                <span class="uploaded-doc-name">${esc(d.ten_file_goc)}</span>
                <span class="uploaded-doc-sub">Năm ${esc(d.nam_chinh)} · ${esc(metricBadge)}</span>
              </span>
            </button>
            <button type="button" class="uploaded-doc-del" data-remove-doc="${esc(d.doc_id)}" title="Gỡ tài liệu này">×</button>
          </div>
        `;
      })
      .join("");
  }

  function renderHeaderState(thread) {
    activeThreadTitle.textContent = thread?.title || "Đoạn chat mới";
    const hasCtx = Boolean(thread?.coNguCanh);
    const turns = thread?.soLuotNguCanh || (hasCtx ? 1 : 0);
    contextBadge.classList.toggle("active", hasCtx);
    contextBadgeText.textContent = hasCtx ? `Nhớ ngữ cảnh (${turns} lượt)` : "Phiên độc lập";
    resetContextBtn.style.display = hasCtx ? "inline-flex" : "none";
  }

  function renderWelcomeStarters() {
    const list = state.initData?.goi_y_cau_hoi || [];
    const isDemo = state.initData?.ban_dang_chon === "MINH_HOA_v1";
    const tags = isDemo ? STARTER_TAGS_MINH_HOA : STARTER_TAGS_THAT;
    starterGrid.innerHTML = list
      .slice(0, 4)
      .map((q, idx) => `
        <button type="button" class="starter-card" data-starter-q="${esc(q)}">
          <span class="starter-tag">${esc(tags[idx] || "Gợi ý tra cứu")}</span>
          <span class="starter-text">${esc(q)}</span>
        </button>
      `)
      .join("");
  }

  function renderNoticesHtml(ketQua) {
    const thieu = ketQua.thieu_du_lieu || [];
    const khongDu = ketQua.khong_du_dieu_kien || [];
    let html = "";
    if (thieu.length) {
      const items = thieu
        .map((m) => {
          const cells = (m.cac_o || []).map((o) => `${metricName(o.chi_tieu)} (${o.nam})`).join(", ");
          return `<li><strong>${esc(m.ma)}:</strong> thiếu ${esc(cells)}</li>`;
        })
        .join("");
      html += `<div class="notice-box"><strong>Mã còn thiếu số liệu:</strong><ul>${items}</ul></div>`;
    }
    if (khongDu.length) {
      const items = khongDu
        .map((m) => `<li><strong>${esc(m.ma)}:</strong> ${esc(m.ly_do)}</li>`)
        .join("");
      html += `<div class="notice-box"><strong>Mã chưa đủ điều kiện tính:</strong><ul>${items}</ul></div>`;
    }
    return html;
  }

  function renderTableHtml(turn, turnIdx) {
    const ketQua = turn.ket_qua;
    const yc = ketQua.yeu_cau || {};
    const bang = ketQua.bang || [];
    if (!bang.length) return "";

    const unit = unitInfo(ketQua, turn.hieu_cau);
    const phep = yc.phep_tinh;
    let headers = "";
    let rowsHtml = "";

    if (phep === "tra_cuu" || phep === "so_sanh" || phep === "xep_hang") {
      const hasRank = phep === "so_sanh" || phep === "xep_hang";
      headers = `<tr>${hasRank ? "<th>Hạng</th>" : ""}<th>Mã</th><th>Năm</th><th class="num">${esc(metricName(yc.chi_tieu))} (${esc(unit.label)})</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => {
          const negCls = Number(d.gia_tri_dong) < 0 ? "neg" : "";
          const activeRow = state.inspectorTurnIndex === turnIdx && state.inspectorCode === d.ma ? "active-row" : "";
          return `
            <tr class="${activeRow}" data-row-turn="${turnIdx}" data-row-code="${esc(d.ma)}">
              ${hasRank ? `<td><strong>#${esc(d.hang)}</strong></td>` : ""}
              <td><strong>${esc(d.ma)}</strong></td>
              <td>${esc(d.nam)}</td>
              <td class="num ${negCls}">${esc(fmtMoney(d.gia_tri_dong, unit.factor))}</td>
              <td style="text-align:right;">
                <button type="button" class="row-src-btn" data-open-src-turn="${turnIdx}" data-open-src-code="${esc(d.ma)}">Nguồn PDF</button>
              </td>
            </tr>
          `;
        })
        .join("");
    } else if (phep === "tang_truong") {
      headers = `<tr><th>Mã</th><th>Kỳ</th><th class="num">Năm gốc</th><th class="num">Năm sau</th><th class="num">Chênh (${esc(unit.short)})</th><th class="num">Tăng/Giảm</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => {
          const activeRow = state.inspectorTurnIndex === turnIdx && state.inspectorCode === d.ma ? "active-row" : "";
          return `
            <tr class="${activeRow}" data-row-turn="${turnIdx}" data-row-code="${esc(d.ma)}">
              <td><strong>${esc(d.ma)}</strong></td>
              <td>${esc(d.nam_goc)} → ${esc(d.nam)}</td>
              <td class="num">${esc(fmtMoney(d.gia_tri_goc_dong, unit.factor))}</td>
              <td class="num">${esc(fmtMoney(d.gia_tri_sau_dong, unit.factor))}</td>
              <td class="num ${Number(d.chenh_lech_dong) < 0 ? "neg" : "pos"}">${esc(fmtMoney(d.chenh_lech_dong, unit.factor))}</td>
              <td class="num ${Number(d.tang_truong_pct) < 0 ? "neg" : "pos"}">${esc(fmtPct(d.tang_truong_pct, true))}</td>
              <td style="text-align:right;">
                <button type="button" class="row-src-btn" data-open-src-turn="${turnIdx}" data-open-src-code="${esc(d.ma)}">Nguồn PDF</button>
              </td>
            </tr>
          `;
        })
        .join("");
    } else if (phep === "lai_duong_tien_am") {
      headers = `<tr><th>Mã</th><th>Năm</th><th class="num">Lãi sau thuế (${esc(unit.short)})</th><th class="num">Tiền thuần HĐKD (${esc(unit.short)})</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => {
          const activeRow = state.inspectorTurnIndex === turnIdx && state.inspectorCode === d.ma ? "active-row" : "";
          return `
            <tr class="${activeRow}" data-row-turn="${turnIdx}" data-row-code="${esc(d.ma)}">
              <td><strong>${esc(d.ma)}</strong></td>
              <td>${esc(d.nam)}</td>
              <td class="num pos">${esc(fmtMoney(d.loi_nhuan_sau_thue_dong, unit.factor))}</td>
              <td class="num neg">${esc(fmtMoney(d.tien_thuan_hdkd_dong, unit.factor))}</td>
              <td style="text-align:right;">
                <button type="button" class="row-src-btn" data-open-src-turn="${turnIdx}" data-open-src-code="${esc(d.ma)}">Nguồn PDF</button>
              </td>
            </tr>
          `;
        })
        .join("");
    } else if (phep === "doanh_thu_tang_bien_giam") {
      headers = `<tr><th>Mã</th><th>Kỳ</th><th class="num">DT gốc → sau (${esc(unit.short)})</th><th class="num">Biên gốc → sau</th><th class="num">Chênh biên</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => {
          const activeRow = state.inspectorTurnIndex === turnIdx && state.inspectorCode === d.ma ? "active-row" : "";
          return `
            <tr class="${activeRow}" data-row-turn="${turnIdx}" data-row-code="${esc(d.ma)}">
              <td><strong>${esc(d.ma)}</strong></td>
              <td>${esc(d.nam_goc)} → ${esc(d.nam)}</td>
              <td class="num">${esc(fmtMoney(d.doanh_thu_goc_dong, unit.factor))} → ${esc(fmtMoney(d.doanh_thu_sau_dong, unit.factor))}</td>
              <td class="num">${esc(fmtPct(d.bien_goc_pct))} → ${esc(fmtPct(d.bien_sau_pct))}</td>
              <td class="num neg">${esc(fmtPct(d.chenh_bien_diem_pct, true, " đpt"))}</td>
              <td style="text-align:right;">
                <button type="button" class="row-src-btn" data-open-src-turn="${turnIdx}" data-open-src-code="${esc(d.ma)}">Nguồn PDF</button>
              </td>
            </tr>
          `;
        })
        .join("");
    } else {
      // Dynamic v2 Text-to-Pandas or generic filter table
      const cols = Object.keys(bang[0]);
      const hasRowCode = cols.includes("ma") || cols.includes("ma_ck");
      const hasSources = (ketQua.nguon || []).length > 0;
      headers = `<tr>${cols.map((c) => {
        const isNum = isMoneyColumn(c) || c.endsWith("_pct") || c.endsWith("_diem_pct") || c.endsWith("_lan") || c === "gia_tri";
        return `<th class="${isNum ? "num" : ""}">${esc(colLabel(c, unit.short))}</th>`;
      }).join("")}${hasSources ? '<th style="text-align:right;">Nguồn</th>' : ""}</tr>`;

      rowsHtml = bang
        .map((d) => {
          const rowMa = d.ma || d.ma_ck || "";
          const activeRow = rowMa && state.inspectorTurnIndex === turnIdx && state.inspectorCode === rowMa ? "active-row" : "";
          const cells = cols.map((c) => {
            const val = d[c];
            const ck = normalizeColKey(c);
            if (ck === "ma" || ck === "ma_ck") return `<td><strong>${esc(val)}</strong></td>`;
            if (ck === "chi_tieu") return `<td>${esc(metricName(val))}</td>`;
            if (isMoneyColumn(ck)) {
              const neg = Number(val) < 0 ? "neg" : "";
              return `<td class="num ${neg}">${esc(fmtMoney(val, unit.factor))}</td>`;
            }
            if (ck.endsWith("_diem_pct")) {
              const neg = Number(val) < 0 ? "neg" : Number(val) > 0 ? "pos" : "";
              return `<td class="num ${neg}">${esc(fmtPct(val, true, " đpt"))}</td>`;
            }
            if (ck.endsWith("_pct") || ck.includes("pct")) {
              const neg = Number(val) < 0 ? "neg" : "";
              return `<td class="num ${neg}">${esc(fmtPct(val))}</td>`;
            }
            if (ck.endsWith("_lan")) {
              return `<td class="num">${esc(fmtPct(val, false, " lần"))}</td>`;
            }
            if (typeof val === "number" && ck !== "nam" && ck !== "nam_goc" && ck !== "hang") {
              return `<td class="num">${esc(val.toLocaleString("vi-VN", { maximumFractionDigits: 2 }))}</td>`;
            }
            return `<td>${esc(val)}</td>`;
          }).join("");

          const srcCell = hasSources
            ? `<td style="text-align:right;"><button type="button" class="row-src-btn" data-open-src-turn="${turnIdx}" data-open-src-code="${esc(hasRowCode ? rowMa : "__ALL__")}">Nguồn PDF</button></td>`
            : "";

          return `<tr class="${activeRow}" data-row-turn="${turnIdx}" data-row-code="${esc(rowMa)}">${cells}${srcCell}</tr>`;
        })
        .join("");
    }

    return `<div class="table-wrap"><table class="data-table"><thead>${headers}</thead><tbody>${rowsHtml}</tbody></table></div>`;
  }

  function buildFollowUpChips(turn, thread) {
    const ketQua = turn.ket_qua;
    if (!ketQua || !["tra_loi", "thieu_du_lieu"].includes(ketQua.trang_thai)) return [];
    if (thread.banDuLieu === "MINH_HOA_v1") {
      return [
        "Còn năm 2024 thì sao?",
        "So sánh doanh thu thuần của A năm 2024 và 2025",
      ];
    }
    const yc = ketQua.yeu_cau || {};
    const phamVi = turn.hieu_cau?.pham_vi_su_dung || {};
    const years = new Set([...(phamVi.nam || []), yc.nam, yc.nam_goc].filter(Boolean));
    const chips = [];
    if (years.has(2025) && !years.has(2024)) {
      chips.push("Xét lại điều kiện đó cho năm 2024 nhé.");
    } else if (years.has(2024) && !years.has(2025)) {
      chips.push("Còn năm 2025 thì sao?");
    }
    const bang = ketQua.bang || [];
    if (bang.length === 1 && bang[0].ma) {
      chips.push(`Tính ROE và ROA của mã đó năm 2025.`);
    } else if (bang.length >= 2) {
      chips.push("So sánh ROE của các mã đó năm 2025.");
    }
    return chips.slice(0, 3);
  }

  function renderTurnCard(msg, idx, totalMessages, thread) {
    const userScopeHtml = (msg.scopedCodes && msg.scopedCodes.length && msg.scopedCodes.length < (state.initData?.cac_ma?.length || 4))
      ? `<div class="user-meta">${msg.scopedCodes.map((c) => `<span class="user-scope-tag">${esc(c)}</span>`).join("")}</div>`
      : "";

    const userHtml = `
      <div class="user-row">
        <div class="user-bubble">
          <div>${esc(msg.cauHoi)}</div>
          ${userScopeHtml}
        </div>
      </div>
    `;

    if (msg.error) {
      return `
        <div class="turn-group" data-turn-index="${idx}">
          ${userHtml}
          <div class="assistant-row">
            <div class="assistant-avatar">FS</div>
            <div class="assistant-card">
              <div class="status-callout error">
                <div><strong>Không thể xử lý yêu cầu:</strong> ${esc(msg.error)}</div>
              </div>
            </div>
          </div>
        </div>
      `;
    }

    if (!msg.turn) {
      return `
        <div class="turn-group" data-turn-index="${idx}">
          ${userHtml}
          <div class="assistant-row">
            <div class="assistant-avatar">FS</div>
            <div class="thinking-card">
              <div class="pulse-dots"><span></span><span></span><span></span></div>
              <span>Đang giải tham chiếu &amp; thực thi Pandas trong AST Sandbox...</span>
            </div>
          </div>
        </div>
      `;
    }

    const turn = msg.turn;
    const ketQua = turn.ket_qua;
    const hieu = turn.hieu_cau || {};
    const yc = ketQua.yeu_cau || {};
    const phamVi = hieu.pham_vi_su_dung || {};
    const status = ketQua.trang_thai;

    const cheDoUsed = ketQua.che_do_nlp || msg.cheDoRequested || "hybrid";
    const cheDoLabel = findModeInfo(cheDoUsed)?.nhan || cheDoUsed;
    const ms = ketQua.thoi_gian_ms ?? 0;
    const soVong = ketQua.so_vong_sua ?? 0;
    const doPhu = ketQua.do_phu || { du: 0, tong: 0 };

    const vietLai = ketQua.cau_hoi_viet_lai || hieu.cau_hoi_viet_lai;
    const showRewritten = vietLai && vietLai.trim() !== msg.cauHoi.trim();

    let statusHtml = "";
    if (status === "hoi_lai") {
      statusHtml = `<div class="status-callout warning"><div><strong>Cần làm rõ:</strong> ${esc(ketQua.thong_bao)}</div></div>`;
    } else if (status === "ngoai_pham_vi") {
      statusHtml = `<div class="status-callout info"><div><strong>Ngoài phạm vi dữ liệu:</strong> ${esc(ketQua.thong_bao)}</div></div>`;
    } else if (status === "yeu_cau_loi" || status === "du_lieu_loi") {
      statusHtml = `<div class="status-callout error"><div><strong>Lỗi thực thi:</strong> ${esc(ketQua.thong_bao)}</div></div>`;
    } else {
      let verdictHtml = "";
      if (ketQua.ket_luan_ngan) {
        const rawVerdict = String(ketQua.ket_luan_ngan).trim();
        const matchVerdict = rawVerdict.match(/^(Kết luận[^:]*):\s*([\s\S]+)$/);
        if (matchVerdict) {
          verdictHtml = `<div class="answer-verdict"><strong class="verdict-label">${esc(matchVerdict[1])}:</strong> ${esc(matchVerdict[2])}</div>`;
        } else {
          verdictHtml = `<div class="answer-verdict">${esc(rawVerdict)}</div>`;
        }
      }
      const subSummary = ketQua.thong_bao && ketQua.thong_bao !== ketQua.ket_luan_ngan
        ? `<div class="answer-summary${verdictHtml ? " subtle" : ""}">${esc(ketQua.thong_bao)}</div>`
        : (!verdictHtml ? `<div class="answer-summary">Hoàn tất tra cứu số liệu.</div>` : "");
      statusHtml = `${verdictHtml}${subSummary}`;
    }

    // Scope pills — hiển thị rõ "Hệ thống hiểu: Mã · Năm · Chỉ tiêu · Phép · Đơn vị · Bản"
    const unit = unitInfo(ketQua, hieu);
    const scopeParts = [];
    const maList = yc.cac_ma || phamVi.ma || [];
    if (maList.length) scopeParts.push(`Mã: ${maList.join(", ")}`);
    if (yc.nam_goc) scopeParts.push(`Kỳ: ${yc.nam_goc} → ${yc.nam}`);
    else if (yc.nam) scopeParts.push(`Năm: ${yc.nam}`);
    else if ((phamVi.nam || []).length) scopeParts.push(`Năm: ${phamVi.nam.join(", ")}`);
    const rawMetrics = yc.chi_tieu || phamVi.chi_tieu || [];
    const metricList = Array.isArray(rawMetrics) ? rawMetrics : (rawMetrics ? [rawMetrics] : []);
    if (metricList.length) {
      const metricLabels = [...new Set(metricList.map((m) => metricName(m)))];
      scopeParts.push(`Chỉ tiêu: ${metricLabels.join(", ")}`);
    }
    if (yc.phep_tinh) scopeParts.push(`Phép: ${opName(yc.phep_tinh)}`);
    scopeParts.push(`Đơn vị hiển thị: ${unit.label}`);
    scopeParts.push(`Bản: ${turn.ban_du_lieu}`);
    const scopeHtml = scopeParts.length
      ? `<div class="card-scope-strip"><span class="scope-strip-label">Hệ thống hiểu:</span>${scopeParts.map((s) => `<span class="card-scope-pill">${esc(s)}</span>`).join("")}</div>`
      : "";

    const noticesHtml = renderNoticesHtml(ketQua);
    const thieuBefore = yc.phep_tinh === "so_sanh" && (ketQua.cac_ma_da_kiem || []).length < 2;
    const tableHtml = renderTableHtml(turn, idx);
    const bangRows = ketQua.bang || [];
    const hasRoeRoa = bangRows.length > 0 && typeof bangRows[0] === "object" && Object.keys(bangRows[0]).some((k) => /(?:^|_)(?:roe|roa)(?:_|$)/i.test(k));
    const formulaNoteHtml = hasRoeRoa
      ? `<div class="formula-note">Quy ước: ROE và ROA tính theo Vốn chủ sở hữu / Tổng tài sản cuối kỳ năm tài chính.</div>`
      : "";

    const emptyDataNote = !tableHtml && status === "tra_loi"
      ? `<div class="status-callout info">Đã kiểm tra đủ tất cả các mã đã chọn nhưng không có doanh nghiệp nào thỏa điều kiện đang xét.</div>`
      : "";

    const nguonCount = (ketQua.nguon || []).length;
    const canExport = ["tra_loi", "thieu_du_lieu", "khong_du_dieu_kien"].includes(status);
    const pCode = ketQua.pandas_code || hieu.pandas_code;
    const buocTinh = ketQua.buoc_tinh || [];
    const hasTech = Boolean(pCode || buocTinh.length);

    const techHtml = hasTech ? `
      <div class="tech-panel" id="techPanel_${idx}" style="display:none;">
        ${pCode ? `
          <div class="tech-panel-head">
            <span>Mã Python Pandas (def solve(df))</span>
            <button type="button" class="copy-code-btn" data-copy-code="${idx}">Sao chép mã</button>
          </div>
          <pre class="code-block">${esc(pCode)}</pre>
        ` : ""}
        ${buocTinh.length ? `
          <div class="tech-panel-head">
            <span>Nhật ký các bước tính</span>
          </div>
          <pre class="steps-block">${esc(JSON.stringify(buocTinh, null, 2))}</pre>
        ` : ""}
      </div>
    ` : "";

    const isLatest = idx === totalMessages - 1;
    const followUps = isLatest ? buildFollowUpChips(turn, thread) : [];
    const followUpHtml = followUps.length
      ? `<div class="followup-row">${followUps.map((f) => `<button type="button" class="followup-chip" data-followup-q="${esc(f)}">↳ ${esc(f)}</button>`).join("")}</div>`
      : "";

    return `
      <div class="turn-group" data-turn-index="${idx}">
        ${userHtml}
        <div class="assistant-row">
          <div class="assistant-avatar">FS</div>
          <div class="assistant-card">
            <div class="assistant-head">
              <div class="assistant-badges">
                <span class="meta-pill mode">${esc(cheDoLabel)}</span>
                <span class="meta-pill sandbox">AST An toàn${soVong ? ` · Tự sửa ${soVong} vòng` : ""}</span>
                <span class="meta-pill mono">${esc(ms)} ms</span>
                ${doPhu.tong ? `<span class="meta-pill">Đủ ${doPhu.du}/${doPhu.tong} mã</span>` : ""}
              </div>
              <span class="turn-id-tag">Lượt #${esc(turn.luot_id || idx + 1)}</span>
            </div>

            ${showRewritten ? `<div class="rewritten-chip"><strong>↳ Giải tham chiếu ngữ cảnh:</strong> ${esc(vietLai)}</div>` : ""}
            ${statusHtml}
            ${scopeHtml}
            ${thieuBefore ? noticesHtml : ""}
            ${tableHtml || emptyDataNote}
            ${formulaNoteHtml}
            ${thieuBefore ? "" : noticesHtml}

            <div class="turn-actions">
              <div class="turn-action-group">
                ${nguonCount ? `
                  <button type="button" class="turn-btn" data-open-src-turn="${idx}" data-open-src-code="__ALL__">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                      <polyline points="14 2 14 8 20 8" />
                    </svg>
                    <span>Nguồn đối chiếu (${nguonCount})</span>
                  </button>
                ` : ""}
                ${hasTech ? `
                  <button type="button" class="turn-btn" data-toggle-tech="${idx}">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="16 18 22 12 16 6" />
                      <polyline points="8 6 2 12 8 18" />
                    </svg>
                    <span>Mã Pandas &amp; Logic</span>
                  </button>
                ` : ""}
              </div>
              ${canExport ? `
                <button type="button" class="turn-btn primary" data-export-turn="${idx}">
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                    <polyline points="7 10 12 15 17 10" />
                    <line x1="12" y1="15" x2="12" y2="3" />
                  </svg>
                  <span>Xuất phiếu HTML</span>
                </button>
              ` : ""}
            </div>

            ${techHtml}
            ${followUpHtml}
          </div>
        </div>
      </div>
    `;
  }

  function renderMessages(thread) {
    const msgs = thread?.messages || [];
    if (!msgs.length) {
      welcomeScreen.style.display = "block";
      messageList.innerHTML = "";
      inspectorCount.style.display = "none";
      return;
    }

    welcomeScreen.style.display = "none";
    messageList.innerHTML = msgs.map((m, i) => renderTurnCard(m, i, msgs.length, thread)).join("");

    const latestWithSrc = [...msgs].reverse().find((m) => m.turn?.ket_qua?.nguon?.length);
    const totalSrc = latestWithSrc ? latestWithSrc.turn.ket_qua.nguon.length : 0;
    if (totalSrc > 0) {
      inspectorCount.textContent = String(totalSrc);
      inspectorCount.style.display = "inline-block";
    } else {
      inspectorCount.style.display = "none";
    }
  }

  function scrollChatToBottom() {
    requestAnimationFrame(() => {
      chatScroll.scrollTop = chatScroll.scrollHeight;
    });
  }

  function openInspectorForTurn(turnIdx, code = "__ALL__", shouldOpenDrawer = true) {
    const thread = getActiveThread();
    const msg = thread?.messages?.[turnIdx];
    const turn = msg?.turn;
    if (!turn) return;

    state.inspectorTurnIndex = turnIdx;
    state.inspectorCode = code;

    if (shouldOpenDrawer) {
      if (window.innerWidth >= 960 && window.innerWidth <= 1200) {
        appShell.classList.add("sidebar-collapsed");
      }
      appShell.classList.add("inspector-open");
    }

    const ketQua = turn.ket_qua;
    const allUsed = ketQua.so_lieu_da_dung || [];
    const nguonById = Object.fromEntries((ketQua.nguon || []).map((n) => [n.ma_nguon, n]));
    const localPdfs = turn.nguon_pdf_cuc_bo || {};

    const distinctCodes = [...new Set(allUsed.map((r) => r.ma))];
    if (distinctCodes.length > 1) {
      inspectorFilterBar.style.display = "flex";
      inspectorFilterBar.innerHTML = [
        `<button type="button" class="insp-filter-chip ${code === "__ALL__" ? "active" : ""}" data-insp-code="__ALL__">Tất cả (${allUsed.length})</button>`,
        ...distinctCodes.map((c) => {
          const cnt = allUsed.filter((r) => r.ma === c).length;
          return `<button type="button" class="insp-filter-chip ${code === c ? "active" : ""}" data-insp-code="${esc(c)}">${esc(c)} (${cnt})</button>`;
        }),
      ].join("");
    } else {
      inspectorFilterBar.style.display = "none";
    }

    const filtered = code === "__ALL__" ? allUsed : allUsed.filter((r) => r.ma === code);
    sourcePanelTitle.textContent = code === "__ALL__"
      ? `Lượt #${turn.luot_id || turnIdx + 1} · Tất cả (${filtered.length})`
      : `Lượt #${turn.luot_id || turnIdx + 1} · ${code} (${filtered.length})`;

    // Highlight active row in message table
    messageList.querySelectorAll("tr[data-row-turn]").forEach((tr) => {
      const match = Number(tr.dataset.rowTurn) === turnIdx && (code === "__ALL__" || tr.dataset.rowCode === code);
      tr.classList.toggle("active-row", match && code !== "__ALL__");
    });

    if (!filtered.length) {
      sourcePanelBody.innerHTML = `
        <div class="inspector-empty">
          <p>Không có dòng số liệu gốc cho bộ lọc hiện tại.</p>
        </div>
      `;
      return;
    }

    sourcePanelBody.innerHTML = filtered
      .map((row) => {
        const ng = nguonById[row.ma_nguon] || {};
        const localFile = localPdfs[row.ma_nguon];
        const onlineUrl = ng.duong_dan && ng.duong_dan !== "AGENTS.md"
          ? `${ng.duong_dan}#page=${ng.trang || 1}`
          : null;
        return `
          <div class="source-card">
            <div class="source-card-head">
              <div class="source-card-title">${esc(row.ma)} · ${esc(metricName(row.chi_tieu))} (${esc(row.nam)})</div>
              <span class="page-badge">Trang ${esc(ng.trang ?? "?")}</span>
            </div>
            <div class="source-kv">
              <span class="k">Tài liệu</span><span class="v">${esc(ng.tai_lieu || "—")}</span>
              <span class="k">Tên dòng</span><span class="v">${esc(ng.dong || "—")}</span>
              <span class="k">Cột năm</span><span class="v">${esc(ng.cot || row.nam)}</span>
              <span class="k">Đơn vị gốc</span><span class="v">${esc(ng.don_vi_goc || "dong")}</span>
              <span class="k">Số gốc (đ)</span><span class="v"><code>${esc(Number(row.gia_tri_dong).toLocaleString("vi-VN"))} đ</code></span>
            </div>
            <div class="source-links">
              ${localFile ? `<a class="link-pill local" href="/api/pdf/${encodeURIComponent(localFile)}#page=${esc(ng.trang || 1)}" target="_blank" rel="noopener">Mở PDF cục bộ</a>` : ""}
              ${onlineUrl ? `<a class="link-pill" href="${esc(onlineUrl)}" target="_blank" rel="noopener">Mở báo cáo (Tr.${esc(ng.trang)})</a>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }

  function clearInspectorView() {
    state.inspectorTurnIndex = null;
    state.inspectorCode = null;
    inspectorFilterBar.style.display = "none";
    sourcePanelTitle.textContent = "Nguồn đối chiếu PDF";
    sourcePanelBody.innerHTML = `
      <div class="inspector-empty">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
        </svg>
        <p>Nhấn <strong>“Nguồn PDF”</strong> ở bất kỳ dòng kết quả hoặc thẻ trả lời nào để kiểm tra số gốc, số trang và mở báo cáo tài chính.</p>
      </div>
    `;
  }

  function renderAll() {
    const thread = getActiveThread();
    if (!thread) return;
    renderSidebar();
    renderUploadedDocsSidebar();
    renderDatasetSelector(thread);
    renderModePicker(thread);
    renderWatchlist(thread);
    renderHeaderState(thread);
    renderWelcomeStarters();
    renderMessages(thread);
  }

  // ===== UPLOAD & REVIEW DOCUMENT WORKFLOW =====
  function guessTickerAndYearFromFilename(name) {
    const stem = String(name || "").replace(/\.[^.]+$/, "");
    const yearMatch = stem.match(/(?<!\d)(20\d{2})(?!\d)/);
    const year = yearMatch ? yearMatch[1] : "";
    const prefixMatch = stem.toUpperCase().match(/^([A-Z]{3,5})(?:[_.\-\s]|$)/);
    const ignore = new Set(["BCTC", "FILE", "SCAN", "BAO", "NAM", "PDF", "IMG"]);
    const code = prefixMatch && !ignore.has(prefixMatch[1]) ? prefixMatch[1] : "";
    return { code, year };
  }

  function setPendingUploadFile(file) {
    if (!file) return;
    state.pendingUploadFile = file;
    const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
    dropzoneFileName.innerHTML = `Đã chọn: <strong>${esc(file.name)}</strong> (${sizeMb} MB)`;
    modalDropzone.classList.add("has-file");
    const guessed = guessTickerAndYearFromFilename(file.name);
    if (!uploadMaInput.value.trim() && guessed.code) uploadMaInput.value = guessed.code;
    if (!uploadNamInput.value.trim() && guessed.year) uploadNamInput.value = guessed.year;
    uploadStatusMsg.textContent = "";
  }

  function openUploadModal(docToInspect = null) {
    uploadModal.style.display = "flex";
    uploadModal.setAttribute("aria-hidden", "false");
    uploadStatusMsg.textContent = "";
    if (docToInspect) {
      state.activeInspectDocId = docToInspect.doc_id;
      uploadModalTitle.textContent = `Chi tiết tài liệu: ${docToInspect.ten_file_goc}`;
      uploadDocForm.style.display = "none";
      renderUploadResultCard(docToInspect);
    } else {
      state.activeInspectDocId = null;
      uploadModalTitle.textContent = "Tải tài liệu lên để hỏi đáp";
      uploadDocForm.style.display = "flex";
      uploadResultSection.style.display = "none";
      uploadResultSection.innerHTML = "";
    }
  }

  function closeUploadModal() {
    if (state.isUploading) return;
    uploadModal.style.display = "none";
    uploadModal.setAttribute("aria-hidden", "true");
  }

  function renderUploadResultCard(doc) {
    const kt = doc.kiem_tra_ke_toan || {};
    let auditBanner = "";
    if (kt.identity_ok) {
      auditBanner = `
        <div class="status-callout positive-callout">
          <div><strong>✓ Kiểm định đẳng thức kế toán đạt 100%:</strong> <code>Tổng tài sản == Nợ phải trả + Vốn chủ sở hữu</code> (lệch 0 đồng).</div>
        </div>
      `;
    } else if (doc.so_chi_tieu_nam_chinh > 0 && kt.delta_dong !== null && kt.delta_dong !== undefined) {
      auditBanner = `
        <div class="status-callout warning">
          <div><strong>Cảnh báo đối chiếu CĐKT:</strong> Tổng tài sản đang lệch <code>${esc(Number(kt.delta_dong).toLocaleString("vi-VN"))} đ</code> so với Nợ + VCSH. Bạn có thể kiểm tra và sửa nhanh ô bị mờ scan bên dưới.</div>
        </div>
      `;
    } else if (doc.so_chi_tieu_nam_chinh === 0) {
      auditBanner = `
        <div class="status-callout info">
          <div><strong>Tài liệu tổng quát (${esc(doc.so_trang_co_chu)} trang văn bản / ${esc(doc.so_dong_bang_khac)} dòng số):</strong> Không phải bảng BCTC 8 chỉ tiêu TT200 cố định — hệ thống đã lập chỉ mục toàn văn theo trang để bạn hỏi đáp tự nhiên. Bạn cũng có thể nhập tay chỉ tiêu BCTC nếu muốn chạy Pandas.</div>
        </div>
      `;
    }

    const rowsHtml = (doc.chi_tieu_nam_chinh || [])
      .map((c) => {
        const valDong = c.gia_tri_dong !== null && c.gia_tri_dong !== undefined ? String(c.gia_tri_dong) : "";
        const previewTy = c.gia_tri_ty !== null && c.gia_tri_ty !== undefined
          ? `${Number(c.gia_tri_ty).toLocaleString("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} tỷ`
          : "Chưa có";
        return `
          <tr>
            <td><strong>${esc(c.ten_chi_tieu)}</strong> <small class="muted-code">(Mã ${esc(c.ma_so)})</small></td>
            <td>
              <input type="text" class="cell-edit-input" data-edit-metric="${esc(c.chi_tieu)}" value="${esc(valDong)}" placeholder="Nhập số đồng (VD: 120000000000)" />
            </td>
            <td class="num muted-preview">${esc(previewTy)}</td>
            <td style="width:82px;">
              <input type="number" class="page-edit-input" data-edit-page="${esc(c.chi_tieu)}" value="${esc(c.trang_pdf || 1)}" min="1" max="${esc(doc.tong_so_trang || 999)}" />
            </td>
          </tr>
        `;
      })
      .join("");

    const previewTextHtml = (doc.xem_truoc_trang || []).length
      ? `
        <details class="extracted-text-preview">
          <summary>Xem trước văn bản đã đọc từ tài liệu (${esc(doc.so_trang_co_chu)}/${esc(doc.tong_so_trang)} trang · ${esc(doc.tong_ky_tu.toLocaleString("vi-VN"))} ký tự)</summary>
          <div class="preview-pages-list">
            ${doc.xem_truoc_trang.map((p) => `<div class="preview-page-item"><strong>Trang ${esc(p.trang)}:</strong> ${esc(p.trich_doan)}</div>`).join("")}
          </div>
        </details>
      `
      : "";

    const suggestionsHtml = (doc.goi_y_cau_hoi || []).length
      ? `
        <div class="doc-suggestions">
          <div class="doc-suggestions-label">Bấm để hỏi ngay trên tài liệu này:</div>
          <div class="followup-row">
            ${doc.goi_y_cau_hoi.map((q) => `<button type="button" class="followup-chip" data-ask-uploaded-q="${esc(q)}">↳ ${esc(q)}</button>`).join("")}
          </div>
        </div>
      `
      : "";

    uploadResultSection.style.display = "flex";
    uploadResultSection.innerHTML = `
      <div class="result-summary-bar">
        <div class="result-meta-pills">
          <span class="meta-pill mode">Mã: ${esc(doc.ma_ck)} · Năm ${esc(doc.nam_chinh)}</span>
          <span class="meta-pill sandbox">${esc(doc.phuong_thuc_trich_xuat)}</span>
          <span class="meta-pill mono">${esc(doc.thoi_gian_xu_ly_ms)} ms</span>
        </div>
        <div class="result-links">
          <a class="link-pill local" href="${esc(doc.pdf_url)}#page=1" target="_blank" rel="noopener">Mở PDF đã tải</a>
          <button type="button" class="turn-btn" id="uploadAnotherBtn">+ Tải thêm tệp khác</button>
        </div>
      </div>

      ${auditBanner}

      <div class="edit-meta-bar">
        <label>Mã CK / Mã tài liệu: <input type="text" id="editDocMa" value="${esc(doc.ma_ck)}" maxlength="10" /></label>
        <label>Năm chính: <input type="number" id="editDocNam" value="${esc(doc.nam_chinh)}" min="1995" max="2099" /></label>
        <label style="flex:1;">Tên hiển thị: <input type="text" id="editDocTen" value="${esc(doc.ten_hien_thi)}" maxlength="80" /></label>
      </div>

      <div class="table-wrap">
        <table class="data-table compact-edit-table">
          <thead>
            <tr>
              <th>Chỉ tiêu BCTC (TT200)</th>
              <th>Giá trị trích xuất (đơn vị: đồng)</th>
              <th class="num">Quy đổi</th>
              <th>Trang PDF</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>

      ${previewTextHtml}
      ${suggestionsHtml}

      <div class="modal-footer-actions">
        <span class="upload-status-msg" id="saveEditStatusMsg"></span>
        <div class="modal-btn-group">
          <button type="button" class="turn-btn" id="saveDocEditsBtn" data-save-doc="${esc(doc.doc_id)}">Lưu chỉnh sửa số liệu</button>
          <button type="button" class="primary-action-btn" id="startChatWithDocBtn">Bắt đầu hỏi đáp ngay →</button>
        </div>
      </div>
    `;
  }

  async function syncInitAfterDocChange(khoiTaoMoi, autoSelectMa = null) {
    const thread = getActiveThread();
    state.initData = khoiTaoMoi;
    state.initCache[khoiTaoMoi.ban_dang_chon] = khoiTaoMoi;
    if (thread) {
      thread.banDuLieu = khoiTaoMoi.ban_dang_chon;
      const validCodes = new Set((khoiTaoMoi.cac_ma || []).map((m) => m.ma));
      const kept = (thread.selectedCodes || []).filter((c) => validCodes.has(c));
      if (autoSelectMa && validCodes.has(autoSelectMa) && !kept.includes(autoSelectMa)) {
        kept.push(autoSelectMa);
      }
      thread.selectedCodes = kept.length ? kept : Array.from(validCodes);
      saveThreads();
    }
    renderAll();
  }

  async function handleUploadSubmit(e) {
    e.preventDefault();
    if (state.isUploading) return;
    const file = state.pendingUploadFile || uploadFileInput.files?.[0];
    if (!file) {
      uploadStatusMsg.textContent = "Vui lòng chọn một tệp PDF, ảnh scan, CSV hoặc TXT trước.";
      uploadStatusMsg.className = "upload-status-msg err";
      return;
    }

    const thread = getActiveThread();
    const sessionId = thread?.id || uid("chat");
    const fd = new FormData();
    fd.append("file", file);
    if (uploadMaInput.value.trim()) fd.append("ma_ck", uploadMaInput.value.trim());
    if (uploadNamInput.value.trim()) fd.append("nam", uploadNamInput.value.trim());
    if (uploadTenInput.value.trim()) fd.append("ten_hien_thi", uploadTenInput.value.trim());
    if (uploadTrangInput.value.trim()) fd.append("trang_quet", uploadTrangInput.value.trim());

    state.isUploading = true;
    submitUploadBtn.disabled = true;
    uploadStatusMsg.className = "upload-status-msg";
    uploadStatusMsg.textContent = "Đang đọc trang PDF / OCR ảnh scan & kiểm định kế toán (có thể mất vài giây với ảnh scan)...";

    try {
      const res = await fetch("/api/tai-tai-lieu", {
        method: "POST",
        headers: { "X-Session-Id": sessionId },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        uploadStatusMsg.className = "upload-status-msg err";
        uploadStatusMsg.textContent = data.loi || "Không thể trích xuất tài liệu.";
        return;
      }
      state.pendingUploadFile = null;
      uploadFileInput.value = "";
      dropzoneFileName.innerHTML = `Kéo-thả tệp PDF / Ảnh Scan vào đây hoặc <strong>nhấn để chọn tệp</strong>`;
      modalDropzone.classList.remove("has-file");
      uploadMaInput.value = "";
      uploadNamInput.value = "";
      uploadTenInput.value = "";
      uploadTrangInput.value = "";

      await syncInitAfterDocChange(data.khoi_tao, data.tai_lieu?.ma_ck);
      state.activeInspectDocId = data.tai_lieu.doc_id;
      uploadModalTitle.textContent = `Đã nạp tài liệu: ${data.tai_lieu.ten_file_goc}`;
      uploadDocForm.style.display = "none";
      renderUploadResultCard(data.tai_lieu);
    } catch (err) {
      uploadStatusMsg.className = "upload-status-msg err";
      uploadStatusMsg.textContent = err?.message || "Lỗi kết nối tới máy chủ khi tải tệp.";
    } finally {
      state.isUploading = false;
      submitUploadBtn.disabled = false;
    }
  }

  // Thread Lifecycle
  async function activateThread(threadId) {
    const thread = state.threads.find((t) => t.id === threadId);
    if (!thread) return;
    // Prune other empty draft threads so history stays clean
    state.threads = state.threads.filter((t) => t.id === threadId || t.messages.length > 0);
    state.activeThreadId = thread.id;

    if (!state.initCache[thread.banDuLieu]) {
      state.initData = await fetchInitForDataset(thread.id, thread.banDuLieu);
    } else {
      state.initData = state.initCache[thread.banDuLieu];
    }

    clearInspectorView();
    const lastSrcIdx = [...thread.messages]
      .map((m, i) => (m.turn?.ket_qua?.nguon?.length ? i : -1))
      .filter((i) => i >= 0)
      .pop();
    if (lastSrcIdx !== undefined) {
      openInspectorForTurn(lastSrcIdx, "__ALL__", false);
    }

    saveThreads();
    renderAll();
    if (thread.messages.length > 0) {
      scrollChatToBottom();
    } else {
      chatScroll.scrollTop = 0;
    }
    appShell.classList.remove("mobile-sidebar-open");
  }

  async function startNewChat(preferredBan = null) {
    const current = getActiveThread();
    if (current && current.messages.length === 0 && (!preferredBan || current.banDuLieu === preferredBan)) {
      appShell.classList.remove("mobile-sidebar-open");
      questionInput.focus();
      return;
    }

    const ban = preferredBan || current?.banDuLieu || state.initData?.ban_dang_chon || "v2";
    const cheDo = current?.cheDo || "hybrid";
    if (!state.initCache[ban]) {
      state.initData = await fetchInitForDataset(uid("tmp"), ban);
    } else {
      state.initData = state.initCache[ban];
    }

    const fresh = createThreadObj(ban, cheDo);
    state.threads.unshift(fresh);
    state.hydratedSessions.add(fresh.id);
    await activateThread(fresh.id);
    questionInput.focus();
  }

  async function deleteThread(threadId) {
    state.threads = state.threads.filter((t) => t.id !== threadId);
    if (!state.threads.length) {
      const fresh = createThreadObj(state.initData?.ban_dang_chon || "v2");
      state.threads.push(fresh);
      state.hydratedSessions.add(fresh.id);
    }
    if (state.activeThreadId === threadId) {
      await activateThread(state.threads[0].id);
    } else {
      saveThreads();
      renderSidebar();
    }
  }

  async function submitQuestion(rawText) {
    const cauHoi = String(rawText || "").trim();
    if (!cauHoi || state.isSending) return;

    const thread = getActiveThread();
    if (!thread) return;

    questionInput.value = "";
    autoResizeTextarea();

    if (thread.messages.length === 0) {
      thread.title = cauHoi.length > 56 ? `${cauHoi.slice(0, 56)}…` : cauHoi;
    }

    const pendingMsg = {
      id: uid("msg"),
      cauHoi,
      scopedCodes: [...thread.selectedCodes],
      cheDoRequested: thread.cheDo,
      turn: null,
      error: null,
    };

    thread.messages.push(pendingMsg);
    thread.updatedAt = new Date().toISOString();
    sortThreadsByUpdated();

    state.isSending = true;
    askBtn.disabled = true;

    try {
      renderSidebar();
      renderHeaderState(thread);
      renderMessages(thread);
      scrollChatToBottom();

      await ensureSessionHydrated(thread);
      const res = await fetch("/api/hoi", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Session-Id": thread.id,
        },
        body: JSON.stringify({
          cau_hoi: cauHoi,
          ma_dang_chon: thread.selectedCodes,
          ban_du_lieu: thread.banDuLieu,
          bat_dau_lai: false,
          che_do: thread.cheDo || "hybrid",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        pendingMsg.error = data.loi || "Có lỗi khi xử lý câu hỏi.";
      } else {
        pendingMsg.turn = data;
        thread.coNguCanh = Boolean(data.co_ngu_canh_truoc);
        thread.soLuotNguCanh = data.so_luot_ngu_canh ?? (thread.coNguCanh ? 1 : 0);
        if (Array.isArray(data.lich_su_ngu_canh)) {
          thread.lichSuNguCanh = data.lich_su_ngu_canh;
        }
        if (data.hieu_cau?.yeu_cau) {
          thread.yeuCauTruoc = data.hieu_cau.yeu_cau;
        } else if (data.hieu_cau?.trang_thai === "san_sang") {
          thread.yeuCauTruoc = null;
        }
      }
    } catch (err) {
      pendingMsg.error = err?.message || "Mất kết nối tới máy chủ cục bộ.";
    } finally {
      state.isSending = false;
      askBtn.disabled = false;
      thread.updatedAt = new Date().toISOString();
      saveThreads();
      renderSidebar();
      renderHeaderState(thread);
      renderMessages(thread);

      const newIdx = thread.messages.length - 1;
      if (pendingMsg.turn?.ket_qua?.nguon?.length) {
        openInspectorForTurn(newIdx, "__ALL__", false);
      }
      scrollChatToBottom();
    }
  }

  async function exportTurnHtml(turnIdx) {
    const thread = getActiveThread();
    const turn = thread?.messages?.[turnIdx]?.turn;
    if (!turn) return;

    try {
      const res = await fetch("/api/xuat-phieu", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Session-Id": thread.id },
        body: JSON.stringify(turn),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        alert(err.loi || "Không thể xuất phiếu HTML.");
        return;
      }
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : `phieu_luot_${turn.luot_id || turnIdx + 1}.html`;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch {
      alert("Lỗi kết nối khi xuất phiếu HTML.");
    }
  }

  function autoResizeTextarea() {
    questionInput.style.height = "auto";
    questionInput.style.height = `${Math.max(32, Math.min(questionInput.scrollHeight, 150))}px`;
  }

  // Event Listeners
  collapseSidebarBtn.addEventListener("click", () => {
    if (window.innerWidth <= 860) {
      appShell.classList.remove("mobile-sidebar-open");
    } else {
      appShell.classList.add("sidebar-collapsed");
    }
  });

  openSidebarBtn.addEventListener("click", () => {
    if (window.innerWidth <= 860) {
      appShell.classList.add("mobile-sidebar-open");
    } else {
      appShell.classList.remove("sidebar-collapsed");
    }
  });

  drawerBackdrop.addEventListener("click", () => {
    appShell.classList.remove("mobile-sidebar-open", "inspector-open");
  });

  newChatBtn.addEventListener("click", () => startNewChat());

  clearHistoryBtn.addEventListener("click", async () => {
    if (!confirm("Xóa toàn bộ lịch sử trò chuyện đã lưu trên trình duyệt?")) return;
    state.threads = [];
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(ACTIVE_THREAD_KEY);
    await startNewChat(state.initData?.ban_dang_chon || "v2");
  });

  threadList.addEventListener("click", async (e) => {
    const delBtn = e.target.closest("[data-delete-thread]");
    if (delBtn) {
      e.stopPropagation();
      await deleteThread(delBtn.dataset.deleteThread);
      return;
    }
    const renBtn = e.target.closest("[data-rename-thread]");
    if (renBtn) {
      e.stopPropagation();
      const t = state.threads.find((x) => x.id === renBtn.dataset.renameThread);
      if (!t) return;
      const next = prompt("Đặt tên mới cho đoạn chat:", t.title);
      if (next && next.trim()) {
        t.title = next.trim();
        saveThreads();
        renderSidebar();
        if (t.id === state.activeThreadId) renderHeaderState(t);
      }
      return;
    }
    const item = e.target.closest("[data-thread-id]");
    if (item && item.dataset.threadId !== state.activeThreadId) {
      await activateThread(item.dataset.threadId);
    } else if (item) {
      appShell.classList.remove("mobile-sidebar-open");
    }
  });

  versionSelect.addEventListener("change", async () => {
    const newBan = versionSelect.value;
    const thread = getActiveThread();
    if (!thread) return;
    if (thread.messages.length > 0) {
      await startNewChat(newBan);
      return;
    }
    state.initData = await fetchInitForDataset(thread.id, newBan);
    thread.banDuLieu = state.initData.ban_dang_chon;
    thread.selectedCodes = state.initData.cac_ma.map((m) => m.ma);
    thread.coNguCanh = false;
    thread.soLuotNguCanh = 0;
    thread.lichSuNguCanh = [];
    thread.yeuCauTruoc = null;
    saveThreads();
    renderAll();
  });

  modeTrigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const isOpen = modePicker.classList.toggle("open");
    modeTrigger.setAttribute("aria-expanded", String(isOpen));
  });

  modeOptions.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-mode-id]");
    if (!btn) return;
    const thread = getActiveThread();
    if (!thread) return;
    thread.cheDo = btn.dataset.modeId;
    saveThreads();
    renderModePicker(thread);
    modePicker.classList.remove("open");
    modeTrigger.setAttribute("aria-expanded", "false");
  });

  document.addEventListener("click", (e) => {
    if (!modePicker.contains(e.target)) {
      modePicker.classList.remove("open");
      modeTrigger.setAttribute("aria-expanded", "false");
    }
  });

  resetContextBtn.addEventListener("click", async () => {
    const thread = getActiveThread();
    if (!thread) return;
    await fetch("/api/bat-dau-lai", {
      method: "POST",
      headers: { "X-Session-Id": thread.id },
    });
    thread.coNguCanh = false;
    thread.soLuotNguCanh = 0;
    thread.lichSuNguCanh = [];
    thread.yeuCauTruoc = null;
    saveThreads();
    renderHeaderState(thread);
  });

  inspectorToggleBtn.addEventListener("click", () => {
    const willOpen = !appShell.classList.contains("inspector-open");
    if (willOpen && window.innerWidth >= 960 && window.innerWidth <= 1200) {
      appShell.classList.add("sidebar-collapsed");
    }
    appShell.classList.toggle("inspector-open", willOpen);
  });

  closeInspectorBtn.addEventListener("click", () => {
    appShell.classList.remove("inspector-open");
  });

  inspectorFilterBar.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-insp-code]");
    if (!btn || state.inspectorTurnIndex === null) return;
    openInspectorForTurn(state.inspectorTurnIndex, btn.dataset.inspCode, true);
  });

  watchlistRow.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-code]");
    const thread = getActiveThread();
    if (!btn || !thread) return;
    const code = btn.dataset.code;
    const set = new Set(thread.selectedCodes);
    if (set.has(code)) set.delete(code);
    else set.add(code);
    thread.selectedCodes = Array.from(set);
    saveThreads();
    renderWatchlist(thread);
  });

  selectAllBtn.addEventListener("click", () => {
    const thread = getActiveThread();
    if (!thread) return;
    const all = (state.initData?.cac_ma || []).map((m) => m.ma);
    thread.selectedCodes = thread.selectedCodes.length === all.length ? [] : all;
    saveThreads();
    renderWatchlist(thread);
  });

  starterGrid.addEventListener("click", (e) => {
    const card = e.target.closest("[data-starter-q]");
    if (!card) return;
    submitQuestion(card.dataset.starterQ);
  });

  messageList.addEventListener("click", async (e) => {
    const srcBtn = e.target.closest("[data-open-src-turn]");
    if (srcBtn) {
      openInspectorForTurn(Number(srcBtn.dataset.openSrcTurn), srcBtn.dataset.openSrcCode || "__ALL__", true);
      return;
    }

    const techBtn = e.target.closest("[data-toggle-tech]");
    if (techBtn) {
      const idx = techBtn.dataset.toggleTech;
      const panel = document.getElementById(`techPanel_${idx}`);
      if (panel) {
        panel.style.display = panel.style.display === "none" ? "block" : "none";
      }
      return;
    }

    const copyBtn = e.target.closest("[data-copy-code]");
    if (copyBtn) {
      const idx = Number(copyBtn.dataset.copyCode);
      const thread = getActiveThread();
      const code = thread?.messages?.[idx]?.turn?.ket_qua?.pandas_code || thread?.messages?.[idx]?.turn?.hieu_cau?.pandas_code || "";
      if (code && navigator.clipboard) {
        await navigator.clipboard.writeText(code);
        copyBtn.textContent = "Đã chép ✓";
        setTimeout(() => { copyBtn.textContent = "Sao chép mã"; }, 1500);
      }
      return;
    }

    const expBtn = e.target.closest("[data-export-turn]");
    if (expBtn) {
      await exportTurnHtml(Number(expBtn.dataset.exportTurn));
      return;
    }

    const fuBtn = e.target.closest("[data-followup-q]");
    if (fuBtn) {
      submitQuestion(fuBtn.dataset.followupQ);
    }
  });

  queryForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitQuestion(questionInput.value);
  });

  // Upload Modal & Sidebar Document Listeners
  openUploadTopBtn?.addEventListener("click", () => openUploadModal(null));
  welcomeUploadBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    openUploadModal(null);
  });
  welcomeUploadDropzone?.addEventListener("click", () => openUploadModal(null));
  attachDocBtn?.addEventListener("click", () => openUploadModal(null));
  closeUploadModalBtn?.addEventListener("click", closeUploadModal);

  uploadModal?.addEventListener("click", (e) => {
    if (e.target === uploadModal) closeUploadModal();
  });

  modalDropzone?.addEventListener("click", () => uploadFileInput.click());
  modalDropzone?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      uploadFileInput.click();
    }
  });

  uploadFileInput?.addEventListener("change", () => {
    if (uploadFileInput.files?.[0]) {
      setPendingUploadFile(uploadFileInput.files[0]);
    }
  });

  for (const dz of [modalDropzone, welcomeUploadDropzone]) {
    if (!dz) continue;
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("drag-over");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("drag-over"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("drag-over");
      const f = e.dataTransfer?.files?.[0];
      if (f) {
        openUploadModal(null);
        setPendingUploadFile(f);
      }
    });
  }

  uploadDocForm?.addEventListener("submit", handleUploadSubmit);

  uploadResultSection?.addEventListener("click", async (e) => {
    if (e.target.closest("#uploadAnotherBtn")) {
      openUploadModal(null);
      return;
    }
    if (e.target.closest("#startChatWithDocBtn")) {
      closeUploadModal();
      questionInput.focus();
      return;
    }
    const askChip = e.target.closest("[data-ask-uploaded-q]");
    if (askChip) {
      const q = askChip.dataset.askUploadedQ;
      closeUploadModal();
      await submitQuestion(q);
      return;
    }
    const saveBtn = e.target.closest("[data-save-doc]");
    if (saveBtn) {
      const docId = saveBtn.dataset.saveDoc;
      const thread = getActiveThread();
      const statusEl = document.getElementById("saveEditStatusMsg");
      const chiTieuPayload = {};
      uploadResultSection.querySelectorAll("[data-edit-metric]").forEach((inp) => {
        const key = inp.dataset.editMetric;
        const pageInp = uploadResultSection.querySelector(`[data-edit-page="${key}"]`);
        const valStr = inp.value.trim();
        chiTieuPayload[key] = valStr === ""
          ? ""
          : { gia_tri: valStr, trang_pdf: Number(pageInp?.value || 1), don_vi: "dong" };
      });
      if (statusEl) statusEl.textContent = "Đang lưu cập nhật...";
      try {
        const res = await fetch("/api/cap-nhat-tai-lieu", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Session-Id": thread?.id || "" },
          body: JSON.stringify({
            doc_id: docId,
            ma_ck: document.getElementById("editDocMa")?.value?.trim(),
            nam_chinh: document.getElementById("editDocNam")?.value?.trim(),
            ten_hien_thi: document.getElementById("editDocTen")?.value?.trim(),
            chi_tieu: chiTieuPayload,
            don_vi_nhap: "dong",
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          if (statusEl) statusEl.textContent = data.loi || "Lỗi cập nhật.";
          return;
        }
        await syncInitAfterDocChange(data.khoi_tao, data.tai_lieu?.ma_ck);
        renderUploadResultCard(data.tai_lieu);
        const newStatusEl = document.getElementById("saveEditStatusMsg");
        if (newStatusEl) newStatusEl.textContent = "✓ Đã cập nhật số liệu & kiểm định lại.";
      } catch {
        if (statusEl) statusEl.textContent = "Lỗi kết nối khi lưu chỉnh sửa.";
      }
    }
  });

  uploadedDocsList?.addEventListener("click", async (e) => {
    const inspectBtn = e.target.closest("[data-inspect-doc]");
    if (inspectBtn) {
      const docs = state.initData?.tai_lieu_da_tai || [];
      const found = docs.find((d) => d.doc_id === inspectBtn.dataset.inspectDoc);
      if (found) openUploadModal(found);
      return;
    }
    const delBtn = e.target.closest("[data-remove-doc]");
    if (delBtn) {
      e.stopPropagation();
      const docId = delBtn.dataset.removeDoc;
      const thread = getActiveThread();
      try {
        const res = await fetch("/api/xoa-tai-lieu", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Session-Id": thread?.id || "" },
          body: JSON.stringify({ doc_id: docId }),
        });
        const data = await res.json();
        if (res.ok && data.khoi_tao) {
          await syncInitAfterDocChange(data.khoi_tao, null);
        }
      } catch {
        // Non-fatal
      }
    }
  });

  questionInput.addEventListener("input", autoResizeTextarea);
  questionInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      submitQuestion(questionInput.value);
    }
  });

  // Bootstrap
  async function initApp() {
    loadThreadsFromStorage();
    const bootstrapId = state.activeThreadId || uid("chat");
    try {
      state.initData = await fetchInitForDataset(bootstrapId, null);
    } catch (err) {
      messageList.innerHTML = `<div class="status-callout error">Không khởi tạo được máy chủ: ${esc(err.message)}</div>`;
      return;
    }

    if (!state.threads.length) {
      const fresh = createThreadObj(state.initData.ban_dang_chon, "hybrid");
      fresh.id = bootstrapId;
      state.threads.push(fresh);
      state.hydratedSessions.add(fresh.id);
    }

    const targetId = state.threads.some((t) => t.id === state.activeThreadId)
      ? state.activeThreadId
      : state.threads[0].id;

    await activateThread(targetId);
    questionInput.focus();
  }

  initApp();
})();
