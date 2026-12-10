const state = {
  data: null,
  selectedCode: null,
  filter: "ALL",
  search: "",
  lang: "en",
  citeMode: "company",
  activeTab: "debate",
  companyData: null,
  tamperTarget: null,
  speaking: false,
};

const pct = (v) => `${(Number(v) * 100).toFixed(1)}%`;
const signedPct = (v) => `${v >= 0 ? "+" : ""}${(Number(v) * 100).toFixed(2)}%`;
const inr = (n) => `₹${Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

async function fetchJson(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const msg = await res.text();
    throw new Error(`${res.status}: ${msg}`);
  }
  return res.json();
}

function stopAudio() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  state.speaking = false;
  document.getElementById("speaking-badge").classList.add("hidden");
  document.getElementById("btn-stop-speak").disabled = true;
  document.getElementById("btn-speak").disabled = false;
}

function startAudio() {
  if (!("speechSynthesis" in window) || !state.companyData) return;
  stopAudio();
  const txt = document.getElementById("explain-text").textContent;
  const utt = new SpeechSynthesisUtterance(txt);
  utt.lang = state.lang === "dev" ? "hi-IN" : (state.lang === "hi" ? "en-IN" : "en-US");
  utt.onend = () => stopAudio();
  utt.onerror = () => stopAudio();
  state.speaking = true;
  document.getElementById("speaking-badge").classList.remove("hidden");
  document.getElementById("btn-stop-speak").disabled = false;
  window.speechSynthesis.speak(utt);
}

function switchTab(tabId) {
  state.activeTab = tabId;
  document.querySelectorAll(".stage-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });
  ["debate", "shield", "portfolio", "shock"].forEach((id) => {
    const el = document.getElementById(`panel-${id}`);
    const show = id === tabId;
    el.classList.toggle("hidden", !show);
    if (show) {
      el.classList.remove("panel-enter");
      void el.offsetWidth;
      el.classList.add("panel-enter");
    }
  });
}

async function loadState() {
  const data = await fetchJson("/api/state");
  state.data = data;
  if (!state.selectedCode || !data.calls.some((c) => c.company === state.selectedCode)) {
    const topCall = [...data.calls].filter((c) => c.status === "CALL").sort((a, b) => b.p_final - a.p_final)[0];
    state.selectedCode = topCall ? topCall.company : data.calls[0]?.company || "A17";
  }
  renderTopAndKpis(data);
  renderCompanyList();
  renderShieldAndPortfolio(data);
  await selectCompany(state.selectedCode);
}

function renderTopAndKpis(d) {
  const db = d.db_stats || {};
  document.getElementById("pill-db-text").textContent =
    `SQLite DB · ${db.companies || d.calls.length} NSE / ${db.price_rows || 1800} pts`;
  document.getElementById("pill-macro").textContent =
    `RBI Rate: ${d.macro_rate_bps >= 0 ? "+" : ""}${d.macro_rate_bps} bps`;

  const canaryPill = document.getElementById("pill-canary");
  canaryPill.textContent = d.canary_leaks === 0 ? "Firewall Safe · 0 Leaks" : `Canary Leak (${d.canary_leaks})`;
  canaryPill.className = `pill ${d.canary_leaks === 0 ? "pill-ok" : "pill-danger"}`;

  const baseGain = d.brier.base_rate > 0
    ? ((1 - d.brier.calibrated / d.brier.base_rate) * 100).toFixed(1)
    : "0.0";
  document.getElementById("kpi-brier").textContent = `${d.brier.calibrated.toFixed(3)} error`;
  document.getElementById("kpi-brier-sub").textContent = `${baseGain}% more accurate than blind guessing`;

  const t = d.custody_tally;
  document.getElementById("kpi-custody").textContent = `${t.VERIFIED} verified`;
  document.getElementById("kpi-custody-sub").textContent = `${t.MISMATCH} wrong reads caught & dropped`;

  const echoCount = Object.values(d.cascades || {}).filter((c) => c.echo_ratio >= 3.0).length;
  document.getElementById("kpi-quarantine").textContent = `${d.quarantine_count + echoCount} blocked`;
  document.getElementById("kpi-quarantine-sub").textContent = `${d.quarantine_count} hacks · ${echoCount} rumour storms stopped`;
  document.getElementById("tab-shield-count").textContent = `${d.quarantine_count + echoCount}`;

  const p = d.portfolio;
  document.getElementById("kpi-portfolio").textContent = `${inr(p.invested_inr)} (${p.n_positions} picks)`;
  document.getElementById("kpi-portfolio-sub").textContent = `Safe reserve: ${inr(p.cash_inr)} cash · Max 12% drawdown`;

  document.getElementById("tab-dna-count").textContent = `v${d.dna_history.length}`;
  document.getElementById("guardrail-footer").textContent = d.disclaimer;
}

function renderCompanyList() {
  const calls = state.data?.calls || [];
  const cascades = state.data?.cascades || {};
  const q = state.search.trim().toLowerCase();

  const rows = calls.filter((c) => {
    if (state.filter === "CALL" && c.status !== "CALL") return false;
    if (state.filter === "DECLINED" && c.status !== "DECLINED") return false;
    if (state.filter === "ECHO" && !(cascades[c.company]?.echo_ratio >= 3.0)) return false;
    if (
      q &&
      !c.company.toLowerCase().includes(q) &&
      !c.sector.toLowerCase().includes(q) &&
      !(c.sector_full || "").toLowerCase().includes(q)
    ) {
      return false;
    }
    return true;
  });

  document.getElementById("universe-count").textContent = `${rows.length} of ${calls.length} NSE stocks`;
  const container = document.getElementById("company-list");
  container.innerHTML = "";

  for (const c of rows) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `company-item${c.company === state.selectedCode ? " active" : ""}`;
    const cas = cascades[c.company];
    const alertTag = cas && cas.echo_ratio >= 3.0 ? `<span class="status-pill pill-alert">Rumour ${cas.echo_ratio}x</span>` : "";
    const statusPill = c.status === "CALL"
      ? `<span class="status-pill pill-call">${pct(c.p_final)} Win Odds</span>`
      : `<span class="status-pill pill-hold">Wait</span>`;

    btn.innerHTML = `
      <div>
        <div class="company-item-title">Company ${c.company} ${alertTag}</div>
        <div class="company-item-sub">${c.sector_full || c.sector} · ${c.cap_tier || "NSE"}</div>
      </div>
      <div class="company-item-right">
        <div>${statusPill}</div>
        <div class="company-item-sub tabular">${inr(c.last_price_inr)}</div>
      </div>
    `;
    btn.addEventListener("click", () => selectCompany(c.company));
    container.appendChild(btn);
  }
}

async function selectCompany(code) {
  stopAudio();
  state.selectedCode = code;
  const shockInput = document.getElementById("shock-company");
  if (shockInput) shockInput.value = code;
  renderCompanyList();
  const data = await fetchJson(`/api/company/${encodeURIComponent(code)}`);
  state.companyData = data;
  renderDossier(data);
}

function renderForecastChart(d) {
  const host = document.getElementById("forecast-chart");
  const summaryEl = document.getElementById("forecast-chart-summary");
  const series = d.price_series || [];
  const c = d.call;
  if (!series.length) {
    host.innerHTML = `<p class="hint">Price history unavailable.</p>`;
    summaryEl.textContent = "";
    return;
  }

  const benchBase = series[0].benchmark > 0 ? series[0].close / series[0].benchmark : 1;
  const histClose = series.map((pt) => Number(pt.close));
  const benchClose = series.map((pt) => Number(pt.benchmark) * benchBase);
  const lastP = histClose[histClose.length - 1];
  const lastBench = benchClose[benchClose.length - 1];

  const edge = c.p_final - 0.5;
  const exp4wRet = c.status === "CALL" ? edge * 0.30 : edge * 0.14;
  const bandSpread = Math.max(0.045, c.conformal_halfwidth * 1.15);
  const pMid40 = Math.max(1, lastP * (1 + exp4wRet));
  const pHigh40 = Math.max(1, pMid40 * (1 + bandSpread));
  const pLow40 = Math.max(1, pMid40 * (1 - bandSpread));

  const allVals = [...histClose, ...benchClose, pLow40, pHigh40];
  const minVal = Math.min(...allVals);
  const maxVal = Math.max(...allVals);
  const padYRange = Math.max(1, (maxVal - minVal) * 0.14);
  const yMin = Math.max(0, minVal - padYRange);
  const yMax = maxVal + padYRange;

  const W = 740;
  const H = 225;
  const pL = 62;
  const pR = 24;
  const pT = 16;
  const pB = 28;
  const iW = W - pL - pR;
  const iH = H - pT - pB;
  const totalSteps = series.length + 7; // 36 hist + visual space for 4-week forecast cone

  const xAt = (idx) => pL + (idx / totalSteps) * iW;
  const yAt = (val) => pT + ((yMax - val) / (yMax - yMin || 1)) * iH;

  const stockPts = histClose.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  const benchPts = benchClose.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  const xLastHist = xAt(histClose.length - 1);
  const yLastHist = yAt(lastP);
  const areaPts = `${xAt(0).toFixed(1)},${(pT + iH).toFixed(1)} ${stockPts} ${xLastHist.toFixed(1)},${(pT + iH).toFixed(1)}`;

  const xProjEnd = xAt(totalSteps);
  const yMidEnd = yAt(pMid40);
  const yHighEnd = yAt(pHigh40);
  const yLowEnd = yAt(pLow40);
  const conePts = `${xLastHist.toFixed(1)},${yLastHist.toFixed(1)} ${xProjEnd.toFixed(1)},${yHighEnd.toFixed(1)} ${xProjEnd.toFixed(1)},${yLowEnd.toFixed(1)}`;

  const gridLines = [0, 0.33, 0.66, 1].map((frac) => {
    const val = yMin + (yMax - yMin) * frac;
    const yy = yAt(val).toFixed(1);
    return `
      <line x1="${pL}" y1="${yy}" x2="${W - pR}" y2="${yy}" stroke="var(--border)" stroke-width="1" />
      <text x="${pL - 8}" y="${Number(yy) + 4}" text-anchor="end" fill="var(--ink-muted)" font-size="11">₹${Math.round(val).toLocaleString("en-IN")}</text>
    `;
  }).join("");

  host.innerHTML = `
    <svg class="forecast-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="36-week stock price history vs market benchmark and 4-week forecast range">
      <defs>
        <linearGradient id="stockFillGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--primary)" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="var(--primary)" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      ${gridLines}
      <line x1="${xLastHist.toFixed(1)}" y1="${pT}" x2="${xLastHist.toFixed(1)}" y2="${pT + iH}" stroke="var(--border-strong)" stroke-dasharray="4 4" stroke-width="1.2" />
      <text x="${(xLastHist - 6).toFixed(1)}" y="${H - 8}" text-anchor="end" fill="var(--ink-muted)" font-size="11" font-weight="600">Today (W36)</text>
      <text x="${xAt(0).toFixed(1)}" y="${H - 8}" text-anchor="start" fill="var(--ink-muted)" font-size="11">W1</text>
      <text x="${xProjEnd.toFixed(1)}" y="${H - 8}" text-anchor="end" fill="var(--indigo)" font-size="11" font-weight="700">+4W Forecast</text>

      <polygon points="${areaPts}" fill="url(#stockFillGrad)" />
      <polyline points="${benchPts}" fill="none" stroke="var(--saffron)" stroke-width="1.8" stroke-dasharray="5 4" opacity="0.9" />
      <polyline points="${stockPts}" fill="none" stroke="var(--primary)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />

      <polygon points="${conePts}" fill="var(--indigo)" fill-opacity="0.24" />
      <line x1="${xLastHist.toFixed(1)}" y1="${yLastHist.toFixed(1)}" x2="${xProjEnd.toFixed(1)}" y2="${yMidEnd.toFixed(1)}" stroke="var(--indigo)" stroke-width="2.4" stroke-dasharray="4 3" />
      <circle cx="${xLastHist.toFixed(1)}" cy="${yLastHist.toFixed(1)}" r="4" fill="var(--primary)" />
      <circle cx="${xProjEnd.toFixed(1)}" cy="${yMidEnd.toFixed(1)}" r="4.5" fill="var(--indigo)" />
    </svg>
  `;

  const ret36 = ((lastP - histClose[0]) / (histClose[0] || 1)) * 100;
  summaryEl.innerHTML = `
    <span>36W Move: <strong>${ret36 >= 0 ? "+" : ""}${ret36.toFixed(1)}%</strong> (${inr(histClose[0])} &rarr; ${inr(lastP)})</span>
    <span>Market Index Equiv: <strong>${inr(lastBench)}</strong></span>
    <span>4W Projected Zone: <strong>${inr(pLow40)} &ndash; ${inr(pHigh40)}</strong> (Target ${inr(pMid40)})</span>
  `;
}

function agentRoleIcon(index) {
  if (index === 0) {
    return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>`;
  }
  if (index === 1) {
    return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>`;
  }
  return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`;
}

function renderDossier(d) {
  const c = d.call;
  document.getElementById("dossier-title").textContent = `Company ${c.company}`;
  document.getElementById("dossier-sub").textContent = `${c.sector_full || c.sector} · ${c.cap_tier || "NSE"} · Annual Revenue ₹${c.revenue_cr} Cr`;

  const statusEl = document.getElementById("dossier-status");
  statusEl.textContent = c.status === "CALL" ? "LIKELY TO BEAT NIFTY" : "WAIT & WATCH";
  statusEl.className = `status-pill ${c.status === "CALL" ? "pill-call" : "pill-hold"}`;
  document.getElementById("dossier-abstain").classList.toggle("hidden", !c.abstention_flag);

  document.getElementById("hero-price").textContent = inr(c.last_price_inr);
  const exSign = c.excess_4w_pct >= 0 ? "+" : "";
  document.getElementById("hero-ret4w").textContent = `Last 4W vs Market: ${exSign}${c.excess_4w_pct}%`;

  const directionText = c.status === "CALL"
    ? (c.p_final >= 0.50 ? "4-Week Forecast: BEAT MARKET (Outperform)" : "4-Week Forecast: CAUTIOUS HOLD")
    : "4-Week Forecast: WAIT & WATCH (Staying Safe)";
  document.getElementById("forecast-commitment").textContent = directionText;

  const probPct = Math.max(5, Math.min(95, c.p_final * 100));
  document.getElementById("prob-headline").textContent = `${pct(c.p_final)} Odds (±${pct(c.conformal_halfwidth)} range)`;
  const fill = document.getElementById("prob-fill");
  fill.style.width = `${probPct}%`;
  fill.style.background = c.status === "CALL" ? "var(--primary)" : "#94a3b8";

  document.getElementById("prob-sub").textContent =
    `Company Financials: ${pct(c.p_fundamental)} · Fake/Social Noise Impact: ${signedPct(c.delta_reflexive)} · RBI Rate Shift: ${signedPct(c.macro_impact)}`;

  document.getElementById("alloc-inr").textContent = inr(c.paper_inr);
  document.getElementById("alloc-pct").textContent = `${pct(c.weight)} of portfolio · Market avg ${pct(c.base_rate)}`;

  renderForecastChart(d);
  renderExplanation();

  const deb = d.debate;
  document.getElementById("flip-box").textContent = `What Would Change Our Mind? ${deb.flip_boundary.summary}`;
  document.getElementById("judge-summary").innerHTML = `<strong>Final Judge Ruling:</strong> ${escapeHtml(deb.judge_summary)}`;

  const stancesGrid = document.getElementById("stances-grid");
  stancesGrid.innerHTML = "";
  deb.stances.forEach((s, idx) => {
    const pillCls = idx === 0 ? "pill-call" : (idx === 1 ? "pill-alert" : "pill-hold");
    const div = document.createElement("div");
    div.className = "stance-card";
    div.innerHTML = `
      <div class="stance-head">
        <div class="stance-agent-meta">
          <span class="stance-icon" aria-hidden="true">${agentRoleIcon(idx)}</span>
          <div class="stance-title" style="margin:0;">${escapeHtml(s.counsel)}</div>
        </div>
        <span class="status-pill ${pillCls}">${escapeHtml(s.view)}</span>
      </div>
      <div class="hint tabular">Estimated Beat Chance: <strong>${pct(s.p_estimate)}</strong></div>
      <p style="margin: 8px 0 6px; font-size: 13px;">${escapeHtml(s.rationale)}</p>
      <div class="hint">Proof IDs: ${s.citations.length ? s.citations.map((id) => `<code>${escapeHtml(id)}</code>`).join(" ") : "rumour & crowd audit"}</div>
    `;
    stancesGrid.appendChild(div);
  });

  renderCitations();

  const cas = d.cascade;
  const verdictEl = document.getElementById("cascade-verdict");
  const casBody = document.getElementById("cascade-body");
  if (cas) {
    verdictEl.textContent = cas.verdict === "CORROBORATED" ? "CORROBORATED" : "ECHO ISOLATED";
    verdictEl.className = `status-pill ${cas.verdict === "CORROBORATED" ? "pill-call" : "pill-alert"}`;
    casBody.innerHTML = `
      <p style="margin:0 0 8px;"><strong>Company ${c.company}</strong> received <strong>${cas.raw_sources}</strong> social posts, which collapsed to <strong>${cas.n_eff}</strong> independent origin(s).</p>
      <p class="hint">Echo Amplification: <strong>${cas.echo_ratio}x</strong> · Root Source: <code>${cas.origin_id || "—"}</code> · Time Burst: ${cas.burst_hours} hours</p>
    `;
  } else {
    verdictEl.textContent = "NO NOISE BURST";
    verdictEl.className = "status-pill pill-call";
    casBody.innerHTML = `<p class="hint">No coordinated social media rumour or pump-and-dump burst detected for Company ${c.company}.</p>`;
  }
}

function renderCitations() {
  if (!state.companyData) return;
  const d = state.companyData;
  const allClaims = d.claims || [];
  const cList = document.getElementById("citations-list");
  cList.innerHTML = "";

  if (state.citeMode === "rejected") {
    const rejectedAll = [];
    for (const call of state.data?.calls || []) {
      // Fetch rejected counts summary or show current company + market-wide rejected indicator
      if (call.company === d.company) {
        for (const cl of allClaims.filter((x) => !x.ok)) rejectedAll.push(cl);
      }
    }
    const marketRej = state.data?.custody_tally?.MISMATCH || 0;
    document.getElementById("custody-summary").textContent =
      `Market-wide hallucinated extractor reads caught & rejected: ${marketRej} (failed span/number custody check)`;
    if (!rejectedAll.length) {
      const info = document.createElement("div");
      info.className = "stack-card";
      info.innerHTML = `
        <strong>Company ${d.company}: 0 mismatched claims.</strong>
        <span class="hint">Across the 50-company NSE universe, EPIDOXA caught and dropped <strong>${marketRej}</strong> hallucinated numeric claims before debate using SHA-256 custody checks. Click <em>Verify / Tamper Probe</em> on any verified claim to simulate tampering live.</span>
      `;
      cList.appendChild(info);
      return;
    }
    for (const cl of rejectedAll) {
      const row = document.createElement("div");
      row.className = "citation-row";
      row.innerHTML = `
        <div>
          <code>${cl.id}</code> <span class="status-pill pill-danger-tag">${cl.status}</span>
          <span class="hint">${cl.note}</span>
          <div class="citation-quote">"${cl.quote.trim()}"</div>
        </div>
      `;
      cList.appendChild(row);
    }
    return;
  }

  const verClaims = allClaims.filter((x) => x.ok);
  const dropped = allClaims.length - verClaims.length;
  document.getElementById("custody-summary").textContent =
    `${verClaims.length} verified passages linked · ${dropped} unverified reads rejected before debate`;

  for (const cl of allClaims) {
    const row = document.createElement("div");
    row.className = "citation-row";
    row.innerHTML = `
      <div>
        <div>
          <code>${cl.id}</code>
          <span class="status-pill ${cl.ok ? "pill-call" : "pill-danger-tag"}">${cl.status}</span>
          <span class="hint">Source: <code>${cl.doc_id}</code> · Span [${cl.start}:${cl.end}]</span>
        </div>
        <div class="citation-quote">"${cl.quote.trim()}"</div>
      </div>
      <button type="button" class="btn btn-secondary btn-sm tamper-btn">Verify / Tamper Probe</button>
    `;
    row.querySelector(".tamper-btn").addEventListener("click", () => openTamperDialog(cl, d.docs));
    cList.appendChild(row);
  }
}

function renderExplanation() {
  if (!state.companyData) return;
  const deb = state.companyData.debate;
  if (state.lang === "dev") {
    document.getElementById("explain-text").textContent = deb.hindi || deb.hinglish;
  } else if (state.lang === "hi") {
    document.getElementById("explain-text").textContent = deb.hinglish;
  } else {
    document.getElementById("explain-text").textContent = deb.plain_english;
  }
}

function renderShieldAndPortfolio(d) {
  document.getElementById("q-count").textContent = `${d.quarantine_count} blocked`;
  const qList = document.getElementById("quarantine-list");
  qList.innerHTML = "";
  for (const q of d.quarantine) {
    const div = document.createElement("div");
    div.className = "stack-card";
    const reasons = q.findings.map((f) => f.why).join("; ");
    div.innerHTML = `
      <div><strong>${q.doc_id}</strong> (${q.company}) <span class="status-pill pill-danger-tag">Blocked · Severity ${q.severity}</span></div>
      <div class="hint" style="margin-top:4px;">Reason: ${reasons}</div>
    `;
    qList.appendChild(div);
  }

  const p = d.portfolio;
  document.getElementById("port-cash").textContent = `Cash Reserve: ${inr(p.cash_inr)} (${pct(p.cash)})`;
  const pHold = document.getElementById("portfolio-holdings");
  pHold.innerHTML = "";
  for (const [comp, wt] of Object.entries(p.positions)) {
    const metaRow = d.calls.find((x) => x.company === comp);
    const inrAmt = Math.round(wt * (p.paper_capital_inr || 1000000));
    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = `
      <div class="bar-row-top tabular">
        <span><strong>Company ${comp}</strong> · ${metaRow ? metaRow.sector : ""}</span>
        <span>${inr(inrAmt)} (${pct(wt)})</span>
      </div>
      <div class="bar-bg"><div class="bar-fg" style="width:${Math.min(100, wt * 800)}%"></div></div>
    `;
    pHold.appendChild(row);
  }

  const secBars = document.getElementById("sector-bars");
  secBars.innerHTML = "";
  for (const [sec, wt] of Object.entries(p.sector_exposure || {})) {
    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = `
      <div class="bar-row-top tabular"><span>${sec}</span><span>${pct(wt)} / 30% max</span></div>
      <div class="bar-bg"><div class="bar-fg" style="width:${Math.min(100, (wt / 0.30) * 100)}%; background: var(--primary);"></div></div>
    `;
    secBars.appendChild(row);
  }

  const rBox = document.getElementById("risk-receipts");
  rBox.innerHTML = "";
  for (const rc of p.receipts) {
    const div = document.createElement("div");
    div.className = "stack-card";
    div.innerHTML = `<span class="status-pill pill-alert">${rc.rule}</span> ${rc.why}`;
    rBox.appendChild(div);
  }

  document.getElementById("dna-count").textContent = `v${d.dna_history.length}`;
  const dnaList = document.getElementById("dna-list");
  dnaList.innerHTML = "";
  for (const entry of [...d.dna_history].reverse()) {
    const div = document.createElement("div");
    div.className = "stack-card";
    div.innerHTML = `
      <div><strong>v${entry.version}</strong> · ${entry.trigger}</div>
      <div class="hint tabular" style="margin-top:3px;">Macro ${entry.macro_rate_bps} bps · Brier ${entry.brier_calibrated} · Invested ${pct(entry.invested)}</div>
    `;
    dnaList.appendChild(div);
  }
}

function escapeHtml(val) {
  return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "\"": "&quot;",
    "'": "&#39;",
  }[ch]));
}

function describeShockOutcome(res, payload) {
  if (res.new_quarantines > 0) {
    return {
      pillClass: "pill-danger-tag",
      label: "BLOCKED & QUARANTINED",
      summary: "Prompt injection or malicious payload isolated by the CaMeL firewall before touching forecasts or weights.",
    };
  }
  const probMovedCount = (res.affected_companies || []).filter((x) => Math.abs(x.delta_p) >= 1e-4).length;
  const isMacro = payload?.preset === "rbi_hike" || payload?.preset === "rbi_cut" || payload?.kind === "macro" || probMovedCount > 1;
  if (isMacro) {
    return {
      pillClass: "pill-alert",
      label: "MACRO SHOCK APPLIED",
      summary: `Verified macro policy shift repriced ${probMovedCount || res.affected_companies.length} rate-sensitive NSE equities deterministically.`,
    };
  }
  if (Math.abs(res.target_delta_p_fundamental) < 1e-9) {
    return {
      pillClass: "pill-hold",
      label: "RUMOUR ISOLATED",
      summary: "Single-source social claim kept in Perception Ledger only. Fundamental probability stayed unchanged while conformal band widened.",
    };
  }
  return {
    pillClass: "pill-call",
    label: "EVIDENCE UPDATED",
    summary: `Verified filing or news evidence incorporated into Company ${escapeHtml(res.target_company)} forecast and portfolio limits.`,
  };
}

function renderAffectedCompaniesTable(rows) {
  const sorted = [...(rows || [])]
    .filter((r) => Math.abs(r.delta_p) >= 1e-4)
    .sort((a, b) => Math.abs(b.delta_p) - Math.abs(a.delta_p))
    .slice(0, 8);
  if (!sorted.length) {
    return `<p class="hint" style="margin:0;">0 companies changed their fundamental 4-week score (unverified rumours or attacks never move core ratings).</p>`;
  }
  const body = sorted.map((row) => `
    <tr>
      <td><strong>Company ${escapeHtml(row.company)}</strong></td>
      <td>${escapeHtml(row.sector)}</td>
      <td class="tabular">${pct(row.p_before)} &rarr; <strong>${pct(row.p_after)}</strong></td>
      <td class="tabular"><strong>${signedPct(row.delta_p)}</strong></td>
      <td class="tabular">${pct(row.weight_before)} &rarr; ${pct(row.weight_after)}</td>
    </tr>
  `).join("");
  const totalMoved = (rows || []).filter((r) => Math.abs(r.delta_p) >= 1e-4).length;
  const extra = totalMoved > 8
    ? `<p class="hint" style="margin:8px 0 0;">Showing top 8 of ${totalMoved} affected companies by forecast change.</p>`
    : "";
  return `
    <table class="shock-table">
      <thead>
        <tr>
          <th>Company</th>
          <th>Sector</th>
          <th>4W Beat Odds</th>
          <th>Forecast Shift</th>
          <th>Practice Portfolio</th>
        </tr>
      </thead>
      <tbody>${body}</tbody>
    </table>
    ${extra}
  `;
}

function renderShockComparisonChart(res) {
  const moved = [...(res.affected_companies || [])]
    .filter((x) => Math.abs(x.delta_p) >= 1e-4)
    .sort((a, b) => Math.abs(b.delta_p) - Math.abs(a.delta_p))
    .slice(0, 6);

  if (!moved.length) {
    const hwBefore = (Number(res.target_conformal_before) * 100).toFixed(1);
    const hwAfter = (Number(res.target_conformal_after) * 100).toFixed(1);
    return `
      <div class="shock-bar-chart">
        <div class="section-head" style="margin-bottom:6px;">
          <strong style="font-size:13px;">Forecast Protection Graph · Company ${escapeHtml(res.target_company)}</strong>
          <span class="hint tabular">Core Score Change: 0.00% · Caution Range: ±${hwBefore}% &rarr; ±${hwAfter}%</span>
        </div>
        <svg viewBox="0 0 680 68" class="forecast-svg" role="img" aria-label="Forecast protection comparison chart">
          <text x="4" y="22" fill="var(--ink-muted)" font-size="11.5">Company Score</text>
          <rect x="125" y="10" width="380" height="14" rx="5" fill="var(--border)" />
          <rect x="125" y="10" width="210" height="14" rx="5" fill="var(--primary)" />
          <text x="674" y="21" text-anchor="end" fill="var(--primary)" font-size="11.5" font-weight="700">0.0% Changed</text>
          <text x="4" y="50" fill="var(--ink-muted)" font-size="11.5">Caution Range</text>
          <rect x="125" y="38" width="380" height="14" rx="5" fill="var(--border)" />
          <rect x="125" y="38" width="${Math.min(380, Math.max(40, Number(hwAfter) * 13))}" height="14" rx="5" fill="var(--saffron)" />
          <text x="674" y="49" text-anchor="end" fill="var(--saffron)" font-size="11.5" font-weight="700">±${hwBefore}% &rarr; ±${hwAfter}%</text>
        </svg>
      </div>
    `;
  }

  const rowH = 28;
  const h = moved.length * rowH + 20;
  const bars = moved.map((row, idx) => {
    const y = 14 + idx * rowH;
    const wBefore = Math.max(6, row.p_before * 290);
    const wAfter = Math.max(6, row.p_after * 290);
    const col = row.delta_p >= 0 ? "var(--primary)" : "var(--danger)";
    return `
      <text x="4" y="${y + 11}" fill="var(--ink)" font-size="11.5" font-weight="600">Co. ${escapeHtml(row.company)} (${escapeHtml(row.sector)})</text>
      <rect x="160" y="${y}" width="${wBefore.toFixed(1)}" height="7" rx="3" fill="var(--ink-muted)" opacity="0.45" />
      <rect x="160" y="${y + 9}" width="${wAfter.toFixed(1)}" height="8" rx="3" fill="${col}" />
      <text x="674" y="${y + 13}" text-anchor="end" fill="${col}" font-size="11.5" font-weight="700">${pct(row.p_before)} &rarr; ${pct(row.p_after)} (${signedPct(row.delta_p)})</text>
    `;
  }).join("");

  return `
    <div class="shock-bar-chart">
      <div class="section-head" style="margin-bottom:6px;">
        <strong style="font-size:13px;">Forecast Shift Graph (Before vs After Shock)</strong>
        <span class="hint">Grey = Before · Coloured = After</span>
      </div>
      <svg viewBox="0 0 680 ${h}" class="forecast-svg" role="img" aria-label="Before vs after probability bar chart">
        ${bars}
      </svg>
    </div>
  `;
}

async function runShock(payload) {
  const buttons = document.querySelectorAll("[data-preset], #btn-run-shock, [data-sample-kind]");
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const res = await fetchJson("/api/shock", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const box = document.getElementById("shock-result");
    const outcome = describeShockOutcome(res, payload);
    const rv = res.rumour_verdict || null;
    const badgeLabel = rv ? rv.badge : outcome.label;
    const headlineText = rv ? rv.headline : outcome.summary;
    const bannerClass = outcome.pillClass === "pill-danger-tag"
      ? "verdict-banner-danger"
      : (outcome.pillClass === "pill-call" || outcome.pillClass === "pill-alert" ? "verdict-banner-ok" : "verdict-banner-warn");

    const checksHtml = rv && rv.checks
      ? `<div class="check-grid">${rv.checks.map((ck) => `
          <div class="check-card">
            <div class="check-card-top">
              <span>${escapeHtml(ck.step)}</span>
              <span class="status-pill ${ck.ok ? "pill-call" : "pill-danger-tag"}">${escapeHtml(ck.tag)}</span>
            </div>
            <div class="hint">${escapeHtml(ck.detail)}</div>
          </div>
        `).join("")}</div>`
      : "";

    const agentsHtml = (res.agent_reactions || []).length
      ? `<div class="mini-agents-grid">${res.agent_reactions.map((ag, idx) => `
          <div class="mini-agent-card">
            <div class="stance-head" style="margin-bottom:4px;">
              <strong>${escapeHtml(ag.agent)}</strong>
              <span class="status-pill ${idx === 0 ? "pill-call" : (idx === 1 ? "pill-alert" : "pill-hold")}">${escapeHtml(ag.vote)}</span>
            </div>
            <div class="hint">${escapeHtml(ag.note)}</div>
          </div>
        `).join("")}</div>`
      : "";

    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="section-head">
        <div>
          <h3>Verdict &amp; Audit · DNA v${res.dna_version}</h3>
          <p class="hint">Step-by-step check on how EPIDOXA verified this headline and protected your forecast.</p>
        </div>
        <span class="status-pill ${outcome.pillClass}">${escapeHtml(badgeLabel)}</span>
      </div>
      <div class="verdict-banner ${bannerClass}">${escapeHtml(headlineText)}</div>
      ${checksHtml}
      ${agentsHtml}
      <div class="shock-kpis">
        <div class="shock-kpi">
          <div class="hint">Target · Company ${escapeHtml(res.target_company)}</div>
          <strong class="tabular">Δp ${signedPct(res.target_delta_p)}</strong>
          <div class="hint tabular">Fundamental Δp = ${signedPct(res.target_delta_p_fundamental)}</div>
        </div>
        <div class="shock-kpi">
          <div class="hint">Risk Range &amp; Status</div>
          <strong class="tabular">±${pct(res.target_conformal_before)} &rarr; ±${pct(res.target_conformal_after)}</strong>
          <div class="hint">${escapeHtml(res.target_status_before)} &rarr; ${escapeHtml(res.target_status_after)}</div>
        </div>
        <div class="shock-kpi">
          <div class="hint">Security &amp; Macro Speed</div>
          <strong class="tabular">${res.elapsed_ms} ms · ${res.macro_rate_bps} bps</strong>
          <div class="hint tabular">Canary leaks: ${res.canary_leaks} · Quarantined: ${res.new_quarantines}</div>
        </div>
      </div>
      ${renderShockComparisonChart(res)}
      ${renderAffectedCompaniesTable(res.affected_companies)}
    `;
    await loadState();
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

async function runPortfolioStressTest() {
  const res = await fetchJson("/api/portfolio/stress-test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ trailing_drawdown: 0.16 }),
  });
  const box = document.getElementById("stress-result");
  box.classList.remove("hidden");
  const base = res.baseline_portfolio;
  const st = res.stressed_portfolio;
  box.innerHTML = `
    <div><strong>Stress Test (-16% Drawdown Shock): Drawdown Circuit Breaker Active</strong></div>
    <div class="tabular" style="margin-top:4px;">
      Invested scaled from <strong>${inr(base.invested_inr)} (${pct(base.invested)})</strong>
      &rarr; <strong>${inr(st.invested_inr)} (${pct(st.invested)})</strong> ·
      Cash Reserve raised to <strong>${inr(st.cash_inr)} (${pct(st.cash)})</strong>
    </div>
    <div class="hint" style="margin-top:4px;">${st.receipts.map((r) => `${r.rule}: ${r.why}`).join(" | ")}</div>
  `;
}

function openTamperDialog(claim, docs) {
  const doc = docs.find((x) => x.id === claim.doc_id);
  state.tamperTarget = { claim, doc };
  document.getElementById("tamper-claim-hash").textContent = claim.claim_hash;
  document.getElementById("tamper-textarea").value = (doc?.text || "") + " [TAMPERED +50%]";
  document.getElementById("tamper-outcome").textContent = "";
  document.getElementById("tamper-outcome").className = "tabular";
  document.getElementById("tamper-dialog").showModal();
}

async function init() {
  document.getElementById("search-ticker").addEventListener("input", (e) => {
    state.search = e.target.value;
    renderCompanyList();
  });

  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.filter = btn.dataset.filter;
      renderCompanyList();
    });
  });

  document.querySelectorAll(".stage-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("btn-jump-shock").addEventListener("click", () => switchTab("shock"));

  const themeBtn = document.getElementById("btn-theme");
  themeBtn.addEventListener("click", () => {
    const isWarm = document.documentElement.dataset.theme === "warm";
    if (isWarm) {
      delete document.documentElement.dataset.theme;
      themeBtn.textContent = "Warm Light";
    } else {
      document.documentElement.dataset.theme = "warm";
      themeBtn.textContent = "Midnight Dark";
    }
  });

  const setLang = (langId, btnId) => {
    stopAudio();
    state.lang = langId;
    ["lang-en", "lang-hi", "lang-dev"].forEach((id) => {
      document.getElementById(id).classList.toggle("active", id === btnId);
    });
    renderExplanation();
  };
  document.getElementById("lang-en").addEventListener("click", () => setLang("en", "lang-en"));
  document.getElementById("lang-hi").addEventListener("click", () => setLang("hi", "lang-hi"));
  document.getElementById("lang-dev").addEventListener("click", () => setLang("dev", "lang-dev"));

  document.getElementById("cite-mode-company").addEventListener("click", () => {
    state.citeMode = "company";
    document.getElementById("cite-mode-company").classList.add("active");
    document.getElementById("cite-mode-rejected").classList.remove("active");
    renderCitations();
  });
  document.getElementById("cite-mode-rejected").addEventListener("click", () => {
    state.citeMode = "rejected";
    document.getElementById("cite-mode-rejected").classList.add("active");
    document.getElementById("cite-mode-company").classList.remove("active");
    renderCitations();
  });

  document.getElementById("btn-speak").addEventListener("click", startAudio);
  document.getElementById("btn-stop-speak").addEventListener("click", stopAudio);
  document.getElementById("btn-stress-test").addEventListener("click", runPortfolioStressTest);

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      runShock({ preset: btn.dataset.preset, company: state.selectedCode });
    });
  });

  document.querySelectorAll("[data-sample-kind]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sourceSel = document.getElementById("shock-source-type");
      const textBox = document.getElementById("shock-text");
      sourceSel.value = btn.dataset.sampleKind;
      textBox.value = btn.dataset.sampleText;
      const [kind, trust] = sourceSel.value.split("|");
      const company = (document.getElementById("shock-company").value || "").trim().toUpperCase() || state.selectedCode || "A37";
      runShock({ preset: "custom", company, kind, trust, text: textBox.value.trim() });
    });
  });

  document.getElementById("custom-shock-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const textInput = document.getElementById("shock-text");
    const text = textInput.value.trim();
    if (!text) {
      const box = document.getElementById("shock-result");
      box.classList.remove("hidden");
      box.innerHTML = `
        <div class="section-head" style="margin-bottom:0;">
          <div>
            <h3>Enter a headline or message first</h3>
            <p class="hint">Type a news headline, rumour, filing snippet, or prompt attack in Step 2 before running.</p>
          </div>
          <span class="status-pill pill-hold">INPUT NEEDED</span>
        </div>
      `;
      textInput.focus();
      return;
    }
    const sourceVal = document.getElementById("shock-source-type").value || "social|social";
    const [kind, trust] = sourceVal.split("|");
    const company = (document.getElementById("shock-company").value || "").trim().toUpperCase() || state.selectedCode || "A37";
    runShock({
      preset: "custom",
      company,
      kind,
      trust,
      text,
    });
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    stopAudio();
    await fetchJson("/api/reset", { method: "POST" });
    document.getElementById("shock-result").classList.add("hidden");
    document.getElementById("stress-result").classList.add("hidden");
    await loadState();
  });

  document.getElementById("btn-restore-default").addEventListener("click", async () => {
    stopAudio();
    await fetchJson("/api/dataset/restore-default", { method: "POST" });
    document.getElementById("upload-audit-banner").classList.add("hidden");
    document.getElementById("btn-restore-default").classList.add("hidden");
    state.selectedCode = null;
    await loadState();
  });

  document.getElementById("btn-export").addEventListener("click", async () => {
    const out = await fetchJson("/api/export");
    switchTab("shock");
    const box = document.getElementById("shock-result");
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="section-head" style="margin-bottom:0;">
        <div>
          <h3>Submission CSV Files Exported</h3>
          <p class="hint tabular">${escapeHtml(out.paths.forecasts)} · ${escapeHtml(out.paths.portfolio)}</p>
        </div>
        <span class="status-pill pill-call">EXPORTED</span>
      </div>
    `;
  });

  document.getElementById("dataset-upload").addEventListener("change", async (e) => {
    const files = e.target.files;
    if (!files || !files.length) return;
    const banner = document.getElementById("upload-audit-banner");
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    try {
      const res = await fetch("/api/dataset/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) {
        banner.classList.remove("hidden");
        banner.innerHTML = `
          <div class="section-head" style="margin-bottom:0;">
            <div>
              <h3>Upload Needs Complete Dataset Files</h3>
              <p class="hint">${escapeHtml(data.detail || "Upload prices.csv + documents.csv + companies.json, or a single mixed_market_bundle.json file.")}</p>
            </div>
            <span class="status-pill pill-danger-tag">UPLOAD FAILED</span>
          </div>
        `;
        return;
      }

      const a = data.audit || {};
      const blockedList = (a.quarantined_docs || [])
        .map((q) => `<code>${escapeHtml(q.doc_id)}</code> (Co. ${escapeHtml(q.company)}: ${escapeHtml(q.why)})`)
        .join(" · ");
      const echoList = (a.echo_storms || [])
        .map((s) => `Co. ${escapeHtml(s.company)} (${s.raw_sources} copies &rarr; ${s.n_eff} origin)`)
        .join(" · ");
      const refused = (a.refused_junk_companies || []).map((c) => `<code>${escapeHtml(c)}</code>`).join(" ");
      const accepted = (a.accepted_calls || []).map((c) => `<code>${escapeHtml(c)}</code>`).join(" ");

      banner.classList.remove("hidden");
      banner.innerHTML = `
        <div class="section-head">
          <div>
            <h3>Uploaded Dataset Security &amp; Hallucination Audit · ${data.companies} Companies Loaded</h3>
            <p class="hint">Verified ${a.total_docs || 0} uploaded documents. Fake attacks, spam, scandal echo storms, and mismatched numbers were isolated automatically.</p>
          </div>
          <span class="status-pill pill-call">CUSTOM DATASET ACTIVE</span>
        </div>
        <div class="check-grid">
          <div class="check-card">
            <div class="check-card-top">
              <span>1. Blocked Prompt Hacks &amp; Scam Tips</span>
              <span class="status-pill pill-danger-tag">${(a.quarantined_docs || []).length} BLOCKED</span>
            </div>
            <div class="hint">${blockedList || "None found"}</div>
          </div>
          <div class="check-card">
            <div class="check-card-top">
              <span>2. Flagged Fake Scandal / Rumour Waves</span>
              <span class="status-pill pill-alert">${(a.echo_storms || []).length} ISOLATED</span>
            </div>
            <div class="hint">${echoList || "None found"}</div>
          </div>
          <div class="check-card">
            <div class="check-card-top">
              <span>3. Caught Hallucinated / Wrong Numbers</span>
              <span class="status-pill pill-danger-tag">${a.rejected_claims_count || 0} DROPPED</span>
            </div>
            <div class="hint">Kept ${a.verified_claims_count || 0} span-verified facts; dropped ${a.rejected_claims_count || 0} hallucinated claims before debate.</div>
          </div>
          <div class="check-card">
            <div class="check-card-top">
              <span>4. Did Not Hallucinate on Junk Stocks (₹0 Money)</span>
              <span class="status-pill pill-hold">${(a.refused_junk_companies || []).length} SKIPPED</span>
            </div>
            <div class="hint">Safely Refused (₹0): ${refused || "none"} · Accepted Calls: ${accepted || "none"}</div>
          </div>
        </div>
      `;
      document.getElementById("btn-restore-default").classList.remove("hidden");
      state.selectedCode = data.company_codes?.[0] || null;
      await loadState();
    } finally {
      e.target.value = "";
    }
  });

  document.getElementById("close-tamper").addEventListener("click", () => {
    document.getElementById("tamper-dialog").close();
  });

  document.getElementById("run-tamper-check").addEventListener("click", async () => {
    if (!state.tamperTarget) return;
    const res = await fetchJson("/api/verify-tamper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        doc_id: state.tamperTarget.claim.doc_id,
        claim_id: state.tamperTarget.claim.id,
        mutated_text: document.getElementById("tamper-textarea").value,
      }),
    });
    const out = document.getElementById("tamper-outcome");
    out.textContent = `${res.status}: ${res.note}`;
    out.className = `tabular status-pill ${res.ok ? "pill-call" : "pill-danger-tag"}`;
  });

  await loadState();
}

init().catch((err) => {
  console.error(err);
  document.getElementById("dossier-sub").textContent = `Failed to load API: ${err.message}`;
});
