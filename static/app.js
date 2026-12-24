/* IRONMAN Belgium Knokke-Heist 2027 — Axel's Training Hub Frontend */

const STATE = {
  bootstrap: null,
  selectedWeek: 1,
  weekData: null,
  trends: null,
  trendMode: "plan", // plan | hist
  draggedWorkoutId: null,
  activeWorkoutForCoach: null,
  sundayBannerDismissed: false,
};

const DISC_META = {
  swim:     { label: "Zwem",         icon: "🏊", color: "#06B6D4" },
  bike:     { label: "Fiets",        icon: "🚴", color: "#F59E0B" },
  run:      { label: "Loop",         icon: "🏃", color: "#10B981" },
  strength: { label: "Benen & Core", icon: "🦵", color: "#A855F7" },
  upper:    { label: "Bovenlichaam", icon: "💪", color: "#EC4899" },
  rest:     { label: "Rust",         icon: "🛌", color: "#64748B" },
  race:     { label: "Race",         icon: "🏆", color: "#F43F5E" },
  other:    { label: "Overig",       icon: "⚡", color: "#94A3B8" },
};

function activityMeta(a) {
  if (a.discipline === "upper" || a.strength_type === "upper") {
    return { label: "Bovenlichaam", icon: "💪", color: "#EC4899" };
  }
  if (a.discipline === "strength") {
    if (a.strength_type === "legs_core") {
      return { label: "Benen & Core", icon: "🦵", color: "#A855F7" };
    }
    return { label: "Kracht", icon: "🏋️", color: "#94A3B8" };
  }
  return DISC_META[a.discipline] || DISC_META.other;
}

const DAY_NAMES = ["Ma", "Di", "Wo", "Do", "Vr", "Za", "Zo"];

const TAB_TITLES = {
  dashboard: "Dashboard",
  schedule: "Trainingsschema (37 Weken)",
  trends: "Trends & Data",
  rehab: "Knie & Rehab Protocol",
  simulator: "Knokke-Heist Simulator & Voeding",
  coach: "Vraag je Coach",
  settings: "Instellingen & Live Sync",
};

// ---------------------------------------------------------------------------
// API & Utilities
// ---------------------------------------------------------------------------
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function toast(msg, isErr = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.borderColor = isErr ? "#F43F5E" : "#06B6D4";
  el.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.add("hidden"), 3800);
}

function fmtTime(totalSec) {
  const s = Math.max(0, Math.round(totalSec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  return `${h}:${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function fmtMinSec(sec) {
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function fmtDateShort(iso) {
  const [, m, d] = iso.split("-");
  const months = ["", "jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
  return `${parseInt(d, 10)} ${months[parseInt(m, 10)]}`;
}

function localTodayIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function isSundayExportDue(storage) {
  if (!storage) return false;
  const isLocalSunday = new Date().getDay() === 0;
  return isLocalSunday && (storage.last_export_date || "") !== localTodayIso();
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function mdSimple(txt) {
  return esc(txt)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`(.+?)`/g, "<code style='background:#0A101D;padding:1px 5px;border-radius:4px;color:#67E8F9'>$1</code>");
}

// ---------------------------------------------------------------------------
// Initialisatie & Navigatie
// ---------------------------------------------------------------------------
async function init() {
  bindEvents();
  await loadBootstrap();
  await loadWeek(STATE.selectedWeek);
  renderSimulator();
  renderNutrition();
  seedWelcomeCoach();
}

async function loadBootstrap() {
  STATE.bootstrap = await api("/api/bootstrap");
  const b = STATE.bootstrap;
  if (!STATE._initializedWeek) {
    STATE.selectedWeek = b.current_week;
    STATE._initializedWeek = true;
  }

  // Topbar
  document.getElementById("topCountdown").textContent = `${b.days_to_race} dagen (${b.weeks_to_race} wk)`;
  const curWk = b.weeks.find((w) => w.week_num === b.current_week);
  if (curWk) {
    document.getElementById("topPhaseBadge").textContent = `Week ${curWk.week_num}/37 • ${curWk.phase}`;
  }

  // Readiness chip
  const rd = b.readiness;
  const chip = document.getElementById("topReadinessChip");
  const dotCls = rd.severity === "green" ? "dot-green" : rd.severity === "amber" ? "dot-amber" : "dot-red";
  chip.innerHTML = `<span class="dot ${dotCls}"></span><span>Readiness ${rd.score}/100</span>`;

  // Sync status
  const syncDot = document.getElementById("syncDot");
  const syncText = document.getElementById("syncText");
  if (b.settings.intervals_last_sync) {
    syncDot.className = "dot dot-green";
    syncText.textContent = `Gesynct: ${b.settings.intervals_last_sync}`;
  } else if (b.settings.has_intervals_key) {
    syncDot.className = "dot dot-amber";
    syncText.textContent = "Key klaar • klik Sync";
  } else {
    syncDot.className = "dot dot-amber";
    syncText.textContent = `ID ${b.settings.intervals_athlete_id} • voer API-key in`;
  }

  // Coach mode badge
  document.getElementById("coachModeBadge").textContent = b.settings.has_gemini_key
    ? "✨ Gemini Live Agent (vrije AI-bewerking + Undo)"
    : "⚡ Lokale Coach Agent (direct bewerken + Undo)";

  // Check-in date + laad workouts van deze week + eventuele al opgeslagen check-in
  const ciDateEl = document.getElementById("ciDate");
  if (!ciDateEl.value) ciDateEl.value = b.today;
  await loadCheckinContext(ciDateEl.value, false);

  renderDashboard();
  renderStorageAndBackupUI();
  renderRoadmap();
  renderRehab();
  renderSettings();
}

function renderStorageAndBackupUI() {
  const st = STATE.bootstrap?.storage;
  if (!st) return;

  const sundayDue = isSundayExportDue(st);
  const storageAlert = document.getElementById("storageAlertBanner");
  const sundayBanner = document.getElementById("sundayExportBanner");
  const sidebarHint = document.getElementById("sidebarSundayHint");

  if (storageAlert) {
    if (st.is_cloud && !st.db_dir_is_mount) {
      storageAlert.classList.remove("hidden");
      storageAlert.innerHTML = `
        <div style="flex:1;min-width:220px">
          <strong>⚠️ Let op: je Railway Volume (<code>/data</code>) lijkt nog niet gekoppeld!</strong><br/>
          Je database staat nu in tijdelijke opslag (${esc(st.db_path)}) en wordt bij elke app-update gewist. Koppel in Railway eerst een Volume met mount path <code>/data</code> aan <code>ironman-2027-hub</code>.
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn btn-danger btn-sm" onclick="downloadBackupJson()">💾 Export backup nu</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="switchTab('settings')">⚙️ Bekijk status</button>
        </div>
      `;
    } else {
      storageAlert.classList.add("hidden");
      storageAlert.innerHTML = "";
    }
  }

  if (sundayBanner) {
    if (sundayDue && !STATE.sundayBannerDismissed) {
      sundayBanner.classList.remove("hidden");
      sundayBanner.innerHTML = `
        <div style="flex:1;min-width:220px">
          <strong>📅 Zondag-check: tijd voor je wekelijkse backup!</strong><br/>
          Klik één keer om al je check-ins, verplaatste trainingen, tags &amp; trends op te slaan in je <code>IRONMAN</code>-map — veilig én handig voor je weekoverzicht.
        </div>
        <div class="btn-row wrap">
          <button type="button" class="btn btn-primary btn-sm" onclick="downloadBackupJson()">💾 Export weekdata (JSON)</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="dismissSundayBanner()">Later</button>
        </div>
      `;
    } else {
      sundayBanner.classList.add("hidden");
      sundayBanner.innerHTML = "";
    }
  }

  if (sidebarHint) {
    sidebarHint.classList.toggle("hidden", !sundayDue);
  }

  const box = document.getElementById("storageStatusBox");
  if (box) {
    let pillHtml = "";
    if (st.db_dir_is_mount) {
      pillHtml = `<span class="pill pill-emerald">✓ Persistente opslag actief (${esc(st.db_dir)})</span>`;
    } else if (st.is_cloud) {
      pillHtml = `<span class="pill pill-crimson">⚠️ Tijdelijke opslag — geen /data volume gekoppeld!</span>`;
    } else {
      pillHtml = `<span class="pill pill-cyan">💻 Lokale opslag (Mac)</span>`;
    }
    const expTxt = st.last_export_at
      ? `${esc(st.last_export_at)}${sundayDue ? " • <b style='color:#FCD34D'>vandaag (zondag) opnieuw aanbevolen</b>" : ""}`
      : (sundayDue ? "<b style='color:#FCD34D'>Nog nooit — vandaag (zondag) aanbevolen!</b>" : "Nog nooit");
    box.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
        ${pillHtml}
        <span class="muted small">${st.db_size_kb} KB</span>
      </div>
      <div class="small muted">Pad: <code style="color:var(--text-soft)">${esc(st.db_path)}</code></div>
      <div class="small">Opgeslagen: <b>${st.checkins_count}</b> check-ins • <b>${st.workouts_modified_count}</b> gewijzigde/voltooide trainingen • <b>${st.activities_count}</b> activiteiten</div>
      <div class="small">Laatste export: ${expTxt}</div>
    `;
  }
}

window.dismissSundayBanner = function () {
  STATE.sundayBannerDismissed = true;
  const el = document.getElementById("sundayExportBanner");
  if (el) el.classList.add("hidden");
};

window.downloadBackupJson = async function () {
  try {
    const todayIso = localTodayIso();
    toast("💾 Backup wordt samengesteld...");
    const res = await fetch(`/api/export/backup?client_date=${encodeURIComponent(todayIso)}`, {
      cache: "no-store",
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.error || `Export mislukt (HTTP ${res.status})`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ironman_backup_${todayIso}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    STATE.sundayBannerDismissed = false;
    toast(`✓ Backup gedownload: ironman_backup_${todayIso}.json`);
    await loadBootstrap();
  } catch (e) {
    toast(e.message, true);
  }
};

async function handleImportBackupFile(ev) {
  const file = ev.target.files?.[0];
  ev.target.value = "";
  if (!file) return;
  try {
    const text = await file.text();
    const payload = JSON.parse(text);
    const ciCnt = Array.isArray(payload.checkins) ? payload.checkins.length : 0;
    const woCnt = Array.isArray(payload.workouts) ? payload.workouts.length : 0;
    const actCnt = Array.isArray(payload.activities) ? payload.activities.length : 0;
    const ok = window.confirm(
      `Backup terugzetten uit "${file.name}"?\n\n` +
      `• ${ciCnt} check-in(s)\n` +
      `• ${woCnt} training(en) (incl. verplaatste dagen & notities)\n` +
      `• ${actCnt} activiteiten (incl. kracht-tags)\n\n` +
      `Je opgeslagen API-keys blijven gewoon behouden.`
    );
    if (!ok) return;
    const res = await api("/api/export/import", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    toast(`✓ ${res.message}`);
    await loadBootstrap();
    await loadWeek(STATE.selectedWeek);
    if (STATE.trends) await loadTrends();
  } catch (e) {
    toast(`Backup terugzetten mislukt: ${e.message}`, true);
  }
}

function resetCheckinSliders() {
  loadCheckinIntoForm({
    rpe: 5,
    feel: 4,
    knee_pain_during: 1,
    knee_pain_24h: 1,
    sleep_feel: 4,
    exam_stress: 2,
    notes: "",
  });
}

function formatCheckinWorkoutOption(wo) {
  const dm = DISC_META[wo.discipline] || DISC_META.other;
  const dObj = new Date(wo.date + "T12:00:00");
  const dowLbl = DAY_NAMES[(dObj.getDay() + 6) % 7];
  const statusMark = wo.status === "completed" ? " [✓]" : (wo.status === "adjusted" ? " [⚡]" : "");
  const durTxt = wo.duration_min > 0 ? ` (${wo.duration_min}')` : "";
  return `${dowLbl} ${fmtDateShort(wo.date)} • ${dm.icon} ${wo.title}${durTxt}${statusMark}`;
}

async function loadCheckinContext(isoDate, resetWhenEmpty = false) {
  const sel = document.getElementById("ciWorkoutId");
  const info = document.getElementById("ciWorkoutLinkedInfo");
  if (!sel || !isoDate) return;
  try {
    const data = await api(`/api/checkin?date=${encodeURIComponent(isoDate)}`);
    const wos = data.week_workouts || [];
    const dayWos = wos.filter((w) => w.date === isoDate);
    const otherWos = wos.filter((w) => w.date !== isoDate);

    let html = `<option value="">— Geen specifieke workout (algemene check-in) —</option>`;
    if (dayWos.length > 0) {
      html += `<optgroup label="Op ${fmtDateShort(isoDate)} (geselecteerde dag)">`;
      html += dayWos.map((wo) => `<option value="${wo.id}">${esc(formatCheckinWorkoutOption(wo))}</option>`).join("");
      html += `</optgroup>`;
    }
    if (otherWos.length > 0) {
      html += `<optgroup label="Overige workouts deze week (W${data.week_num})">`;
      html += otherWos.map((wo) => `<option value="${wo.id}">${esc(formatCheckinWorkoutOption(wo))}</option>`).join("");
      html += `</optgroup>`;
    }
    sel.innerHTML = html;

    const ci = data.checkin;
    if (ci) {
      loadCheckinIntoForm(ci);
      if (ci.workout_id != null) {
        const strId = String(ci.workout_id);
        if (!Array.from(sel.options).some((o) => o.value === strId)) {
          const opt = document.createElement("option");
          opt.value = strId;
          opt.textContent = `Gekoppelde workout (#${strId})`;
          sel.appendChild(opt);
        }
        sel.value = strId;
        const linked = wos.find((w) => w.id === ci.workout_id);
        if (info) {
          const lbl = linked ? linked.title : `Workout #${ci.workout_id}`;
          info.textContent = `🔗 Gekoppeld aan: ${lbl} (RPE ${ci.rpe} • kniepijn ${ci.knee_pain_during}/10)`;
          info.classList.remove("hidden");
        }
      } else {
        sel.value = "";
        if (info) {
          info.textContent = "";
          info.classList.add("hidden");
        }
      }
    } else {
      if (resetWhenEmpty) resetCheckinSliders();
      const preferred = dayWos.find((w) => w.status === "completed") || dayWos[0];
      sel.value = preferred ? String(preferred.id) : "";
      if (info) {
        info.textContent = "";
        info.classList.add("hidden");
      }
    }
  } catch (e) {
    // Houd bestaande dropdown intact bij tijdelijke netwerkfout
  }
}

function loadCheckinIntoForm(ci) {
  if (!ci) return;
  const setS = (id, lbl, val, suf, isKnee = false) => {
    const v = val ?? 0;
    document.getElementById(id).value = v;
    const el = document.getElementById(lbl);
    el.textContent = `${v} ${suf}`;
    if (isKnee) el.style.color = v >= 4 ? "#F43F5E" : v === 3 ? "#F59E0B" : "#10B981";
  };
  setS("ciRpe", "valRpe", ci.rpe ?? 5, "/ 10");
  setS("ciFeel", "valFeel", ci.feel ?? 4, "/ 5");
  setS("ciKneeDuring", "valKneeDuring", ci.knee_pain_during ?? 0, "/ 10", true);
  setS("ciKnee24h", "valKnee24h", ci.knee_pain_24h ?? 0, "/ 10", true);
  setS("ciSleepFeel", "valSleepFeel", ci.sleep_feel ?? 4, "/ 5");
  setS("ciExamStress", "valExamStress", ci.exam_stress ?? 2, "/ 5");
  document.getElementById("ciNotes").value = ci.notes || "";
}

function switchTab(tabId) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-panel").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `tab-${tabId}`);
  });
  document.getElementById("pageTitle").textContent = TAB_TITLES[tabId] || "Dashboard";
  if (tabId === "trends") loadTrends();
  if (tabId === "schedule" && !STATE.weekData) loadWeek(STATE.selectedWeek);
}

// ---------------------------------------------------------------------------
// TAB 1: DASHBOARD
// ---------------------------------------------------------------------------
function estimateFinishSec() {
  const s = STATE.bootstrap.settings;
  const css = parseFloat(s.swim_css_sec || 116);
  const ftp = parseFloat(s.bike_ftp || 230);
  // Verwachte zomer-FTP groei +10% boven huidige baseline richting sept 2027
  const projFtp = Math.max(ftp, Math.round(ftp * 1.11));
  const raceW = projFtp * 0.71;
  // Vlakke polders Giant Propel aero (CdA ~0.275, Crr 0.0045, matige bries)
  const kmh = bikeSpeedKmh(raceW, "moderate", parseFloat(s.weight_kg || 80));
  const swimSec = 38 * (css + 1); // wetsuit compenseert 3,8km duur
  const bikeSec = (180 / kmh) * 3600;
  const runSec = 42.2 * 385; // ~6:25/km conservatief op Zeedijk (incl. 9'/1' strategie)
  return { total: swimSec + bikeSec + runSec + 720, swimSec, bikeSec, runSec, kmh, projFtp, raceW };
}

function renderDashboard() {
  const b = STATE.bootstrap;
  const rd = b.readiness;
  const lw = rd.latest_wellness || {};
  const est = estimateFinishSec();
  const curWk = b.weeks.find((w) => w.week_num === b.current_week) || b.weeks[0];

  const hrvTxt = lw.hrv ? `${Math.round(lw.hrv)} ms` : "Sync nodig";
  const rhrTxt = lw.resting_hr ? `${Math.round(lw.resting_hr)} bpm` : `~${b.settings.rhr_baseline} bpm`;
  const sleepTxt = lw.sleep_secs ? `${(lw.sleep_secs / 3600).toFixed(1)} u` : "Sync nodig";
  const bbTxt = lw.body_battery_max ? `${Math.round(lw.body_battery_max)}/100` : "Sync nodig";
  const tsbTxt = lw.tsb != null ? `${lw.tsb >= 0 ? "+" : ""}${Math.round(lw.tsb)}` : "—";

  const sub12 = est.total < 12 * 3600;

  document.getElementById("dashKpis").innerHTML = `
    <div class="kpi-card" style="--accent:var(--c-crimson)">
      <div class="kpi-label">Geschatte Finish Knokke-Heist</div>
      <div class="kpi-val">${fmtTime(est.total)}</div>
      <div class="kpi-sub">${sub12 ? "✅ Op koers voor Sub-12u A-doel" : "Bouwdoel richting <12:00"} (proj. FTP ${est.projFtp}W)</div>
    </div>
    <div class="kpi-card" style="--accent:var(--c-swim)">
      <div class="kpi-label">Huidige Week • W${curWk.week_num}/37</div>
      <div class="kpi-val" title="Effectief gesynct: ${Math.round(curWk.completed_minutes || 0)} min">${curWk.completed_hours} / ${curWk.planned_hours} u</div>
      <div class="kpi-sub">${esc(curWk.title)} • Gesynct: ${Math.round(curWk.completed_minutes || 0)}'</div>
    </div>
    <div class="kpi-card" style="--accent:var(--c-emerald)">
      <div class="kpi-label">HRV & Rusthartslag</div>
      <div class="kpi-val">${hrvTxt}</div>
      <div class="kpi-sub">RHR: ${rhrTxt}${rd.hrv_baseline ? ` • Baseline ${rd.hrv_baseline} ms` : ""}</div>
    </div>
    <div class="kpi-card" style="--accent:var(--c-bike)">
      <div class="kpi-label">Slaap & Body Battery</div>
      <div class="kpi-val">${sleepTxt}</div>
      <div class="kpi-sub">Body Battery: ${bbTxt} ${lw.sleep_score ? `• Score ${Math.round(lw.sleep_score)}` : ""}</div>
    </div>
    <div class="kpi-card" style="--accent:var(--c-strength)">
      <div class="kpi-label">Fitness (CTL) / Form (TSB)</div>
      <div class="kpi-val">${lw.ctl != null ? Math.round(lw.ctl) : "—"} <span style="font-size:14px;color:var(--muted)">/ ${tsbTxt}</span></div>
      <div class="kpi-sub">Return-to-Run Stage ${b.rehab.stage ?? 0} • Knie-bewaking actief</div>
    </div>
  `;

  // Readiness Card
  const ringColor = rd.severity === "green" ? "#10B981" : rd.severity === "amber" ? "#F59E0B" : "#F43F5E";
  const circ = 2 * Math.PI * 32;
  const dashOff = circ * (1 - rd.score / 100);
  const firstAdapt = rd.adaptations[0];

  document.getElementById("readinessCard").innerHTML = `
    <div class="card-header">
      <div>
        <h2>Readiness & Slimme Adaptatie</h2>
        <p class="muted">Combineert Garmin/Intervals.icu (HRV, RHR, slaap, Body Battery) + jouw kniescore & RPE</p>
      </div>
      <span class="pill ${rd.severity === "green" ? "pill-emerald" : rd.severity === "amber" ? "pill-amber" : "pill-crimson"}">${esc(rd.label)}</span>
    </div>
    <div class="readiness-hero">
      <div class="score-ring">
        <svg viewBox="0 0 76 76" width="76" height="76">
          <circle cx="38" cy="38" r="32" fill="none" stroke="#1E2D44" stroke-width="7"/>
          <circle cx="38" cy="38" r="32" fill="none" stroke="${ringColor}" stroke-width="7"
            stroke-dasharray="${circ}" stroke-dashoffset="${dashOff}" stroke-linecap="round"
            transform="rotate(-90 38 38)"/>
        </svg>
        <div class="score-ring-val" style="color:${ringColor}">${rd.score}</div>
      </div>
      <div style="flex:1">
        <ul class="signal-list">
          ${rd.signals.map((s) => `<li>${esc(s)}</li>`).join("")}
        </ul>
      </div>
    </div>
    ${firstAdapt ? `
      <div class="adapt-box">
        <div style="flex:1;min-width:220px">
          <div style="font-weight:700;margin-bottom:3px">💡 Advies: ${esc(firstAdapt.title)}</div>
          <div class="small muted">${esc(firstAdapt.detail)}</div>
        </div>
        ${firstAdapt.action !== "proceed" ? `
          <button class="btn btn-primary btn-sm" onclick="applyTodayAdaptation('${firstAdapt.action}')">⚡ Pas vandaag aan</button>
        ` : `<button class="btn btn-ghost btn-sm" onclick="switchTab('schedule')">📅 Open weekschema</button>`}
      </div>
    ` : ""}
  `;

  // Today's workouts
  const tw = rd.today_workouts || [];
  document.getElementById("todayWorkoutsCard").innerHTML = `
    <div class="card-header">
      <div>
        <h2>Vandaag op de Planning (${fmtDateShort(b.today)})</h2>
        <p class="muted">Vink direct af, pas aan of vraag extra uitleg aan je Coach</p>
      </div>
      <button class="btn btn-ghost btn-sm" onclick="switchTab('schedule')">Volledige week →</button>
    </div>
    ${tw.length === 0 ? `<p class="muted">Geen training gepland op deze datum (of rustdag). Open het Trainingsschema om een sessie toe te voegen.</p>` :
      tw.map((wo) => {
        const dm = DISC_META[wo.discipline] || DISC_META.other;
        return `
          <div class="today-item" style="--disc-color:${dm.color}">
            <div class="today-item-top">
              <div>
                <div style="font-size:11.5px;color:${dm.color};font-weight:700">${dm.icon} ${dm.label.toUpperCase()} • ${wo.duration_min} min ${wo.distance_km > 0 ? `• ${wo.distance_km} km` : ""}</div>
                <div style="font-size:14.5px;font-weight:700;color:#fff;margin-top:2px">${esc(wo.title)}</div>
                <div class="small muted">${esc(wo.zone_target)} ${wo.carbs_g_hr ? `• 🍌 Doel ${wo.carbs_g_hr}g carbs/u` : ""}</div>
              </div>
              <span class="pill ${wo.status === "completed" ? "pill-emerald" : wo.status === "adjusted" ? "pill-amber" : "pill-muted"}">
                ${wo.status === "completed" ? "✓ Voltooid" : wo.status === "adjusted" ? "⚡ Aangepast" : "Gepland"}
              </span>
            </div>
            ${wo.blocks ? `<div class="today-blocks">${esc(wo.blocks)}</div>` : ""}
            <div class="btn-row wrap" style="margin-top:8px">
              ${wo.status !== "completed" ? `<button class="btn btn-emerald btn-sm" onclick="quickCompleteWorkout(${wo.id})">✓ Afvinken</button>` : ""}
              <button class="btn btn-ghost btn-sm" onclick="openWorkoutModalById(${wo.id})">✏️ Bewerken</button>
              <button class="btn btn-ghost btn-sm" onclick="askCoachAboutWorkout(${wo.id})">🧠 Vraag uitleg</button>
              ${wo.discipline !== "rest" ? `<button class="btn btn-ghost btn-sm" onclick="pushSingleWorkout(${wo.id})">📡 Push naar Garmin</button>` : ""}
            </div>
          </div>
        `;
      }).join("")
    }
  `;

  // Upcoming Milestones
  const upcoming = Object.entries(b.milestones)
    .filter(([d]) => d >= b.today)
    .sort(([a], [c]) => a.localeCompare(c))
    .slice(0, 7);

  document.getElementById("upcomingMilestonesCard").innerHTML = `
    <div class="card-header">
      <div>
        <h2>Aankomende Examens & Mijlpalen</h2>
        <p class="muted">Rechtstreeks uit jouw TimeEdit-agenda & intake</p>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:7px">
      ${upcoming.map(([d, m]) => `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:7px 10px;background:var(--bg-input);border-radius:8px;border:1px solid var(--border)">
          <span class="small" style="font-weight:700;color:${m.type === "exam" ? "#FDA4AF" : m.type === "race" ? "#FCD34D" : "#93C5FD"}">${fmtDateShort(d)}</span>
          <span class="small" style="flex:1;color:var(--text-soft)">${esc(m.label)}</span>
        </div>
      `).join("")}
    </div>
  `;
}

async function applyTodayAdaptation(action) {
  try {
    const res = await api("/api/readiness/apply-adaptation", {
      method: "POST",
      body: JSON.stringify({ action }),
    });
    toast(`✓ ${res.modified} training(en) van vandaag aangepast!`);
    await loadBootstrap();
    await loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
}

async function quickCompleteWorkout(id) {
  try {
    await api(`/api/workouts/${id}`, { method: "PUT", body: JSON.stringify({ status: "completed" }) });
    toast("✓ Training afgevinkt!");
    await loadBootstrap();
    if (STATE.weekData) await loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// TAB 2: TRAININGSSCHEMA (37 WEKEN + DRAG-AND-DROP)
// ---------------------------------------------------------------------------
function renderRoadmap() {
  const weeks = STATE.bootstrap.weeks;
  const maxH = Math.max(...weeks.map((w) => w.planned_hours), 20);
  document.getElementById("roadmapStrip").innerHTML = weeks.map((w) => {
    const pct = Math.max(8, Math.round((w.planned_hours / maxH) * 100));
    const tag = w.week_num === 37 ? "🏆" : w.is_vacation ? "✈️" : w.is_exam ? "📚" : w.is_recovery ? "🔋" : "";
    return `
      <div class="rm-week ${w.week_num === STATE.selectedWeek ? "active" : ""}" onclick="loadWeek(${w.week_num})" title="Week ${w.week_num}: ${esc(w.title)} (${w.planned_hours}u)">
        <div class="rm-tag">${tag || "&nbsp;"}</div>
        <div class="rm-bar-wrap">
          <div class="rm-bar" style="height:${pct}%;background:${w.phase_color}"></div>
        </div>
        <div class="rm-num">W${w.week_num}</div>
        <div class="rm-hrs">${w.planned_hours}u</div>
      </div>
    `;
  }).join("");
}

async function loadWeek(weekNum) {
  STATE.selectedWeek = Math.max(1, Math.min(37, weekNum));
  STATE.weekData = await api(`/api/week/${STATE.selectedWeek}`);
  renderRoadmap();
  renderWeekView();
}

function renderWeekView() {
  const { week, workouts, activities } = STATE.weekData;
  const milestones = STATE.bootstrap.milestones;
  const today = STATE.bootstrap.today;

  document.getElementById("weekHeading").textContent = `Week ${week.week_num}/37 — ${week.title}`;
  document.getElementById("weekSubheading").textContent =
    `${fmtDateShort(week.start_date)} t/m ${fmtDateShort(week.end_date)} • ${week.phase} • Focus: ${week.focus}`;

  // Bereken geplande totalen per discipline + effectief gepresteerde (gesyncte) uren
  const tot = { swim: 0, bike: 0, run: 0, strength: 0, upper: 0, done: 0 };
  workouts.forEach((wo) => {
    if (tot[wo.discipline] != null) tot[wo.discipline] += wo.duration_min;
  });
  const countedDiscs = new Set(["swim", "bike", "run", "strength", "upper"]);
  (activities || []).forEach((a) => {
    if (countedDiscs.has(a.discipline)) tot.done += Number(a.duration_min || 0);
  });
  const totalMin = tot.swim + tot.bike + tot.run + tot.strength + tot.upper;

  document.getElementById("weekSummaryBar").innerHTML = `
    <span><strong>Totaal gepland:</strong> ${(totalMin / 60).toFixed(1)} u</span>
    <span><strong>Voltooid (gesynct):</strong> ${(tot.done / 60).toFixed(1)} u <span class="muted small">(${Math.round(tot.done)}')</span></span>
    <span class="accent-cyan">🏊 ${(tot.swim / 60).toFixed(1)}u</span>
    <span class="accent-amber">🚴 ${(tot.bike / 60).toFixed(1)}u</span>
    <span class="accent-emerald">🏃 ${(tot.run / 60).toFixed(1)}u</span>
    <span style="color:var(--c-strength)">🦵 Kine ${(tot.strength / 60).toFixed(1)}u</span>
    <span style="color:var(--c-upper)">💪 Upper ${(tot.upper / 60).toFixed(1)}u</span>
    <span class="muted">• 🍌 Voeding: <b>${week.carbs_g_hr} g/u</b> • R2R St.<b>${week.r2r_stage}</b></span>
  `;

  // Bouw 7 dagkolommen
  const startDt = new Date(week.start_date + "T12:00:00");
  let colsHtml = "";
  for (let i = 0; i < 7; i++) {
    const d = new Date(startDt);
    d.setDate(startDt.getDate() + i);
    const iso = d.toISOString().slice(0, 10);
    const dayWos = workouts.filter((w) => w.date === iso);
    const dayActs = activities.filter((a) => a.date === iso);
    const ms = milestones[iso];

    colsHtml += `
      <div class="day-col ${iso === today ? "is-today" : ""}" data-date="${iso}"
           ondragover="onDayDragOver(event)" ondragleave="onDayDragLeave(event)" ondrop="onDayDrop(event, '${iso}')">
        <div class="day-head">
          <span class="day-name">${DAY_NAMES[i]}</span>
          <span class="day-date">${fmtDateShort(iso)}</span>
        </div>
        ${ms ? `<div class="milestone-tag type-${ms.type}">${esc(ms.label)}</div>` : ""}
        ${dayWos.map((wo) => {
          const dm = DISC_META[wo.discipline] || DISC_META.other;
          return `
            <div class="wo-card status-${wo.status}" draggable="true"
                 style="--disc-color:${dm.color}"
                 ondragstart="onWoDragStart(event, ${wo.id})"
                 onclick="openWorkoutModal(${wo.id})">
              <div class="wo-card-top">
                <span style="color:${dm.color}">${dm.icon} ${dm.label}</span>
                <span>${wo.duration_min > 0 ? `${wo.duration_min}'` : "Rust"}</span>
              </div>
              <div class="wo-card-title">${esc(wo.title)}</div>
              <div class="wo-card-meta">${esc(wo.zone_target)}${wo.distance_km > 0 ? ` • ${wo.distance_km} km` : ""}</div>
              <div class="wo-card-badges">
                ${wo.is_key ? `<span class="mini-badge key">SLEUTEL</span>` : ""}
                ${wo.status === "completed" ? `<span class="mini-badge done">✓ KLAAR</span>` : ""}
                ${wo.knee_flag ? `<span class="mini-badge knee">🦵 KNIE</span>` : ""}
                ${wo.rpe != null ? `<span class="mini-badge rpe">RPE ${wo.rpe}</span>` : ""}
                ${wo.knee_pain != null ? `<span class="mini-badge ${wo.knee_pain >= 4 ? "knee" : "done"}">Pijn ${wo.knee_pain}/10</span>` : ""}
                ${wo.intervals_event_id ? `<span class="mini-badge garmin">GARMIN</span>` : ""}
              </div>
            </div>
          `;
        }).join("")}
        ${dayActs.map((a) => {
          const dm = activityMeta(a);
          return `
            <div class="act-pill" title="Uitgevoerde activiteit (${a.source})">
              ✓ ${dm.icon} ${esc(a.name)} • ${Math.round(a.duration_min)}' ${a.distance_km > 0 ? `(${a.distance_km}km)` : ""}
              ${a.avg_watts ? `• ${Math.round(a.avg_watts)}W` : ""} ${a.avg_hr ? `• ${Math.round(a.avg_hr)}bpm` : ""}
            </div>
          `;
        }).join("")}
      </div>
    `;
  }
  document.getElementById("weekGrid").innerHTML = colsHtml;
}

// Drag & Drop handlers
window.onWoDragStart = function (ev, id) {
  STATE.draggedWorkoutId = id;
  ev.dataTransfer.setData("text/plain", String(id));
};
window.onDayDragOver = function (ev) {
  ev.preventDefault();
  ev.currentTarget.classList.add("drag-over");
};
window.onDayDragLeave = function (ev) {
  ev.currentTarget.classList.remove("drag-over");
};
window.onDayDrop = async function (ev, newDate) {
  ev.preventDefault();
  ev.currentTarget.classList.remove("drag-over");
  const id = STATE.draggedWorkoutId || parseInt(ev.dataTransfer.getData("text/plain"), 10);
  if (!id) return;
  try {
    await api(`/api/workouts/${id}`, { method: "PUT", body: JSON.stringify({ date: newDate }) });
    toast(`📅 Training verplaatst naar ${fmtDateShort(newDate)}`);
    await loadBootstrap();
    await loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
};

// Workout Modal
function openWorkoutModal(id) {
  const wo = STATE.weekData?.workouts.find((w) => w.id === id);
  if (!wo) return;
  populateWorkoutModal(wo);
}

async function openWorkoutModalById(id) {
  const fromDash = (STATE.bootstrap.readiness.today_workouts || []).find((w) => w.id === id);
  if (fromDash) return populateWorkoutModal(fromDash);
  await loadWeek(STATE.selectedWeek);
  openWorkoutModal(id);
}

function populateWorkoutModal(wo) {
  document.getElementById("modalTitle").textContent = wo ? "Training Bewerken" : "Nieuwe Training Toevoegen";
  document.getElementById("woId").value = wo ? wo.id : "";
  document.getElementById("woTitle").value = wo ? wo.title : "";
  document.getElementById("woDate").value = wo ? wo.date : (STATE.weekData?.week.start_date || STATE.bootstrap.today);
  document.getElementById("woDiscipline").value = wo ? wo.discipline : "bike";
  document.getElementById("woStatus").value = wo ? wo.status : "planned";
  document.getElementById("woDuration").value = wo ? wo.duration_min : 60;
  document.getElementById("woDistance").value = wo ? wo.distance_km : 0;
  document.getElementById("woZone").value = wo ? wo.zone_target : "Z2";
  document.getElementById("woCarbs").value = wo ? (wo.carbs_g_hr || 0) : 0;
  document.getElementById("woBlocks").value = wo ? (wo.blocks || "") : "";
  document.getElementById("woNote").value = wo ? (wo.coaching_note || "") : "";
  document.getElementById("woRpe").value = wo && wo.rpe ? wo.rpe : "";
  document.getElementById("woKneePain").value = wo && wo.knee_pain != null ? wo.knee_pain : "";
  document.getElementById("woSessionNotes").value = wo ? (wo.session_notes || "") : "";
  document.getElementById("btnDeleteWo").style.display = wo ? "inline-flex" : "none";
  document.getElementById("btnAskCoachWo").style.display = wo ? "inline-flex" : "none";
  document.getElementById("btnPushSingleWo").style.display = wo ? "inline-flex" : "none";
  document.getElementById("workoutModal").classList.remove("hidden");
}

async function pushSingleWorkout(id) {
  try {
    toast("📡 Training pushen naar Intervals.icu / Garmin...");
    const res = await api(`/api/intervals/push-workout/${id}`, { method: "POST" });
    toast(`✓ ${res.message}`);
    if (STATE.weekData) await loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// TAB 3: TRENDS & DATA (Pure SVG Charts — 100% offline!)
// ---------------------------------------------------------------------------
async function loadTrends() {
  STATE.trends = await api("/api/trends");
  renderVolumeChart();
  renderPmcChart();
  renderRecoveryChart();
  renderKneeChart();
  renderRecentActivities();
}

function renderVolumeChart() {
  const wrap = document.getElementById("volumeChart");
  if (!STATE.trends) return;
  const isPlan = STATE.trendMode === "plan";
  const rows = isPlan ? STATE.trends.weekly_plan : STATE.trends.monthly_history;

  const W = isPlan ? 1020 : 860;
  const H = 230;
  const padL = 38, padR = 14, padT = 16, padB = 32;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const totals = rows.map((r) => {
    if (isPlan) {
      const p = r.planned.swim + r.planned.bike + r.planned.run + r.planned.strength;
      const a = r.actual.swim + r.actual.bike + r.actual.run + r.actual.strength;
      return Math.max(p, a);
    }
    return r.total || (r.swim + r.bike + r.run + r.strength);
  });
  const maxY = Math.max(10, Math.ceil(Math.max(...totals, 10) / 5) * 5);

  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="xMidYMid meet" style="display:block;height:auto;max-height:240px">`;
  // Gridlines
  for (let i = 0; i <= 4; i++) {
    const val = (maxY / 4) * i;
    const y = padT + plotH - (val / maxY) * plotH;
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#1E2D44" stroke-dasharray="3 3"/>`;
    svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" fill="#8295B0" font-size="10">${val.toFixed(0)}u</text>`;
  }

  const slotW = plotW / Math.max(rows.length, 1);
  const barW = Math.min(34, Math.max(11, slotW * 0.68));

  rows.forEach((r, idx) => {
    const x = padL + idx * slotW + (slotW - barW) / 2;
    const src = isPlan ? r.planned : r;
    const parts = [
      { k: "swim", val: src.swim || 0, c: "#06B6D4" },
      { k: "bike", val: src.bike || 0, c: "#F59E0B" },
      { k: "run", val: src.run || 0, c: "#10B981" },
      { k: "strength", val: src.strength || 0, c: "#A855F7" },
    ];
    let curY = padT + plotH;
    const sumP = parts.reduce((s, p) => s + p.val, 0);
    parts.forEach((p) => {
      if (p.val <= 0) return;
      const h = (p.val / maxY) * plotH;
      curY -= h;
      svg += `<rect x="${x}" y="${curY}" width="${barW}" height="${h}" rx="2" fill="${p.c}" opacity="0.88">
        <title>${isPlan ? `W${r.week_num}` : r.ym} • ${p.k}: ${p.val.toFixed(1)}u (Totaal ${sumP.toFixed(1)}u)</title>
      </rect>`;
    });

    // Uitgevoerde uren marker (uitsluitend effectief gesyncte uren)
    if (isPlan) {
      const actSum = r.actual_minutes != null
        ? (r.actual_minutes / 60.0)
        : (r.actual.swim + r.actual.bike + r.actual.run + r.actual.strength);
      if (actSum > 0) {
        const ah = (actSum / maxY) * plotH;
        const ay = padT + plotH - ah;
        svg += `<rect x="${x + barW * 0.25}" y="${ay}" width="${barW * 0.5}" height="${ah}" fill="#FFFFFF" opacity="0.9">
          <title>W${r.week_num} Uitgevoerd (gesynct): ${actSum.toFixed(1)}u (${Math.round(actSum * 60)}')</title>
        </rect>`;
      }
    }

    const lbl = isPlan ? `W${r.week_num}` : r.ym.slice(2);
    if (!isPlan || idx % 2 === 0 || idx === rows.length - 1) {
      svg += `<text x="${x + barW / 2}" y="${H - 10}" text-anchor="middle" fill="#8295B0" font-size="9.5">${lbl}</text>`;
    }
  });

  svg += `</svg>`;
  wrap.innerHTML = svg;
}

function renderLineChart(containerId, data, series, emptyMsg, extraGuideY = null) {
  const wrap = document.getElementById(containerId);
  if (!data || data.length === 0) {
    wrap.innerHTML = `<div style="height:190px;display:grid;place-items:center;text-align:center;color:var(--muted);padding:16px">${emptyMsg}</div>`;
    return;
  }
  const W = 560, H = 205, padL = 36, padR = 14, padT = 18, padB = 28;
  const plotW = W - padL - padR, plotH = H - padT - padB;

  let allVals = [];
  series.forEach((s) => data.forEach((d) => { if (d[s.key] != null) allVals.push(Number(d[s.key])); }));
  if (extraGuideY != null) allVals.push(extraGuideY);
  if (allVals.length === 0) {
    wrap.innerHTML = `<div style="height:190px;display:grid;place-items:center;text-align:center;color:var(--muted);padding:16px">${emptyMsg}</div>`;
    return;
  }
  let minY = Math.min(...allVals);
  let maxY = Math.max(...allVals);
  if (minY === maxY) { minY -= 5; maxY += 5; }
  const margin = (maxY - minY) * 0.12;
  minY = Math.floor(minY - margin);
  maxY = Math.ceil(maxY + margin);

  const xOf = (i) => padL + (data.length === 1 ? plotW / 2 : (i / (data.length - 1)) * plotW);
  const yOf = (v) => padT + plotH - ((v - minY) / (maxY - minY)) * plotH;

  let svg = `<div class="legend-row" style="margin-bottom:6px">${series.map((s) => `<span class="leg"><i style="background:${s.color}"></i>${s.label}</span>`).join("")}</div>`;
  svg += `<svg viewBox="0 0 ${W} ${H}" width="100%" style="height:190px">`;

  for (let i = 0; i <= 4; i++) {
    const v = minY + ((maxY - minY) / 4) * i;
    const y = yOf(v);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#1E2D44" stroke-dasharray="3 3"/>`;
    svg += `<text x="${padL - 5}" y="${y + 3}" text-anchor="end" fill="#8295B0" font-size="9.5">${Math.round(v)}</text>`;
  }

  if (extraGuideY != null) {
    const gy = yOf(extraGuideY);
    svg += `<line x1="${padL}" y1="${gy}" x2="${W - padR}" y2="${gy}" stroke="#F43F5E" stroke-width="1.5" stroke-dasharray="5 4"/>`;
    svg += `<text x="${W - padR - 4}" y="${gy - 4}" text-anchor="end" fill="#FDA4AF" font-size="9.5">Veilige grens (${extraGuideY}/10)</text>`;
  }

  series.forEach((s) => {
    const pts = [];
    data.forEach((d, i) => {
      if (d[s.key] != null) pts.push([xOf(i), yOf(Number(d[s.key])), d.date, d[s.key]]);
    });
    if (pts.length > 1) {
      const pathD = pts.map((p, idx) => `${idx === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
      svg += `<path d="${pathD}" fill="none" stroke="${s.color}" stroke-width="2.2" stroke-linejoin="round"/>`;
    }
    pts.forEach((p) => {
      svg += `<circle cx="${p[0]}" cy="${p[1]}" r="3" fill="${s.color}"><title>${p[2]} • ${s.label}: ${p[3]}</title></circle>`;
    });
  });

  // X-as labels
  const step = Math.max(1, Math.floor(data.length / 6));
  data.forEach((d, i) => {
    if (i % step === 0 || i === data.length - 1) {
      svg += `<text x="${xOf(i)}" y="${H - 8}" text-anchor="middle" fill="#8295B0" font-size="9.5">${fmtDateShort(d.date)}</text>`;
    }
  });
  svg += `</svg>`;
  wrap.innerHTML = svg;
}

function renderPmcChart() {
  renderLineChart(
    "pmcChart",
    STATE.trends.wellness,
    [
      { key: "ctl", label: "Fitness (CTL)", color: "#06B6D4" },
      { key: "atl", label: "Fatigue (ATL)", color: "#A855F7" },
      { key: "tsb", label: "Form (TSB)", color: "#10B981" },
    ],
    "Koppel je Intervals.icu API-key onder <b>Instellingen & Sync</b> om je live Fitness (CTL), Fatigue (ATL) en Form (TSB) te plotten!"
  );
}

function renderRecoveryChart() {
  renderLineChart(
    "recoveryChart",
    STATE.trends.wellness,
    [
      { key: "hrv", label: "HRV (ms)", color: "#10B981" },
      { key: "resting_hr", label: "Rust-HR (bpm)", color: "#F43F5E" },
      { key: "body_battery_max", label: "Body Battery", color: "#F59E0B" },
    ],
    "Koppel je Intervals.icu API-key onder <b>Instellingen & Sync</b> om Garmin HRV, Rusthartslag, Slaap & Body Battery live te zien!"
  );
}

function renderKneeChart() {
  renderLineChart(
    "kneeChart",
    STATE.trends.checkins,
    [
      { key: "knee_pain_during", label: "Pijn tijdens (0–10)", color: "#F59E0B" },
      { key: "knee_pain_24h", label: "Kniepijn in de ochtend (0–10)", color: "#F43F5E" },
    ],
    "Vul op het <b>Dashboard</b> je eerste dagelijkse check-in in om jouw kniepijn-trend (tijdens vs. ochtend) te volgen.",
    3
  );
}

function renderRecentActivities() {
  const acts = STATE.trends.recent_activities || [];
  document.getElementById("recentActivitiesTable").innerHTML = `
    <table class="data-table">
      <thead>
        <tr><th>Datum</th><th>Sport</th><th>Training</th><th>Duur</th><th>Afstand</th><th>Pace/Watt</th><th>HR</th></tr>
      </thead>
      <tbody>
        ${acts.slice(0, 20).map((a) => {
          const dm = activityMeta(a);
          const isStrength = a.discipline === "strength" || a.discipline === "upper";
          const stVal = a.strength_type === "upper" || a.discipline === "upper"
            ? "upper"
            : (a.strength_type === "legs_core" ? "legs_core" : "");
          const stClass = stVal === "upper" ? "is-upper" : (stVal === "legs_core" ? "is-legs" : "is-untagged");
          const sportCell = isStrength
            ? `<select class="act-type-select ${stClass}" aria-label="Kies type krachttraining"
                       data-act-id="${esc(a.id)}" onchange="updateActivityStrengthType(this)">
                 <option value="" ${stVal === "" ? "selected" : ""}>🏋️ Kracht</option>
                 <option value="upper" ${stVal === "upper" ? "selected" : ""}>💪 Bovenlichaam</option>
                 <option value="legs_core" ${stVal === "legs_core" ? "selected" : ""}>🦵 Benen &amp; Core</option>
               </select>`
            : `<span style="color:${dm.color};font-weight:700">${dm.icon} ${dm.label}</span>`;
          const metric = a.avg_watts ? `${Math.round(a.avg_watts)}W${a.np_watts ? ` (NP ${Math.round(a.np_watts)})` : ""}` : (a.pace_str || "—");
          return `
            <tr>
              <td>${a.date}</td>
              <td>${sportCell}</td>
              <td>${esc(a.name)}</td>
              <td>${Math.round(a.duration_min)}'</td>
              <td>${a.distance_km > 0 ? `${a.distance_km} km` : "—"}</td>
              <td>${metric}</td>
              <td>${a.avg_hr ? `${Math.round(a.avg_hr)}` : "—"}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    </table>
  `;
}

window.updateActivityStrengthType = async function (selEl) {
  const actId = selEl.dataset.actId;
  const val = selEl.value;
  try {
    const res = await api(`/api/activities/${encodeURIComponent(actId)}`, {
      method: "PUT",
      body: JSON.stringify({ strength_type: val }),
    });
    const idx = (STATE.trends?.recent_activities || []).findIndex((x) => x.id === actId);
    if (idx >= 0 && res.activity) {
      STATE.trends.recent_activities[idx] = res.activity;
    }
    selEl.className = `act-type-select ${val === "upper" ? "is-upper" : (val === "legs_core" ? "is-legs" : "is-untagged")}`;
    const labelMap = { "": "Kracht", upper: "Bovenlichaam", legs_core: "Benen & Core" };
    toast(`✓ Opgeslagen als ${labelMap[val] || "Kracht"}`);
    if (STATE.weekData) loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
};

// ---------------------------------------------------------------------------
// TAB 4: KNIE & REHAB
// ---------------------------------------------------------------------------
function renderRehab() {
  const rehab = STATE.bootstrap.rehab || { stage: 0, gates: {}, bikefit_checks: {} };
  const gates = rehab.gates || {};
  const bf = rehab.bikefit_checks || {};

  const stages = [
    {
      num: 0, name: "Stage 0 • Kine, HSR & Mini-Plyo", period: "Nu – Feb 2027 (W1–W11)",
      desc: "IT-band kalmeren (0% lopen), Heavy-Slow Resistance (glutes/hamstrings/R-quad) + zachte Mini-Plyo brug in W10–W11.",
      checks: [
        ["s0_kine_ok", "Groen licht van kinesist om op te bouwen"],
        ["s0_daily_pain_low", "Dagelijkse pijn & na kine-oefeningen <= 2/10"],
        ["s0_stepdown_clean", "20 gecontroleerde single-leg step-downs R pijnvrij"],
        ["s0_hop_test_clean", "Zachte pogo hops & 10 single-leg landings R zonder steek"],
      ],
    },
    {
      num: 1, name: "Stage 1 • Walk/Jog Gate", period: "Mrt – Apr (W12–W15)",
      desc: "3×/wk vlak terrein (66'→84', +12–13%/wk), hoge cadans 176–182 spm + 'twee spoorrails' (geen crossover gait).",
      checks: [
        ["s1_three_sessions_ok", "3 opeenvolgende sessies pijn <= 2/10 tijdens lopen"],
        ["s1_no_24h_spike", "Nul ochtendstijfheid of 24u-stijging na 5×(3'15/1'15)"],
      ],
    },
    {
      num: 2, name: "Stage 2 • Continu Z2 Lopen", period: "Apr – Mei 2027",
      desc: "Continu vlak in LT1-zone (HR 130–145 bpm) van 20' naar 40' + eerste 15' mini-bricks.",
      checks: [
        ["s2_30min_continuous", "30–35 min continu vlak pijnvrij (<= 1/10)"],
        ["s2_cadence_176", "Gemiddelde cadans stabiel >= 176 spm"],
      ],
    },
    {
      num: 3, name: "Stage 3 • Duur & Bricks", period: "Jun – Jul 2027",
      desc: "Lange duurloop 45' → 100' + IM-bricks 25–35' direct na fiets. Geen heuvels/sprints!",
      checks: [
        ["s3_90min_clean", "90 min vlakke Z2 duurloop zonder 24u-reactie"],
        ["s3_brick_30min", "30 min brick na 120+ km fiets pijnvrij"],
      ],
    },
    {
      num: 4, name: "Stage 4 • Zeedijk Marathon Ready", period: "Aug – 5 sept 2027",
      desc: "Piekduurloop max 2u15–2u20 + 60' brick + test slimme 9'/1' Run/Walk marathonstrategie.",
      checks: [],
    },
  ];

  document.getElementById("r2rStages").innerHTML = stages.map((st) => `
    <div class="stage-card ${rehab.stage === st.num ? "active" : ""}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
        <span class="pill ${rehab.stage === st.num ? "pill-emerald" : "pill-muted"}">Stage ${st.num}</span>
        <span class="small muted">${st.period}</span>
      </div>
      <div style="font-weight:700;font-size:13.5px;color:#fff">${st.name}</div>
      <div class="small muted">${st.desc}</div>
      <div>
        ${st.checks.map(([k, lbl]) => `
          <label class="check-item">
            <input type="checkbox" ${gates[k] ? "checked" : ""} onchange="toggleRehabGate('${k}', this.checked)" />
            <span>${lbl}</span>
          </label>
        `).join("")}
      </div>
      <button class="btn btn-sm ${rehab.stage === st.num ? "btn-emerald" : "btn-ghost"} full-width" style="margin-top:auto"
              onclick="setRehabStage(${st.num})">
        ${rehab.stage === st.num ? "✓ Huidige actieve fase" : `Selecteer Stage ${st.num}`}
      </button>
    </div>
  `).join("");

  document.getElementById("kineRoutinesCard").innerHTML = `
    <div class="card-header">
      <div>
        <h2>🏋️ Krachtstructuur: 2× Kine-Benen + 2× Upper Body</h2>
        <p class="muted">Knie-rehab (Glutes, extra L-hamstring, R-quad) + Spierbehoud 80 kg (Chest/Back & Shoulders/Arms)</p>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:10px">
      <div class="today-item" style="--disc-color:var(--c-strength)">
        <div style="font-weight:700;color:#D8B4FE;margin-bottom:4px">🦵 Kine-Benen A & B (2×/wk • Pijn <= 3/10!)</div>
        <div class="small" style="color:var(--text-soft);line-height:1.55">
          • <b>Kine A (Ma):</b> Clamshells & Monster Walks (3×15) • Single-Leg RDL <b>3×10 R + 4×10 L</b> • Hamstring Sliders (3×10) • Isometrische Wall Sit / Spanish Squat (3×45s) • Lage Step-Downs <b>3×10 L + 4×10 R</b> • Side Plank.<br>
          • <b>Kine B (Do):</b> Glute Bridge met band (3×15) • Zware Hip Thrust (4×10) • Nordic Hamstring excentrisch (3×6–8) • Korte Copenhagen Adductor (pijnvrij R-lies!) • Dead Bugs & Pallof Press.
        </div>
      </div>
      <div class="today-item" style="--disc-color:var(--c-upper)">
        <div style="font-weight:700;color:#F9A8D4;margin-bottom:4px">💪 Upper Body A & B (2×/wk • 0% kniebelasting!)</div>
        <div class="small" style="color:var(--text-soft);line-height:1.55">
          • <b>Upper A — Chest & Back (Di):</b> Bench/DB Press (4×8–10) • Pull-ups / Lat Pulldown (4×8–10) • Incline DB Press (3×10) • Seated Cable Row (4×10 — aero-bovenrug!) • Face Pulls (3×15) • Core.<br>
          • <b>Upper B — Shoulders & Arms (Vr, NA zwem):</b> Overhead Press (4×8–10) • Lateral + Rear Delt Raises (3×12–15) • Biceps & Hammer Curls • Triceps Pushdowns/Ext. (zwem-finish!) • Rotator Cuff elastiek.
        </div>
      </div>
    </div>
  `;

  const bfItems = [
    ["bf_saddle_height", "Zadelhoogte controleren i.v.m. R-ITBS (zelfs 5 mm te hoog rekt de IT-band bij elke omwenteling!)"],
    ["bf_cleat_float", "Schoenplaatjes: voldoende float (geel/blauw) en géén toe-in op rechtervoet"],
    ["bf_q_factor", "Q-factor & kniesporing (zorgen dat R-knie niet naar binnen valt onder druk)"],
    ["bf_aerobar_reach", "Giant Propel clip-on aerobars: reach & pad-stack iets verfijnen tegen bovenrug/schouder-spanning na 3,5u"],
    ["bf_crank_length_4iiii", "Exacte cranklengte laten bepalen VOOR bestelling 4iiii powermeter (170–172,5 mm is vaak vriendelijker voor R-heup/labrum!)"],
  ];

  document.getElementById("bikefitChecklistCard").innerHTML = `
    <div class="card-header">
      <div>
        <h2>🔧 Bikefit Checklist (Eind Januari — Giant Propel)</h2>
        <p class="muted">Neem deze 5 punten mee naar je bikefitter vóór je jouw 4iiii bestelt</p>
      </div>
    </div>
    <div>
      ${bfItems.map(([k, lbl]) => `
        <label class="check-item" style="padding:8px 0;border-bottom:1px solid var(--border)">
          <input type="checkbox" ${bf[k] ? "checked" : ""} onchange="toggleBikefitCheck('${k}', this.checked)" />
          <span>${lbl}</span>
        </label>
      `).join("")}
    </div>
    <div style="margin-top:12px;padding:10px 12px;background:var(--bg-input);border-radius:8px;font-size:12px;color:var(--muted)">
      💡 <b>Extra tip 180 km Polders:</b> Vraag direct naar de optimale positie van je <b>2×950 ml frame-bidons</b> + mogelijke <b>achterzadel-houder</b> zodat je tijdens zijwind moeiteloos kan drinken.
    </div>
  `;
}

async function saveRehab(rehabObj) {
  STATE.bootstrap.rehab = rehabObj;
  await api("/api/rehab", { method: "PUT", body: JSON.stringify(rehabObj) });
  renderRehab();
  toast("✓ Rehab-voortgang opgeslagen");
}
window.toggleRehabGate = (k, val) => {
  const r = structuredClone(STATE.bootstrap.rehab);
  r.gates = r.gates || {};
  r.gates[k] = val;
  saveRehab(r);
};
window.toggleBikefitCheck = (k, val) => {
  const r = structuredClone(STATE.bootstrap.rehab);
  r.bikefit_checks = r.bikefit_checks || {};
  r.bikefit_checks[k] = val;
  saveRehab(r);
};
window.setRehabStage = (num) => {
  const r = structuredClone(STATE.bootstrap.rehab);
  r.stage = num;
  saveRehab(r);
};

async function openKineReport() {
  const rep = await api("/api/export/kine-report");
  const lines = [
    `KINE-OVERZICHT — ${rep.athlete} (Gegenereerd: ${rep.generated_at})`,
    `Diagnose: ${rep.diagnosis}`,
    `Kine-focus: ${rep.kine_focus}`,
    `Huidige Return-to-Run Stage: Stage ${rep.rehab.stage ?? 0}`,
    ``,
    `Trainingsbelasting laatste 28 dagen:`,
    ...(rep.load_last_28d.length ? rep.load_last_28d.map((l) => `  • ${l.discipline}: ${l.cnt} sessies (${l.hrs} uur)`) : ["  • Nog geen recente data"]),
    ``,
    `Kniepijn Check-ins (laatste 30 dagen):`,
    ...(rep.checkins_last_30d.length
      ? rep.checkins_last_30d.map((c) => `  • ${c.date}: pijn tijdens ${c.knee_pain_during}/10 | ochtend ${c.knee_pain_24h}/10 | RPE ${c.rpe}/10 ${c.notes ? `— "${c.notes}"` : ""}`)
      : ["  • Nog geen check-ins ingevuld (vul ze in op het Dashboard)."]),
  ];
  window._lastKineText = lines.join("\n");
  document.getElementById("kineReportBody").innerHTML = `<pre style="white-space:pre-wrap;font-family:inherit;font-size:13px;line-height:1.55;color:var(--text-soft)">${esc(window._lastKineText)}</pre>`;
  document.getElementById("kineModal").classList.remove("hidden");
}

// ---------------------------------------------------------------------------
// TAB 5: KNOKKE-HEIST SIMULATOR & VOEDINGSCALCULATOR
// ---------------------------------------------------------------------------
function bikeSpeedKmh(watts, windMode, weightKg = 80) {
  // Fysisch vermogensmodel vlak parcours (Giant Propel Aero + clip-on bars, CdA ~0.275, Crr 0.0045, rho 1.225)
  const rho = 1.225;
  const cda = 0.275;
  const crr = 0.0045;
  const mTotal = weightKg + 9.5; // atleet + fiets + bidons
  const drivetrain = 0.965;
  const pWheel = watts * drivetrain;
  // Wind-straf op heen/terug open polderlussen (effectieve aero-weerstand stijgt bij zij-/tegenwind!)
  const windFactor = windMode === "calm" ? 1.0 : windMode === "moderate" ? 1.09 : 1.21;
  // Newton-Raphson voor v in: 0.5*rho*cda*windFactor*v^3 + crr*m*g*v = pWheel
  let v = 9.0; // m/s
  for (let i = 0; i < 15; i++) {
    const f = 0.5 * rho * cda * windFactor * v * v * v + crr * mTotal * 9.81 * v - pWheel;
    const df = 1.5 * rho * cda * windFactor * v * v + crr * mTotal * 9.81;
    v = Math.max(4, v - f / df);
  }
  return v * 3.6;
}

function renderSimulator() {
  const swimSec100 = parseInt(document.getElementById("simSwimSec").value, 10);
  const ftp = parseInt(document.getElementById("simFtp").value, 10);
  const ifPct = parseInt(document.getElementById("simIf").value, 10);
  const wind = document.getElementById("simWind").value;
  const runStrat = document.getElementById("simRunStrategy").value;
  const runSecKm = parseInt(document.getElementById("simRunSec").value, 10);
  const transMin = parseInt(document.getElementById("simTrans").value, 10);

  const raceWatts = Math.round(ftp * (ifPct / 100));
  const weight = parseFloat(STATE.bootstrap?.settings.weight_kg || 80);
  const bikeKmh = bikeSpeedKmh(raceWatts, wind, weight);

  const swimTotal = 38 * swimSec100;
  const bikeTotal = (180 / bikeKmh) * 3600;
  // Run/walk (9' loop / 1' wandel) maakt het knievriendelijker maar met verstandig tempo gelijk gemiddeld pace
  const runTotal = 42.195 * runSecKm;
  const transTotal = transMin * 60;
  const grandTotal = swimTotal + bikeTotal + runTotal + transTotal;

  const bikeTss = Math.round((bikeTotal / 3600) * (ifPct / 100) * (ifPct / 100) * 100);
  const diff12 = 12 * 3600 - grandTotal;
  const isSub12 = diff12 > 0;

  document.getElementById("simSwimLbl").textContent = `${fmtMinSec(swimSec100)} /100m`;
  document.getElementById("simFtpLbl").textContent = `${ftp} W`;
  document.getElementById("simIfLbl").textContent = `${ifPct}% (${raceWatts} W • TSS ~${bikeTss})`;
  document.getElementById("simRunLbl").textContent = `${fmtMinSec(runSecKm)} /km`;
  document.getElementById("simTransLbl").textContent = `${transMin} min`;

  const ifWarn = ifPct > 75
    ? "⚠️ Let op: IF > 75% (TSS > 300) kost vaak je benen op de Zeedijk-marathon — houd 68–73% aan!"
    : (runStrat === "runwalk"
      ? "🦵 Slimme 9'/1' Run/Walk (wandelen bij elke drankpost) spaart je R-ITBS en houdt vaak snellere eindsplits over!"
      : "🏃 Continu vlak lopen: houd de eerste 10 km bewust in op HR < 150 bpm & cadans 178+ spm.");

  document.getElementById("simResultHero").innerHTML = `
    <div>
      <div class="kpi-label">GESCHATTE FINISHTIJD KNOKKE-HEIST</div>
      <div class="sim-time-big">${fmtTime(grandTotal)}</div>
      <div class="small muted" style="margin-top:4px">${ifWarn}</div>
    </div>
    <div>
      <span class="pill ${isSub12 ? "pill-emerald" : "pill-amber"}" style="font-size:13px;padding:6px 12px">
        ${isSub12 ? `🏆 ${fmtMinSec(Math.round(diff12 / 60))} min ONDER 12u!` : `+${fmtMinSec(Math.round(-diff12 / 60))} boven 12:00`}
      </span>
    </div>
  `;

  document.getElementById("simSplits").innerHTML = `
    <div class="split-box" style="--accent:var(--c-swim)">
      <div class="kpi-label">🏊 3,8 km Damse Vaart</div>
      <div class="s-val">${fmtTime(swimTotal)}</div>
      <div class="s-sub">${fmtMinSec(swimSec100)}/100m • Wetsuit</div>
    </div>
    <div class="split-box" style="--accent:var(--c-bike)">
      <div class="kpi-label">🚴 180 km Polders</div>
      <div class="s-val">${fmtTime(bikeTotal)}</div>
      <div class="s-sub">${bikeKmh.toFixed(1)} km/u • ${raceWatts}W (${ifPct}%)</div>
    </div>
    <div class="split-box" style="--accent:var(--c-run)">
      <div class="kpi-label">🏃 42,2 km Zeedijk</div>
      <div class="s-val">${fmtTime(runTotal)}</div>
      <div class="s-sub">${fmtMinSec(runSecKm)}/km • ${runStrat === "runwalk" ? "9'/1' strategie" : "Continu"}</div>
    </div>
  `;
}

function renderNutrition() {
  const disc = document.getElementById("nutDisc").value;
  const dur = Math.max(0.5, parseFloat(document.getElementById("nutDur").value) || 4);
  const carbsHr = parseInt(document.getElementById("nutPhase").value, 10);
  const temp = document.getElementById("nutTemp").value;
  const weight = parseFloat(STATE.bootstrap?.settings.weight_kg || 80);

  const effCarbsHr = disc === "run" ? Math.min(carbsHr, 70) : carbsHr;
  const totalCarbs = Math.round(effCarbsHr * dur);
  const fluidHr = temp === "cool" ? 550 : temp === "mild" ? 700 : 900;
  const totalFluidL = ((fluidHr * dur) / 1000).toFixed(1);
  const sodiumHr = temp === "cool" ? 500 : temp === "mild" ? 650 : 850;
  const totalSodium = Math.round(sodiumHr * dur);

  // Verdeling voor Giant Propel 2x950ml bidons + gels
  const bottles950 = Math.ceil((fluidHr * dur) / 950);
  const liquidCarbs = Math.min(totalCarbs, Math.round(dur * 35)); // ~35g/u uit isotone/high-carb drank
  const solidCarbs = Math.max(0, totalCarbs - liquidCarbs);
  const gels = Math.ceil(solidCarbs / 25); // 25-30g per gel/reep

  document.getElementById("nutOutput").innerHTML = `
    <div class="nut-grid">
      <div class="nut-stat">
        <div class="kpi-label">Koolhydraten Totaal</div>
        <div class="n-big accent-amber">${totalCarbs} g</div>
        <div class="small muted">${effCarbsHr} g/uur (doel 2:1 / 1:0,8 mix)</div>
      </div>
      <div class="nut-stat">
        <div class="kpi-label">Vocht & 950ml Bidons</div>
        <div class="n-big accent-cyan">${totalFluidL} L</div>
        <div class="small muted">${fluidHr} ml/u • ca. ${bottles950}× 950ml bidon</div>
      </div>
      <div class="nut-stat">
        <div class="kpi-label">Natrium / Elektrolyten</div>
        <div class="n-big accent-emerald">${totalSodium} mg</div>
        <div class="small muted">${sodiumHr} mg/u (voorkomt kramp op Zeedijk!)</div>
      </div>
      <div class="nut-stat">
        <div class="kpi-label">Praktische Verdeling</div>
        <div class="n-big">${gels} gels/repen</div>
        <div class="small muted">+ ~${liquidCarbs}g via sportdrank in je bidons</div>
      </div>
    </div>
    <div class="small muted" style="line-height:1.5">
      💡 <b>Giant Propel Tip:</b> Met 2×950 ml tussen je benen (1,9 L) dek je ca. <b>${(1900 / fluidHr).toFixed(1)} uur</b> zonder bijvullen. Voor ritten &gt; 3u of Knokke-Heist: zet 1–2 bidons achter je zadel en eet elke <b>20 min</b> een portie (nooit wachten tot je honger krijgt!).
    </div>
  `;

  // Dagelijkse macro's voor spierbehoud bij 80 kg
  const prot = Math.round(weight * 1.9);
  const carbsLow = Math.round(weight * 5.0);
  const carbsHigh = Math.round(weight * 7.5);
  const fat = Math.round(weight * 1.0);

  document.getElementById("dailyMacros").innerHTML = `
    <div class="nut-stat">
      <div class="kpi-label">Eiwit (Spierbehoud)</div>
      <div class="n-big accent-emerald">${prot - 8}–${prot + 8} g</div>
      <div class="small muted">~1,9 g/kg • 4× 35–40g/dag</div>
    </div>
    <div class="nut-stat">
      <div class="kpi-label">Koolhydraten / dag</div>
      <div class="n-big accent-amber">${carbsLow}–${carbsHigh} g</div>
      <div class="small muted">Laag op blok/rustdag, hoog rond lange ritten</div>
    </div>
    <div class="nut-stat">
      <div class="kpi-label">Gezonde Vetten</div>
      <div class="n-big accent-cyan">${fat - 5}–${fat + 10} g</div>
      <div class="small muted">Olijfolie, noten, vette vis (hormoon/herstel)</div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// TAB 6: VRAAG JE COACH
// ---------------------------------------------------------------------------
function seedWelcomeCoach() {
  const feed = document.getElementById("chatFeed");
  if (feed.children.length > 0) return;
  appendChat(
    "coach",
    "Hoi Axel! Ik ben je interactieve IRONMAN Coach Chatbot — ik geef niet alleen uitleg, maar kan **jouw trainingsschema nu ook rechtstreeks live aanpassen**!\n\nProbeer gerust een groene actie-knop hierboven of typ zelf iets als:\n• *\"Ik heb slecht geslapen, kort mijn training van vandaag in naar 45 min\"*\n• *\"Verplaats mijn zwemtraining van donderdag naar vrijdag\"*\n• *\"Vervang de training van morgen door 90 min fietsen\"*\n• *\"Voeg zaterdag een upper body workout van 45 min toe\"*\n\nElke wijziging krijgt direct een **↩️ Ongedaan maken**-knop!"
  );
}

function appendChat(role, text, meta = {}) {
  const feed = document.getElementById("chatFeed");
  const div = document.createElement("div");
  div.className = `msg msg-${role}`;
  let html = role === "coach" ? mdSimple(text) : esc(text);
  if (role === "coach" && meta.actions_applied && meta.actions_applied.length > 0) {
    html += `
      <div class="coach-action-card">
        <div style="font-weight:700;color:#6EE7B7">✓ Trainingsschema live bijgewerkt:</div>
        <ul class="coach-action-list">
          ${meta.actions_applied.map((a) => `<li>${esc(a)}</li>`).join("")}
        </ul>
        <div class="btn-row wrap">
          <button class="btn btn-primary btn-sm" onclick="switchTab('schedule')">📅 Bekijk in schema</button>
          ${meta.undo_id ? `<button class="btn btn-ghost btn-sm" onclick="undoCoachAction(${meta.undo_id}, this)">↩️ Ongedaan maken</button>` : ""}
        </div>
      </div>
    `;
  }
  div.innerHTML = html;
  feed.appendChild(div);
  feed.scrollTop = feed.scrollHeight;
}

window.undoCoachAction = async function (undoId, btnEl) {
  try {
    const res = await api(`/api/coach/undo/${undoId}`, { method: "POST" });
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "✓ Ongedaan gemaakt";
    }
    toast(`↩️ ${res.message}`);
    await loadBootstrap();
    await loadWeek(STATE.selectedWeek);
  } catch (e) {
    toast(e.message, true);
  }
};

async function sendCoachQuestion(qText, workoutId = null) {
  if (!qText.trim()) return;
  appendChat("user", qText);
  try {
    const res = await api("/api/coach/ask", {
      method: "POST",
      body: JSON.stringify({
        question: qText,
        workout_id: workoutId,
        selected_week: STATE.selectedWeek,
      }),
    });
    appendChat("coach", res.answer, {
      actions_applied: res.actions_applied || [],
      undo_id: res.undo_id || null,
    });
    if (res.plan_changed) {
      toast("⚡ Schema live aangepast via Coach Chatbot!");
      await loadBootstrap();
      await loadWeek(STATE.selectedWeek);
    }
  } catch (e) {
    appendChat("coach", `Oeps, foutje bij ophalen antwoord: ${e.message}`);
  }
}

window.askCoachAboutWorkout = async function (woId) {
  document.getElementById("workoutModal").classList.add("hidden");
  switchTab("coach");
  await sendCoachQuestion("Geef mij extra uitleg over deze training: waarom staat hij erin en waar moet ik op letten?", woId);
};

// ---------------------------------------------------------------------------
// TAB 7: INSTELLINGEN & LIVE INTERVALS.ICU SYNC
// ---------------------------------------------------------------------------
function renderSettings() {
  const s = STATE.bootstrap.settings;
  document.getElementById("setAthleteId").value = s.intervals_athlete_id || "i857384";
  document.getElementById("setApiKey").value = "";
  const badge = document.getElementById("apiKeyStatusBadge");
  badge.textContent = s.has_intervals_key ? "✓ Opgeslagen (lokaal)" : "Nog invullen";
  badge.className = `pill ${s.has_intervals_key ? "pill-emerald" : "pill-amber"}`;

  document.getElementById("bonjourUrlBox").textContent = STATE.bootstrap.bonjour_url || STATE.bootstrap.lan_url;
  document.getElementById("lanUrlBox").textContent = STATE.bootstrap.lan_url;

  document.getElementById("setFtp").value = s.bike_ftp || 230;
  document.getElementById("setCss").value = s.swim_css_sec || 116;
  document.getElementById("setHrMax").value = s.hr_max || 204;
  document.getElementById("setRhr").value = s.rhr_baseline || 50;
  document.getElementById("setLt1").value = s.lt1_hr || 138;
  document.getElementById("setLt2").value = s.lt2_hr || 189;
  document.getElementById("setWeight").value = s.weight_kg || 80;
  document.getElementById("setPool").value = s.pool_length_m || "25";

  const ftp = parseFloat(s.bike_ftp || 230);
  const css = parseInt(s.swim_css_sec || 116, 10);
  const lt1 = parseInt(s.lt1_hr || 138, 10);
  const lt2 = parseInt(s.lt2_hr || 189, 10);

  document.getElementById("zonesPreviewTable").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Zone</th><th>Fiets Watt (FTP ${ftp}W)</th><th>Hartslag (Lopen/Fiets)</th><th>Zwem (CSS ${fmtMinSec(css)})</th></tr></thead>
      <tbody>
        <tr><td><b>Z1 Herstel</b></td><td>&lt; ${Math.round(ftp * 0.55)} W</td><td>&lt; ${lt1 - 15} bpm</td><td>&gt; ${fmtMinSec(css + 10)} /100m</td></tr>
        <tr><td class="accent-cyan"><b>Z2 Basis (LT1!)</b></td><td>${Math.round(ftp * 0.55)}–${Math.round(ftp * 0.75)} W</td><td>${lt1 - 14}–${lt1 + 7} bpm</td><td>${fmtMinSec(css + 3)}–${fmtMinSec(css + 8)} /100m</td></tr>
        <tr><td class="accent-amber"><b>Z3 Tempo / IM</b></td><td>${Math.round(ftp * 0.75)}–${Math.round(ftp * 0.90)} W</td><td>${lt1 + 8}–${lt2 - 20} bpm</td><td>${fmtMinSec(css - 1)}–${fmtMinSec(css + 2)} /100m</td></tr>
        <tr><td class="accent-crimson"><b>Z4 Drempel (LT2)</b></td><td>${Math.round(ftp * 0.90)}–${Math.round(ftp * 1.05)} W</td><td>${lt2 - 19}–${lt2} bpm</td><td>${fmtMinSec(css - 5)}–${fmtMinSec(css - 2)} /100m</td></tr>
        <tr><td style="color:#D8B4FE"><b>Z5 VO2max</b></td><td>&gt; ${Math.round(ftp * 1.05)} W</td><td>&gt; ${lt2} bpm (max ${s.hr_max})</td><td>&lt; ${fmtMinSec(css - 5)} /100m</td></tr>
      </tbody>
    </table>
  `;
}

async function runFullSync() {
  const log = document.getElementById("syncLogBox");
  try {
    toast("↻ Synchroniseren met Intervals.icu...");
    if (log) log.textContent = "Bezig met ophalen van activiteiten (365d) en Garmin wellness (HRV, RHR, slaap, Body Battery)...";
    const res = await api("/api/intervals/sync", { method: "POST" });
    const msg = `✓ Gesynct (${res.last_sync}): ${res.activities_synced} activiteiten & ${res.wellness_synced} wellness-dagen voor ${res.athlete_name}!`;
    if (log) log.textContent = msg;
    toast(msg);
    await loadBootstrap();
    if (STATE.weekData) await loadWeek(STATE.selectedWeek);
    if (STATE.trends) await loadTrends();
  } catch (e) {
    if (log) log.textContent = `❌ ${e.message}`;
    toast(e.message, true);
    if (e.message.includes("API-key")) switchTab("settings");
  }
}

// ---------------------------------------------------------------------------
// Event Bindings
// ---------------------------------------------------------------------------
function bindEvents() {
  // Nav tabs
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Quick sync & backup sidebar/settings
  document.getElementById("btnQuickSync").addEventListener("click", runFullSync);
  document.getElementById("btnSidebarExport").addEventListener("click", downloadBackupJson);
  document.getElementById("btnSettingsExport").addEventListener("click", downloadBackupJson);
  document.getElementById("btnSettingsImport").addEventListener("click", () => {
    document.getElementById("importBackupFile").click();
  });
  document.getElementById("importBackupFile").addEventListener("change", handleImportBackupFile);

  // Check-in sliders live labels
  const sliders = [
    ["ciRpe", "valRpe", "/ 10"],
    ["ciFeel", "valFeel", "/ 5"],
    ["ciKneeDuring", "valKneeDuring", "/ 10"],
    ["ciKnee24h", "valKnee24h", "/ 10"],
    ["ciSleepFeel", "valSleepFeel", "/ 5"],
    ["ciExamStress", "valExamStress", "/ 5"],
  ];
  sliders.forEach(([id, lbl, suf]) => {
    document.getElementById(id).addEventListener("input", (e) => {
      const v = parseInt(e.target.value, 10);
      const el = document.getElementById(lbl);
      el.textContent = `${v} ${suf}`;
      if (id.includes("Knee")) {
        el.style.color = v >= 4 ? "#F43F5E" : v === 3 ? "#F59E0B" : "#10B981";
      }
    });
  });

  document.getElementById("ciDate").addEventListener("change", (e) => {
    if (e.target.value) loadCheckinContext(e.target.value, true);
  });

  document.getElementById("checkinForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const ciDateVal = document.getElementById("ciDate").value;
    const rawWoId = document.getElementById("ciWorkoutId").value;
    try {
      const res = await api("/api/checkin", {
        method: "POST",
        body: JSON.stringify({
          date: ciDateVal,
          workout_id: rawWoId ? parseInt(rawWoId, 10) : null,
          rpe: document.getElementById("ciRpe").value,
          feel: document.getElementById("ciFeel").value,
          knee_pain_during: document.getElementById("ciKneeDuring").value,
          knee_pain_24h: document.getElementById("ciKnee24h").value,
          sleep_feel: document.getElementById("ciSleepFeel").value,
          exam_stress: document.getElementById("ciExamStress").value,
          notes: document.getElementById("ciNotes").value,
        }),
      });
      if (res.linked_workout) {
        toast(`✓ Check-in opgeslagen & gekoppeld aan "${res.linked_workout.title}"!`);
      } else {
        toast("✓ Check-in opgeslagen — Readiness opnieuw berekend!");
      }
      await loadBootstrap();
      if (STATE.weekData) await loadWeek(STATE.selectedWeek);
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Schedule controls
  document.getElementById("btnPrevWeek").addEventListener("click", () => loadWeek(STATE.selectedWeek - 1));
  document.getElementById("btnNextWeek").addEventListener("click", () => loadWeek(STATE.selectedWeek + 1));
  document.getElementById("btnJumpCurrentWeek").addEventListener("click", () => loadWeek(STATE.bootstrap.current_week));
  document.getElementById("btnAddWorkout").addEventListener("click", () => populateWorkoutModal(null));

  document.getElementById("weekModeSelect").addEventListener("change", async (e) => {
    const mode = e.target.value;
    e.target.value = "";
    if (!mode) return;
    const modeLabels = {
      vacation_no_bike: "Vakantie zonder fiets (zet fietssessies om naar zwemmen/loop/wandelen vanaf de originele week)",
      exam_light: "Examenmodus (kort trainingen compact in tot 30–60 min vanaf de originele week)",
      knee_protect: "Knie-bescherming (loop → Z1 fiets, intensieve fiets → hoge cadans Z1–Z2, kracht → isometrisch)",
      reset: "Herstel originele week (zet alle sessies van deze week terug naar het oorspronkelijke trainingsplan)",
    };
    if (!window.confirm(`Week ${STATE.selectedWeek} aanpassen?\n\n${modeLabels[mode]}\n\n(Je kan altijd weer op '↩️ Reset week' klikken om terug te gaan naar het origineel.)`)) {
      return;
    }
    try {
      const endpoint = mode === "reset"
        ? `/api/week/${STATE.selectedWeek}/reset`
        : `/api/week/${STATE.selectedWeek}/apply-mode`;
      const res = await api(endpoint, {
        method: "POST",
        body: JSON.stringify({ mode }),
      });
      toast(`⚡ ${res.message || "Week bijgewerkt!"}`);
      await loadBootstrap();
      await loadWeek(STATE.selectedWeek);
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("btnResetWeek").addEventListener("click", async () => {
    if (!window.confirm(`Wil je Week ${STATE.selectedWeek} volledig terugzetten naar het originele trainingsplan?`)) {
      return;
    }
    try {
      const res = await api(`/api/week/${STATE.selectedWeek}/reset`, { method: "POST" });
      toast(`↩️ ${res.message}`);
      await loadBootstrap();
      await loadWeek(STATE.selectedWeek);
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("btnPushWeekGarmin").addEventListener("click", async () => {
    try {
      toast(`📡 Week ${STATE.selectedWeek} pushen naar Intervals.icu / Garmin...`);
      const res = await api(`/api/intervals/push-week/${STATE.selectedWeek}`, { method: "POST" });
      toast(`✓ ${res.message}`);
      await loadWeek(STATE.selectedWeek);
    } catch (err) {
      toast(err.message, true);
      if (err.message.includes("API-key")) switchTab("settings");
    }
  });

  // Workout modal
  document.getElementById("btnCloseModal").addEventListener("click", () => {
    document.getElementById("workoutModal").classList.add("hidden");
  });
  document.getElementById("workoutForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("woId").value;
    const payload = {
      title: document.getElementById("woTitle").value,
      date: document.getElementById("woDate").value,
      discipline: document.getElementById("woDiscipline").value,
      status: document.getElementById("woStatus").value,
      duration_min: parseInt(document.getElementById("woDuration").value || "0", 10),
      distance_km: parseFloat(document.getElementById("woDistance").value || "0"),
      zone_target: document.getElementById("woZone").value,
      carbs_g_hr: parseInt(document.getElementById("woCarbs").value || "0", 10),
      blocks: document.getElementById("woBlocks").value,
      coaching_note: document.getElementById("woNote").value,
      rpe: document.getElementById("woRpe").value ? parseInt(document.getElementById("woRpe").value, 10) : null,
      knee_pain: document.getElementById("woKneePain").value !== "" ? parseInt(document.getElementById("woKneePain").value, 10) : null,
      session_notes: document.getElementById("woSessionNotes").value,
    };
    try {
      if (id) {
        await api(`/api/workouts/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        toast("✓ Training bijgewerkt!");
      } else {
        await api("/api/workouts", { method: "POST", body: JSON.stringify(payload) });
        toast("✓ Nieuwe training toegevoegd!");
      }
      document.getElementById("workoutModal").classList.add("hidden");
      await loadBootstrap();
      await loadWeek(STATE.selectedWeek);
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("btnDeleteWo").addEventListener("click", async () => {
    const id = document.getElementById("woId").value;
    if (!id) return;
    await api(`/api/workouts/${id}`, { method: "DELETE" });
    document.getElementById("workoutModal").classList.add("hidden");
    toast("🗑️ Training verwijderd");
    await loadBootstrap();
    await loadWeek(STATE.selectedWeek);
  });

  document.getElementById("btnAskCoachWo").addEventListener("click", () => {
    const id = parseInt(document.getElementById("woId").value, 10);
    if (id) askCoachAboutWorkout(id);
  });

  document.getElementById("btnPushSingleWo").addEventListener("click", () => {
    const id = parseInt(document.getElementById("woId").value, 10);
    if (id) pushSingleWorkout(id);
  });

  // Trends view switcher
  document.getElementById("btnTrendViewPlan").addEventListener("click", () => {
    STATE.trendMode = "plan";
    document.getElementById("btnTrendViewPlan").className = "btn btn-sm btn-primary";
    document.getElementById("btnTrendViewHist").className = "btn btn-sm btn-ghost";
    renderVolumeChart();
  });
  document.getElementById("btnTrendViewHist").addEventListener("click", () => {
    STATE.trendMode = "hist";
    document.getElementById("btnTrendViewHist").className = "btn btn-sm btn-primary";
    document.getElementById("btnTrendViewPlan").className = "btn btn-sm btn-ghost";
    renderVolumeChart();
  });

  // Kine report
  document.getElementById("btnExportKine").addEventListener("click", openKineReport);
  document.getElementById("btnExportKine2").addEventListener("click", openKineReport);
  document.getElementById("btnCloseKineModal").addEventListener("click", () => {
    document.getElementById("kineModal").classList.add("hidden");
  });
  document.getElementById("btnCopyKine").addEventListener("click", () => {
    navigator.clipboard.writeText(window._lastKineText || "");
    toast("📋 Kine-samenvatting gekopieerd!");
  });

  // Simulator & Nutrition live inputs
  ["simSwimSec", "simFtp", "simIf", "simWind", "simRunStrategy", "simRunSec", "simTrans"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderSimulator);
    document.getElementById(id).addEventListener("change", renderSimulator);
  });
  ["nutDisc", "nutDur", "nutPhase", "nutTemp"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderNutrition);
    document.getElementById(id).addEventListener("change", renderNutrition);
  });

  // Coach Q&A
  document.querySelectorAll("#quickPrompts .chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendCoachQuestion(btn.dataset.q));
  });
  document.getElementById("coachForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("coachInput");
    const q = inp.value.trim();
    if (!q) return;
    inp.value = "";
    await sendCoachQuestion(q);
  });

  // Copy mobile URLs
  document.getElementById("btnCopyBonjour").addEventListener("click", () => {
    navigator.clipboard.writeText(STATE.bootstrap.bonjour_url || "");
    toast("📋 Vaste iPhone-link gekopieerd!");
  });
  document.getElementById("btnCopyLan").addEventListener("click", () => {
    navigator.clipboard.writeText(STATE.bootstrap.lan_url || "");
    toast("📋 Huidig Wi-Fi IP-adres gekopieerd!");
  });

  // Settings & Intervals.icu
  document.getElementById("btnSaveIntervals").addEventListener("click", async () => {
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          intervals_athlete_id: document.getElementById("setAthleteId").value,
          intervals_api_key: document.getElementById("setApiKey").value,
        }),
      });
      toast("✓ Intervals.icu gegevens lokaal opgeslagen!");
      await loadBootstrap();
    } catch (e) {
      toast(e.message, true);
    }
  });

  document.getElementById("btnTestIntervals").addEventListener("click", async () => {
    const log = document.getElementById("syncLogBox");
    try {
      const aid = document.getElementById("setAthleteId").value;
      const key = document.getElementById("setApiKey").value;
      if (key) {
        await api("/api/settings", { method: "PUT", body: JSON.stringify({ intervals_athlete_id: aid, intervals_api_key: key }) });
      }
      log.textContent = "Verbinding testen met Intervals.icu...";
      const res = await api("/api/intervals/test", { method: "POST", body: JSON.stringify({ athlete_id: aid, api_key: key }) });
      log.textContent = `✓ ${res.message}`;
      toast(res.message);
      await loadBootstrap();
    } catch (e) {
      log.textContent = `❌ ${e.message}`;
      toast(e.message, true);
    }
  });

  document.getElementById("btnFullSync").addEventListener("click", async () => {
    const aid = document.getElementById("setAthleteId").value;
    const key = document.getElementById("setApiKey").value;
    if (key) {
      await api("/api/settings", { method: "PUT", body: JSON.stringify({ intervals_athlete_id: aid, intervals_api_key: key }) });
    }
    await runFullSync();
  });

  document.getElementById("zonesForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          bike_ftp: document.getElementById("setFtp").value,
          swim_css_sec: document.getElementById("setCss").value,
          hr_max: document.getElementById("setHrMax").value,
          rhr_baseline: document.getElementById("setRhr").value,
          lt1_hr: document.getElementById("setLt1").value,
          lt2_hr: document.getElementById("setLt2").value,
          weight_kg: document.getElementById("setWeight").value,
          pool_length_m: document.getElementById("setPool").value,
          gemini_api_key: document.getElementById("setGeminiKey").value,
        }),
      });
      toast("✓ Zones & profiel opgeslagen!");
      await loadBootstrap();
      renderSimulator();
      renderNutrition();
    } catch (err) {
      toast(err.message, true);
    }
  });
}

document.addEventListener("DOMContentLoaded", init);
