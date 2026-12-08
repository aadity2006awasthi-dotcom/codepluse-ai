let activeInputMode = "paste";
let presetsCache = [];
let lastAuditResult = null;

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.display = "block";
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => { el.style.display = "none"; }, 3800);
}

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function switchInputMode(mode, btn) {
  activeInputMode = mode;
  document.querySelectorAll(".input-mode").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".input-tabs .tab-pill").forEach(el => el.classList.remove("active"));
  document.getElementById(`mode-${mode}`).classList.add("active");
  if (btn) btn.classList.add("active");
}

function switchOutputTab(tabId, btn) {
  document.querySelectorAll(".output-pane").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".output-tabs .tab-pill").forEach(el => el.classList.remove("active"));
  document.getElementById(tabId).classList.add("active");
  if (btn) btn.classList.add("active");
}

async function loadPresets() {
  try {
    const resp = await fetch("/api/presets");
    const data = await resp.json();
    presetsCache = data.presets || [];
    const wrap = document.getElementById("preset-buttons");
    wrap.innerHTML = presetsCache
      .map(p => `<button class="btn btn-sm" onclick="applyPreset('${esc(p.id)}')">${esc(p.title)}</button>`)
      .join("");
    if (presetsCache.length) {
      applyPreset(presetsCache[0].id, false);
    }
  } catch (err) {
    showToast("Failed to load presets: " + err.message);
  }
}

function applyPreset(id, notify = true) {
  const preset = presetsCache.find(p => p.id === id);
  if (!preset) return;
  switchInputMode("paste", document.querySelector('.input-tabs .tab-pill[data-mode="paste"]'));
  document.getElementById("filename-input").value = preset.filename;
  document.getElementById("lang-select").value = preset.language;
  document.getElementById("code-input").value = preset.code;
  if (notify) showToast(`Loaded preset: ${preset.title}`);
}

async function runAudit() {
  const btn = document.getElementById("btn-audit");
  const useGemini = document.getElementById("opt-gemini").checked;
  const runSandbox = document.getElementById("opt-sandbox").checked;

  btn.disabled = true;
  btn.textContent = "Auditing & Refactoring...";

  try {
    let resp;
    if (activeInputMode === "paste") {
      const code = document.getElementById("code-input").value;
      if (!code.trim()) throw new Error("Paste some code first.");
      resp = await fetch("/api/audit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code,
          filename: document.getElementById("filename-input").value.trim(),
          language: document.getElementById("lang-select").value,
          use_gemini: useGemini,
          run_sandbox: runSandbox,
        }),
      });
    } else if (activeInputMode === "github") {
      const url = document.getElementById("github-url-input").value.trim();
      if (!url) throw new Error("Enter a public GitHub URL.");
      resp = await fetch("/api/audit/github", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, use_gemini: useGemini, run_sandbox: runSandbox }),
      });
    } else {
      const fileEl = document.getElementById("file-upload-input");
      if (!fileEl.files || !fileEl.files[0]) throw new Error("Select a file to upload.");
      const form = new FormData();
      form.append("file", fileEl.files[0]);
      form.append("use_gemini", String(useGemini));
      form.append("run_sandbox", String(runSandbox));
      resp = await fetch("/api/audit/upload", { method: "POST", body: form });
    }

    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `Request failed (${resp.status})`);
    lastAuditResult = data;
    renderAuditResult(data);
    document.getElementById("btn-report").disabled = false;
    showToast("Hybrid Audit Complete!");
  } catch (err) {
    showToast("Audit Error: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Run Hybrid Audit & Auto-Refactor";
  }
}

function renderAuditResult(data) {
  const before = data.before;
  const after = data.after;
  const ai = data.ai;

  const modePill = document.getElementById("engine-mode-pill");
  modePill.textContent = `Engine: ${ai.engine_mode} (${ai.model_used})`;
  modePill.className = `pill ${ai.engine_mode === "gemini-hybrid" ? "safe" : "info"}`;

  document.getElementById("score-before").textContent = `${before.scores.overall}/100`;
  document.getElementById("score-after").textContent = `${after.scores.overall}/100`;
  document.getElementById("complexity-before").textContent = `Complexity: ${before.metrics.cyclomatic_complexity}`;
  document.getElementById("complexity-after").textContent = `Complexity: ${after.metrics.cyclomatic_complexity}`;

  document.getElementById("bigo-time").textContent = `${ai.big_o.before_time} → ${ai.big_o.after_time}`;
  document.getElementById("bigo-space").textContent = `${ai.big_o.before_space} → ${ai.big_o.after_space}`;
  document.getElementById("exec-summary").textContent = ai.executive_summary + (ai.warning ? ` (${ai.warning})` : "");

  const hl = document.getElementById("highlights-list");
  hl.innerHTML = (ai.improvement_highlights || []).map(item => `<li>${esc(item)}</li>`).join("");

  const sbx = data.sandbox;
  const sbxBadge = document.getElementById("sandbox-badge");
  if (!sbx) {
    sbxBadge.className = "pill info";
    sbxBadge.textContent = "Sandbox: Python only";
  } else if (sbx.syntax_ok && sbx.failed === 0 && sbx.passed > 0) {
    sbxBadge.className = "pill safe";
    sbxBadge.textContent = `Sandbox Verified: ${sbx.passed} passed`;
  } else if (sbx.syntax_ok) {
    sbxBadge.className = "pill warn";
    sbxBadge.textContent = sbx.summary || "Sandbox Checked";
  } else {
    sbxBadge.className = "pill danger";
    sbxBadge.textContent = "Sandbox Syntax Error";
  }

  renderRadarSvg(before.scores, after.scores);
  renderDiffTable(data.diff?.line_diff || []);
  renderFindings(data.findings || []);
  renderTestsAndSandbox(ai.unit_tests || "", sbx);
  renderRepoScan(data.repo_scan || null);
}

function renderRadarSvg(beforeScores, afterScores) {
  const svg = document.getElementById("radar-svg");
  const axes = [
    { key: "security", label: "Security" },
    { key: "performance", label: "Perf" },
    { key: "maintainability", label: "Maint" },
    { key: "readability", label: "Read" },
    { key: "testability", label: "Test" },
  ];
  const cx = 130, cy = 112, r = 74;
  const pts = (scores) => axes.map((a, idx) => {
    const angle = (-Math.PI / 2) + (idx * 2 * Math.PI / axes.length);
    const val = Math.max(10, Math.min(100, scores[a.key] || 0)) / 100;
    return `${(cx + r * val * Math.cos(angle)).toFixed(1)},${(cy + r * val * Math.sin(angle)).toFixed(1)}`;
  }).join(" ");

  const rings = [0.33, 0.66, 1.0].map(scale => {
    const ringPts = axes.map((_, idx) => {
      const angle = (-Math.PI / 2) + (idx * 2 * Math.PI / axes.length);
      return `${(cx + r * scale * Math.cos(angle)).toFixed(1)},${(cy + r * scale * Math.sin(angle)).toFixed(1)}`;
    }).join(" ");
    return `<polygon points="${ringPts}" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="1" />`;
  }).join("");

  const labels = axes.map((a, idx) => {
    const angle = (-Math.PI / 2) + (idx * 2 * Math.PI / axes.length);
    const lx = cx + (r + 22) * Math.cos(angle);
    const ly = cy + (r + 18) * Math.sin(angle);
    return `<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" fill="#94a3b8" font-size="10" text-anchor="middle">${a.label}</text>`;
  }).join("");

  svg.innerHTML = `
    ${rings}
    <polygon points="${pts(beforeScores)}" fill="rgba(245,158,11,0.22)" stroke="#f59e0b" stroke-width="2" />
    <polygon points="${pts(afterScores)}" fill="rgba(34,197,94,0.24)" stroke="#22c55e" stroke-width="2" />
    ${labels}
  `;
}

function renderDiffTable(rows) {
  const wrap = document.getElementById("diff-container");
  if (!rows.length) {
    wrap.innerHTML = `<div class="empty-state">No changes needed.</div>`;
    return;
  }
  wrap.innerHTML = `
    <table class="diff-table">
      <thead>
        <tr><th class="diff-ln">#</th><th>Original Code</th><th class="diff-ln">#</th><th>AI-Improved Code</th></tr>
      </thead>
      <tbody>
        ${rows.map(row => {
          const oldCls = (row.type === "replace" || row.type === "delete") && row.old_text !== "" ? "diff-del" : "";
          const newCls = (row.type === "replace" || row.type === "insert") && row.new_text !== "" ? "diff-add" : "";
          return `
            <tr>
              <td class="diff-ln">${row.old_line ?? ""}</td>
              <td class="${oldCls}">${esc(row.old_text)}</td>
              <td class="diff-ln">${row.new_line ?? ""}</td>
              <td class="${newCls}">${esc(row.new_text)}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    </table>
  `;
}

function renderFindings(findings) {
  document.getElementById("findings-count").textContent = String(findings.length);
  const wrap = document.getElementById("findings-container");
  if (!findings.length) {
    wrap.innerHTML = `<div class="empty-state">Zero critical or structural issues found!</div>`;
    return;
  }
  const sevClass = (s) => (s === "critical" || s === "high") ? "danger" : (s === "medium" ? "warn" : "info");
  wrap.innerHTML = findings.map(f => `
    <div class="finding-card">
      <div class="finding-top">
        <span class="pill ${sevClass(f.severity)}">${esc(f.severity.toUpperCase())} · Line ${f.line}</span>
        <span class="pill info">${esc(f.cwe || f.category)} · ${esc(f.source)}</span>
      </div>
      <h4>${esc(f.title)}</h4>
      <p>${esc(f.description)}</p>
      <div class="finding-fix">Fix: ${esc(f.recommendation)}</div>
    </div>
  `).join("");
}

function renderTestsAndSandbox(unitTests, sbx) {
  document.getElementById("tests-code").textContent = unitTests || "# No unit tests generated for this target.";
  document.getElementById("sandbox-output").textContent = sbx
    ? `${sbx.summary}\n\n${sbx.output || "(no console output)"}`
    : "Sandbox test runner executes for Python targets.";
}

function renderRepoScan(repoScan) {
  const wrap = document.getElementById("repo-container");
  if (!repoScan) {
    wrap.innerHTML = `<div class="empty-state">Use the "GitHub Repo / File" input mode to audit a public GitHub repository.</div>`;
    return;
  }
  wrap.innerHTML = `
    <p><strong>Repository:</strong> ${esc(repoScan.repo)} · <strong>Average Health:</strong> ${repoScan.average_score}/100 · <strong>Deep-Audited Hotspot:</strong> <code>${esc(repoScan.hotspot_path)}</code></p>
    <table class="repo-table">
      <thead><tr><th>File</th><th>Language</th><th>Score</th><th>Security</th><th>Complexity</th><th>Issues</th></tr></thead>
      <tbody>
        ${repoScan.files_scanned.map(f => `
          <tr>
            <td><code>${esc(f.path)}</code></td>
            <td>${esc(f.language)}</td>
            <td>${f.overall_score}/100</td>
            <td>${f.security_score}/100</td>
            <td>${f.complexity}</td>
            <td>${f.issue_count}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

async function copyRefactoredCode() {
  const code = lastAuditResult?.ai?.refactored_code;
  if (!code) return showToast("Run an audit first.");
  await navigator.clipboard.writeText(code);
  showToast("Improved code copied to clipboard!");
}

function downloadBlob(filename, text) {
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

function downloadRefactoredCode() {
  const code = lastAuditResult?.ai?.refactored_code;
  if (!code) return showToast("Run an audit first.");
  const target = lastAuditResult.target || "improved.py";
  downloadBlob(`improved_${target.split("/").pop()}`, code);
}

function downloadReport() {
  const md = lastAuditResult?.report_markdown;
  if (!md) return showToast("Run an audit first.");
  downloadBlob("codepulse_audit_report.md", md);
}

loadPresets();
