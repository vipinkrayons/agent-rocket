// Dispatch — frontend logic
// Talks to the local Flask backend at /api/*

const state = {
  resumeLoaded: false,
  targetsLoaded: false,
  companies: [],
  activeRowId: null,
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function toast(message, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 3200);
}

function getSenderInfo() {
  return {
    name: document.getElementById("input-sender-name").value.trim(),
    phone: document.getElementById("input-sender-phone").value.trim(),
    linkedin: document.getElementById("input-sender-linkedin").value.trim(),
    portfolio: document.getElementById("input-sender-portfolio").value.trim(),
  };
}

function getCreds() {
  return {
    dashscope_key: document.getElementById("input-dashscope-key").value.trim(),
    region: document.getElementById("input-region").value,
    gmail_address: document.getElementById("input-gmail-address").value.trim(),
    gmail_app_password: document.getElementById("input-gmail-password").value.trim(),
  };
}

function checkCredsFilled() {
  const c = getCreds();
  const sender = getSenderInfo();
  const ok = c.dashscope_key && c.gmail_address && c.gmail_app_password && sender.name;
  document.getElementById("creds-step-status").textContent = ok ? "ready" : "not set";
  document.getElementById("creds-step-status").parentElement.parentElement.classList.toggle("complete", ok);
  updateOpenManifestButton();
  return ok;
}

function updateOpenManifestButton() {
  const btn = document.getElementById("btn-open-manifest");
  btn.disabled = !(state.resumeLoaded && state.targetsLoaded && checkCredsFilledSilent());
}

function checkCredsFilledSilent() {
  const c = getCreds();
  const sender = getSenderInfo();
  return !!(c.dashscope_key && c.gmail_address && c.gmail_app_password && sender.name);
}

["input-dashscope-key", "input-gmail-address", "input-gmail-password", "input-sender-name"]
  .forEach(id => document.getElementById(id).addEventListener("input", checkCredsFilled));

// ---------------------------------------------------------------------------
// Resume upload
// ---------------------------------------------------------------------------

const dzResume = document.getElementById("dropzone-resume");
const inputResume = document.getElementById("input-resume");

dzResume.addEventListener("click", () => inputResume.click());
inputResume.addEventListener("change", () => {
  if (inputResume.files.length) uploadResume(inputResume.files[0]);
});
["dragover", "dragleave", "drop"].forEach(evt => {
  dzResume.addEventListener(evt, e => e.preventDefault());
});
dzResume.addEventListener("drop", e => {
  const f = e.dataTransfer.files[0];
  if (f) uploadResume(f);
});

async function uploadResume(file) {
  const resultEl = document.getElementById("resume-result");
  resultEl.textContent = "Reading…";
  resultEl.classList.remove("error");

  const fd = new FormData();
  fd.append("resume", file);

  try {
    const res = await fetch("/api/upload-resume", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Upload failed");

    document.getElementById("dropzone-resume-label").textContent = data.filename;
    dzResume.classList.add("filled");
    resultEl.textContent = `${data.char_count.toLocaleString()} characters extracted`;

    document.getElementById("resume-step-status").textContent = "loaded";
    document.querySelector('[data-step="resume"]').classList.add("complete");

    state.resumeLoaded = true;
    updateOpenManifestButton();
  } catch (err) {
    resultEl.textContent = err.message;
    resultEl.classList.add("error");
  }
}

// ---------------------------------------------------------------------------
// Targets upload
// ---------------------------------------------------------------------------

const dzTargets = document.getElementById("dropzone-targets");
const inputTargets = document.getElementById("input-targets");

dzTargets.addEventListener("click", () => inputTargets.click());
inputTargets.addEventListener("change", () => {
  if (inputTargets.files.length) uploadTargets(inputTargets.files[0]);
});
["dragover", "dragleave", "drop"].forEach(evt => {
  dzTargets.addEventListener(evt, e => e.preventDefault());
});
dzTargets.addEventListener("drop", e => {
  const f = e.dataTransfer.files[0];
  if (f) uploadTargets(f);
});

async function uploadTargets(file) {
  const resultEl = document.getElementById("targets-result");
  resultEl.textContent = "Reading…";
  resultEl.classList.remove("error");

  const fd = new FormData();
  fd.append("companies", file);

  try {
    const res = await fetch("/api/upload-companies", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Upload failed");

    document.getElementById("dropzone-targets-label").textContent = file.name;
    dzTargets.classList.add("filled");
    resultEl.textContent = `${data.count} companies loaded`;

    document.getElementById("targets-step-status").textContent = `${data.count} loaded`;
    document.querySelector('[data-step="targets"]').classList.add("complete");

    state.companies = data.companies;
    state.targetsLoaded = true;
    updateOpenManifestButton();
    renderLedger();
    updateManifestCounts();
  } catch (err) {
    resultEl.textContent = err.message;
    resultEl.classList.add("error");
  }
}

// ---------------------------------------------------------------------------
// Panel switching
// ---------------------------------------------------------------------------

document.getElementById("btn-open-manifest").addEventListener("click", () => {
  document.getElementById("panel-setup").classList.add("hidden");
  document.getElementById("panel-ledger").classList.remove("hidden");
  document.getElementById("ledger-subtitle").textContent =
    `${state.companies.length} companies loaded from your target list.`;
});

document.getElementById("btn-back-setup").addEventListener("click", () => {
  document.getElementById("panel-ledger").classList.add("hidden");
  document.getElementById("panel-setup").classList.remove("hidden");
});

// ---------------------------------------------------------------------------
// Ledger rendering
// ---------------------------------------------------------------------------

function renderLedger() {
  const tbody = document.getElementById("ledger-tbody");
  tbody.innerHTML = "";

  state.companies.forEach(company => {
    const tr = document.createElement("tr");
    tr.dataset.rowId = company._row_id;

    tr.innerHTML = `
      <td class="col-stamp"><div class="postmark ${company.status}"></div></td>
      <td>
        <div class="td-company">${escapeHtml(company.company_name)}</div>
        <div class="td-email">${escapeHtml(company.email)}</div>
      </td>
      <td>${escapeHtml(company.contact_name || "—")}</td>
      <td>${escapeHtml(company.country || "—")}</td>
      <td><span class="status-label ${company.status}">${statusText(company.status)}</span></td>
      <td class="col-actions"><button class="row-open-btn">Open ›</button></td>
    `;

    tr.addEventListener("click", () => openDrawer(company._row_id));
    tbody.appendChild(tr);
  });
}

function statusText(status) {
  const map = {
    pending: "Pending",
    drafted: "Drafted",
    sent: "Sent",
    already_sent: "Already sent",
    send_failed: "Send failed",
  };
  return map[status] || status;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

function updateManifestCounts() {
  document.getElementById("stat-total").textContent = state.companies.length;
  document.getElementById("stat-drafted").textContent =
    state.companies.filter(c => c.status === "drafted").length;
  document.getElementById("stat-sent").textContent =
    state.companies.filter(c => c.status === "sent" || c.status === "already_sent").length;
}

// ---------------------------------------------------------------------------
// Drawer
// ---------------------------------------------------------------------------

const backdrop = document.getElementById("drawer-backdrop");

function openDrawer(rowId) {
  const company = state.companies.find(c => c._row_id === rowId);
  if (!company) return;
  state.activeRowId = rowId;

  document.getElementById("drawer-company").textContent = company.company_name;
  document.getElementById("drawer-email-addr").textContent = company.email;

  document.getElementById("drawer-loading").classList.add("hidden");

  if (company.subject && company.body) {
    showDrawerDraft(company);
  } else {
    document.getElementById("drawer-body-empty").classList.remove("hidden");
    document.getElementById("drawer-body-draft").classList.add("hidden");
  }

  backdrop.classList.add("open");
}

function showDrawerDraft(company) {
  document.getElementById("drawer-body-empty").classList.add("hidden");
  document.getElementById("drawer-body-draft").classList.remove("hidden");
  document.getElementById("drawer-subject").value = company.subject;
  document.getElementById("drawer-body-text").value = company.body;
  document.getElementById("drawer-note").textContent =
    company.status === "sent" ? "Sent." :
    company.status === "already_sent" ? "Already sent in a previous session." :
    company.status === "send_failed" ? "Last send attempt failed — check credentials and try again." : "";
}

document.getElementById("drawer-close").addEventListener("click", () => backdrop.classList.remove("open"));
backdrop.addEventListener("click", e => { if (e.target === backdrop) backdrop.classList.remove("open"); });

document.getElementById("btn-draft-this").addEventListener("click", () => draftOne(state.activeRowId));
document.getElementById("btn-redraft-this").addEventListener("click", () => draftOne(state.activeRowId));
document.getElementById("btn-send-this").addEventListener("click", () => sendOne(state.activeRowId));

async function draftOne(rowId) {
  if (!checkCredsFilled()) {
    toast("Fill in your DashScope key and sender name first", true);
    return;
  }
  document.getElementById("drawer-body-empty").classList.add("hidden");
  document.getElementById("drawer-body-draft").classList.add("hidden");
  document.getElementById("drawer-loading").classList.remove("hidden");

  try {
    const res = await fetch(`/api/generate/${rowId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...getCreds(), sender: getSenderInfo() }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Generation failed");

    const company = state.companies.find(c => c._row_id === rowId);
    company.subject = data.subject;
    company.body = data.body;
    company.status = "drafted";

    document.getElementById("drawer-loading").classList.add("hidden");
    showDrawerDraft(company);
    renderLedger();
    updateManifestCounts();
    toast("Draft ready");
  } catch (err) {
    document.getElementById("drawer-loading").classList.add("hidden");
    document.getElementById("drawer-body-empty").classList.remove("hidden");
    toast(err.message, true);
  }
}

async function sendOne(rowId) {
  const company = state.companies.find(c => c._row_id === rowId);
  if (!company) return;

  // pick up any manual edits before sending
  company.subject = document.getElementById("drawer-subject").value;
  company.body = document.getElementById("drawer-body-text").value;

  await fetch(`/api/update/${rowId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject: company.subject, body: company.body }),
  });

  const creds = getCreds();
  if (!creds.gmail_address || !creds.gmail_app_password) {
    toast("Fill in your Gmail address and app password first", true);
    return;
  }

  const btn = document.getElementById("btn-send-this");
  btn.disabled = true;
  btn.textContent = "Sending…";

  try {
    const res = await fetch(`/api/send/${rowId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        gmail_address: creds.gmail_address,
        gmail_app_password: creds.gmail_app_password,
        sender_name: getSenderInfo().name,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Send failed");

    company.status = "sent";
    document.getElementById("drawer-note").textContent = "Sent.";
    renderLedger();
    updateManifestCounts();
    toast(`Sent to ${company.company_name}`);
  } catch (err) {
    company.status = "send_failed";
    renderLedger();
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Send this pitch";
  }
}

// ---------------------------------------------------------------------------
// Draft all pending
// ---------------------------------------------------------------------------

document.getElementById("btn-generate-all").addEventListener("click", async () => {
  if (!checkCredsFilled()) {
    toast("Fill in your DashScope key and sender name first", true);
    return;
  }
  const btn = document.getElementById("btn-generate-all");
  const pending = state.companies.filter(c => c.status === "pending");
  if (!pending.length) {
    toast("Nothing left to draft");
    return;
  }

  btn.disabled = true;
  for (let i = 0; i < pending.length; i++) {
    const company = pending[i];
    btn.textContent = `Drafting ${i + 1}/${pending.length}…`;
    try {
      const res = await fetch(`/api/generate/${company._row_id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...getCreds(), sender: getSenderInfo() }),
      });
      const data = await res.json();
      if (res.ok) {
        company.subject = data.subject;
        company.body = data.body;
        company.status = "drafted";
        renderLedger();
        updateManifestCounts();
      }
    } catch (err) {
      // continue to next company even if one fails
    }
  }
  btn.disabled = false;
  btn.textContent = "Draft all pending";
  toast("Finished drafting");
});
