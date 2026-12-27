(() => {
  const SESSION_ID = (() => {
    const key = "afda_session_id";
    let sid = sessionStorage.getItem(key);
    if (!sid) {
      sid = (crypto.randomUUID ? crypto.randomUUID() : `s_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`);
      sessionStorage.setItem(key, sid);
    }
    return sid;
  })();

  const state = {
    initData: null,
    selectedCodes: new Set(),
    currentTurn: null,
    activeSourceCode: null,
    resetNextTurn: false,
  };

  const modeSelect = document.getElementById("modeSelect");
  const versionSelect = document.getElementById("versionSelect");
  const versionMeta = document.getElementById("versionMeta");
  const watchlistRow = document.getElementById("watchlistRow");
  const selectAllBtn = document.getElementById("selectAllBtn");
  const resetTurnBtn = document.getElementById("resetTurnBtn");
  const contextBadge = document.getElementById("contextBadge");
  const queryForm = document.getElementById("queryForm");
  const questionInput = document.getElementById("questionInput");
  const askBtn = document.getElementById("askBtn");
  const suggestRow = document.getElementById("suggestRow");
  const alertBox = document.getElementById("alertBox");
  const exportBtn = document.getElementById("exportBtn");
  const scopePills = document.getElementById("scopePills");
  const coverageLabel = document.getElementById("coverageLabel");
  const summaryBanner = document.getElementById("summaryBanner");
  const beforeTableNotices = document.getElementById("beforeTableNotices");
  const tableContainer = document.getElementById("tableContainer");
  const afterTableNotices = document.getElementById("afterTableNotices");
  const pandasBox = document.getElementById("pandasBox");
  const pandasStepsPre = document.getElementById("pandasStepsPre");
  const execBadge = document.getElementById("execBadge");
  const rewrittenQueryBox = document.getElementById("rewrittenQueryBox");
  const pandasCodeDetails = document.getElementById("pandasCodeDetails");
  const pandasCodePre = document.getElementById("pandasCodePre");
  const sourcePanelTitle = document.getElementById("sourcePanelTitle");
  const sourcePanelBody = document.getElementById("sourcePanelBody");

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const DYNAMIC_COL_LABELS = {
    ma: "Mã",
    nam: "Năm",
    nam_goc: "Năm gốc",
    hang: "Hạng",
    gia_tri_dong: "Giá trị",
    gia_tri_goc_dong: "Năm gốc",
    gia_tri_sau_dong: "Năm sau",
    chenh_lech_dong: "Chênh lệch",
    loi_nhuan_sau_thue_dong: "Lãi sau thuế",
    tien_kinh_doanh_dong: "Tiền kinh doanh",
    tien_thuan_hdkd_dong: "Tiền thuần HĐKD",
    doanh_thu_goc_dong: "Doanh thu gốc",
    doanh_thu_sau_dong: "Doanh thu sau",
    tong_tai_san_dong: "Tổng tài sản",
    no_phai_tra_dong: "Nợ phải trả",
    von_chu_so_huu_dong: "Vốn chủ sở hữu",
    hang_ton_kho_dong: "Hàng tồn kho",
    bien_goc_pct: "Tỷ lệ lãi gộp gốc (%)",
    bien_sau_pct: "Tỷ lệ lãi gộp sau (%)",
    chenh_bien_diem_pct: "Chênh tỷ lệ (đpt)",
    tang_truong_pct: "Tăng/giảm (%)",
    roe_pct: "ROE (%)",
    roa_pct: "ROA (%)",
    bien_lai_gop_pct: "Biên lãi gộp (%)",
    bien_lnst_pct: "Biên LNST (%)",
    bien_rong_pct: "Biên lợi nhuận ròng (%)",
    no_tren_vcsh_lan: "Nợ / VCSH (lần)",
    cfo_tren_lnst_lan: "CFO / LNST (lần)",
    ton_kho_tren_tts_pct: "Hàng tồn kho / Tổng tài sản (%)",
    ghi_chu: "Ghi chú",
  };

  function isMoneyColumn(col) {
    return col.endsWith("_dong") || Boolean(state.initData?.ten_chi_tieu?.[col]);
  }

  function dynamicColLabel(col, unitLabel) {
    if (DYNAMIC_COL_LABELS[col]) {
      const base = DYNAMIC_COL_LABELS[col];
      return col.endsWith("_dong") ? `${base} (${unitLabel})` : base;
    }
    if (state.initData?.ten_chi_tieu?.[col]) {
      return `${state.initData.ten_chi_tieu[col]} (${unitLabel})`;
    }
    if (col.endsWith("_dong")) {
      const baseKey = col.slice(0, -5);
      const ten = state.initData?.ten_chi_tieu?.[baseKey] || baseKey.replace(/_/g, " ");
      return `${ten} (${unitLabel})`;
    }
    if (col.endsWith("_diem_pct")) return `${col.slice(0, -9).replace(/_/g, " ")} (đpt)`;
    if (col.endsWith("_pct")) return `${col.slice(0, -4).replace(/_/g, " ")} (%)`;
    if (col.endsWith("_lan")) return `${col.slice(0, -4).replace(/_/g, " ")} (lần)`;
    return col;
  }

  function unitInfo(ketQua, hieuCau = null) {
    const code = ketQua?.yeu_cau?.don_vi_hien_thi || hieuCau?.don_vi_hien_thi || "ty_dong";
    if (code === "dong") return { factor: 1, label: "đồng" };
    if (code === "trieu_dong") return { factor: 1e6, label: "triệu đồng" };
    return { factor: 1e9, label: "tỷ đồng" };
  }

  function fmtMoney(dong, factor) {
    if (dong === null || dong === undefined) return "—";
    const v = Number(dong) / factor;
    const absStr = Math.abs(v).toLocaleString("vi-VN", {
      minimumFractionDigits: factor === 1 ? 0 : 2,
      maximumFractionDigits: factor === 1 ? 0 : 2,
    });
    return v < 0 ? `−${absStr}` : absStr;
  }

  function fmtPct(pct, signed = false, suffix = "%") {
    if (pct === null || pct === undefined) return "—";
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
    return state.initData?.ten_chi_tieu?.[key] || key || "";
  }

  function opName(key) {
    return state.initData?.ten_phep_tinh?.[key] || key || "";
  }

  function updateContextBadge(hasCtx) {
    contextBadge.textContent = hasCtx
      ? "Đang giữ ngữ cảnh lượt trước (hỗ trợ đổi năm / thêm mã)"
      : "Chưa có lượt hỏi trước";
    contextBadge.classList.toggle("active", Boolean(hasCtx));
  }

  function showAlert(kind, text) {
    if (!text) {
      alertBox.className = "alert-box";
      alertBox.innerHTML = "";
      return;
    }
    alertBox.className = `alert-box visible ${kind}`;
    const prefix = kind === "warning" ? "Cần làm rõ:" : kind === "error" ? "Thông báo lỗi:" : "Lưu ý:";
    alertBox.innerHTML = `<div><strong>${prefix}</strong> ${esc(text)}</div>`;
  }

  async function loadInit(banId = null) {
    const url = banId ? `/api/init?ban=${encodeURIComponent(banId)}` : "/api/init";
    const res = await fetch(url, { headers: { "X-Session-Id": SESSION_ID } });
    const data = await res.json();
    if (!res.ok) {
      showAlert("error", data.loi || "Không nạp được dữ liệu khởi tạo.");
      return;
    }
    state.initData = data;
    state.selectedCodes = new Set(data.cac_ma.map((m) => m.ma));
    state.currentTurn = null;
    state.activeSourceCode = null;
    state.resetNextTurn = false;

    versionSelect.innerHTML = data.cac_ban_du_lieu
      .map((b) => `<option value="${esc(b.id)}" ${b.id === data.ban_dang_chon ? "selected" : ""}>${esc(b.nhan)}</option>`)
      .join("");
    versionMeta.textContent = `${data.ban_dang_chon} · ${data.so_dong_du_lieu} dòng`;
    updateContextBadge(data.co_ngu_canh_truoc);
    renderWatchlist();
    renderSuggestions();
    resetOutputView();
  }

  function renderWatchlist() {
    const items = state.initData?.cac_ma || [];
    watchlistRow.innerHTML = items
      .map((item) => {
        const selected = state.selectedCodes.has(item.ma);
        return `
          <button type="button" class="ticker-chip ${selected ? "selected" : ""}" data-code="${esc(item.ma)}" title="${esc(item.ten)}">
            <span>${selected ? "✓ " : ""}${esc(item.ma)}</span>
            <span class="sub-name">${esc(item.ten)}</span>
          </button>
        `;
      })
      .join("");
  }

  function renderSuggestions() {
    const list = state.initData?.goi_y_cau_hoi || [];
    suggestRow.innerHTML = list
      .map((q) => `<button type="button" class="suggest-chip" data-q="${esc(q)}">${esc(q)}</button>`)
      .join("");
  }

  function resetOutputView() {
    showAlert(null, "");
    exportBtn.disabled = true;
    scopePills.innerHTML = `<span class="scope-pill">Bản: ${esc(state.initData?.ban_dang_chon || "")}</span><span class="scope-pill">Chờ câu hỏi</span>`;
    coverageLabel.textContent = "";
    summaryBanner.textContent = "Chưa có kết quả. Chọn danh sách mã và gửi câu hỏi ở Bước 2.";
    beforeTableNotices.innerHTML = "";
    afterTableNotices.innerHTML = "";
    tableContainer.className = "empty-state";
    tableContainer.innerHTML = "Bảng kết quả và các thông tin kiểm chứng sẽ hiển thị tại đây.";
    pandasBox.style.display = "none";
    execBadge.style.display = "none";
    rewrittenQueryBox.style.display = "none";
    pandasCodeDetails.style.display = "none";
    sourcePanelTitle.textContent = "Số gốc & Nguồn đối chiếu";
    sourcePanelBody.innerHTML = "Bấm nút <strong>“Xem số gốc”</strong> ở một dòng trong bảng để mở đúng báo cáo, số trang, tên dòng, cột năm và đơn vị.";
  }

  function renderNotices(ketQua) {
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
      html += `<div class="notice-list"><strong>Mã chưa đủ dữ liệu để kết luận:</strong><ul>${items}</ul></div>`;
    }

    if (khongDu.length) {
      const items = khongDu
        .map((m) => `<li><strong>${esc(m.ma)}:</strong> ${esc(m.ly_do)}</li>`)
        .join("");
      html += `<div class="notice-list"><strong>Mã chưa đủ điều kiện tính tỷ lệ:</strong><ul>${items}</ul></div>`;
    }
    return html;
  }

  function renderSourcePanel(code) {
    state.activeSourceCode = code;
    const turn = state.currentTurn;
    if (!turn) return;
    const ketQua = turn.ket_qua;
    const used = (ketQua.so_lieu_da_dung || []).filter((r) => r.ma === code);
    const nguonById = Object.fromEntries((ketQua.nguon || []).map((n) => [n.ma_nguon, n]));
    const localPdfs = turn.nguon_pdf_cuc_bo || {};

    // Highlight active row
    tableContainer.querySelectorAll("tr[data-row-code]").forEach((tr) => {
      tr.classList.toggle("active-row", tr.dataset.rowCode === code);
    });

    sourcePanelTitle.textContent = `Số gốc: ${code} (${used.length} nguồn)`;
    if (!used.length) {
      sourcePanelBody.innerHTML = `<div style="color:var(--text-muted);">Không tìm thấy dòng số liệu gốc cho mã <strong>${esc(code)}</strong>.</div>`;
      return;
    }

    sourcePanelBody.innerHTML = used
      .map((row) => {
        const ng = nguonById[row.ma_nguon] || {};
        const localFile = localPdfs[row.ma_nguon];
        const onlineUrl = ng.duong_dan && ng.duong_dan !== "AGENTS.md"
          ? `${ng.duong_dan}#page=${ng.trang || 1}`
          : null;
        return `
          <div class="source-card">
            <div class="source-card-head">
              <strong>${esc(metricName(row.chi_tieu))} (${esc(row.nam)})</strong>
              <span class="page-badge">Trang ${esc(ng.trang ?? "?")}</span>
            </div>
            <div class="source-kv">
              <span class="k">Tài liệu</span><span class="v">${esc(ng.tai_lieu || "—")}</span>
              <span class="k">Tên dòng</span><span class="v">${esc(ng.dong || "—")}</span>
              <span class="k">Cột năm</span><span class="v">${esc(ng.cot || row.nam)}</span>
              <span class="k">Đơn vị gốc</span><span class="v">${esc(ng.don_vi_goc || "dong")}</span>
              <span class="k">Quy đồng</span><span class="v"><code>${esc(Number(row.gia_tri_dong).toLocaleString("vi-VN"))} đ</code></span>
            </div>
            <div class="source-links">
              ${onlineUrl ? `<a class="link-pill" href="${esc(onlineUrl)}" target="_blank" rel="noopener">Mở báo cáo (Trang ${esc(ng.trang)})</a>` : ""}
              ${localFile ? `<a class="link-pill local" href="/api/pdf/${encodeURIComponent(localFile)}#page=${esc(ng.trang || 1)}" target="_blank" rel="noopener">Mở PDF cục bộ</a>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderResult(turn) {
    state.currentTurn = turn;
    state.activeSourceCode = null;
    updateContextBadge(turn.co_ngu_canh_truoc);

    const ketQua = turn.ket_qua;
    const hieu = turn.hieu_cau;
    const yc = ketQua.yeu_cau || {};
    const pv = yc.pham_vi_su_dung || hieu?.pham_vi_su_dung || {};
    const status = ketQua.trang_thai;
    const unit = unitInfo(ketQua, hieu);

    // Scope pills (hỗ trợ cả v1 `yc.cac_ma` lẫn v2 `pham_vi_su_dung`)
    const cacMaScope = yc.cac_ma || pv.ma || [];
    const namScope = yc.nam_goc
      ? `${yc.nam_goc} → ${yc.nam}`
      : (yc.nam != null ? `${yc.nam}` : (Array.isArray(pv.nam) && pv.nam.length ? pv.nam.join(", ") : ""));

    if (hieu?.trang_thai === "san_sang" && (cacMaScope.length || namScope)) {
      const pills = [];
      if (cacMaScope.length) pills.push(`Mã đang xét: ${cacMaScope.join(", ")}`);
      if (namScope) pills.push(`Kỳ: ${namScope}`);
      if (yc.phep_tinh) pills.push(`Phép: ${opName(yc.phep_tinh)}`);
      pills.push(`Đơn vị hiển thị: ${unit.label}`);
      pills.push(`Bản: ${ketQua.ban_du_lieu}`);
      scopePills.innerHTML = pills.map((p) => `<span class="scope-pill">${esc(p)}</span>`).join("");
      const doPhu = ketQua.do_phu || { du: 0, tong: 0 };
      coverageLabel.textContent = doPhu.tong ? `Đủ dữ liệu: ${doPhu.du}/${doPhu.tong} mã` : "";
    } else {
      scopePills.innerHTML = `<span class="scope-pill">Bản: ${esc(turn.ban_du_lieu)}</span><span class="scope-pill">Trạng thái: ${esc(status)}</span>`;
      coverageLabel.textContent = "";
    }

    // Thẻ minh bạch Neuro-Symbolic (luôn cập nhật kể cả khi bảng rỗng)
    const cheDo = ketQua.che_do_nlp || hieu?.che_do || (modeSelect ? modeSelect.value : "rule");
    const soVong = ketQua.so_vong_sua ?? 0;
    const ms = ketQua.thoi_gian_ms ?? 0;
    execBadge.style.display = "inline-flex";
    execBadge.textContent = `Chế độ: ${cheDo} · AST An toàn · Tự sửa: ${soVong} vòng · ${ms} ms`;

    const vietLai = ketQua.cau_hoi_viet_lai || hieu?.cau_hoi_viet_lai;
    if (vietLai && vietLai !== turn?.cau_hoi) {
      rewrittenQueryBox.style.display = "block";
      rewrittenQueryBox.innerHTML = `<strong>Câu hỏi hệ thống hiểu độc lập:</strong> ${esc(vietLai)}`;
    } else {
      rewrittenQueryBox.style.display = "none";
    }

    const pCode = ketQua.pandas_code || hieu?.pandas_code;
    if (pCode) {
      pandasCodeDetails.style.display = "block";
      pandasCodePre.textContent = pCode;
    } else {
      pandasCodeDetails.style.display = "none";
    }

    // Alerts for non-data statuses
    if (status === "hoi_lai") {
      showAlert("warning", ketQua.thong_bao);
    } else if (status === "ngoai_pham_vi") {
      showAlert("info", ketQua.thong_bao);
    } else if (status === "yeu_cau_loi" || status === "du_lieu_loi") {
      showAlert("error", ketQua.thong_bao);
    } else {
      showAlert(null, "");
    }

    const canExport = ["tra_loi", "thieu_du_lieu", "khong_du_dieu_kien"].includes(status);
    exportBtn.disabled = !canExport;

    summaryBanner.textContent = ketQua.thong_bao || "Hoàn tất tra cứu.";

    const noticesHtml = renderNotices(ketQua);
    const thieuBefore = yc.phep_tinh === "so_sanh" && (ketQua.cac_ma_da_kiem || []).length < 2;
    beforeTableNotices.innerHTML = thieuBefore ? noticesHtml : "";
    afterTableNotices.innerHTML = thieuBefore ? "" : noticesHtml;

    const bang = ketQua.bang || [];
    if (!bang.length) {
      tableContainer.className = "empty-state";
      tableContainer.innerHTML = status === "hoi_lai"
        ? "Đang chờ bạn làm rõ thông tin ở hộp cảnh báo phía trên."
        : status === "tra_loi"
          ? "Đã kiểm tra đủ tất cả các mã đã chọn nhưng không có mã nào thỏa điều kiện lọc."
          : "Không có bảng dữ liệu cho lượt này.";
      pandasBox.style.display = "none";
      sourcePanelTitle.textContent = "Số gốc & Nguồn đối chiếu";
      sourcePanelBody.innerHTML = "Chưa có dòng kết quả để mở nguồn.";
      return;
    }

    const phep = yc.phep_tinh;
    let headers = "";
    let rowsHtml = "";

    if (phep === "tra_cuu" || phep === "so_sanh" || phep === "xep_hang") {
      const hasRank = phep === "so_sanh" || phep === "xep_hang";
      const rankHint = hasRank ? " (trong các mã đã chọn)" : "";
      headers = `<tr>${hasRank ? "<th>Hạng</th>" : ""}<th>Mã</th><th>Năm</th><th>${esc(metricName(yc.chi_tieu))}${rankHint}</th><th>Đơn vị</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => {
          const negCls = Number(d.gia_tri_dong) < 0 ? "neg" : "";
          return `
            <tr data-row-code="${esc(d.ma)}">
              ${hasRank ? `<td><strong>#${esc(d.hang)}</strong></td>` : ""}
              <td><strong>${esc(d.ma)}</strong></td>
              <td>${esc(d.nam)}</td>
              <td class="num ${negCls}">${esc(fmtMoney(d.gia_tri_dong, unit.factor))}</td>
              <td>${esc(unit.label)}</td>
              <td style="text-align:right;"><button type="button" class="btn-secondary" data-view-src="${esc(d.ma)}">Xem số gốc</button></td>
            </tr>
          `;
        })
        .join("");
    } else if (phep === "tang_truong") {
      headers = `<tr><th>Mã</th><th>Kỳ</th><th class="num">Năm gốc</th><th class="num">Năm sau</th><th class="num">Chênh (${esc(unit.label)})</th><th class="num">Tăng/Giảm</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => `
          <tr data-row-code="${esc(d.ma)}">
            <td><strong>${esc(d.ma)}</strong></td>
            <td>${esc(d.nam_goc)} → ${esc(d.nam)}</td>
            <td class="num">${esc(fmtMoney(d.gia_tri_goc_dong, unit.factor))}</td>
            <td class="num">${esc(fmtMoney(d.gia_tri_sau_dong, unit.factor))}</td>
            <td class="num ${Number(d.chenh_lech_dong) < 0 ? "neg" : "pos"}">${esc(fmtMoney(d.chenh_lech_dong, unit.factor))}</td>
            <td class="num ${Number(d.tang_truong_pct) < 0 ? "neg" : "pos"}">${esc(fmtPct(d.tang_truong_pct, true))}</td>
            <td style="text-align:right;"><button type="button" class="btn-secondary" data-view-src="${esc(d.ma)}">Xem số gốc</button></td>
          </tr>
        `)
        .join("");
    } else if (phep === "lai_duong_tien_am") {
      headers = `<tr><th>Mã</th><th>Năm</th><th class="num">Lãi sau thuế</th><th class="num">Tiền thuần HĐKD</th><th>Đơn vị</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => `
          <tr data-row-code="${esc(d.ma)}">
            <td><strong>${esc(d.ma)}</strong></td>
            <td>${esc(d.nam)}</td>
            <td class="num pos">${esc(fmtMoney(d.loi_nhuan_sau_thue_dong, unit.factor))}</td>
            <td class="num neg">${esc(fmtMoney(d.tien_thuan_hdkd_dong, unit.factor))}</td>
            <td>${esc(unit.label)}</td>
            <td style="text-align:right;"><button type="button" class="btn-secondary" data-view-src="${esc(d.ma)}">Xem số gốc</button></td>
          </tr>
        `)
        .join("");
    } else if (phep === "doanh_thu_tang_bien_giam") {
      headers = `<tr><th>Mã</th><th>Kỳ</th><th class="num">DT gốc → sau (${esc(unit.label)})</th><th class="num">Biên gốc → sau</th><th class="num">Chênh biên</th><th style="text-align:right;">Nguồn</th></tr>`;
      rowsHtml = bang
        .map((d) => `
          <tr data-row-code="${esc(d.ma)}">
            <td><strong>${esc(d.ma)}</strong></td>
            <td>${esc(d.nam_goc)} → ${esc(d.nam)}</td>
            <td class="num">${esc(fmtMoney(d.doanh_thu_goc_dong, unit.factor))} → ${esc(fmtMoney(d.doanh_thu_sau_dong, unit.factor))}</td>
            <td class="num">${esc(fmtPct(d.bien_goc_pct))} → ${esc(fmtPct(d.bien_sau_pct))}</td>
            <td class="num neg">${esc(fmtPct(d.chenh_bien_diem_pct, true, " đpt"))}</td>
            <td style="text-align:right;"><button type="button" class="btn-secondary" data-view-src="${esc(d.ma)}">Xem số gốc</button></td>
          </tr>
        `)
        .join("");
    } else {
      // loc_dieu_kien & text_to_pandas động (đồng bộ quy ước hậu tố với Phiếu HTML v2)
      const cols = Object.keys(bang[0]);
      const hasCodeCol = bang.some((d) => d && d.ma);
      headers = `<tr>${cols
        .map((c) => {
          const isNum = isMoneyColumn(c) || c.endsWith("_pct") || c.endsWith("_diem_pct") || c.endsWith("_lan") || c.includes("pct");
          return `<th class="${isNum ? "num" : ""}">${esc(dynamicColLabel(c, unit.label))}</th>`;
        })
        .join("")}${hasCodeCol ? '<th style="text-align:right;">Nguồn</th>' : ""}</tr>`;
      rowsHtml = bang
        .map((d) => `
          <tr ${d.ma ? `data-row-code="${esc(d.ma)}"` : ""}>
            ${cols.map((c) => {
              if (c === "ma") return `<td><strong>${esc(d[c])}</strong></td>`;
              if (isMoneyColumn(c)) {
                const neg = Number(d[c]) < 0 ? "neg" : "";
                return `<td class="num ${neg}">${esc(fmtMoney(d[c], unit.factor))}</td>`;
              }
              if (c.endsWith("_diem_pct")) return `<td class="num">${esc(fmtPct(d[c], true, " đpt"))}</td>`;
              if (c.endsWith("_pct") || c.includes("pct")) return `<td class="num">${esc(fmtPct(d[c]))}</td>`;
              if (c.endsWith("_lan")) return `<td class="num">${esc(fmtPct(d[c], false, " lần"))}</td>`;
              return `<td>${esc(d[c])}</td>`;
            }).join("")}
            ${hasCodeCol ? `<td style="text-align:right;">${d.ma ? `<button type="button" class="btn-secondary" data-view-src="${esc(d.ma)}">Xem số gốc</button>` : "—"}</td>` : ""}
          </tr>
        `)
        .join("");
    }

    tableContainer.className = "table-wrap";
    tableContainer.innerHTML = `<table class="data-table"><thead>${headers}</thead><tbody>${rowsHtml}</tbody></table>`;

    pandasBox.style.display = "block";
    pandasStepsPre.textContent = JSON.stringify(ketQua.buoc_tinh || [], null, 2);

    // Tự mở nguồn dòng đầu tiên để người dùng thấy ngay số gốc
    if (bang[0]?.ma) {
      renderSourcePanel(bang[0].ma);
    }
  }

  async function submitQuestion(cauHoi) {
    askBtn.disabled = true;
    askBtn.textContent = "Đang tính...";
    try {
      const res = await fetch("/api/hoi", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Session-Id": SESSION_ID },
        body: JSON.stringify({
          cau_hoi: cauHoi,
          ma_dang_chon: Array.from(state.selectedCodes),
          ban_du_lieu: versionSelect.value,
          bat_dau_lai: state.resetNextTurn,
          che_do: modeSelect ? modeSelect.value : "hybrid",
        }),
      });
      let data = {};
      try {
        data = await res.json();
      } catch (_) {
        data = {};
      }
      if (!res.ok) {
        showAlert("error", data.loi || `Máy chủ trả lỗi HTTP ${res.status} khi xử lý câu hỏi.`);
        return;
      }
      state.resetNextTurn = false;
      renderResult(data);
    } catch (err) {
      showAlert("error", `Không kết nối được máy chủ cục bộ: ${err?.message || err}`);
    } finally {
      askBtn.disabled = false;
      askBtn.textContent = "Gửi câu hỏi";
    }
  }

  // Events
  versionSelect.addEventListener("change", () => {
    loadInit(versionSelect.value);
  });

  watchlistRow.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-code]");
    if (!btn) return;
    const code = btn.dataset.code;
    if (state.selectedCodes.has(code)) state.selectedCodes.delete(code);
    else state.selectedCodes.add(code);
    renderWatchlist();
  });

  selectAllBtn.addEventListener("click", () => {
    const all = (state.initData?.cac_ma || []).map((m) => m.ma);
    if (state.selectedCodes.size === all.length) state.selectedCodes.clear();
    else state.selectedCodes = new Set(all);
    renderWatchlist();
  });

  resetTurnBtn.addEventListener("click", async () => {
    await fetch("/api/bat-dau-lai", { method: "POST", headers: { "X-Session-Id": SESSION_ID } });
    state.resetNextTurn = true;
    state.currentTurn = null;
    updateContextBadge(false);
    resetOutputView();
    questionInput.focus();
  });

  suggestRow.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-q]");
    if (!chip) return;
    questionInput.value = chip.dataset.q;
    submitQuestion(chip.dataset.q);
  });

  queryForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitQuestion(questionInput.value);
  });

  tableContainer.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-view-src]");
    if (btn) renderSourcePanel(btn.dataset.viewSrc);
  });

  exportBtn.addEventListener("click", () => {
    if (!state.currentTurn?.luot_id) return;
    window.location.href = `/api/xuat-phieu?luot_id=${encodeURIComponent(state.currentTurn.luot_id)}&session_id=${encodeURIComponent(SESSION_ID)}`;
  });

  loadInit();
})();
