// =====================================================================================
//  PlaceMate AI - frontend logic (plain JavaScript, no framework)
// =====================================================================================
(function () {
  const root = document.documentElement;
  const saved = localStorage.getItem('theme');
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  if (saved === 'dark' || (!saved && prefersDark)) {
    root.setAttribute('data-theme', 'dark');
  }

  function init() {
    const btn = document.createElement('button');
    btn.className = 'theme-toggle';
    btn.id = 'themeToggle';
    btn.type = 'button';
    btn.setAttribute('aria-label', 'Toggle dark mode');
    document.body.appendChild(btn);

    function sync() {
      const dark = root.getAttribute('data-theme') === 'dark';
      btn.textContent = dark ? '☀️' : '🌙';
      btn.setAttribute('aria-pressed', String(dark));
    }

    btn.addEventListener('click', () => {
      if (root.getAttribute('data-theme') === 'dark') {
        root.removeAttribute('data-theme');
        localStorage.setItem('theme', 'light');
      } else {
        root.setAttribute('data-theme', 'dark');
        localStorage.setItem('theme', 'dark');
      }
      sync();
    });

    sync();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
const API = window.API_BASE ||
  ((location.protocol === "file:" || location.port === "5500") ? "http://127.0.0.1:5000" : "");
const $ = (sel) => document.querySelector(sel);

// ------------------------------------------------------------------ Helpers
function esc(text) {
  const d = document.createElement("div");
  d.textContent = text ?? "";
  return d.innerHTML;
}

const fmtDate = (iso) => new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleDateString();
const scoreClass = (v) => (v >= 7 ? "good" : v >= 4 ? "ok" : "low");
const num = (v) => (Number(v) || 0);
const jsonStr = (v) => JSON.stringify(v);

function fmtClock(sec) {
  const s = Math.max(0, Math.ceil(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function bar(label, value) {
  const v = Math.max(0, Math.min(10, num(value)));
  return `<div class="bar-row">
            <span>${esc(label)}</span>
            <div class="bar"><div class="fill ${scoreClass(v)}" data-pct="${(v * 10).toFixed(1)}" style="width:0%"></div></div>
            <b>${v.toFixed(1)}</b>
          </div>`;
}

function animateBars(root = document) {
  requestAnimationFrame(() => {
    root.querySelectorAll(".fill[data-pct]").forEach((el) => {
      el.style.width = el.dataset.pct + "%";
    });
  });
}

function setMsg(el, text, ok = false) {
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("ok", ok);
}

function showToast(message, type = "info") {
  let box = $("#toast-container");
  if (!box) {
    box = document.createElement("div");
    box.id = "toast-container";
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(6px)";
    setTimeout(() => el.remove(), 220);
  }, 3800);
}

// ------------------------------------------------------------------ Circular Countdown Timer
class CircularTimer {
  constructor(mountEl) {
    this.mount = mountEl;
    this.interval = null;
    this.total = 0;
    this.startedAt = 0;
    this.deadline = 0;
    this.expired = false;
    this.circ = 2 * Math.PI * 33;
  }

  start(totalSeconds, onExpire) {
    this.stop();
    this.total = Math.max(1, Number(totalSeconds) || 60);
    this.startedAt = Date.now();
    this.deadline = this.startedAt + this.total * 1000;
    this.expired = false;

    this.mount.innerHTML = `
      <div class="circle-timer" id="ct-ring">
        <svg viewBox="0 0 78 78">
          <circle class="ring-bg" cx="39" cy="39" r="33"></circle>
          <circle class="ring-fg" cx="39" cy="39" r="33"
                  stroke-dasharray="${this.circ.toFixed(2)}"
                  stroke-dashoffset="0"></circle>
        </svg>
        <span class="timer-text">${fmtClock(this.total)}</span>
      </div>`;

    const tick = () => {
      const remMs = Math.max(0, this.deadline - Date.now());
      const remSec = remMs / 1000;
      const ring = this.mount.querySelector(".circle-timer");
      const fg = this.mount.querySelector(".ring-fg");
      const txt = this.mount.querySelector(".timer-text");
      if (!ring || !fg || !txt) return;

      const frac = remSec / this.total;
      fg.style.strokeDashoffset = (this.circ * (1 - frac)).toFixed(2);
      txt.textContent = fmtClock(remSec);

      ring.classList.toggle("warn", remSec <= Math.min(60, this.total * 0.25) && remSec > 15);
      ring.classList.toggle("danger", remSec <= 15);

      if (remMs <= 0 && !this.expired) {
        this.expired = true;
        this.stop();
        onExpire?.();
      }
    };

    tick();
    this.interval = setInterval(tick, 250);
  }

  elapsedSeconds() {
    if (!this.startedAt) return 0;
    return Math.min(this.total, Math.round((Date.now() - this.startedAt) / 1000));
  }

  stop() {
    if (this.interval) {
      clearInterval(this.interval);
      this.interval = null;
    }
  }
}

// ------------------------------------------------------------------ API & Auth
async function api(path, method = "GET", body = null) {
  const headers = {};
  const isForm = body instanceof FormData;
  if (body && !isForm) headers["Content-Type"] = "application/json";
  const token = localStorage.getItem("token");
  if (token) headers.Authorization = "Bearer " + token;

  let res;
  try {
    res = await fetch(API + path, { method, headers, body: body ? (isForm ? body : JSON.stringify(body)) : null });
  } catch (e) {
    throw new Error("Cannot reach the server. Is the backend running?");
  }
  const data = await res.json().catch(() => ({}));

  if (res.status === 401 && token && path !== "/login") { logout(); }
  if (!res.ok) throw new Error(data.error || "Something went wrong");
  return data;
}

function logout() {
  localStorage.removeItem("token");
  localStorage.removeItem("user");
  sessionStorage.removeItem("copilot_history");
  location.href = "index.html";
}

function requireAuth() {
  if (!localStorage.getItem("token")) location.href = "index.html";
}

function renderNav() {
  const user = JSON.parse(localStorage.getItem("user") || "{}");
  const page = document.body.dataset.page;
  const active = (p) => (page === p ? "active" : "");
  $("#nav").innerHTML = `
    <span class="brand">InterviewIQ</span>
    <a href="dashboard.html" class="${active("dashboard")}">Dashboard</a>
    <a href="interview.html" class="${active("interview")}">Interview</a>
    <a href="history.html" class="${active("history")}">History</a>
    <span class="nav-divider"></span>
    <a href="coding.html" class="${active("coding")}">Coding Lab</a>
    <a href="resume.html" class="${active("resume")}">Resume</a>
    <a href="account.html" class="${active("account")}">${esc(user.name || "Account")}</a>
    <a href="#" id="logout">Logout</a>`;
  $("#logout").addEventListener("click", (e) => { e.preventDefault(); logout(); });
}

// ------------------------------------------------------------------ AI Copilot (all pages)
const COPILOT_MAX_CHARS = 1500;
let copilotContextProvider = null;

function getCopilotHistory() {
  try {
    const raw = sessionStorage.getItem("copilot_history");
    const parsed = JSON.parse(raw || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveCopilotHistory(items) {
  sessionStorage.setItem("copilot_history", JSON.stringify(items.slice(-30)));
}

function defaultCopilotContext() {
  if (typeof copilotContextProvider === "function") {
    return copilotContextProvider();
  }
  return { page_context: document.body.dataset.page || "app" };
}

function setCopilotVisible(visible) {
  document.body.classList.toggle("round-active", !visible);
  if (!visible) toggleCopilot(false);
}

function toggleCopilot(forceOpen = null) {
  const drawer = $("#copilot-drawer");
  if (!drawer) return;
  const open = forceOpen === null ? !drawer.classList.contains("open") : Boolean(forceOpen);
  drawer.classList.toggle("open", open);
  if (open) {
    updateCopilotModeBadge();
    $("#copilot-input")?.focus();
  }
}

function updateCopilotModeBadge() {
  const badge = $("#copilot-mode-badge");
  if (!badge) return;
  const ctx = defaultCopilotContext();
  if (ctx.active_round) {
    badge.textContent = "Hint-only mode (active round)";
    badge.className = "pill warn";
  } else {
    badge.textContent = "Coach ready";
    badge.className = "pill good";
  }
}

function renderCopilotMessages() {
  const box = $("#copilot-messages");
  if (!box) return;
  const msgs = getCopilotHistory();
  if (!msgs.length) {
    box.innerHTML = `<div class="chat-bubble assistant">Hi! Ask me for interview tips, concept explanations, or debugging hints. During active timed rounds, I only share hints — never full solutions.</div>`;
    return;
  }
  box.innerHTML = msgs.map((m) => {
    const safeHtml = esc(m.text).replace(/\n/g, "<br>");
    return `<div class="chat-bubble ${m.role === "user" ? "user" : "assistant"}">${safeHtml}</div>`;
  }).join("");
  box.scrollTop = box.scrollHeight;
}

function initCopilot() {
  if ($("#copilot-fab")) return;

  const fab = document.createElement("button");
  fab.id = "copilot-fab";
  fab.type = "button";
  fab.className = "copilot-fab";
  fab.textContent = "Ask Copilot";
  fab.addEventListener("click", () => toggleCopilot());

  const drawer = document.createElement("aside");
  drawer.id = "copilot-drawer";
  drawer.className = "copilot-drawer";
  drawer.setAttribute("aria-label", "AI Copilot");
  drawer.innerHTML = `
    <div class="copilot-head">
      <div>
        <strong style="font-size:1rem">AI Copilot</strong><br>
        <span id="copilot-mode-badge" class="pill good">Coach ready</span>
      </div>
      <div class="btn-row" style="margin:0">
        <button type="button" class="btn secondary small" id="copilot-clear">Clear</button>
        <button type="button" class="btn secondary small" id="copilot-close">Close</button>
      </div>
    </div>
    <div class="copilot-messages" id="copilot-messages"></div>
    <form class="copilot-foot" id="copilot-form">
      <textarea id="copilot-input" maxlength="${COPILOT_MAX_CHARS}" placeholder="Ask a question or ask for a hint (max 1,500 chars)..."></textarea>
      <div class="copilot-meta">
        <span id="copilot-count">0 / ${COPILOT_MAX_CHARS}</span>
        <button type="submit" class="btn small" id="copilot-send" style="margin:0">Send</button>
      </div>
      <p class="msg" id="copilot-msg" style="margin:.35rem 0 0"></p>
    </form>`;

  document.body.appendChild(fab);
  document.body.appendChild(drawer);

  renderCopilotMessages();
  $("#copilot-close").addEventListener("click", () => toggleCopilot(false));
  $("#copilot-clear").addEventListener("click", () => {
    sessionStorage.removeItem("copilot_history");
    renderCopilotMessages();
    showToast("Copilot chat cleared", "info");
  });

  const input = $("#copilot-input");
  const counter = $("#copilot-count");
  input.addEventListener("input", () => {
    counter.textContent = `${input.value.length} / ${COPILOT_MAX_CHARS}`;
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      $("#copilot-form").requestSubmit();
    }
  });

  $("#copilot-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    setMsg($("#copilot-msg"), "");
    if (!text) return;
    if (text.length > COPILOT_MAX_CHARS) {
      setMsg($("#copilot-msg"), `Message must be ${COPILOT_MAX_CHARS} characters or fewer`);
      return;
    }
    if (!localStorage.getItem("token")) {
      setMsg($("#copilot-msg"), "Please log in first to chat with Copilot.");
      return;
    }

    const hist = getCopilotHistory();
    hist.push({ role: "user", text });
    saveCopilotHistory(hist);
    renderCopilotMessages();
    input.value = "";
    counter.textContent = `0 / ${COPILOT_MAX_CHARS}`;

    const sendBtn = $("#copilot-send");
    sendBtn.disabled = true;
    sendBtn.textContent = "...";
    try {
      const ctx = defaultCopilotContext();
      const res = await api("/api/copilot/chat", "POST", {
        message: text,
        page_context: ctx.page_context || document.body.dataset.page || "app",
        interview_id: ctx.interview_id || null,
        interview_type: ctx.interview_type || "",
        role: ctx.role || "",
        current_question: ctx.current_question || "",
        user_answer: ctx.user_answer || "",
        coding_language: ctx.coding_language || "",
        code: ctx.code || "",
        active_round: Boolean(ctx.active_round),
      });
      const updated = getCopilotHistory();
      updated.push({ role: "assistant", text: res.reply });
      saveCopilotHistory(updated);
      renderCopilotMessages();
    } catch (err) {
      setMsg($("#copilot-msg"), err.message);
    } finally {
      sendBtn.disabled = false;
      sendBtn.textContent = "Send";
    }
  });
}

// ------------------------------------------------------------------ Page: index (login / signup / forgot)
function initIndex() {
  if (localStorage.getItem("token")) { location.href = "dashboard.html"; return; }

  const forms = { login: $("#login-form"), signup: $("#signup-form"), forgot: $("#forgot-form") };
  const showForm = (name) => {
    Object.entries(forms).forEach(([k, f]) => f.classList.toggle("hidden", k !== name));
    $("#tab-login").classList.toggle("active", name === "login" || name === "forgot");
    $("#tab-signup").classList.toggle("active", name === "signup");
    setMsg($("#msg"), "");
  };
  $("#tab-login").onclick = () => showForm("login");
  $("#tab-signup").onclick = () => showForm("signup");
  $("#forgot-link").onclick = () => showForm("forgot");
  $("#back-login").onclick = () => showForm("login");

  async function authenticate(path, payload) {
    try {
      const data = await api(path, "POST", payload);
      localStorage.setItem("token", data.token);
      localStorage.setItem("user", JSON.stringify(data.user));
      location.href = "dashboard.html";
    } catch (err) {
      setMsg($("#msg"), err.message);
    }
  }

  forms.login.addEventListener("submit", (e) => {
    e.preventDefault();
    authenticate("/login", { email: $("#login-email").value, password: $("#login-password").value });
  });
  forms.signup.addEventListener("submit", (e) => {
    e.preventDefault();
    authenticate("/signup", {
      name: $("#signup-name").value,
      email: $("#signup-email").value,
      password: $("#signup-password").value,
    });
  });
  forms.forgot.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const data = await api("/forgot-password", "POST", { email: $("#forgot-email").value });
      setMsg($("#msg"), data.message, true);
    } catch (err) {
      setMsg($("#msg"), err.message);
    }
  });
}

// ------------------------------------------------------------------ Page: reset password
function initReset() {
  const token = new URLSearchParams(location.search).get("token");
  if (!token) setMsg($("#msg"), "This reset link is incomplete. Request a new one from the login page.");

  $("#reset-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if ($("#new-password").value !== $("#new-password2").value) {
      setMsg($("#msg"), "The two passwords do not match");
      return;
    }
    try {
      const data = await api("/reset-password", "POST", { token, password: $("#new-password").value });
      setMsg($("#msg"), data.message, true);
      $("#reset-form").classList.add("hidden");
    } catch (err) {
      setMsg($("#msg"), err.message);
    }
  });
}

// ------------------------------------------------------------------ Page: account
function initAccount() {
  $("#pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const data = await api("/change-password", "POST",
        { current_password: $("#cur-pw").value, new_password: $("#new-pw").value });
      localStorage.setItem("token", data.token);
      setMsg($("#msg"), data.message, true);
      showToast("Password updated", "success");
      $("#pw-form").reset();
    } catch (err) {
      setMsg($("#msg"), err.message);
    }
  });
}

// ------------------------------------------------------------------ Page: resume
async function loadResumes() {
  const { resumes } = await api("/resume");
  $("#resume-list").innerHTML = resumes.length ? resumes.map((r) => `
    <div class="card">
      <b>${esc(r.filename)}</b> <span class="muted">uploaded ${fmtDate(r.created_at)}</span>
      <p>${esc(r.headline)}</p>
      <div>${r.skills.map((s) => `<span class="pill">${esc(s)}</span>`).join("")}</div>
      ${r.projects.length ? `<p class="muted">Projects: ${r.projects.map(esc).join(", ")}</p>` : ""}
      <button class="btn secondary small" data-del="${r.id}" type="button">Delete</button>
    </div>`).join("") : `<p class="muted">No resumes yet.</p>`;

  document.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Delete this resume?")) return;
    try { await api("/resume/" + b.dataset.del, "DELETE"); loadResumes(); showToast("Resume deleted", "info"); }
    catch (err) { setMsg($("#msg"), err.message); }
  }));
}

function initResume() {
  loadResumes().catch((err) => setMsg($("#msg"), err.message));
  $("#resume-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#resume-btn");
    btn.disabled = true; btn.textContent = "Analysing...";
    setMsg($("#msg"), "");
    try {
      const fd = new FormData();
      fd.append("file", $("#resume-file").files[0]);
      await api("/resume/upload", "POST", fd);
      $("#resume-form").reset();
      setMsg($("#msg"), "Resume uploaded and analysed.", true);
      showToast("Resume analysed successfully", "success");
      await loadResumes();
    } catch (err) {
      setMsg($("#msg"), err.message);
    } finally {
      btn.disabled = false; btn.textContent = "Upload and analyse";
    }
  });
}

// ------------------------------------------------------------------ Shared CodeMirror helper
const CM_MODES = {
  Python: "python",
  JavaScript: "javascript",
  Java: "text/x-java",
  "C++": "text/x-c++src",
};

function createCodeEditor(textareaEl, language = "Python") {
  if (typeof CodeMirror !== "undefined") {
    const cm = CodeMirror.fromTextArea(textareaEl, {
      mode: CM_MODES[language] || "python",
      theme: "dracula",
      lineNumbers: true,
      indentUnit: 4,
      tabSize: 4,
      indentWithTabs: false,
    });
    return {
      getValue: () => cm.getValue(),
      setValue: (val) => cm.setValue(val || ""),
      setLanguage: (lang) => cm.setOption("mode", CM_MODES[lang] || "python"),
      refresh: () => setTimeout(() => cm.refresh(), 50),
    };
  }
  // Fallback textarea with Tab support
  textareaEl.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    e.preventDefault();
    const s = textareaEl.selectionStart;
    textareaEl.value = textareaEl.value.slice(0, s) + "    " + textareaEl.value.slice(textareaEl.selectionEnd);
    textareaEl.selectionStart = textareaEl.selectionEnd = s + 4;
  });
  return {
    getValue: () => textareaEl.value,
    setValue: (val) => { textareaEl.value = val || ""; },
    setLanguage: () => {},
    refresh: () => {},
  };
}

// ------------------------------------------------------------------ Page: interview (4 modes)
let currentInterview = null;
let activeMode = "interview";

// Aptitude state
let aptState = null;
let aptTimer = null;

// Coding Round state (on interview.html)
let crState = null;
let crTimer = null;
let crEditor = null;

// Communication state
let commState = null;
let commTimer = null;
let commRec = null;
let commSpeechActive = false;

const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

function selectSetupMode(mode) {
  activeMode = mode;
  document.querySelectorAll(".mode-card").forEach((c) => c.classList.toggle("active", c.dataset.mode === mode));
  $("#setup-form")?.classList.toggle("hidden", mode !== "interview");
  $("#aptitude-form")?.classList.toggle("hidden", mode !== "aptitude");
  $("#coding-round-form")?.classList.toggle("hidden", mode !== "coding");
  $("#comm-form")?.classList.toggle("hidden", mode !== "communication");
}

function hideAllInterviewStages() {
  ["#setup", "#questions", "#results", "#aptitude-stage", "#aptitude-results",
   "#coding-stage", "#comm-stage", "#comm-results"].forEach((s) => $(s)?.classList.add("hidden"));
}

function initInterview() {
  const params = new URLSearchParams(location.search);
  const viewId = params.get("id");
  const modeParam = params.get("mode");

  if (viewId) {
    if (modeParam === "aptitude") { loadPastAptitude(viewId); return; }
    if (modeParam === "communication") { loadPastCommunication(viewId); return; }
    if (modeParam === "coding") { loadPastCodingRound(viewId); return; }
    loadPastResult(viewId);
    return;
  }

  if (modeParam && ["interview", "aptitude", "coding", "communication"].includes(modeParam)) {
    selectSetupMode(modeParam);
  }
  if (params.get("focus")) $("#focus").checked = true;

  document.querySelectorAll(".mode-card").forEach((btn) => {
    btn.addEventListener("click", () => selectSetupMode(btn.dataset.mode));
  });

  // Register Copilot context provider for interview page
  copilotContextProvider = () => {
    if (aptState && !$("#aptitude-stage").classList.contains("hidden")) {
      const q = aptState.questions[aptState.idx];
      return {
        page_context: "aptitude_round",
        interview_id: aptState.interview_id,
        interview_type: "aptitude",
        role: aptState.topic,
        current_question: q ? `${q.question} (A: ${q.options.A}, B: ${q.options.B}, C: ${q.options.C}, D: ${q.options.D})` : "",
        user_answer: q ? (aptState.answers[q.id] || "") : "",
        active_round: true,
      };
    }
    if (crState && !$("#coding-stage").classList.contains("hidden")) {
      return {
        page_context: "coding_round",
        interview_id: crState.interview_id,
        interview_type: "coding",
        role: crState.language + " Developer",
        current_question: `${crState.title}\n${crState.description}`,
        coding_language: crState.language,
        code: crEditor ? crEditor.getValue().slice(0, 3500) : "",
        active_round: !crState.submitted,
      };
    }
    if (commState && !$("#comm-stage").classList.contains("hidden")) {
      const sec = commState.sections[commState.idx];
      return {
        page_context: "communication_round",
        interview_id: commState.interview_id,
        interview_type: "communication",
        role: commState.role,
        current_question: sec ? `${sec.section_key}: ${sec.section_title} - ${sec.prompt}` : "",
        user_answer: $("#comm-transcript")?.value || "",
        active_round: true,
      };
    }
    if (currentInterview && !$("#questions").classList.contains("hidden")) {
      const firstQ = currentInterview.questions?.[0];
      const firstAns = firstQ ? $(`textarea[data-qid="${firstQ.id}"]`)?.value : "";
      return {
        page_context: "mock_interview",
        interview_id: currentInterview.interview_id,
        interview_type: $("#type")?.value || "interview",
        role: $("#role")?.value || "",
        current_question: firstQ?.question || "",
        user_answer: firstAns || "",
        active_round: false,
      };
    }
    return { page_context: "interview_setup", interview_type: activeMode };
  };

  // --- Mode 1: Standard Interview ---
  const typeSelect = $("#type");
  typeSelect.addEventListener("change", async () => {
    const isResume = typeSelect.value === "Resume";
    $("#resume-row").classList.toggle("hidden", !isResume);
    if (!isResume) return;
    try {
      const { resumes } = await api("/resume");
      $("#resume-id").innerHTML = resumes.map((r) => `<option value="${r.id}">${esc(r.filename)}</option>`).join("");
      $("#resume-hint").innerHTML = resumes.length ? ""
        : 'You have no resume yet. <a href="resume.html">Upload one first</a>.';
    } catch (err) { $("#resume-hint").textContent = err.message; }
  });

  $("#setup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#start-btn");
    btn.disabled = true; btn.textContent = "Generating questions...";
    setMsg($("#setup-msg"), "");
    try {
      const body = {
        role: $("#role").value, level: $("#level").value, type: typeSelect.value,
        n: Number($("#count").value), focus_weak: $("#focus").checked,
      };
      if (typeSelect.value === "Resume") body.resume_id = Number($("#resume-id").value) || null;
      currentInterview = await api("/interview/start", "POST", body);
      renderQuestions(currentInterview);
      showToast("Interview started!", "success");
    } catch (err) {
      setMsg($("#setup-msg"), err.message);
    } finally {
      btn.disabled = false; btn.textContent = "Generate questions";
    }
  });

  $("#submit-btn").addEventListener("click", submitAnswers);

  // --- Mode 2: Aptitude ---
  $("#aptitude-form").addEventListener("submit", startAptitude);
  $("#apt-prev-btn").addEventListener("click", () => { if (aptState && aptState.idx > 0) { aptState.idx--; renderAptitudeQuestion(); } });
  $("#apt-next-btn").addEventListener("click", () => { if (aptState && aptState.idx < aptState.questions.length - 1) { aptState.idx++; renderAptitudeQuestion(); } });
  $("#apt-submit-btn").addEventListener("click", () => submitAptitude(false));

  // --- Mode 3: Coding Round ---
  $("#coding-round-form").addEventListener("submit", startCodingRound);
  $("#cr-run-btn").addEventListener("click", runCodingRoundSamples);
  $("#cr-submit-btn").addEventListener("click", () => submitCodingRound(false));
  $("#cr-back-btn").addEventListener("click", () => {
    crTimer?.stop();
    setCopilotVisible(true);
    hideAllInterviewStages();
    $("#setup").classList.remove("hidden");
  });

  // --- Mode 4: Communication Round ---
  $("#comm-form").addEventListener("submit", startCommunicationRound);
  $("#comm-sec-start-btn").addEventListener("click", startCommSection);
  $("#comm-sec-restart-btn").addEventListener("click", restartCommSection);
  $("#comm-sec-mic-btn").addEventListener("click", toggleCommMic);
  $("#comm-sec-submit-btn").addEventListener("click", () => submitCommSection(false));
  $("#comm-finish-btn").addEventListener("click", finishCommRoundEarly);
}

// ---------------- Standard Interview Logic
function renderQuestions(data) {
  setCopilotVisible(false);
  $("#setup").classList.add("hidden");
  $("#questions").classList.remove("hidden");
  $("#q-title").textContent = `${$("#role").value} (${$("#level").value}, ${$("#type").selectedOptions[0].text})`;
  $("#q-list").innerHTML = data.questions.map((q, i) => `
    <div class="card">
      <span class="tag">${esc(q.topic)}</span>
      <h3>Q${i + 1}. ${esc(q.question)}</h3>
      <textarea data-qid="${q.id}" rows="5" placeholder="Type your answer, or press Speak answer..."></textarea>
      <button class="btn secondary small listen-btn" data-text="${esc(q.question)}" type="button">Listen</button>
      <button class="btn secondary small mic-btn" data-qid="${q.id}" type="button">Speak answer</button>
      <span class="mic-status" data-status="${q.id}"></span>
    </div>`).join("");
  setupVoice();
}

const voiceStats = {};
let activeMic = null;

function setupVoice() {
  document.querySelectorAll(".listen-btn").forEach((b) => b.addEventListener("click", () => {
    if (!("speechSynthesis" in window)) { b.disabled = true; return; }
    speechSynthesis.cancel();
    speechSynthesis.speak(new SpeechSynthesisUtterance(b.dataset.text));
  }));

  document.querySelectorAll(".mic-btn").forEach((b) => {
    if (!SpeechRec) {
      b.disabled = true;
      b.title = "Voice input needs Chrome or Edge";
      return;
    }
    b.addEventListener("click", () => toggleMic(b));
  });
}

function toggleMic(btn) {
  const qid = btn.dataset.qid;
  if (activeMic && activeMic.qid === qid) { activeMic.rec.stop(); return; }
  if (activeMic) activeMic.rec.stop();

  const area = document.querySelector(`textarea[data-qid="${qid}"]`);
  const status = document.querySelector(`[data-status="${qid}"]`);
  const stats = voiceStats[qid] || (voiceStats[qid] = { seconds: 0, pauses: 0 });

  const rec = new SpeechRec();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = navigator.language || "en-US";

  const base = area.value && !area.value.endsWith(" ") ? area.value + " " : area.value;
  let finalText = "";
  let lastFinalAt = null;
  const startedAt = Date.now();

  rec.onresult = (e) => {
    const now = Date.now();
    if (lastFinalAt && now - lastFinalAt > 2500) stats.pauses += 1;
    lastFinalAt = null;
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const piece = e.results[i][0].transcript;
      if (e.results[i].isFinal) { finalText += piece + " "; lastFinalAt = now; }
      else interim += piece;
    }
    area.value = base + finalText + interim;
  };
  rec.onerror = (e) => { status.textContent = "Mic error: " + e.error; };
  rec.onend = () => {
    stats.seconds += (Date.now() - startedAt) / 1000;
    btn.classList.remove("recording"); btn.textContent = "Speak answer";
    if (!status.textContent.startsWith("Mic error")) status.textContent = "";
    if (activeMic && activeMic.qid === qid) activeMic = null;
  };

  try {
    rec.start();
    activeMic = { rec, qid };
    btn.classList.add("recording"); btn.textContent = "Stop";
    status.textContent = "Listening...";
  } catch (err) {
    status.textContent = "Could not start the microphone";
  }
}

async function submitAnswers() {
  if (activeMic) activeMic.rec.stop();
  const btn = $("#submit-btn");
  btn.disabled = true; btn.textContent = "Evaluating... (usually 10-30 seconds)";
  setMsg($("#submit-msg"), "");

  const answers = [...document.querySelectorAll("textarea[data-qid]")].map((t) => {
    const v = voiceStats[t.dataset.qid];
    const item = { question_id: Number(t.dataset.qid), answer_text: t.value };
    if (v && v.seconds > 0) { item.speech_seconds = Math.round(v.seconds); item.pauses = v.pauses; }
    return item;
  });

  try {
    const data = await api("/interview/submit", "POST",
      { interview_id: currentInterview.interview_id, answers });
    $("#questions").classList.add("hidden");
    renderResults(data);
    setCopilotVisible(true);
    showToast("Evaluation complete!", "success");
  } catch (err) {
    setMsg($("#submit-msg"), err.message);
    btn.disabled = false; btn.textContent = "Submit for evaluation";
  }
}

async function loadPastResult(id) {
  setCopilotVisible(true);
  $("#setup").classList.add("hidden");
  try {
    renderResults(await api("/interview/" + id));
  } catch (err) {
    $("#results").classList.remove("hidden");
    $("#results").innerHTML = `<div class="card msg">${esc(err.message)}</div>`;
  }
}

function communicationBlock(a) {
  if (!a) return "";
  const pills = [`<span class="pill">${a.word_count} words</span>`];
  pills.push(`<span class="pill ${a.filler_count > 3 ? "warn" : "good"}">${a.filler_count} filler word${a.filler_count === 1 ? "" : "s"}</span>`);
  if (a.wpm) pills.push(`<span class="pill ${a.pace === "good" ? "good" : "warn"}">${Math.round(a.wpm)} words/min (${esc(a.pace)} pace)</span>`);
  if (a.pauses != null) pills.push(`<span class="pill ${a.pauses > 3 ? "warn" : ""}">${a.pauses} long pause${a.pauses === 1 ? "" : "s"}</span>`);
  if (a.tone) pills.push(`<span class="pill ${["hesitant", "negative", "too_casual"].includes(a.tone) ? "warn" : "good"}">tone: ${esc(a.tone.replace("_", " "))}</span>`);

  let star = "";
  if (a.star) {
    star = `<div style="margin-top:.5rem"><b>STAR method:</b> ` + [["situation", "Situation"], ["task", "Task"], ["action", "Action"], ["result", "Result"]]
      .map(([k, label]) => `<span class="pill ${a.star[k] ? "good" : "bad"}">${a.star[k] ? "✓" : "✗"} ${label}</span>`).join("") + `</div>`;
  }
  const fillers = Object.keys(a.fillers || {}).length
    ? `<div class="muted" style="margin-top:.35rem">Filler words: ${Object.entries(a.fillers).map(([w, c]) => `${esc(w)} (${c})`).join(", ")}</div>` : "";
  const tips = (a.tips || []).length ? `<ul>${a.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : "";

  return `<div class="comm"><h4>Communication</h4>${pills.join("")}${star}${fillers}${tips}</div>`;
}

function renderResults(data) {
  const box = $("#results");
  box.classList.remove("hidden");
  const overall = num(data.overall_score);

  box.innerHTML = `
    <div class="card" style="text-align:center">
      <div class="muted">${esc(data.role)} | ${esc(data.level)} | ${esc(data.interview_type)}</div>
      <div class="score-big ${scoreClass(overall)}">${overall.toFixed(1)} / 10</div>
      <div class="muted">Overall score</div>
    </div>
    ${data.results.map((r, i) => `
      <div class="card">
        <span class="tag">${esc(r.topic)}</span>
        <h3>Q${i + 1}. ${esc(r.question)}</h3>
        <div class="your-answer">${esc(r.answer_text) || "<i>No answer</i>"}</div>
        <h3 style="margin-top:1rem">Score: <span class="score-big ${scoreClass(r.score)}" style="font-size:1.5rem">${num(r.score).toFixed(1)}</span> / 10</h3>
        ${bar("Correctness", r.correctness)}
        ${bar("Relevance", r.relevance)}
        ${bar("Completeness", r.completeness)}
        ${bar("Explanation", r.explanation)}
        <p><b>Feedback:</b> ${esc(r.feedback)}</p>
        ${communicationBlock(r.analysis)}
        ${r.suggested_answer ? `<details><summary>Suggested better answer</summary>
           <div class="suggested">${esc(r.suggested_answer)}</div></details>` : ""}
      </div>`).join("")}
    <div class="btn-row">
      <a class="btn" href="interview.html">Practise again</a>
      <a class="btn secondary" href="dashboard.html">Go to dashboard</a>
    </div>`;
  animateBars(box);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ---------------- Mode 2: Aptitude Round
async function startAptitude(e) {
  e.preventDefault();
  const btn = $("#apt-start-btn");
  btn.disabled = true; btn.textContent = "Generating MCQs...";
  setMsg($("#apt-setup-msg"), "");
  try {
    const data = await api("/aptitude/start", "POST", {
      topic: $("#apt-topic").value,
      difficulty: $("#apt-diff").value,
      count: Number($("#apt-count").value),
      time_limit_minutes: Number($("#apt-time").value),
    });
    aptState = { ...data, idx: 0, answers: {}, submitted: false };
    setCopilotVisible(false);
    hideAllInterviewStages();
    $("#aptitude-stage").classList.remove("hidden");
    $("#apt-badge").textContent = `${data.topic} • ${data.difficulty}`;
    aptTimer = new CircularTimer($("#apt-timer-mount"));
    aptTimer.start(data.time_limit_seconds, () => {
      showToast("Time is up! Submitting aptitude round...", "warning");
      submitAptitude(true);
    });
    renderAptitudeQuestion();
    showToast("Aptitude round started", "success");
  } catch (err) {
    setMsg($("#apt-setup-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Start Aptitude Round";
  }
}

function renderAptitudeQuestion() {
  const qs = aptState.questions;
  const q = qs[aptState.idx];
  const answeredCount = Object.keys(aptState.answers).length;
  $("#apt-progress-label").textContent = `Question ${aptState.idx + 1} of ${qs.length} (${answeredCount} answered)`;

  $("#apt-nav").innerHTML = qs.map((item, i) => {
    const cls = ["q-dot", i === aptState.idx ? "current" : "", aptState.answers[item.id] ? "answered" : ""].filter(Boolean).join(" ");
    return `<button type="button" class="${cls}" data-qidx="${i}">${i + 1}</button>`;
  }).join("");
  $("#apt-nav").querySelectorAll(".q-dot").forEach((b) => b.addEventListener("click", () => {
    aptState.idx = Number(b.dataset.qidx);
    renderAptitudeQuestion();
  }));

  const selected = aptState.answers[q.id] || "";
  $("#apt-q-card").innerHTML = `
    <span class="tag">${esc(q.skill)}</span>
    <h3>Q${aptState.idx + 1}. ${esc(q.question)}</h3>
    <div class="opt-list">
      ${["A", "B", "C", "D"].map((key) => `
        <div class="opt-card ${selected === key ? "selected" : ""}" data-opt="${key}" tabindex="0" role="button">
          <span class="opt-key">${key}</span>
          <span>${esc(q.options[key])}</span>
        </div>`).join("")}
    </div>`;

  $("#apt-q-card").querySelectorAll(".opt-card").forEach((card) => {
    const choose = () => {
      aptState.answers[q.id] = card.dataset.opt;
      renderAptitudeQuestion();
    };
    card.addEventListener("click", choose);
    card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } });
  });

  $("#apt-prev-btn").disabled = aptState.idx === 0;
  $("#apt-next-btn").disabled = aptState.idx === qs.length - 1;
}

async function submitAptitude(auto = false) {
  if (!aptState || aptState.submitted) return;
  aptState.submitted = true;
  aptTimer?.stop();
  const btn = $("#apt-submit-btn");
  btn.disabled = true; btn.textContent = "Scoring...";
  setMsg($("#apt-msg"), "");

  const answers = aptState.questions.map((q) => ({
    question_id: q.id,
    selected_option: aptState.answers[q.id] || "",
  }));

  try {
    const res = await api("/aptitude/submit", "POST", { interview_id: aptState.interview_id, answers });
    $("#aptitude-stage").classList.add("hidden");
    renderAptitudeResults(res);
    setCopilotVisible(true);
    showToast(auto ? "Auto-submitted aptitude round" : "Aptitude round scored!", "success");
  } catch (err) {
    aptState.submitted = false;
    setMsg($("#apt-msg"), err.message);
    btn.disabled = false; btn.textContent = "Submit Aptitude Round";
  }
}

async function loadPastAptitude(id) {
  setCopilotVisible(true);
  hideAllInterviewStages();
  try {
    const res = await api("/aptitude/" + id);
    renderAptitudeResults(res);
  } catch (err) {
    $("#aptitude-results").classList.remove("hidden");
    $("#aptitude-results").innerHTML = `<div class="card msg">${esc(err.message)}</div>`;
  }
}

function renderAptitudeResults(data) {
  const box = $("#aptitude-results");
  box.classList.remove("hidden");
  const overall = num(data.overall_score);

  box.innerHTML = `
    <div class="card" style="text-align:center">
      <div class="muted">${esc(data.topic)} | ${esc(data.difficulty)}</div>
      <div class="score-big ${scoreClass(overall)}">${data.correct_count} / ${data.total_count}</div>
      <div class="muted">${num(data.percentage).toFixed(1)}% accuracy &bull; Score: <b>${overall.toFixed(1)} / 10</b></div>
    </div>
    ${data.results.map((r, i) => `
      <div class="card">
        <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:.4rem">
          <span class="tag">${esc(r.skill)}</span>
          <span class="pill ${r.is_correct ? "good" : "bad"}">${r.is_correct ? "✓ Correct" : (r.selected_option ? "✗ Incorrect" : "Unanswered")}</span>
        </div>
        <h3>Q${i + 1}. ${esc(r.question)}</h3>
        <div class="opt-list">
          ${["A", "B", "C", "D"].map((k) => {
            const isCorr = r.correct_option === k;
            const isSel = r.selected_option === k;
            let badge = "";
            if (isCorr) badge = `<span class="pill good" style="margin-left:auto">Correct Answer</span>`;
            else if (isSel) badge = `<span class="pill bad" style="margin-left:auto">Your Answer</span>`;
            return `<div class="opt-card ${isCorr ? "selected" : ""}" style="cursor:default">
              <span class="opt-key">${k}</span>
              <span>${esc(r.options[k])}</span>${badge}
            </div>`;
          }).join("")}
        </div>
        <div class="comm" style="margin-top:.85rem"><b>Explanation:</b> ${esc(r.explanation)}</div>
      </div>`).join("")}
    <div class="btn-row">
      <a class="btn" href="interview.html?mode=aptitude">New Aptitude Round</a>
      <a class="btn secondary" href="dashboard.html">Go to dashboard</a>
    </div>`;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ---------------- Mode 3: Coding Round (interview.html)
async function startCodingRound(e) {
  e.preventDefault();
  const btn = $("#cr-start-btn");
  btn.disabled = true; btn.textContent = "Generating problem...";
  setMsg($("#cr-setup-msg"), "");
  try {
    const p = await api("/coding/start", "POST", {
      language: $("#cr-lang").value,
      difficulty: $("#cr-diff").value,
      time_limit_minutes: Number($("#cr-time").value),
      topic: $("#cr-topic").value,
    });
    showCodingRoundProblem(p);
    showToast("Coding round started!", "success");
  } catch (err) {
    setMsg($("#cr-setup-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Start Coding Round";
  }
}

function showCodingRoundProblem(p) {
  crState = { ...p, submitted: false };
  setCopilotVisible(false);
  hideAllInterviewStages();
  $("#coding-stage").classList.remove("hidden");

  $("#cr-badge-lang").textContent = p.language;
  $("#cr-badge-diff").textContent = p.difficulty || p.level;
  $("#cr-badge-topic").textContent = p.topic;
  $("#cr-title").textContent = p.title;
  $("#cr-desc").textContent = p.description;
  $("#cr-lang-display").textContent = p.language;

  if (p.constraints) {
    $("#cr-constraints-wrap").classList.remove("hidden");
    $("#cr-constraints").textContent = p.constraints;
  } else {
    $("#cr-constraints-wrap").classList.add("hidden");
  }

  $("#cr-examples").innerHTML = (p.examples || []).map((ex, i) => `
    <div class="comm" style="margin-top:.5rem">
      <div><b>Example ${i + 1}:</b></div>
      <pre class="code">Input:\n${esc(ex.input)}\nOutput:\n${esc(ex.output)}</pre>
      ${ex.explanation ? `<div class="muted">${esc(ex.explanation)}</div>` : ""}
    </div>`).join("");

  if (!crEditor) crEditor = createCodeEditor($("#cr-code"), p.language);
  crEditor.setLanguage(p.language);
  crEditor.setValue(p.starter_code);
  crEditor.refresh();

  $("#cr-run-out").innerHTML = p.can_run_tests ? "" :
    `<div class="info-box">Sandboxed execution is set to <b>${esc(p.runner_mode || "off")}</b>. You can still submit your code for AI review.</div>`;
  $("#cr-runner-hint").textContent = p.can_run_tests ? `Sandbox: ${p.runner_mode} (10s limit)` : "AI review mode";
  $("#cr-result").innerHTML = "";
  setMsg($("#cr-msg"), "");

  crTimer?.stop();
  crTimer = new CircularTimer($("#cr-timer-mount"));
  crTimer.start(p.time_limit_seconds || 1800, () => {
    showToast("Time is up! Auto-submitting code...", "warning");
    submitCodingRound(true);
  });
}

function renderStdioRun(run, titleLabel) {
  if (!run.ran) {
    return `<div class="info-box">${esc(run.note || "Code execution is unavailable on this server. AI review will still grade your submission.")}</div>`;
  }
  if (run.error) {
    return `<div class="error-box"><b>Execution Error:</b><pre class="code" style="margin-top:.4rem">${esc(run.error)}</pre></div>`;
  }
  const rows = (run.results || []).map((r) => {
    const mark = r.ok ? `<span class="test-ok">✓ Pass</span>` : `<span class="test-fail">✗ Fail</span>`;
    let detail = r.input !== null && r.input !== undefined
      ? `<div><span class="muted">Input:</span> <code>${esc(r.input)}</code> &bull; <span class="muted">Expected:</span> <code>${esc(r.expected)}</code> &bull; <span class="muted">Got:</span> <code>${esc(r.got ?? "")}</code></div>`
      : `<span class="muted">Hidden test case</span>`;
    if (r.error) detail += `<div class="test-fail">${esc(r.error)}</div>`;
    return `<div class="test-row"><b>${esc(titleLabel)} ${r.index}:</b> ${mark} ${detail}</div>`;
  }).join("");
  const cls = run.passed === run.total ? "good" : run.passed === 0 ? "bad" : "warn";
  return `<p style="margin-top:.75rem"><span class="pill ${cls}">Passed ${run.passed} of ${run.total} tests</span></p>${rows}`;
}

async function runCodingRoundSamples() {
  const btn = $("#cr-run-btn");
  btn.disabled = true; btn.textContent = "Running sample tests...";
  setMsg($("#cr-msg"), "");
  try {
    const run = await api("/coding/run", "POST", { problem_id: crState.problem_id, code: crEditor.getValue() });
    $("#cr-run-out").innerHTML = renderStdioRun(run, "Sample");
  } catch (err) {
    setMsg($("#cr-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Run Sample Tests";
  }
}

async function submitCodingRound(auto = false) {
  if (!crState || crState.submitted) return;
  const code = crEditor.getValue();
  if (!auto && code.trim().length < 5) {
    setMsg($("#cr-msg"), "Write some code first");
    return;
  }
  crState.submitted = true;
  crTimer?.stop();
  const btn = $("#cr-submit-btn");
  btn.disabled = true; btn.textContent = "Running hidden tests & AI review...";
  setMsg($("#cr-msg"), "");

  try {
    const out = await api("/coding/submit", "POST", {
      problem_id: crState.problem_id,
      code: code.trim().length >= 5 ? code : (crState.starter_code || "// blank"),
    });
    $("#cr-run-out").innerHTML = renderStdioRun(out.run, "Hidden Test");
    renderCodingRoundResult($("#cr-result"), out);
    setCopilotVisible(true);
    showToast(auto ? "Coding round auto-submitted" : "Coding solution evaluated!", "success");
  } catch (err) {
    crState.submitted = false;
    setMsg($("#cr-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Submit Solution";
  }
}

function renderCodingRoundResult(mount, out) {
  const r = out.review || {};
  mount.innerHTML = `
    <div class="card">
      <div style="text-align:center">
        <div class="score-big ${scoreClass(out.score)}">${num(out.score).toFixed(1)} / 10</div>
        <div class="muted">${out.run?.ran ? `Hidden tests: ${out.run.passed}/${out.run.total} &bull; 50% tests + 50% AI review` : "AI code review"}</div>
      </div>
      ${bar("Correctness", r.correctness)}
      ${bar("Edge cases", r.edge_cases)}
      ${bar("Complexity", r.complexity ?? r.efficiency)}
      ${bar("Readability", r.readability)}
      <div class="btn-row" style="margin:.75rem 0">
        ${r.time_complexity ? `<span class="pill">Time: ${esc(r.time_complexity)}</span>` : ""}
        ${r.space_complexity ? `<span class="pill">Space: ${esc(r.space_complexity)}</span>` : ""}
      </div>
      <p><b>Feedback:</b> ${esc(r.feedback)}</p>
      ${(r.suggestions || []).length ? `<ul>${r.suggestions.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
      ${out.reference_solution ? `<details><summary>Reference solution</summary><pre class="code">${esc(out.reference_solution)}</pre></details>` : ""}
    </div>`;
  animateBars(mount);
  mount.scrollIntoView({ behavior: "smooth" });
}

async function loadPastCodingRound(id) {
  hideAllInterviewStages();
  try {
    const data = await api("/coding/interview/" + id);
    showCodingRoundProblem(data.problem);
    crTimer?.stop();
    $("#cr-timer-mount").innerHTML = `<span class="pill good">Completed</span>`;
    if (data.submission) {
      crState.submitted = true;
      setCopilotVisible(true);
      crEditor.setValue(data.submission.code);
      if (data.submission.run) $("#cr-run-out").innerHTML = renderStdioRun(data.submission.run, "Hidden Test");
      renderCodingRoundResult($("#cr-result"), data.submission);
    }
  } catch (err) {
    $("#coding-stage").classList.remove("hidden");
    setMsg($("#cr-msg"), err.message);
  }
}

// ---------------- Mode 4: Communication Round
async function startCommunicationRound(e) {
  e.preventDefault();
  const btn = $("#comm-start-btn");
  btn.disabled = true; btn.textContent = "Preparing topics...";
  setMsg($("#comm-setup-msg"), "");
  try {
    const data = await api("/communication/start", "POST", {
      role: $("#comm-role").value,
      level: $("#comm-level").value,
    });
    commState = { ...data, idx: 0, timerRunning: false };
    setCopilotVisible(false);
    hideAllInterviewStages();
    $("#comm-stage").classList.remove("hidden");
    renderCommSection();
    showToast("Communication round ready!", "success");
  } catch (err) {
    setMsg($("#comm-setup-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Start Communication Round";
  }
}

function stopCommMic() {
  if (commRec && commSpeechActive) {
    try { commRec.stop(); } catch {}
  }
  commSpeechActive = false;
  const micBtn = $("#comm-sec-mic-btn");
  if (micBtn) { micBtn.classList.remove("recording"); micBtn.textContent = "Speak (Mic)"; }
}

function renderCommSection() {
  stopCommMic();
  commTimer?.stop();
  commState.timerRunning = false;

  const sec = commState.sections[commState.idx];
  const isD = sec.section_key === "D";

  $("#comm-sec-badge").textContent = `Section ${sec.section_key} • ${sec.time_limit_seconds}s`;
  $("#comm-sec-title").textContent = sec.section_title;
  $("#comm-prompt").textContent = sec.prompt;
  $("#comm-transcript").value = sec.transcript || "";
  $("#comm-transcript").disabled = sec.submitted;
  $("#comm-mic-status").textContent = "";
  setMsg($("#comm-msg"), "");

  $("#comm-steps").innerHTML = commState.sections.map((s, i) => {
    const cls = ["step-pill", i === commState.idx ? "active" : "", s.submitted ? "done" : ""].filter(Boolean).join(" ");
    return `<span class="${cls}">Section ${esc(s.section_key)} (${s.time_limit_seconds}s)</span>`;
  }).join("");

  const warnBox = $("#comm-speech-warn");
  if (isD && !SpeechRec) {
    warnBox.classList.remove("hidden");
    warnBox.innerHTML = `<b>SpeechRecognition unsupported:</b> This browser does not support Web Speech API microphone transcription. Please use Google Chrome or Microsoft Edge for voice input, or type your response before the 45-second timer expires.`;
  } else if (!SpeechRec) {
    warnBox.classList.remove("hidden");
    warnBox.innerHTML = `<b>Note:</b> Web Speech API is unavailable in this browser. You can type your response instead.`;
  } else {
    warnBox.classList.add("hidden");
  }

  $("#comm-sec-start-btn").classList.toggle("hidden", sec.submitted);
  $("#comm-sec-start-btn").disabled = false;
  $("#comm-sec-start-btn").textContent = isD ? "Start 45s Speaking" : `Start ${sec.time_limit_seconds}s Timer`;
  $("#comm-sec-restart-btn").classList.toggle("hidden", !isD || sec.submitted);
  $("#comm-sec-mic-btn").classList.toggle("hidden", sec.submitted || !SpeechRec);
  $("#comm-sec-submit-btn").classList.toggle("hidden", sec.submitted);

  $("#comm-timer-mount").innerHTML = `
    <div class="circle-timer">
      <svg viewBox="0 0 78 78">
        <circle class="ring-bg" cx="39" cy="39" r="33"></circle>
        <circle class="ring-fg" cx="39" cy="39" r="33"></circle>
      </svg>
      <span class="timer-text">${fmtClock(sec.time_limit_seconds)}</span>
    </div>`;
}

async function startCommSection() {
  const sec = commState.sections[commState.idx];
  if (sec.submitted || commState.timerRunning) return;
  setMsg($("#comm-msg"), "");

  try {
    await api(`/communication/${commState.interview_id}/section/${sec.section_key}/start`, "POST", {});
  } catch (err) {
    setMsg($("#comm-msg"), err.message);
    return;
  }

  commState.timerRunning = true;
  $("#comm-sec-start-btn").disabled = true;
  commTimer = new CircularTimer($("#comm-timer-mount"));
  commTimer.start(sec.time_limit_seconds, () => {
    stopCommMic();
    showToast(`Section ${sec.section_key} time is up! Submitting...`, "warning");
    submitCommSection(true);
  });

  if (sec.section_key === "D" && SpeechRec) {
    startCommMic(true);
  }
}

async function restartCommSection() {
  const sec = commState.sections[commState.idx];
  if (sec.submitted) return;
  stopCommMic();
  commTimer?.stop();
  commState.timerRunning = false;
  $("#comm-transcript").value = "";
  await startCommSection();
  showToast("Section D restarted", "info");
}

function startCommMic(clearFirst = false) {
  if (!SpeechRec) return;
  if (commSpeechActive) return;
  const area = $("#comm-transcript");
  const status = $("#comm-mic-status");
  const btn = $("#comm-sec-mic-btn");

  const rec = new SpeechRec();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = navigator.language || "en-US";
  if (clearFirst) area.value = "";
  const base = area.value && !area.value.endsWith(" ") ? area.value + " " : area.value;
  let finalText = "";

  rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const piece = e.results[i][0].transcript;
      if (e.results[i].isFinal) finalText += piece + " ";
      else interim += piece;
    }
    area.value = base + finalText + interim;
  };
  rec.onerror = (e) => { status.textContent = "Mic error: " + e.error; };
  rec.onend = () => {
    commSpeechActive = false;
    btn.classList.remove("recording");
    btn.textContent = "Speak (Mic)";
    if (!status.textContent.startsWith("Mic error")) status.textContent = "";
  };

  try {
    rec.start();
    commRec = rec;
    commSpeechActive = true;
    btn.classList.add("recording");
    btn.textContent = "Stop Mic";
    status.textContent = "Listening...";
  } catch {
    status.textContent = "Could not start microphone";
  }
}

function toggleCommMic() {
  if (commSpeechActive) stopCommMic();
  else startCommMic(false);
}

async function submitCommSection(auto = false) {
  const sec = commState.sections[commState.idx];
  if (!sec || sec.submitted) return;

  if (sec.section_key === "D" && !commState.timerRunning && !auto) {
    setMsg($("#comm-msg"), "Click 'Start 45s Speaking' first so your 45-second timer begins.");
    return;
  }

  stopCommMic();
  const elapsed = commTimer ? commTimer.elapsedSeconds() : 0;
  commTimer?.stop();
  commState.timerRunning = false;

  const btn = $("#comm-sec-submit-btn");
  btn.disabled = true; btn.textContent = "Evaluating...";
  setMsg($("#comm-msg"), "");

  try {
    const res = await api(`/communication/${commState.interview_id}/section/${sec.section_key}/submit`, "POST", {
      transcript: $("#comm-transcript").value,
      duration_seconds: Math.min(elapsed, sec.time_limit_seconds),
    });
    commState.sections[commState.idx] = res.section;
    renderSectionFeedback(res.section);

    if (res.completed) {
      const full = await api(`/communication/${commState.interview_id}`);
      $("#comm-stage").classList.add("hidden");
      renderCommResults(full);
      setCopilotVisible(true);
      showToast("Communication round completed!", "success");
    } else if (commState.idx < commState.sections.length - 1) {
      commState.idx++;
      renderCommSection();
      showToast(`Section ${sec.section_key} evaluated! Moving to Section ${commState.sections[commState.idx].section_key}.`, "success");
    }
  } catch (err) {
    setMsg($("#comm-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Submit Section";
  }
}

function renderSectionFeedback(s) {
  const mount = $("#comm-sec-feedback");
  mount.innerHTML = `
    <div class="card">
      <span class="tag">Last Completed: Section ${esc(s.section_key)}</span>
      <h3>${esc(s.section_title)} — Score: <span class="score-big ${scoreClass(s.score)}" style="font-size:1.5rem">${num(s.score).toFixed(1)}</span> / 10</h3>
      ${bar("Clarity", s.clarity)}
      ${bar("Relevance", s.relevance)}
      ${bar("Structure", s.structure)}
      ${bar("Confidence", s.confidence)}
      ${bar("Vocabulary", s.vocabulary)}
      ${bar("Coherence", s.coherence)}
      <p><b>Feedback:</b> ${esc(s.feedback)}</p>
    </div>`;
  animateBars(mount);
}

async function finishCommRoundEarly() {
  stopCommMic();
  commTimer?.stop();
  try {
    const full = await api(`/communication/${commState.interview_id}/complete`, "POST", {});
    $("#comm-stage").classList.add("hidden");
    renderCommResults(full);
    setCopilotVisible(true);
  } catch (err) {
    setMsg($("#comm-msg"), err.message);
  }
}

async function loadPastCommunication(id) {
  setCopilotVisible(true);
  hideAllInterviewStages();
  try {
    const full = await api("/communication/" + id);
    renderCommResults(full);
  } catch (err) {
    $("#comm-results").classList.remove("hidden");
    $("#comm-results").innerHTML = `<div class="card msg">${esc(err.message)}</div>`;
  }
}

function renderCommResults(data) {
  const box = $("#comm-results");
  box.classList.remove("hidden");
  const overall = num(data.overall_score);

  box.innerHTML = `
    <div class="card" style="text-align:center">
      <div class="muted">${esc(data.role)} | ${esc(data.level)} | Communication Round</div>
      <div class="score-big ${scoreClass(overall)}">${overall.toFixed(1)} / 10</div>
      <div class="muted">Overall Communication Score</div>
    </div>
    ${data.sections.map((s) => `
      <div class="card">
        <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:.4rem">
          <span class="tag">Section ${esc(s.section_key)} (${s.time_limit_seconds}s)</span>
          <span class="pill ${scoreClass(s.score)}">Score: ${num(s.score).toFixed(1)} / 10</span>
        </div>
        <h3>${esc(s.section_title)}</h3>
        <p class="muted">${esc(s.prompt)}</p>
        <div class="your-answer">${esc(s.transcript) || "<i>No transcript recorded</i>"}</div>
        <div style="margin-top:.85rem">
          ${bar("Clarity", s.clarity)}
          ${bar("Relevance", s.relevance)}
          ${bar("Structure", s.structure)}
          ${bar("Confidence", s.confidence)}
          ${bar("Vocabulary", s.vocabulary)}
          ${bar("Coherence", s.coherence)}
        </div>
        <p><b>Feedback:</b> ${esc(s.feedback)}</p>
        ${s.metrics?.tips?.length ? `<ul>${s.metrics.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
      </div>`).join("")}
    <div class="btn-row">
      <a class="btn" href="interview.html?mode=communication">New Communication Round</a>
      <a class="btn secondary" href="dashboard.html">Go to dashboard</a>
    </div>`;
  animateBars(box);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ------------------------------------------------------------------ Page: dashboard
function drawCharts(d) {
  if (typeof Chart === "undefined") {
    const msg = "Charts could not load (they need an internet connection).";
    $("#trend-note").textContent = msg; $("#skill-note").textContent = msg;
    return;
  }
  const tickColor = "#94a3b8";
  const gridColor = "rgba(148, 163, 184, 0.12)";

  if (!d.trend.length) $("#trend-note").textContent = "Complete a round to see your progress.";
  else {
    new Chart($("#trend-chart"), {
      type: "line",
      data: {
        labels: d.trend.map((t) => fmtDate(t.date)),
        datasets: [{ label: "Overall score", data: d.trend.map((t) => t.score), borderColor: "#818cf8",
                     backgroundColor: "rgba(99, 102, 241, 0.18)", fill: true, tension: 0.35 }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#e2e8f0" } } },
        scales: {
          x: { ticks: { color: tickColor }, grid: { color: gridColor } },
          y: { min: 0, max: 10, ticks: { color: tickColor }, grid: { color: gridColor } },
        },
      },
    });
  }

  if (!d.skills.length) { $("#skill-note").textContent = "Your skills will appear here after your first round."; return; }
  const labels = d.skills.map((s) => s.skill), values = d.skills.map((s) => s.average);
  const radar = d.skills.length >= 3;
  new Chart($("#skill-chart"), {
    type: radar ? "radar" : "bar",
    data: {
      labels,
      datasets: [{
        label: "Average score", data: values, borderColor: "#22d3ee",
        backgroundColor: radar ? "rgba(34, 211, 238, 0.18)" : "rgba(34, 211, 238, 0.5)",
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: radar
        ? { r: { min: 0, max: 10, ticks: { stepSize: 2, color: tickColor, backdropColor: "transparent" }, pointLabels: { color: "#cbd5e1" }, grid: { color: gridColor }, angleLines: { color: gridColor } } }
        : { x: { ticks: { color: tickColor }, grid: { color: gridColor } }, y: { min: 0, max: 10, ticks: { color: tickColor }, grid: { color: gridColor } } },
    },
  });
}

function renderCommunication(c, commRounds) {
  const parts = [];
  if (commRounds && commRounds.count) {
    parts.push(`<p><b>${commRounds.count}</b> Communication round${commRounds.count === 1 ? "" : "s"}, average <b>${commRounds.average}</b>/10</p>`);
  }
  if (!c) {
    parts.push(`<p class="muted">Complete a mock interview or communication round to see voice &amp; speaking stats.</p>`);
    return parts.join("");
  }
  const pills = [
    `<span class="pill ${c.fillers_per_100_words > 3 ? "warn" : "good"}">${c.fillers_per_100_words} filler words per 100 words</span>`,
  ];
  if (c.avg_wpm) pills.push(`<span class="pill ${c.pace === "good" ? "good" : "warn"}">${c.avg_wpm} words/min (${esc(c.pace)})</span>`);
  if (c.star_coverage != null) pills.push(`<span class="pill ${c.star_coverage >= 75 ? "good" : "warn"}">STAR coverage ${c.star_coverage}%</span>`);
  if (c.common_tone) pills.push(`<span class="pill">usual tone: ${esc(c.common_tone.replace("_", " "))}</span>`);
  parts.push(pills.join("") + `<p class="muted">Based on your latest ${c.answers_analysed} answers.</p>`);
  return parts.join("");
}

function renderCodingStats(c) {
  if (!c.count) return `<p class="muted">No coding practice yet.</p>`;
  return `<p><b>${c.count}</b> submission${c.count === 1 ? "" : "s"}, average <b>${c.average}</b>/10</p>` +
    c.recent.map((r) => `<div class="muted">${esc(r.title)}: ${num(r.score).toFixed(1)}</div>`).join("");
}

function renderPlan(p) {
  $("#plan").innerHTML = `
    <p>${esc(p.summary)}</p>
    ${p.weak_areas.map((w) => `<div class="comm"><h4>${esc(w.skill)}</h4><div class="muted">${esc(w.why)}</div>
        <ul>${w.actions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>`).join("")}
    <h4 style="margin-top:1rem">7-day plan</h4>
    <div class="table-wrap"><table>
      <thead><tr><th>Day</th><th>Focus</th><th>Task</th></tr></thead>
      <tbody>${p.week_plan.map((d) => `<tr><td>${esc(d.day)}</td><td class="wrap">${esc(d.focus)}</td><td class="wrap">${esc(d.task)}</td></tr>`).join("")}</tbody>
    </table></div>
    ${p.search_terms.length ? `<p class="muted" style="margin-top:.75rem">Search for: ${p.search_terms.map((t) => `<span class="pill">${esc(t)}</span>`).join("")}</p>` : ""}`;
}

function viewHref(i) {
  if (["aptitude", "communication", "coding"].includes(i.interview_type)) {
    return `interview.html?mode=${encodeURIComponent(i.interview_type)}&id=${i.id}`;
  }
  return `interview.html?id=${i.id}`;
}

async function initDashboard() {
  try {
    const d = await api("/dashboard");
    $("#stat-avg").textContent = d.interviews_completed ? d.overall_average.toFixed(1) : "-";
    $("#stat-count").textContent = d.interviews_completed;
    $("#stat-coding").textContent = d.coding.count ? d.coding.average.toFixed(1) : "-";
    if ($("#stat-aptitude")) {
      $("#stat-aptitude").textContent = d.aptitude?.count ? d.aptitude.average.toFixed(1) : "-";
    }

    $("#categories").innerHTML = d.interviews_completed
      ? Object.entries(d.categories).map(([k, v]) => bar(k[0].toUpperCase() + k.slice(1), v)).join("")
      : `<p class="muted">Complete an interview to see your stats.</p>`;

    $("#skills").innerHTML = d.skills.length
      ? d.skills.map((s) => bar(s.skill, s.average)).join("")
      : `<p class="muted">No skills tracked yet.</p>`;
    animateBars(document);

    const interviewWeak = d.weak_skills.filter((s) => !s.startsWith("Coding:") && !s.startsWith("Aptitude:") && !s.startsWith("Communication:"));
    if (interviewWeak.length && d.skills.length > 1) {
      $("#weak-box").innerHTML = `<p class="muted" style="margin-top:.6rem">Weakest: ${interviewWeak.map((s) => `<span class="pill warn">${esc(s)}</span>`).join("")}</p>
        <a class="btn small" href="interview.html?focus=1">Practise weak skills</a>`;
    }

    $("#comm").innerHTML = renderCommunication(d.communication, d.communication_rounds);
    $("#coding").innerHTML = renderCodingStats(d.coding);

    $("#recent").innerHTML = d.recent.map((i) => `
      <tr><td>${fmtDate(i.date)}</td><td>${esc(i.role)}</td><td>${esc(i.level)}</td>
          <td><span class="tag" style="margin:0">${esc(i.interview_type)}</span></td>
          <td><b>${num(i.overall_score).toFixed(1)}</b></td>
          <td><a href="${viewHref(i)}">View</a></td></tr>`).join("")
      || `<tr><td colspan="6" class="muted">No rounds completed yet.</td></tr>`;

    drawCharts(d);
  } catch (err) {
    $("#categories").innerHTML = `<p class="msg">${esc(err.message)}</p>`;
  }

  $("#plan-btn").addEventListener("click", async () => {
    const btn = $("#plan-btn");
    btn.disabled = true; btn.textContent = "Building your plan...";
    setMsg($("#plan-msg"), "");
    try {
      renderPlan((await api("/dashboard/recommendations", "POST")).plan);
      showToast("Study plan ready!", "success");
    } catch (err) {
      setMsg($("#plan-msg"), err.message);
    } finally {
      btn.disabled = false; btn.textContent = "Generate study plan";
    }
  });
}

// ------------------------------------------------------------------ Page: history
async function initHistory() {
  try {
    const { history } = await api("/interview/history");
    $("#history-body").innerHTML = history.map((i) => `
      <tr><td>${fmtDate(i.created_at)}</td><td>${esc(i.role)}</td><td>${esc(i.level)}</td>
          <td><span class="tag" style="margin:0">${esc(i.interview_type)}</span></td>
          <td>${esc(i.status)}</td>
          <td>${i.overall_score != null ? num(i.overall_score).toFixed(1) : "-"}</td>
          <td>${i.status === "completed" ? `<a href="${viewHref(i)}">View</a>` : ""}</td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">No interviews yet.</td></tr>`;
  } catch (err) {
    $("#history-body").innerHTML = `<tr><td colspan="7" class="msg">${esc(err.message)}</td></tr>`;
  }
  try {
    const { history } = await api("/coding/history");
    $("#coding-body").innerHTML = history.map((s) => `
      <tr><td>${fmtDate(s.created_at)}</td><td class="wrap">${esc(s.title)}</td>
          <td><span class="tag" style="margin:0">${esc(s.language || "Python")}</span></td>
          <td>${esc(s.level)}</td>
          <td>${esc(s.topic)}</td>
          <td>${s.tests_total != null ? `${s.tests_passed}/${s.tests_total}` : "-"}</td>
          <td><b>${num(s.score).toFixed(1)}</b></td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">No coding practice yet.</td></tr>`;
  } catch (err) {
    $("#coding-body").innerHTML = `<tr><td colspan="7" class="msg">${esc(err.message)}</td></tr>`;
  }
}

// ------------------------------------------------------------------ Page: coding (standalone Coding Lab)
let currentProblem = null;
let cpTimer = null;
let cpEditor = null;

function initCoding() {
  copilotContextProvider = () => ({
    page_context: "coding_lab",
    interview_id: currentProblem?.interview_id || null,
    interview_type: "coding",
    role: (currentProblem?.language || "Python") + " Developer",
    current_question: currentProblem ? `${currentProblem.title}\n${currentProblem.description}` : "",
    coding_language: currentProblem?.language || $("#cp-lang")?.value || "Python",
    code: cpEditor ? cpEditor.getValue().slice(0, 3500) : "",
    active_round: Boolean(currentProblem && !currentProblem.submitted),
  });

  $("#cp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#cp-btn");
    btn.disabled = true; btn.textContent = "Creating problem... (about 10-20 seconds)";
    setMsg($("#cp-msg"), "");
    try {
      const p = await api("/coding/start", "POST", {
        language: $("#cp-lang").value,
        difficulty: $("#cp-level").value,
        time_limit_minutes: Number($("#cp-time").value),
        topic: $("#cp-topic").value,
      });
      showProblem(p);
      showToast("Coding problem generated!", "success");
    } catch (err) {
      setMsg($("#cp-msg"), err.message);
    } finally {
      btn.disabled = false; btn.textContent = "Start Coding Problem";
    }
  });

  $("#run-btn").addEventListener("click", runTests);
  $("#submit-code-btn").addEventListener("click", () => submitCode(false));
  $("#new-problem-btn").addEventListener("click", () => {
    cpTimer?.stop();
    setCopilotVisible(true);
    $("#problem").classList.add("hidden");
    $("#cp-setup").classList.remove("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
}

function showProblem(p) {
  currentProblem = { ...p, submitted: false };
  setCopilotVisible(false);
  $("#cp-setup").classList.add("hidden");
  $("#problem").classList.remove("hidden");
  $("#p-lang").textContent = p.language || "Python";
  $("#p-level").textContent = p.difficulty || p.level;
  $("#p-topic").textContent = p.topic;
  $("#p-title").textContent = p.title;
  $("#p-desc").textContent = p.description;
  $("#p-lang-display").textContent = p.language || "Python";

  if (p.constraints) {
    $("#p-constraints-wrap").classList.remove("hidden");
    $("#p-constraints").textContent = p.constraints;
  } else {
    $("#p-constraints-wrap").classList.add("hidden");
  }

  if (p.is_round) {
    $("#p-examples").innerHTML = (p.examples || []).map((ex, i) => `
      <div class="comm" style="margin-top:.5rem">
        <div><b>Example ${i + 1}:</b></div>
        <pre class="code">Input:\n${esc(ex.input)}\nOutput:\n${esc(ex.output)}</pre>
        ${ex.explanation ? `<div class="muted">${esc(ex.explanation)}</div>` : ""}
      </div>`).join("");
  } else {
    $("#p-examples").innerHTML = p.examples.map((ex) =>
      `<pre class="code">${esc(p.function_name)}(${ex.args.map(jsonStr).join(", ")})  →  ${esc(jsonStr(ex.expected))}</pre>`).join("");
  }

  if (!cpEditor) cpEditor = createCodeEditor($("#code"), p.language || "Python");
  cpEditor.setLanguage(p.language || "Python");
  cpEditor.setValue(p.starter_code);
  cpEditor.refresh();

  $("#run-btn").classList.toggle("hidden", !p.can_run_tests && !p.is_round);
  $("#p-runner-hint").textContent = p.can_run_tests ? `Sandbox: ${p.runner_mode || "sandbox"} (10s limit)` : "AI review mode";
  $("#run-out").innerHTML = p.can_run_tests ? ""
    : `<div class="info-box">Code execution is set to <b>${esc(p.runner_mode || "off")}</b>, so Submit will run AI code review.</div>`;
  $("#code-result").innerHTML = "";
  setMsg($("#code-msg"), "");

  cpTimer?.stop();
  if (p.time_limit_seconds) {
    cpTimer = new CircularTimer($("#p-timer-mount"));
    cpTimer.start(p.time_limit_seconds, () => {
      showToast("Time is up! Auto-submitting...", "warning");
      submitCode(true);
    });
  }
}

function renderRun(run) {
  if (currentProblem?.is_round) return renderStdioRun(run, "Sample");
  if (!run.ran) {
    return `<div class="info-box">Tests could not run${run.note ? ": " + esc(run.note) : ""}. The AI will still review your code.</div>`;
  }
  if (run.error) return `<div class="error-box"><b>Your code did not run:</b> ${esc(run.error)}</div>`;
  const fn = currentProblem.function_name;
  const rows = run.results.map((r) => {
    const mark = r.ok ? `<span class="test-ok">✓ pass</span>` : `<span class="test-fail">✗ fail</span>`;
    let detail = r.args ? `<code>${esc(fn)}(${r.args.map(jsonStr).join(", ")})</code> expected <code>${esc(jsonStr(r.expected))}</code>, got <code>${esc(jsonStr(r.got))}</code>`
                        : `<span class="muted">hidden test</span>`;
    if (r.error) detail += ` <span class="test-fail">${esc(r.error)}</span>`;
    return `<div class="test-row">Test ${r.index}: ${mark} ${detail}</div>`;
  }).join("");
  const cls = run.passed === run.total ? "good" : run.passed === 0 ? "bad" : "warn";
  return `<p><span class="pill ${cls}">Passed ${run.passed} of ${run.total} tests</span></p>${rows}`;
}

async function runTests() {
  const btn = $("#run-btn");
  btn.disabled = true; btn.textContent = "Running...";
  setMsg($("#code-msg"), "");
  try {
    const run = await api("/coding/run", "POST", { problem_id: currentProblem.problem_id, code: cpEditor.getValue() });
    $("#run-out").innerHTML = renderRun(run);
  } catch (err) {
    setMsg($("#code-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Run Sample Tests";
  }
}

async function submitCode(auto = false) {
  if (!currentProblem || currentProblem.submitted) return;
  const code = cpEditor.getValue();
  if (!auto && code.trim().length < 5) {
    setMsg($("#code-msg"), "Write some code first");
    return;
  }
  currentProblem.submitted = true;
  cpTimer?.stop();
  const btn = $("#submit-code-btn");
  btn.disabled = true; btn.textContent = "Submitting...";
  setMsg($("#code-msg"), "");
  try {
    const out = await api("/coding/submit", "POST", {
      problem_id: currentProblem.problem_id,
      code: code.trim().length >= 5 ? code : (currentProblem.starter_code || "// blank"),
    });
    $("#run-out").innerHTML = currentProblem.is_round ? renderStdioRun(out.run, "Hidden Test") : renderRun(out.run);
    renderCodingRoundResult($("#code-result"), out);
    setCopilotVisible(true);
    showToast("Solution evaluated!", "success");
  } catch (err) {
    currentProblem.submitted = false;
    setMsg($("#code-msg"), err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Submit Solution";
  }
}

// ------------------------------------------------------------------ Boot
document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (!["index", "reset"].includes(page)) { requireAuth(); renderNav(); }
  initCopilot();
  const pages = {
    index: initIndex, reset: initReset, account: initAccount, resume: initResume,
    interview: initInterview, dashboard: initDashboard, history: initHistory,
    coding: initCoding,
  };
  pages[page]?.();
});
