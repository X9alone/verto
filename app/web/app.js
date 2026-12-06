/* Verto frontend */
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const I18N = window.VERTO_I18N || { en: false, t: (ru, en) => ru };

  const state = { projects: [], clips: [], jobs: [], settings: {}, system: {}, presets: [], youtube: null };
  let currentStyle = "bold_white";
  let currentPage = "new";
  let modalClip = null;
  let libFilter = "";
  let libProject = "";
  let clipsSig = "";
  let projectsSig = "";
  let fcMode = "auto";
  let fcCorner = "br";
  const openLogs = new Set();
  const jobEls = new Map();
  let trendSig = "";
  let trendTimer = null;
  let trendStatus = "";
  let ytPoll = null;
  let ytKeysOpen = false;

  const PRESET_DEFAULTS = {
    bold_white: { text: "#ffffff", active: "#ffd400", outline: "#000000", box: false,
      boxColor: "#000000", boxOpacity: 55, boxPadding: 14, outlineW: 5.5, shadow: 2,
      glow: 0, font: "montserrat", weight: "extrabold", spacing: 0.4, anim: "pop" },
    neon: { text: "#ffffff", active: "#ff3cc0", outline: "#400080", box: false,
      boxColor: "#12001f", boxOpacity: 55, boxPadding: 14, outlineW: 6, shadow: 3,
      glow: 3, font: "montserrat", weight: "black", spacing: 0.4, anim: "bounce" },
    minimal: { text: "#ffffff", active: "#ffffff", outline: "#000000", box: false,
      boxColor: "#000000", boxOpacity: 45, boxPadding: 10, outlineW: 2.4, shadow: 1.2,
      glow: 0, font: "montserrat", weight: "semibold", spacing: 0.4, anim: "fade" },
    box: { text: "#ffffff", active: "#ffd400", outline: "#000000", box: true,
      boxColor: "#000000", boxOpacity: 60, boxPadding: 14, outlineW: 14, shadow: 0,
      glow: 0, font: "montserrat", weight: "extrabold", spacing: 0.4, anim: "pop" },
  };

  const CSS_FONTS = {
    montserrat: "'Montserrat', 'Golos Text', sans-serif",
    impact: "Impact, 'Arial Black', sans-serif",
    arial_black: "'Arial Black', Arial, sans-serif",
    segoe: "'Segoe UI', system-ui, sans-serif",
    bahnschrift: "Bahnschrift, 'Segoe UI', sans-serif",
    trebuchet: "'Trebuchet MS', sans-serif",
    verdana: "Verdana, Geneva, sans-serif",
    georgia: "Georgia, 'Times New Roman', serif",
    comic: "'Comic Sans MS', 'Segoe Print', cursive",
  };
  const FONT_WEIGHTS = { black: 900, extrabold: 800, semibold: 600, bold: 700, regular: 400 };

  // ---------------------------------------------------------------- utils
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmtDur = (s) => {
    s = Math.max(0, Math.round(s || 0));
    const m = Math.floor(s / 60), r = s % 60;
    return `${m}:${String(r).padStart(2, "0")}`;
  };
  const fmtAgo = (ts) => {
    if (!ts) return "";
    const d = Date.now() / 1000 - ts;
    if (I18N.en) {
      if (d < 60) return "just now";
      if (d < 3600) return `${Math.floor(d / 60)} min ago`;
      if (d < 86400) return `${Math.floor(d / 3600)} h ago`;
      return new Date(ts * 1000).toLocaleDateString("en-US");
    }
    if (d < 60) return "только что";
    if (d < 3600) return `${Math.floor(d / 60)} мин назад`;
    if (d < 86400) return `${Math.floor(d / 3600)} ч назад`;
    return new Date(ts * 1000).toLocaleDateString("ru-RU");
  };

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {},
      ...opts,
    });
    if (!res.ok) {
      let msg = res.statusText;
      try { const j = await res.json(); msg = j.detail || msg; } catch (e) {}
      throw new Error(msg);
    }
    const ct = res.headers.get("content-type") || "";
    return ct.includes("application/json") ? res.json() : res.text();
  }

  function showGuestBanner() {
    if (document.getElementById("guestBanner")) return;
    const el = document.createElement("div");
    el.id = "guestBanner";
    el.textContent = "Гостевой режим: можно смотреть библиотеку и AI-тренды. Запуск рендера, настройки, облако и YouTube недоступны.";
    el.style.cssText = "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:9999;max-width:min(720px,92vw);padding:9px 14px;border:1px solid rgba(201,244,90,.28);border-radius:10px;background:rgba(17,21,26,.96);color:#dfe5f2;font-size:12px;line-height:1.4;text-align:center;box-shadow:0 10px 30px rgba(0,0,0,.45);";
    document.body.appendChild(el);
  }

  function toast(text, kind = "") {
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.textContent = text;
    $("#toasts").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateY(8px)"; el.style.transition = ".3s"; }, 3800);
    setTimeout(() => el.remove(), 4300);
  }

  const STAGE = {
    start: "Подготовка", download: "Скачивание", transcribe: "Распознавание речи",
    analyze: "Анализ звука", segment: "Поиск лучших моментов", render: "Рендер клипов",
    finalize: "Завершение", done: "Готово",
  };
  const STATUS = {
    queued: "в очереди", running: "работает", done: "готово", failed: "ошибка",
    canceled: "отменено", new: "новый", downloading: "скачивание",
    transcribing: "распознавание", analyzing: "анализ", rendering: "рендер",
  };

  // ---------------------------------------------------------------- router
  function go(page) {
    currentPage = page;
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
    $$(".page").forEach((p) => p.classList.toggle("hidden", p.id !== "page-" + page));
    const titles = {
      new: ["Новый проект", "Ссылка на стрим, и через пару минут готовые Shorts"],
      jobs: ["Очередь", "Прогресс обработки в реальном времени"],
      lib: ["Библиотека", "Готовые вертикальные клипы с субтитрами"],
      trends: ["AI-тренды", "Что сейчас заходит в YouTube Shorts и что выкладывать"],
      settings: ["Настройки", "Модели, качество, облако, YouTube и AI"],
    };
    $("#pageTitle").textContent = titles[page][0];
    $("#pageSub").textContent = titles[page][1];
    location.hash = page;
    if (page === "lib") renderLibrary();
    if (page === "settings") {
      renderSettings();
      loadYoutube(true);
      startYoutubePolling();
    }
    if (page === "jobs") renderJobs();
    if (page === "trends") {
      loadTrends().then((t) => {
        if (t && t.status === "running") startTrendPolling();
      });
    } else {
      stopTrendPolling();
    }
  }

  // ---------------------------------------------------------------- state
  async function refresh(force = false) {
    try {
      const s = await api("/api/state");
      Object.assign(state, s);
      if (s.guest) showGuestBanner();
      renderSystem();
      renderRecent();
      renderJobs();
      renderLibrary(force);
      if (currentPage === "settings") {
        renderSettingsValues();
        renderSystemInfo();
        renderCloudStatus();
        renderYoutube();
      }
    } catch (e) {
      console.warn("state error", e);
    }
  }

  // ---------------------------------------------------------------- system
  function renderSystem() {
    const sys = state.system || {};
    const gpu = $("#gpuChip");
    if (sys.gpu) {
      gpu.className = "chip ok";
      gpu.querySelector("span").textContent = sys.gpu.split(",")[0];
    } else {
      gpu.className = "chip";
      gpu.querySelector("span").textContent = "CPU";
    }
    const cl = $("#cloudChip");
    const remote = state.settings.cloud_remote;
    if (remote) {
      cl.className = "chip ok";
      cl.querySelector("span").textContent = remote;
    } else {
      cl.className = "chip";
      cl.querySelector("span").textContent = "Без облака";
    }
    const disk = $("#diskChip");
    if (sys.disk_free_gb != null) disk.querySelector("span").textContent = `Свободно ${sys.disk_free_gb} ГБ`;
    else disk.classList.add("hidden");

    const running = state.jobs.filter((j) => j.status === "running" || j.status === "queued").length;
    const jb = $("#jobsBadge");
    jb.textContent = running;
    jb.classList.toggle("hidden", !running);
    jb.classList.toggle("live", running > 0);
    const cb = $("#clipsBadge");
    cb.textContent = state.clips.length;
    cb.classList.toggle("hidden", !state.clips.length);
  }

  // ---------------------------------------------------------------- recent
  function renderRecent() {
    const el = $("#recentList");
    const sig = state.projects.map((p) => p.id + p.status + p.clips_count).join("|");
    if (sig === projectsSig) return;
    projectsSig = sig;
    if (!state.projects.length) {
      el.innerHTML = '<div class="empty">Пока пусто. Запусти первый проект.</div>';
      return;
    }
    el.innerHTML = state.projects.slice(0, 6).map((p) => {
      const meta = p.meta || {};
      const thumb = meta.thumbnail ? `<img class="recent-thumb" src="${esc(meta.thumbnail)}" loading="lazy" onerror="this.style.display='none'">` : '<div class="recent-thumb"></div>';
      return `<div class="recent-item" data-project="${p.id}">
        ${thumb}
        <div class="recent-main">
          <b>${esc(p.title || "Без названия")}</b>
          <span>${fmtDur(p.duration)} · ${p.clips_count} клипов · ${fmtAgo(p.created_at)}</span>
        </div>
        <span class="status-pill ${esc(p.status)}">${STATUS[p.status] || p.status}</span>
      </div>`;
    }).join("");
    $$("#recentList .recent-item").forEach((it) => {
      it.onclick = () => { libProject = it.dataset.project; $("#libProject").value = libProject; go("lib"); renderLibrary(true); };
    });
  }

  // ---------------------------------------------------------------- jobs
  function renderJobs() {
    const wrap = $("#jobsList");
    const jobs = state.jobs.slice(0, 40);
    if (!jobs.length) {
      wrap.innerHTML = '<div class="empty">Очередь пуста. Запусти нарезку на вкладке «Новый проект».</div>';
      jobEls.clear();
      return;
    }
    const emptyEl = wrap.querySelector(".empty");
    if (emptyEl) emptyEl.remove();
    const ids = new Set(jobs.map((j) => j.id));
    for (const [id, el] of jobEls) {
      if (!ids.has(id)) { el.card.remove(); jobEls.delete(id); }
    }
    jobs.forEach((job, idx) => {
      let ref = jobEls.get(job.id);
      if (!ref) {
        const card = document.createElement("div");
        card.className = "card job-card";
        card.innerHTML = `
          <div class="job-top">
            <h3></h3>
            <span class="status-pill"></span>
          </div>
          <div class="job-stage"><span class="pct"></span><span class="msg"></span></div>
          <div class="progress"><i></i></div>
          <div class="job-actions">
            <button class="btn ghost sm act-log">Лог</button>
            <button class="btn ghost sm act-resume hidden">Продолжить</button>
            <button class="btn ghost sm act-cancel">Отменить</button>
            <button class="btn ghost sm act-retry hidden">Пересобрать</button>
            <button class="btn ghost sm act-del" title="Удалить из очереди">✕</button>
          </div>
          <div class="job-log hidden"></div>
        `;
        wrap.appendChild(card);
        ref = {
          card,
          title: $("h3", card),
          status: $(".status-pill", card),
          pct: $(".pct", card),
          msg: $(".msg", card),
          bar: $(".progress i", card),
          log: $(".job-log", card),
          cancel: $(".act-cancel", card),
          resumeBtn: $(".act-resume", card),
          retry: $(".act-retry", card),
          del: $(".act-del", card),
          logBtn: $(".act-log", card),
        };
        $(".act-log", card).onclick = () => toggleLog(job.id, ref);
        $(".act-cancel", card).onclick = async () => {
          await api(`/api/jobs/${job.id}/cancel`, { method: "POST" });
          toast("Задача отменяется…");
          refresh(true);
        };
        $(".act-resume", card).onclick = async () => {
          await api(`/api/jobs/${job.id}/resume`, { method: "POST" });
          toast("Продолжаем: скачанное и расшифровка сохранятся", "ok");
          refresh(true);
        };
        $(".act-retry", card).onclick = async () => {
          await api(`/api/jobs/${job.id}/retry`, { method: "POST" });
          toast("Задача поставлена в очередь", "ok");
          refresh(true);
        };
        $(".act-del", card).onclick = async () => {
          if (!confirm("Удалить задачу из очереди? Готовые клипы и проект останутся.")) return;
          await api(`/api/jobs/${job.id}`, { method: "DELETE" });
          jobEls.delete(job.id);
          card.remove();
          toast("Удалено из очереди");
          refresh(true);
        };
        jobEls.set(job.id, ref);
      }
      const p = state.projects.find((x) => x.id === job.project_id);
      ref.title.textContent = p ? p.title || "Проект" : "Проект";
      ref.status.textContent = STATUS[job.status] || job.status;
      ref.status.className = "status-pill " + job.status;
      const pct = Math.round((job.progress || 0) * 100);
      ref.pct.textContent = job.status === "done" ? "100%" : pct + "%";
      const stage = STAGE[job.stage] || job.stage || "";
      ref.msg.textContent = job.status === "failed" ? (job.error || "Ошибка") : (job.message || stage);
      ref.bar.style.width = (job.status === "done" ? 100 : pct) + "%";
      ref.cancel.classList.toggle("hidden", !["queued", "running"].includes(job.status));
      ref.resumeBtn.classList.toggle("hidden", !["canceled", "failed"].includes(job.status));
      ref.retry.classList.toggle("hidden", job.status !== "done");
      ref.del.classList.toggle("hidden", job.status === "running");
      if (openLogs.has(job.id)) {
        ref.log.classList.remove("hidden");
        if (!ref.lastLog || Date.now() - ref.lastLog > 1800) {
          ref.lastLog = Date.now();
          api(`/api/jobs/${job.id}/log`).then((r) => {
            ref.log.textContent = r.log || "…";
            ref.log.scrollTop = ref.log.scrollHeight;
          }).catch(() => {});
        }
      }
    });
  }

  function toggleLog(id, ref) {
    if (openLogs.has(id)) {
      openLogs.delete(id);
      ref.log.classList.add("hidden");
    } else {
      openLogs.add(id);
      ref.log.classList.remove("hidden");
      ref.lastLog = 0;
      renderJobs();
    }
  }

  // ---------------------------------------------------------------- AI trends
  function fmtViews(n) {
    n = Number(n) || 0;
    if (I18N.en) {
      if (n >= 1e9) return (n / 1e9).toFixed(1) + "B";
      if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M";
      if (n >= 1e3) return Math.round(n / 1e3) + "K";
      return String(n);
    }
    if (n >= 1e9) return (n / 1e9).toFixed(1).replace(".", ",") + " млрд";
    if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(".", ",") + " млн";
    if (n >= 1e3) return Math.round(n / 1e3) + " тыс";
    return String(n);
  }

  function fmtAge(h, fallback) {
    if (h == null) return fallback || (I18N.en ? "n/a" : "н/д");
    if (I18N.en) {
      if (h < 1) return Math.max(1, Math.round(h * 60)) + " min";
      if (h < 24) return Math.round(h) + " h";
      const days = h / 24;
      if (days < 30) return Math.round(days) + " d";
      if (days < 365) return Math.round(days / 30) + " mo";
      return (days / 365).toFixed(days < 730 ? 1 : 0) + " y";
    }
    if (h < 1) return Math.max(1, Math.round(h * 60)) + " мин";
    if (h < 24) return Math.round(h) + " ч";
    const d = h / 24;
    if (d < 30) return Math.round(d) + " дн";
    if (d < 365) return Math.round(d / 30) + " мес";
    return (d / 365).toFixed(d < 730 ? 1 : 0).replace(".", ",") + " г";
  }

  function fmtDuration(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return h
      ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
      : `${m}:${String(s).padStart(2, "0")}`;
  }

  function mdInline(text) {
    let s = esc(text);
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/(^|\s)(#[\w\u0400-\u04FF]+)/g, '$1<span class="md-tag">$2</span>');
    return s;
  }

  function mdToHtml(md) {
    const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let list = null;
    let para = [];
    const flushPara = () => {
      if (para.length) {
        out.push(`<p>${para.map(mdInline).join("<br>")}</p>`);
        para = [];
      }
    };
    const flushList = () => {
      if (list) {
        out.push(`<${list.tag}>${list.items.map((i) => `<li>${i}</li>`).join("")}</${list.tag}>`);
        list = null;
      }
    };
    for (const raw of lines) {
      const line = raw.trimEnd();
      if (!line.trim()) { flushPara(); flushList(); continue; }
      const h = line.match(/^(#{1,6})\s+(.*)$/);
      if (h) { flushPara(); flushList(); out.push(`<h4>${mdInline(h[2])}</h4>`); continue; }
      const ul = line.match(/^\s*[-*•]\s+(.*)$/);
      if (ul) {
        flushPara();
        if (!list || list.tag !== "ul") { flushList(); list = { tag: "ul", items: [] }; }
        list.items.push(mdInline(ul[1]));
        continue;
      }
      const ol = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
      if (ol) {
        flushPara();
        flushList();
        out.push(`<p class="md-step"><span class="md-num">${ol[1]}.</span><span>${mdInline(ol[2])}</span></p>`);
        continue;
      }
      if (line.startsWith("> ")) { flushPara(); flushList(); out.push(`<blockquote>${mdInline(line.slice(2))}</blockquote>`); continue; }
      if (/^[-*_]{3,}$/.test(line.trim())) { flushPara(); flushList(); out.push("<hr>"); continue; }
      para.push(line.trim());
    }
    flushPara();
    flushList();
    return out.join("");
  }

  function potClass(value) {
    const v = String(value || "").toLowerCase();
    if (v.startsWith("выс")) return "high";
    if (v.startsWith("сред")) return "mid";
    return "low";
  }

  function initials(name) {
    const parts = String(name || "?").replace(/[^\p{L}\p{N} ]/gu, "").trim().split(/\s+/);
    return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "?";
  }

  function renderTrends(t) {
    if (!t) return;
    const running = t.status === "running";
    $("#trendRun").disabled = running;
    $("#trendCancel").classList.toggle("hidden", !running);
    $("#trendProgress").classList.toggle("hidden", !running);
    $("#trendModel").textContent = t.model || "локальная";
    const pct = Math.max(0, Math.min(100, Math.round((t.progress || 0) * 100)));
    $("#trendBar").style.width = pct + "%";
    $("#trendPct").textContent = pct + "%";
    $("#trendStage").textContent = t.message || (running ? "Работаем…" : "");

    const stats = t.stats || {};
    const cells = $$("#trendStats .trend-stat b");
    if (cells.length >= 4) {
      cells[0].textContent = stats.videos ? String(stats.videos) : "—";
      cells[1].textContent = stats.queries ? String(stats.queries) : "—";
      cells[2].textContent = stats.channels ? String(stats.channels) : "—";
      cells[3].textContent = stats.sources ? String(stats.sources) : "—";
    }

    const rep = t.report;
    const status = t.status || "";
    $("#trendEmpty").classList.toggle("hidden", !!rep || running);
    $("#trendReport").classList.toggle("hidden", !rep);

    // Empty state doubles as the failure/cancel notice, so a run that dies
    // before producing a report still explains itself instead of staying blank.
    if (!rep && !running) {
      const title = $("#trendEmptyTitle");
      const text = $("#trendEmptyText");
      if (status === "error") {
        title.textContent = "Не удалось собрать отчёт";
        text.textContent = t.error || "Проверь интернет и попробуй ещё раз.";
      } else if (status === "canceled") {
        title.textContent = "Анализ отменён";
        text.textContent = "Данные не потеряны — можно запустить анализ заново в любой момент.";
      } else {
        title.textContent = "Отчёта пока нет";
        text.textContent = "Нажми «Анализировать Shorts» или впиши тему — соберём актуальную выдачу и покажем, какие темы и каналы растут.";
      }
    }

    if (status === "error" && trendStatus !== "error") {
      toast("Не удалось собрать отчёт" + (t.error ? ": " + t.error : ""), "err");
    }
    trendStatus = status;

    if (!rep) { trendSig = ""; return; }
    $("#trendReport").classList.toggle("stale", running);

    const sig = String(rep.generated_at || "") + "|" + (rep.llm_ok ? "1" : "0");
    if (sig === trendSig) return;
    trendSig = sig;

    $("#trendWhen").textContent = [
      rep.generated_at
        ? new Date(rep.generated_at * 1000).toLocaleString(I18N.en ? "en-US" : "ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
        : "",
      rep.topic
        ? I18N.t(
            `тема: ${rep.topic} · ${rep.period_days || 7} дн.`,
            `topic: ${rep.topic} · ${rep.period_days || 7} days`,
          )
        : "",
    ].filter(Boolean).join(" · ");
    if (rep.topic && !$("#trendKeywords").value) $("#trendKeywords").value = rep.topic;
    $("#trendSummary").innerHTML = mdToHtml(rep.summary || "");
    $("#trendAnalysis").innerHTML = mdToHtml(rep.analysis || "");
    $("#trendCreatorsHint").textContent = `${rep.stats?.channels || 0} каналов в выборке`;

    $("#trendTopics").innerHTML = (rep.topics || []).map((topic) => `
      <div class="topic-item">
        <div class="topic-top">
          <span class="topic-name">#${esc(topic.name)}</span>
          <span class="topic-potential ${potClass(topic.potential)}">${esc(topic.potential || "")}</span>
        </div>
        <div class="topic-meta">${topic.recent} свежих · ${fmtViews(topic.views)} просмотров</div>
        ${(topic.examples || []).slice(0, 2).map((x) => `<div class="topic-example">${esc(x)}</div>`).join("")}
      </div>
    `).join("") || '<div class="empty">Тем пока мало</div>';

    $("#trendCreators").innerHTML = (rep.creators || []).map((c) => `
      <a class="creator-card" href="${esc(c.url || "#")}" target="_blank" rel="noopener">
        <span class="creator-avatar">${esc(initials(c.name))}</span>
        <span class="creator-body">
          <b>${esc(c.name)}</b>
          <span>${c.videos} ролик(а) · ${fmtViews(c.views)} просмотров</span>
          <em>«${esc((c.title || "").slice(0, 64))}»</em>
        </span>
      </a>
    `).join("") || '<div class="empty">Не удалось определить каналы</div>';

    $("#trendVideos").innerHTML = (rep.videos || []).map((v) => `
      <a class="trend-video" href="${esc(v.url)}" target="_blank" rel="noopener">
        <span class="tv-thumb"><img src="${esc(v.thumb)}" alt="" referrerpolicy="no-referrer" onerror="this.style.display='none'"><i>▶</i></span>
        <span class="tv-body">
          <b>${esc(v.title)}</b>
          <span>${v.channel ? esc(v.channel) + " · " : ""}${fmtViews(v.views)} · ${fmtAge(v.age_hours, rep.custom ? I18N.t("за неделю", "last week") : null)}</span>
        </span>
      </a>
    `).join("") || '<div class="empty">Пока нет свежих хитов</div>';

    const sources = rep.sources || [];
    $("#trendSourcesHint").textContent = sources.length
      ? `${sources.length} роликов · можно скачать`
      : "пока нет подборки";
    $("#trendSources").innerHTML = sources.map((v) => `
      <article class="source-card">
        <a class="source-thumb" href="${esc(v.url)}" target="_blank" rel="noopener">
          <img src="${esc(v.thumb)}" alt="" referrerpolicy="no-referrer" onerror="this.style.display='none'">
          <i>${esc(fmtDuration(v.duration))}</i>
        </a>
        <div class="source-body">
          <b>${esc(v.title)}</b>
          <span>${v.channel ? esc(v.channel) + " · " : ""}${fmtViews(v.views)} · ${fmtAge(v.age_hours, rep.custom ? I18N.t("за неделю", "last week") : null)}</span>
          <div class="source-actions">
            <button class="btn sm primary" type="button" data-source-url="${esc(v.url)}">Взять в нарезку</button>
            <a class="btn sm ghost" href="${esc(v.url)}" target="_blank" rel="noopener">YouTube</a>
          </div>
        </div>
      </article>
    `).join("") || '<div class="empty">Подборка появится после нового анализа</div>';

    $("#trendFoot").innerHTML = [
      `Собрано <b>${rep.stats?.videos || 0}</b> Shorts`,
      `свежих <b>${rep.stats?.recent || 0}</b>`,
      `каналов <b>${rep.stats?.channels || 0}</b>`,
      rep.llm_ok ? `отчёт: <b>${esc(rep.model || "локальная модель")}</b>` : "разбор: <b>автоматический</b>",
    ].join(" · ");
  }

  async function loadTrends() {
    try {
      const t = await api("/api/trends");
      renderTrends(t);
      return t;
    } catch (e) {
      console.warn("trends error", e);
      return null;
    }
  }

  function startTrendPolling() {
    if (trendTimer) return;
    trendTimer = setInterval(async () => {
      const t = await loadTrends();
      if (!t || t.status !== "running") stopTrendPolling();
    }, 1200);
  }

  function stopTrendPolling() {
    if (trendTimer) {
      clearInterval(trendTimer);
      trendTimer = null;
    }
  }

  // ---------------------------------------------------------------- library
  function clipFiltered() {
    let list = state.clips;
    if (libProject) list = list.filter((c) => c.project_id === libProject);
    if (libFilter) {
      const q = libFilter.toLowerCase();
      list = list.filter((c) => (c.title || "").toLowerCase().includes(q) || (c.text || "").toLowerCase().includes(q));
    }
    return list;
  }

  function renderLibrary(force = false) {
    const el = $("#clipsGrid");
    const sel = $("#libProject");
    const projSig = state.projects.map((p) => p.id + p.title).join("|");
    if (sel.dataset.sig !== projSig) {
      sel.dataset.sig = projSig;
      const cur = libProject;
      sel.innerHTML = '<option value="">Все проекты</option>' + state.projects.map((p) =>
        `<option value="${p.id}">${esc(p.title || "Проект")} (${p.clips_count})</option>`).join("");
      sel.value = cur;
    }
    const list = clipFiltered();
    const sig = list.map((c) => c.id + c.title + c.cloud_status + c.youtube_status + (c.youtube_progress || 0)).join("|") + "|" + libProject + "|" + libFilter;
    if (!force && sig === clipsSig) { $("#libCount").textContent = `${list.length} клипов`; return; }
    clipsSig = sig;
    $("#libCount").textContent = `${list.length} клипов`;
    if (!list.length) {
      el.innerHTML = '<div class="empty">Клипов пока нет. Запусти нарезку, готовые фрагменты появятся здесь.</div>';
      return;
    }
    el.innerHTML = list.map((c) => {
      const p = state.projects.find((x) => x.id === c.project_id);
      const cloudCls = c.cloud_status === "uploaded" ? "" : "off";
      const yt = c.youtube_status || "none";
      const ytTitle = yt === "uploaded" ? "Опубликовано на YouTube"
        : yt === "uploading" ? `Публикуется: ${Math.round(c.youtube_progress || 0)}%`
        : yt === "queued" ? "В очереди на YouTube"
        : yt === "error" ? `Ошибка YouTube: ${c.youtube_error || "неизвестно"}`
        : "Не опубликовано на YouTube";
      const ytBadge = yt === "none" ? "" : `<span class="clip-yt ${yt}" title="${esc(ytTitle)}">
        <svg viewBox="0 0 24 24"><rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="M10.2 9.4l5 2.6-5 2.6z"/></svg>
        ${yt === "uploading" ? `<b>${Math.round(c.youtube_progress || 0)}%</b>` : ""}
      </span>`;
      return `<div class="clip-card" data-id="${c.id}">
        <div class="clip-media" data-open>
          ${c.thumb_url ? `<img src="${c.thumb_url}" loading="lazy" alt="">` : ""}
          <video muted loop playsinline preload="none"></video>
          <span class="clip-score">★ ${(c.score || 0).toFixed(1)}</span>
          <span class="clip-dur">${fmtDur(c.duration)}</span>
          <span class="clip-cloud ${cloudCls}" title="${c.cloud_status === "uploaded" ? "В облаке" : "Локально"}">
            <svg viewBox="0 0 24 24"><path d="M7.5 18a4.3 4.3 0 0 1-.6-8.5 5.6 5.6 0 0 1 10.7-1.1A4.4 4.4 0 0 1 17 17.9"/><path d="M7.5 18H17"/></svg>
          </span>
          ${ytBadge}
        </div>
        <div class="clip-body">
          <div class="clip-title">${esc(c.title || "Фрагмент")}</div>
          <div class="clip-sub">${esc(p ? (p.title || "").slice(0, 28) : "")} · ${fmtDur(c.start)}</div>
          <div class="clip-actions">
            <a class="icon-btn" href="${c.download_url}" title="Скачать" download>
              <svg viewBox="0 0 24 24"><path d="M12 4v10.5m0 0l-3.6-3.6M12 14.5l3.6-3.6"/><path d="M5 19.5h14"/></svg>
            </a>
            <button class="icon-btn act-cloud" title="Загрузить в облако">
              <svg viewBox="0 0 24 24"><path d="M12 17V7m0 0l-3.4 3.4M12 7l3.4 3.4"/><path d="M7.5 18a4.3 4.3 0 0 1-.6-8.5 5.6 5.6 0 0 1 10.7-1.1A4.4 4.4 0 0 1 17 17.9"/></svg>
            </button>
            <button class="icon-btn act-yt ${yt === "uploaded" ? "on" : ""}" title="${esc(ytTitle)}">
              <svg viewBox="0 0 24 24"><rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="M10.2 9.4l5 2.6-5 2.6z"/></svg>
            </button>
            <button class="icon-btn danger act-del" title="Удалить">
              <svg viewBox="0 0 24 24"><path d="M4.5 7h15"/><path d="M9.5 7V5.3a1.3 1.3 0 0 1 1.3-1.3h2.4a1.3 1.3 0 0 1 1.3 1.3V7"/><path d="M6.5 7l.9 11.3a1.8 1.8 0 0 0 1.8 1.7h5.6a1.8 1.8 0 0 0 1.8-1.7L17.5 7"/></svg>
            </button>
          </div>
        </div>
      </div>`;
    }).join("");

    $$(".clip-card", el).forEach((card) => {
      const clip = state.clips.find((c) => c.id === card.dataset.id);
      const media = $(".clip-media", card);
      const video = $("video", media);
      media.onmouseenter = () => {
        if (!clip || !clip.exists) return;
        if (!video.src) video.src = clip.url;
        video.play().then(() => video.classList.add("playing")).catch(() => {});
      };
      media.onmouseleave = () => {
        video.pause();
        video.classList.remove("playing");
      };
      media.onclick = () => openModal(clip);
      $(".act-del", card).onclick = async (e) => {
        e.stopPropagation();
        if (!confirm("Удалить этот клип?")) return;
        await api(`/api/clips/${clip.id}`, { method: "DELETE" });
        toast("Клип удалён");
        refresh(true);
      };
      $(".act-cloud", card).onclick = async (e) => {
        e.stopPropagation();
        try {
          await api(`/api/clips/${clip.id}/upload`, { method: "POST" });
          toast("Загружено в облако", "ok");
          refresh(true);
        } catch (err) {
          toast("Облако: " + err.message, "err");
        }
      };
      $(".act-yt", card).onclick = async (e) => {
        e.stopPropagation();
        if (clip.youtube_status === "uploaded" && clip.youtube_url) {
          window.open(clip.youtube_url, "_blank");
          return;
        }
        try {
          await api(`/api/clips/${clip.id}/youtube`, { method: "POST" });
          toast("Клип в очереди на YouTube", "ok");
          refresh(true);
        } catch (err) {
          toast("YouTube: " + err.message, "err");
        }
      };
    });
  }

  // ---------------------------------------------------------------- modal
  function openModal(clip) {
    if (!clip) return;
    modalClip = clip;
    const m = $("#modal");
    m.classList.remove("hidden");
    const v = $("#modalVideo");
    v.src = clip.url;
    v.play().catch(() => {});
    $("#modalTitle").value = clip.title || "";
    $("#modalDownload").href = clip.download_url;
    const p = state.projects.find((x) => x.id === clip.project_id);
    const ytMeta = clip.youtube_status === "uploaded" ? "▶ на YouTube"
      : clip.youtube_status === "uploading" ? `▶ публикуется ${Math.round(clip.youtube_progress || 0)}%`
      : clip.youtube_status === "queued" ? "▶ в очереди"
      : clip.youtube_status === "error" ? "▶ ошибка YouTube"
      : "";
    $("#modalMeta").innerHTML = `
      <span>${fmtDur(clip.duration)}</span>
      <span>★ ${(clip.score || 0).toFixed(1)}</span>
      <span>${fmtDur(clip.start)} → ${fmtDur(clip.end)}</span>
      <span>${esc(p ? p.title || "" : "")}</span>
      <span>${clip.cloud_status === "uploaded" ? "☁ в облаке" : "на диске"}</span>
      ${ytMeta ? `<span>${ytMeta}</span>` : ""}`;
    $("#modalText").textContent = clip.text || "Нет текста";
    const clipMeta = clip.meta || {};
    $("#modalDescription").value = clipMeta.yt_description || "";
    $("#modalTags").value = Array.isArray(clipMeta.yt_tags)
      ? clipMeta.yt_tags.join(", ")
      : (clipMeta.yt_tags || "");
    $("#modalLang").value = clipMeta.yt_language || "";
    $("#modalSaveMeta").onclick = async () => {
      try {
        await api(`/api/clips/${clip.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            description: $("#modalDescription").value,
            tags: $("#modalTags").value,
          }),
        });
        toast("Описание и теги сохранены", "ok");
        refresh(true);
      } catch (e) { toast("Не сохранилось: " + e.message, "err"); }
    };
    $("#modalRegen").onclick = async () => {
      const btn = $("#modalRegen");
      btn.disabled = true;
      try {
        const r = await api(`/api/clips/${clip.id}/metadata`, {
          method: "POST",
          body: JSON.stringify({ language: $("#modalLang").value || null }),
        });
        const m = (r.clip && r.clip.meta) || {};
        $("#modalDescription").value = m.yt_description || "";
        $("#modalTags").value = Array.isArray(m.yt_tags) ? m.yt_tags.join(", ") : "";
        if (m.yt_language) $("#modalLang").value = m.yt_language;
        toast("ИИ обновил описание и теги", "ok");
        refresh(true);
      } catch (e) {
        toast("ИИ: " + e.message, "err");
      } finally {
        btn.disabled = false;
      }
    };
    const ytBtn = $("#modalYoutube");
    if (clip.youtube_status === "uploaded" && clip.youtube_url) {
      ytBtn.textContent = "Открыть на YouTube";
      ytBtn.onclick = () => window.open(clip.youtube_url, "_blank");
    } else {
      ytBtn.textContent = "На YouTube";
      ytBtn.onclick = async () => {
        try {
          await api(`/api/clips/${clip.id}/youtube`, { method: "POST" });
          toast("Клип в очереди на YouTube", "ok");
          refresh(true);
        } catch (e) { toast("YouTube: " + e.message, "err"); }
      };
    }
    $("#modalDelete").onclick = async () => {
      if (!confirm("Удалить клип?")) return;
      await api(`/api/clips/${clip.id}`, { method: "DELETE" });
      closeModal();
      toast("Клип удалён");
      refresh(true);
    };
    $("#modalCloud").onclick = async () => {
      try {
        await api(`/api/clips/${clip.id}/upload`, { method: "POST" });
        toast("Загружено в облако", "ok");
        refresh(true);
      } catch (e) { toast("Облако: " + e.message, "err"); }
    };
    $("#modalTitle").onblur = async () => {
      const title = $("#modalTitle").value.trim();
      if (!title || title === clip.title) return;
      await api(`/api/clips/${clip.id}`, { method: "PATCH", body: JSON.stringify({ title }) });
      toast("Название сохранено");
      refresh(true);
    };
  }
  function closeModal() {
    $("#modal").classList.add("hidden");
    const v = $("#modalVideo");
    v.pause(); v.removeAttribute("src"); v.load();
    modalClip = null;
  }

  // ---------------------------------------------------------------- settings
  function renderSettings() {
    renderSettingsValues();
    renderSystemInfo();
    renderCloudStatus();
    renderYoutube();
  }

  async function loadYoutube(force = false) {
    try {
      state.youtube = await api("/api/youtube/status");
      renderYoutube();
    } catch (e) {
      console.warn("youtube status", e);
    }
  }

  function startYoutubePolling() {
    if (ytPoll) return;
    ytPoll = setInterval(() => {
      if (currentPage === "settings") loadYoutube();
    }, 2500);
  }

  const fmtCount = (n) => {
    if (n == null || n === "") return "";
    n = Number(n);
    if (!isFinite(n)) return "";
    if (I18N.en) {
      if (n >= 1e6) return (n / 1e6).toFixed(1).replace(".0", "") + "M";
      if (n >= 1e3) return (n / 1e3).toFixed(1).replace(".0", "") + "K";
      return String(n);
    }
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace(".0", "") + " млн";
    if (n >= 1e3) return (n / 1e3).toFixed(1).replace(".0", "") + " тыс.";
    return String(n);
  };

  function renderYoutube() {
    const y = state.youtube;
    if (!y) return;
    const ch = y.channel || null;
    $("#ytChannelName").textContent = ch ? ch.title : "Канал не подключён";
    let meta = "Подключи аккаунт, чтобы публиковать клипы";
    if (ch) {
      const bits = [];
      if (ch.handle) bits.push(ch.handle);
      if (ch.subscribers != null) bits.push(fmtCount(ch.subscribers) + " подписчиков");
      if (ch.videos != null) bits.push(fmtCount(ch.videos) + " видео");
      meta = bits.join(" · ") || "Канал подключён";
    } else if (y.configured) {
      meta = "Ключи сохранены — осталось войти в Google";
    }
    $("#ytChannelMeta").textContent = meta;

    const avatar = $("#ytAvatar");
    const src = ch && ch.thumbnail ? ch.thumbnail : "";
    if (avatar.dataset.src !== src) {
      avatar.dataset.src = src;
      avatar.innerHTML = src
        ? `<img src="${esc(src)}" alt="">`
        : `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5.5" width="18" height="13" rx="4"/><path d="M10.4 9.6l4.6 2.4-4.6 2.4z"/></svg>`;
    }

    $("#ytConnectBtn").textContent = ch ? "Переподключить" : "Подключить канал";
    $("#ytConnectBtn").classList.toggle("hidden", false);
    $("#ytDisconnectBtn").classList.toggle("hidden", !ch);
    const showSetup = !y.configured || ytKeysOpen;
    $("#ytSetup").classList.toggle("hidden", !showSetup);
    $("#ytKeysClose").classList.toggle("hidden", !y.configured || !ytKeysOpen);
    $("#ytKeysToggle").textContent = y.configured ? "Ключи OAuth" : "Ключи OAuth";
    $("#ytRedirect").textContent = y.redirect_uri || "";

    const st = $("#ytStatus");
    const up = y.uploader || {};
    const current = up.current ? state.clips.find((c) => c.id === up.current) : null;
    if (current) {
      st.className = "cloud-status ok";
      st.textContent = `Публикуется: ${current.title || "клип"} · ${Math.round(up.progress || 0)}%`;
    } else if (up.queued) {
      st.className = "cloud-status";
      st.textContent = `В очереди на YouTube: ${up.queued}`;
    } else if (!y.configured) {
      st.className = "cloud-status";
      st.textContent = "Ключи OAuth не заданы — публикация выключена";
    } else if (!y.authorized) {
      st.className = "cloud-status bad";
      st.textContent = y.last_error || "Канал не подключён";
    } else if (y.last_error) {
      st.className = "cloud-status bad";
      st.textContent = y.last_error;
    } else {
      st.className = "cloud-status ok";
      st.textContent = (ch ? `Канал «${ch.title}» готов` : "Канал подключён") +
        " · публикация по кнопке";
    }
    $("#ytSync").disabled = !y.authorized;
    $("#ytSync").title = y.authorized ? "" : "Сначала подключи канал";
  }

  function renderCloudStatus() {
    const st = $("#cloudStatus");
    if (!st) return;
    const s = state.settings || {};
    const remote = s.cloud_remote || "";
    if (st.dataset.remote === remote) return;
    st.dataset.remote = remote;
    if (remote) {
      st.className = "cloud-status ok";
      st.textContent = `${remote} · папка ${s.cloud_path || "ShortsForge"}`;
    } else {
      st.className = "cloud-status";
      st.textContent = "rclone не настроен";
    }
  }

  function renderSettingsValues() {
    const s = state.settings || {};
    $$("[data-set]").forEach((el) => {
      const key = el.dataset.set;
      if (!(key in s)) return;
      if (el.tagName === "SELECT") {
        if (key === "cloud_remote") {
          const remotes = (state.system.remotes || []);
          const cur = s[key] || "";
          el.innerHTML = '<option value="">не выбрано</option>' +
            remotes.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("") +
            (cur && !remotes.includes(cur) ? `<option value="${esc(cur)}">${esc(cur)}</option>` : "");
        }
        if (el.value !== String(s[key])) el.value = s[key];
      } else if (el.type === "checkbox") {
        el.checked = !!s[key];
      } else if (document.activeElement !== el) {
        el.value = s[key] ?? "";
      }
    });
    $("#workDir").textContent = s.work_dir || "";
    $("#libDir").textContent = s.library_dir || "";
    const oll = state.system.ollama || [];
    const st = $("#ollamaStatus");
    if (oll.length) {
      st.className = "cloud-status ok";
      st.textContent = "Ollama доступна · модели: " + oll.join(", ");
    } else {
      st.className = "cloud-status bad";
      st.textContent = "Ollama не найдена. AI-ранжирование будет отключено (нарезка продолжит работать на эвристике).";
    }
  }

  function renderSystemInfo() {
    const sys = state.system || {};
    const rows = [
      ["GPU", sys.gpu || "нет"],
      ["Свободно на диске", sys.disk_free_gb != null ? sys.disk_free_gb + " ГБ" : "нет"],
      ["ffmpeg", sys.ffmpeg || "нет"],
      ["rclone", sys.rclone ? "есть" : "нет"],
      ["Облака rclone", (sys.remotes || []).join(", ") || "не настроены"],
      ["Ollama", (sys.ollama || []).join(", ") || "не найдена"],
      ["Python", sys.python || "нет"],
    ];
    $("#sysList").innerHTML = rows.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");
  }

  async function saveSetting(key, value) {
    try {
      const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ [key]: value }) });
      state.settings = r.settings;
      toast("Сохранено", "ok");
      renderSystem();
    } catch (e) {
      toast("Ошибка: " + e.message, "err");
    }
  }

  // ---------------------------------------------------------------- new project
  const optVal = (id) => {
    const el = document.getElementById(id);
    return el ? el.value : "";
  };

  function applyPreset(style) {
    const p = PRESET_DEFAULTS[style] || PRESET_DEFAULTS.bold_white;
    $("#optColorText").value = p.text;
    $("#optColorActive").value = p.active;
    $("#optColorOutline").value = p.outline;
    $("#optColorBox").value = p.boxColor;
    $("#optBoxOpacity").value = p.boxOpacity;
    $("#optBoxPadding").value = p.boxPadding;
    $("#optOutline").value = p.outlineW;
    $("#optShadow").value = p.shadow;
    $("#optGlow").value = p.glow;
    $("#optFontFamily").value = p.font;
    $("#optFontWeight").value = p.weight;
    $("#optSpacing").value = p.spacing;
    $("#optAnim").value = p.anim;
    $("#optBox").checked = p.box;
  }

  function setStyle(style, opts = {}) {
    const { apply = true, silent = false } = opts;
    currentStyle = style;
    $$(".style-card").forEach((b) => b.classList.toggle("active", b.dataset.style === style));
    if (apply) applyPreset(style);
    const p = PRESET_DEFAULTS[style] || PRESET_DEFAULTS.bold_white;
    $$(".pv-word").forEach((w) => { w.style.color = ""; });
    const activeWord = $(".pv-word.active");
    if (activeWord) activeWord.style.color = p.active;
    updateFontPreview();
    if (!silent) saveOpts();
  }

  function setFcMode(mode, opts = {}) {
    fcMode = mode;
    $$(".fc-mode").forEach((b) => b.classList.toggle("active", b.dataset.fc === mode));
    updateFcPreview();
    if (!opts.silent) saveOpts();
  }

  function setFcCorner(corner, opts = {}) {
    fcCorner = corner;
    $$("#fcCorner button").forEach((b) => b.classList.toggle("active", b.dataset.corner === corner));
    updateFcPreview();
    if (!opts.silent) saveOpts();
  }

  function hexToRgba(hex, a) {
    const s = String(hex || "#000000").replace("#", "");
    const full = s.length === 3 ? s.split("").map((c) => c + c).join("") : s;
    const n = parseInt(full || "000000", 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${Math.max(0, Math.min(1, a))})`;
  }

  function updateFontPreview() {
    const subs = $("#fpSubs");
    if (!subs) return;
    const fam = optVal("optFontFamily");
    const weight = optVal("optFontWeight");
    const size = +optVal("optFontSize") || 78;
    const spacing = +optVal("optSpacing") || 0;
    const outline = +optVal("optOutline") || 0;
    const shadow = +optVal("optShadow") || 0;
    const glow = +optVal("optGlow") || 0;
    const marginV = +optVal("optMarginV") || 16;
    const text = optVal("optColorText") || "#ffffff";
    const active = optVal("optColorActive") || "#ffd400";
    const outlineColor = optVal("optColorOutline") || "#000000";
    const box = $("#optBox") && $("#optBox").checked;
    const boxColor = optVal("optColorBox") || "#000000";
    const boxOpacity = +optVal("optBoxOpacity") || 0;
    const boxPadding = +optVal("optBoxPadding") || 0;
    const upper = $("#optUpper") && $("#optUpper").checked;
    const anim = optVal("optAnim") || "pop";

    subs.style.fontFamily = CSS_FONTS[fam] || CSS_FONTS.montserrat;
    subs.style.fontWeight = FONT_WEIGHTS[weight] || 800;
    subs.style.fontSize = Math.max(14, Math.round(size * 0.27)) + "px";
    subs.style.letterSpacing = spacing + "px";
    subs.style.textTransform = upper ? "uppercase" : "none";
    subs.style.color = text;
    const act = subs.querySelector(".active");
    if (act) act.style.color = active;
    subs.style.webkitTextStroke = outline > 0
      ? `${Math.max(0.6, outline * 0.18)}px ${outlineColor}` : "0";
    const sh = [];
    if (shadow > 0) sh.push(`${shadow * 0.55}px ${shadow * 0.55}px ${shadow * 0.8}px rgba(0,0,0,.72)`);
    if (glow > 0) {
      sh.push(`0 0 ${glow * 1.7}px ${active}`);
      sh.push(`0 0 ${glow * 3.4}px ${hexToRgba(active, 0.45)}`);
    }
    subs.style.textShadow = sh.join(", ");
    if (box) {
      subs.style.background = hexToRgba(boxColor, boxOpacity / 100);
      subs.style.padding = `${Math.max(4, boxPadding * 0.35)}px ${Math.max(8, boxPadding * 0.5)}px`;
      subs.style.borderRadius = "9px";
    } else {
      subs.style.background = "transparent";
      subs.style.padding = "0";
      subs.style.borderRadius = "0";
    }
    const previewBox = subs.closest(".font-preview");
    const previewH = previewBox ? previewBox.clientHeight : 480;
    subs.style.marginBottom = Math.round(previewH * marginV / 100) + "px";
    subs.dataset.anim = anim;

    const setLabel = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setLabel("fontSizeVal", size);
    setLabel("spacingVal", spacing);
    setLabel("outlineVal", outline);
    setLabel("shadowVal", shadow);
    setLabel("glowVal", glow);
    setLabel("marginVVal", marginV + "%");
    setLabel("maxWordsVal", optVal("optMaxWords"));
    setLabel("boxOpacityVal", boxOpacity + "%");
    setLabel("boxPaddingVal", boxPadding);
    const boxRow = $("#boxRow");
    if (boxRow) {
      boxRow.style.opacity = box ? "1" : ".45";
      boxRow.style.pointerEvents = box ? "" : "none";
    }
  }

  function updateFcPreview() {
    const face = $("#fcPreview .fc-face");
    const game = $("#fcPreview .fc-game");
    if (!face || !game) return;
    const size = +optVal("optFcSize") || 32;
    const split = +optVal("optFcSplit") || 55;
    const hint = $("#fcHint");
    const splitRow = $("#fcSplitRow");
    const cornerRow = $(".fc-corner-row");
    const sizeRow = $("#fcSizeRow");
    if (splitRow) splitRow.style.opacity = fcMode === "split" ? "1" : ".45";
    if (cornerRow) cornerRow.style.opacity = fcMode === "pip" ? "1" : ".45";
    if (sizeRow) sizeRow.style.opacity = fcMode === "split" || fcMode === "off" ? ".45" : "1";

    face.style.display = fcMode === "off" ? "none" : "";
    face.style.left = face.style.right = face.style.top = face.style.bottom = "auto";
    face.style.width = face.style.height = "auto";
    face.style.aspectRatio = "";
    face.style.borderRadius = "9px";
    game.style.inset = "0";

    if (fcMode === "split") {
      face.style.left = "0";
      face.style.right = "0";
      face.style.top = "0";
      face.style.width = "100%";
      face.style.height = split + "%";
      face.style.aspectRatio = "auto";
      face.style.borderRadius = "0 0 10px 10px";
      game.style.top = split + "%";
      game.style.height = (100 - split) + "%";
      game.style.left = "0";
      game.style.right = "0";
      game.style.bottom = "0";
      if (hint) hint.textContent = "лицо сверху, игра снизу — как в референсе";
    } else {
      const pad = 7;
      face.style.width = size + "%";
      face.style.aspectRatio = "16 / 9";
      face.style.left = fcCorner.includes("l") ? pad + "px" : "auto";
      face.style.right = fcCorner.includes("r") ? pad + "px" : "auto";
      face.style.top = fcCorner.includes("t") ? pad + "px" : "auto";
      face.style.bottom = fcCorner.includes("b") ? pad + "px" : "auto";
      if (hint) hint.textContent = fcMode === "auto"
        ? "вебка найдётся автоматически и встанет в свой угол"
        : fcMode === "off"
          ? "обычное кадрирование без вебки"
          : "игра на весь кадр, вебка поверх в углу";
    }
    const setLabel = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setLabel("fcSizeVal", size + "%");
    setLabel("fcSplitVal", split + "%");
  }

  function loadOpts() {
    try {
      const o = JSON.parse(localStorage.getItem("sf_opts") || "{}");
      if (o.count != null) $("#optCount").value = o.count;
      if (o.length) $("#optLength").value = o.length;
      if (o.quality) $("#optQuality").value = o.quality;
      if (o.crop) $("#optCrop").value = o.crop;
      if (o.lang) $("#optLang").value = o.lang;
      if (o.model) $("#optModel").value = o.model;
      if (o.style) setStyle(o.style, { apply: false, silent: true });
      if (o.fcMode) setFcMode(o.fcMode, { silent: true });
      if (o.fcCorner) setFcCorner(o.fcCorner, { silent: true });

      const restore = (id, v) => { const el = document.getElementById(id); if (el && v != null) el.value = v; };
      restore("optFcSize", o.fcSize);
      restore("optFcSplit", o.fcSplit);
      restore("optFontFamily", o.font);
      restore("optFontWeight", o.weight);
      restore("optAnim", o.anim);
      restore("optMaxWords", o.maxWords);
      restore("optFontSize", o.fontSize);
      restore("optSpacing", o.spacing);
      restore("optOutline", o.outline);
      restore("optShadow", o.shadow);
      restore("optGlow", o.glow);
      restore("optMarginV", o.marginV);
      restore("optColorText", o.colorText);
      restore("optColorActive", o.colorActive);
      restore("optColorOutline", o.colorOutline);
      restore("optColorBox", o.colorBox);
      restore("optBoxOpacity", o.boxOpacity);
      restore("optBoxPadding", o.boxPadding);
      if (o.upper != null) $("#optUpper").checked = !!o.upper;
      if (o.box != null) $("#optBox").checked = !!o.box;
      if (o.hook != null) $("#optHook").checked = !!o.hook;
      if (o.llm != null) $("#optLLM").checked = !!o.llm;
    } catch (e) {}
    updateFcPreview();
    updateFontPreview();
  }

  function saveOpts() {
    localStorage.setItem("sf_opts", JSON.stringify({
      count: optVal("optCount"), length: optVal("optLength"),
      quality: optVal("optQuality"), crop: optVal("optCrop"),
      lang: optVal("optLang"), model: optVal("optModel"),
      style: currentStyle,
      fcMode, fcCorner,
      fcSize: optVal("optFcSize"), fcSplit: optVal("optFcSplit"),
      font: optVal("optFontFamily"), weight: optVal("optFontWeight"),
      anim: optVal("optAnim"), maxWords: optVal("optMaxWords"),
      fontSize: optVal("optFontSize"), spacing: optVal("optSpacing"),
      outline: optVal("optOutline"), shadow: optVal("optShadow"),
      glow: optVal("optGlow"), marginV: optVal("optMarginV"),
      colorText: optVal("optColorText"), colorActive: optVal("optColorActive"),
      colorOutline: optVal("optColorOutline"), colorBox: optVal("optColorBox"),
      box: $("#optBox").checked, boxOpacity: optVal("optBoxOpacity"),
      boxPadding: optVal("optBoxPadding"),
      upper: $("#optUpper").checked, hook: $("#optHook").checked, llm: $("#optLLM").checked,
    }));
  }

  function collectOptions() {
    const len = $("#optLength").value.split(",").map(Number);
    return {
      clips_count: +$("#optCount").value,
      clip_min: len[0], clip_max: len[1], clip_target: len[2],
      video_height: +$("#optQuality").value,
      crop_mode: $("#optCrop").value,
      language: $("#optLang").value,
      whisper_model: $("#optModel").value,
      subtitle_style: currentStyle,
      subtitle_font_size: +$("#optFontSize").value,
      subtitle_uppercase: $("#optUpper").checked,
      hook_title: $("#optHook").checked,
      use_llm: $("#optLLM").checked,
      // facecam / gameplay composition
      facecam_mode: fcMode,
      facecam_corner: fcCorner,
      facecam_size: +$("#optFcSize").value,
      facecam_split: +$("#optFcSplit").value,
      // deep subtitle styling
      subtitle_font: $("#optFontFamily").value,
      subtitle_weight: $("#optFontWeight").value,
      subtitle_letter_spacing: +$("#optSpacing").value,
      subtitle_outline_width: +$("#optOutline").value,
      subtitle_shadow: +$("#optShadow").value,
      subtitle_glow: +$("#optGlow").value,
      subtitle_text_color: $("#optColorText").value,
      subtitle_active_color: $("#optColorActive").value,
      subtitle_outline_color: $("#optColorOutline").value,
      subtitle_box: $("#optBox").checked,
      subtitle_box_color: $("#optColorBox").value,
      subtitle_box_opacity: +$("#optBoxOpacity").value,
      subtitle_box_padding: +$("#optBoxPadding").value,
      subtitle_margin_v: +$("#optMarginV").value,
      subtitle_anim: $("#optAnim").value,
      subtitle_max_words: +$("#optMaxWords").value,
    };
  }

  async function startProject(source, title = "") {
    const btn = $("#startBtn");
    btn.disabled = true;
    try {
      const body = { options: collectOptions() };
      if (source.startsWith("http")) body.url = source; else body.path = source;
      if (title) body.title = title;
      await api("/api/projects", { method: "POST", body: JSON.stringify(body) });
      toast("Проект запущен, следи за прогрессом", "ok");
      $("#urlInput").value = "";
      go("jobs");
      refresh(true);
    } catch (e) {
      toast("Ошибка: " + e.message, "err");
    } finally {
      btn.disabled = false;
    }
  }

  async function uploadFile(file) {
    if (!file) return;
    const bar = $("#uploadProgress");
    bar.classList.remove("hidden");
    const fill = $(".bar i", bar);
    const label = $("span", bar);
    const fd = new FormData();
    fd.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        const p = Math.round((e.loaded / e.total) * 100);
        fill.style.width = p + "%";
        label.textContent = `Загрузка ${p}% · ${(e.loaded / 1e9).toFixed(2)} ГБ`;
      }
    };
    xhr.onload = async () => {
      bar.classList.add("hidden");
      fill.style.width = "0";
      if (xhr.status >= 200 && xhr.status < 300) {
        const r = JSON.parse(xhr.responseText);
        toast("Файл загружен, запускаем…", "ok");
        await startProject(r.path, r.name.replace(/\.[^.]+$/, ""));
      } else {
        toast("Не удалось загрузить файл", "err");
      }
    };
    xhr.onerror = () => { bar.classList.add("hidden"); toast("Ошибка загрузки файла", "err"); };
    xhr.send(fd);
  }

  // ---------------------------------------------------------------- bindings
  function bind() {
    $$(".nav-item").forEach((b) => (b.onclick = () => go(b.dataset.page)));
    $("#trendRun").onclick = async () => {
      const btn = $("#trendRun");
      const raw = ($("#trendKeywords").value || "").trim();
      const queries = raw.split(/[,;]+/).map((s) => s.trim()).filter(Boolean).slice(0, 6);
      btn.disabled = true;
      try {
        const body = queries.length ? { queries, period_days: 7 } : {};
        try {
          if (queries.length) localStorage.setItem("verto_trend_topic", queries.join(", "));
          else localStorage.removeItem("verto_trend_topic");
        } catch (e) {}
        await api("/api/trends/run", { method: "POST", body: JSON.stringify(body) });
        toast(queries.length
          ? `Ищем по теме: ${queries.join(", ")} · последняя неделя`
          : "Собираем Shorts и готовим отчёт…");
        await loadTrends();
        startTrendPolling();
      } catch (e) {
        toast("Не удалось запустить анализ: " + e.message, "err");
        btn.disabled = false;
      }
    };
    $("#trendKeywords").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        $("#trendRun").click();
      }
    };
    try {
      const savedTopic = localStorage.getItem("verto_trend_topic");
      if (savedTopic && !$("#trendKeywords").value) $("#trendKeywords").value = savedTopic;
    } catch (e) {}
    $("#trendCancel").onclick = async () => {
      try {
        await api("/api/trends/cancel", { method: "POST" });
        toast("Останавливаем анализ…");
        await loadTrends();
      } catch (e) {
        toast(e.message, "err");
      }
    };
    $("#trendSources").onclick = (event) => {
      const btn = event.target.closest && event.target.closest("[data-source-url]");
      if (!btn) return;
      const url = btn.getAttribute("data-source-url");
      if (!url) return;
      go("new");
      const input = $("#urlInput");
      input.value = url;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus({ preventScroll: true });
      input.scrollIntoView({ behavior: "smooth", block: "center" });
      toast("Ссылка подставлена — проверь параметры и нажми «Нарезать»", "ok");
    };
    $("#startBtn").onclick = () => {
      const url = $("#urlInput").value.trim();
      if (!url) { toast("Вставь ссылку на видео", "err"); return; }
      if (!/^https?:\/\//i.test(url)) { toast("Ссылка должна начинаться с http:// или https://", "err"); return; }
      startProject(url);
    };
    $("#urlInput").onkeydown = (e) => { if (e.key === "Enter") $("#startBtn").click(); };
    const drop = $("#dropZone");
    const fi = $("#fileInput");
    drop.onclick = () => fi.click();
    fi.onchange = () => { if (fi.files[0]) uploadFile(fi.files[0]); fi.value = ""; };
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
    drop.addEventListener("drop", (e) => {
      const f = e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) uploadFile(f);
    });
    $$(".style-card").forEach((b) => (b.onclick = () => setStyle(b.dataset.style)));
    $$(".fc-mode").forEach((b) => (b.onclick = () => setFcMode(b.dataset.fc)));
    $$("#fcCorner button").forEach((b) => (b.onclick = () => setFcCorner(b.dataset.corner)));

    const liveInputs = ["optFontFamily", "optFontWeight", "optAnim", "optMaxWords",
      "optFontSize", "optSpacing", "optOutline", "optShadow", "optGlow", "optMarginV",
      "optColorText", "optColorActive", "optColorOutline", "optColorBox",
      "optBox", "optUpper", "optBoxOpacity", "optBoxPadding",
      "optFcSize", "optFcSplit"];
    liveInputs.forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener("input", () => { updateFontPreview(); updateFcPreview(); saveOpts(); });
    });

    ["optCount", "optLength", "optQuality", "optCrop", "optLang", "optModel", "optHook", "optLLM"]
      .forEach((id) => { const el = document.getElementById(id); if (el) el.onchange = saveOpts; });

    $("#refreshBtn").onclick = () => { refresh(true); toast("Обновлено"); };
    $("#openFolderBtn").onclick = () => api("/api/open-folder", { method: "POST", body: JSON.stringify({}) }).catch(() => {});

    $("#libProject").onchange = (e) => { libProject = e.target.value; renderLibrary(true); };
    $("#libSearch").oninput = (e) => { libFilter = e.target.value.trim(); renderLibrary(true); };
    $("#syncAllBtn").onclick = async () => {
      try {
        toast("Синхронизация с облаком…");
        const r = await api("/api/cloud/sync", { method: "POST" });
        toast(`Загружено: ${r.uploaded}, ошибок: ${r.failed}`, r.failed ? "err" : "ok");
        refresh(true);
      } catch (e) { toast("Облако: " + e.message, "err"); }
    };

    $$("[data-set]").forEach((el) => {
      el.onchange = () => {
        const key = el.dataset.set;
        let val = el.type === "checkbox" ? el.checked : el.value;
        saveSetting(key, val);
      };
    });

    $("#cloudRefresh").onclick = async () => {
      const s = await api("/api/state");
      state.system = s.system;
      state.settings = s.settings;
      renderSettingsValues();
      toast("Список облаков обновлён");
    };
    $("#cloudCheck").onclick = async () => {
      const st = $("#cloudStatus");
      st.className = "cloud-status";
      st.textContent = "Проверяем…";
      try {
        const r = await api("/api/cloud/check", { method: "POST", body: JSON.stringify({ remote: state.settings.cloud_remote }) });
        st.className = "cloud-status " + (r.ok ? "ok" : "bad");
        st.textContent = r.message;
      } catch (e) {
        st.className = "cloud-status bad";
        st.textContent = e.message;
      }
    };
    $("#cloudSetup").onclick = async () => {
      try {
        const r = await api("/api/cloud/config", { method: "POST" });
        toast(r.message || "Открыто окно настройки");
      } catch (e) { toast(e.message, "err"); }
    };

    // ---- YouTube
    $("#ytConnectBtn").onclick = async () => {
      if (!state.youtube || !state.youtube.configured) {
        ytKeysOpen = true;
        renderYoutube();
        toast("Сначала сохрани Client ID и Client Secret");
        return;
      }
      try {
        const r = await api("/api/youtube/connect", { method: "POST" });
        window.open(r.url, "_blank", "noopener");
        toast("Войди в Google и разреши доступ к каналу");
      } catch (e) { toast("YouTube: " + e.message, "err"); }
    };
    $("#ytDisconnectBtn").onclick = async () => {
      if (!confirm("Отключить канал YouTube? Автопубликация перестанет работать.")) return;
      try {
        await api("/api/youtube/disconnect", { method: "POST" });
        await loadYoutube(true);
        toast("Канал отключён");
      } catch (e) { toast(e.message, "err"); }
    };
    $("#ytSaveClient").onclick = async () => {
      const client_id = $("#ytClientId").value.trim();
      const client_secret = $("#ytClientSecret").value.trim();
      if (!client_id || !client_secret) { toast("Заполни Client ID и Client Secret", "err"); return; }
      try {
        await api("/api/youtube/client", { method: "POST", body: JSON.stringify({ client_id, client_secret }) });
        $("#ytClientSecret").value = "";
        ytKeysOpen = false;
        await loadYoutube(true);
        toast("Ключи сохранены", "ok");
      } catch (e) { toast("YouTube: " + e.message, "err"); }
    };
    $("#ytClientFile").onchange = async (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = "";
      if (!f) return;
      const fd = new FormData();
      fd.append("file", f);
      try {
        await api("/api/youtube/client-file", { method: "POST", body: fd });
        ytKeysOpen = false;
        await loadYoutube(true);
        toast("Ключи из файла сохранены", "ok");
      } catch (err) { toast("YouTube: " + err.message, "err"); }
    };
    $("#ytKeysToggle").onclick = () => { ytKeysOpen = !ytKeysOpen; renderYoutube(); };
    $("#ytKeysClose").onclick = () => { ytKeysOpen = false; renderYoutube(); };
    $("#ytSync").onclick = async () => {
      if (!state.youtube || !state.youtube.authorized) { toast("Сначала подключи канал", "err"); return; }
      try {
        const r = await api("/api/youtube/sync", { method: "POST" });
        toast(r.queued ? `В очередь добавлено: ${r.queued}` : "Нет клипов для загрузки", "ok");
        refresh(true);
        loadYoutube(true);
      } catch (e) { toast("YouTube: " + e.message, "err"); }
    };
    window.addEventListener("focus", () => {
      if (currentPage === "settings") loadYoutube(true);
    });

    $$("[data-close]").forEach((el) => (el.onclick = closeModal));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeModal();
      if (e.key === " " && modalClip) e.preventDefault();
    });
  }

  // ---------------------------------------------------------------- boot
  loadOpts();
  bind();
  const hash = (location.hash || "").replace("#", "");
  go(["new", "jobs", "lib", "trends", "settings"].includes(hash) ? hash : "new");
  refresh(true);
  // ?still=1 останавливает опрос: так страницу снимает вёрстка-линтер, которому нужен networkidle
  if (!new URLSearchParams(location.search).has("still")) {
    setInterval(() => refresh(false), 1500);
  }
})();
