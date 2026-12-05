// JustGiftLah — Runway Editorial Frontend
// People carousel ticks, multimodal capture, inline editing, Google Search links, Before/After compare & shortlist bag

const BAG_STORAGE_KEY = "justgiftlah-shortlist-v1";

const state = {
  config: null,
  devReloadVersion: null,
  user: null,
  friends: [],
  activeFriend: null,
  selectedNoteRefs: new Set(),
  selectedGiftRefs: new Set(),
  captureTarget: "note", // "note" | "gift"
  captureMode: "text",   // "text" | "audio" | "image"
  beforeResult: null,
  afterResult: null,
  lastSingleResult: null,
  mediaRecorder: null,
  audioChunks: [],
  recInterval: null,
  recSeconds: 0,
  editingNoteId: null,
  editingGiftId: null,
  bag: [],
  toastTimer: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatShortDate(iso) {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString("en-SG", { month: "short", day: "numeric" });
  } catch {
    return (iso || "").slice(0, 10);
  }
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function showToast(msg) {
  const el = $("bag-status");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("is-on");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => el.classList.remove("is-on"), 2500);
}

// --- Shortlist Bag (localStorage, Runway dialog style) ---

function loadBag() {
  try {
    const raw = JSON.parse(localStorage.getItem(BAG_STORAGE_KEY) || "[]");
    state.bag = Array.isArray(raw) ? raw.slice(0, 50) : [];
  } catch {
    state.bag = [];
  }
  updateBagCount();
}

function saveBag() {
  try {
    localStorage.setItem(BAG_STORAGE_KEY, JSON.stringify(state.bag));
  } catch {}
  updateBagCount();
}

function updateBagCount() {
  document.querySelectorAll("[data-cart-count]").forEach((el) => {
    el.textContent = String(state.bag.length);
  });
}

function addToBag(item) {
  const friendName = state.activeFriend ? state.activeFriend.name : "Friend";
  const key = `${friendName}::${item.idea}`;
  if (state.bag.some((b) => b.key === key)) {
    showToast("Already in your gift shortlist");
    return;
  }
  state.bag.push({
    key,
    friendName,
    idea: item.idea,
    estCost: Number(item.estCost) || 0,
    currency: item.currency || "SGD",
    whereToBuy: item.whereToBuy || "",
    buyUrl: item.buyUrl || "",
    sourceNoteRefs: item.sourceNoteRefs || [],
  });
  saveBag();
  showToast(`Saved "${item.idea}" to shortlist`);
}

function renderBagDialog() {
  const itemsEl = $("bag-items");
  const totalEl = $("bag-total");
  const exportBtn = $("export-bag");

  if (!state.bag.length) {
    itemsEl.innerHTML = `<p class="text-xs text-[#66625c] py-4">Your gift shortlist is empty. Click + on any recommended gift to save it.</p>`;
    totalEl.textContent = "";
    exportBtn.disabled = true;
    exportBtn.style.opacity = "0.4";
    return;
  }

  exportBtn.disabled = false;
  exportBtn.style.opacity = "1";

  itemsEl.innerHTML = state.bag
    .map(
      (b, idx) => `
      <div class="bag-row">
        <div>
          <p class="rw__label mb-1">For ${escapeHtml(b.friendName)} · ${escapeHtml((b.sourceNoteRefs || []).join(", ") || "Verified")}</p>
          <h3 class="text-sm font-medium text-[#151413] m-0">${escapeHtml(b.idea)}</h3>
          <p class="text-xs text-[#66625c] mt-1 tabular">${escapeHtml(b.currency)} ${Number(b.estCost).toFixed(0)} · ${escapeHtml(b.whereToBuy)}</p>
          ${
            b.buyUrl
              ? `<a href="${escapeHtml(b.buyUrl)}" target="_blank" rel="noopener noreferrer" class="inline-block mt-1 text-xs underline underline-offset-4 text-[#151413]">Open verified store link ↗</a>`
              : ""
          }
        </div>
        <button data-remove-bag="${idx}" aria-label="Remove ${escapeHtml(b.idea)}" style="font-size:20px;padding:10px;background:none;border:none;cursor:pointer;">×</button>
      </div>
    `
    )
    .join("");

  const sum = state.bag.reduce((acc, b) => acc + (Number(b.estCost) || 0), 0);
  const curr = state.bag[0]?.currency || "SGD";
  totalEl.textContent = `Reference subtotal ${curr} ${sum.toFixed(0)}`;

  itemsEl.querySelectorAll("[data-remove-bag]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.bag.splice(Number(btn.dataset.removeBag), 1);
      saveBag();
      renderBagDialog();
    });
  });
}

function exportBagTxt() {
  if (!state.bag.length) return;
  const parts = [
    "JUSTGIFTLAH — GIFT SHORTLIST",
    "Reference prices grounded via Gemini Search; no payment collected here.",
    "",
    ...state.bag.map(
      (b) =>
        `For ${b.friendName}: ${b.idea} · ${b.currency} ${Number(b.estCost).toFixed(0)} · Sources: ${(b.sourceNoteRefs || []).join(", ")}\n${b.buyUrl || b.whereToBuy}`
    ),
  ];
  const blob = new Blob([parts.join("\n\n")], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "justgiftlah-shortlist.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --- API Helper ---

async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data.detail) detail = data.detail;
    } catch {}
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

// --- Boot & Auth ---

async function init() {
  loadBag();
  state.config = await api("/api/config");
  if (state.config.devReloadEnabled) checkDevReload();
  if (!state.config.geminiConfigured) {
    $("gemini-warning").classList.remove("hidden");
  }

  try {
    state.user = await api("/api/auth/me");
    showApp();
  } catch {
    showAuthScreen();
  }
}

async function checkDevReload() {
  try {
    const { version } = await api("/api/dev/reload-version", { cache: "no-store" });
    if (state.devReloadVersion && state.devReloadVersion !== version) {
      window.location.reload();
      return;
    }
    state.devReloadVersion = version;
  } catch {}

  window.setTimeout(checkDevReload, 1000);
}

function showAuthScreen() {
  $("app-screen").classList.add("hidden");
  $("auth-screen").classList.remove("hidden");

  if (state.config.devBypassEnabled) {
    $("dev-login-btn").classList.remove("hidden");
  }

  if (state.config.googleClientId) {
    const renderGoogleBtn = () => {
      if (window.google && window.google.accounts && window.google.accounts.id) {
        window.google.accounts.id.initialize({
          client_id: state.config.googleClientId,
          callback: handleGoogleCredential,
        });
        window.google.accounts.id.renderButton($("google-signin-btn"), {
          theme: "outline",
          size: "large",
          shape: "rectangular",
          width: 280,
          text: "signin_with",
        });
      } else {
        setTimeout(renderGoogleBtn, 200);
      }
    };
    renderGoogleBtn();
  } else {
    $("google-config-warning").classList.remove("hidden");
  }
}

async function handleGoogleCredential(response) {
  $("auth-error").classList.add("hidden");
  try {
    state.user = await api("/api/auth/google", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ credential: response.credential }),
    });
    showApp();
  } catch (err) {
    $("auth-error").textContent = err.message;
    $("auth-error").classList.remove("hidden");
  }
}

async function showApp() {
  $("auth-screen").classList.add("hidden");
  $("app-screen").classList.remove("hidden");

  $("user-name").textContent = state.user.name || state.user.email;
  if (state.user.picture) {
    $("user-avatar").src = state.user.picture;
    $("user-avatar").classList.remove("hidden");
  } else {
    $("user-avatar").classList.add("hidden");
  }

  await loadFriends();
}

// --- People Carousel (Header Nav + Runway Ticks) ---

async function loadFriends(selectId = null, preserveComparison = false) {
  state.friends = await api("/api/friends");
  const targetId =
    selectId ||
    (state.activeFriend && state.friends.some((f) => f.id === state.activeFriend.id)
      ? state.activeFriend.id
      : state.friends[0]?.id);
  if (targetId) {
    await selectFriend(targetId, preserveComparison);
  } else {
    renderPeopleNav();
  }
}

function renderPeopleNav() {
  const activeIdx = state.friends.findIndex(
    (f) => state.activeFriend && f.id === state.activeFriend.id
  );

  // 1. Header People Tabs
  const bar = $("friends-bar");
  bar.innerHTML = state.friends
    .map((f, i) => {
      const active = i === activeIdx;
      return `
        <button
          data-friend-id="${f.id}"
          class="nav-person-btn"
          aria-current="${active ? "page" : "false"}"
        >
          <span class="nav-person-num">${pad2(i + 1)}</span>${escapeHtml(f.name)}
        </button>
      `;
    })
    .join("");

  bar.querySelectorAll("[data-friend-id]").forEach((btn) => {
    btn.addEventListener("click", () => selectFriend(Number(btn.dataset.friendId)));
  });

  // 2. Runway Expandable Ticks
  const ticks = $("people-ticks");
  ticks.innerHTML = state.friends
    .map((f, i) => {
      const active = i === activeIdx;
      const past = i < activeIdx;
      return `
        <button
          class="rw__tick ${past ? "is-past" : ""}"
          data-tick-friend="${f.id}"
          aria-current="${active ? "true" : "false"}"
          aria-label="Person ${i + 1}: ${escapeHtml(f.name)}"
        >
          <span class="rw__tick-bar"></span>
          <span class="rw__tick-label">${pad2(i + 1)}<span class="rw__tick-name">&nbsp;&nbsp;${escapeHtml(f.name)}</span></span>
        </button>
      `;
    })
    .join("");

  ticks.querySelectorAll("[data-tick-friend]").forEach((btn) => {
    btn.addEventListener("click", () => selectFriend(Number(btn.dataset.tickFriend)));
  });
}

function stepPerson(delta) {
  if (state.friends.length < 2) return;
  const idx = state.friends.findIndex(
    (f) => state.activeFriend && f.id === state.activeFriend.id
  );
  const nextIdx = (idx + delta + state.friends.length) % state.friends.length;
  selectFriend(state.friends[nextIdx].id);
}

async function selectFriend(friendId, preserveComparison = false) {
  const isSameFriend = state.activeFriend && state.activeFriend.id === friendId;
  state.activeFriend = await api(`/api/friends/${friendId}`);
  state.selectedNoteRefs = new Set(state.activeFriend.notes.map((n) => n.refId));
  state.selectedGiftRefs = new Set(state.activeFriend.pastGifts.map((g) => g.refId));
  state.editingNoteId = null;
  state.editingGiftId = null;

  if (!(preserveComparison && isSameFriend)) {
    state.beforeResult = null;
    state.afterResult = null;
    state.lastSingleResult = null;
    $("pin-before-btn").textContent = "Pin as Before";
  }

  $("occasion-input").value = state.activeFriend.upcomingOccasion || "Birthday";
  renderPeopleNav();
  renderActiveFriend();
  renderResults();
}

function modeBadge(mode) {
  if (mode === "audio") return `<span class="rw__tag-text">Voice</span>`;
  if (mode === "image") return `<span class="rw__tag-text">Screenshot</span>`;
  return `<span class="rw__tag-text rw__tag-text--muted">Text</span>`;
}

function sentimentBadge(sentiment) {
  if (sentiment === "disliked") return `<span class="rw__tag-text rw__tag-text--warn">Disliked</span>`;
  if (sentiment === "loved") return `<span class="rw__tag-text rw__tag-text--ok">Loved</span>`;
  if (sentiment === "liked") return `<span class="rw__tag-text rw__tag-text--muted">Liked</span>`;
  return `<span class="rw__tag-text rw__tag-text--muted">Meh</span>`;
}

// --- Right Panel ("Memory & Reaction Context") ---

function renderActiveFriend() {
  const f = state.activeFriend;
  if (!f) return;

  $("friend-title").textContent = `${f.name}.`;
  $("friend-meta").textContent = `${f.relationship} · ${f.upcomingOccasion} — Recommendations sharpen as memories accumulate, traced back to real notes and verified store links.`;
  $("context-counter").textContent = `${f.notes.length} NOTE${f.notes.length === 1 ? "" : "S"} · ${f.pastGifts.length} REACTION${f.pastGifts.length === 1 ? "" : "S"}`;

  // Notes list
  const notesEl = $("notes-list");
  if (!f.notes.length) {
    notesEl.innerHTML = `<p class="text-xs text-[#66625c] py-3">No notes yet. Log a text, voice memo, or screenshot above.</p>`;
  } else {
    notesEl.innerHTML = f.notes
      .map((n) => {
        const checked = state.selectedNoteRefs.has(n.refId);
        const isEditing = state.editingNoteId === n.id;
        const cluesHtml = (n.clues || [])
          .map(
            (c) =>
              `<span class="text-[10px] px-2 py-0.5 border border-[#e4e4e4] text-[#66625c]"><strong class="text-[#151413] font-medium">${escapeHtml(c.category)}:</strong> ${escapeHtml(c.detail)}</span>`
          )
          .join("");
        const previewHtml = n.mediaPreview
          ? `<img src="${n.mediaPreview}" alt="Attached note image" class="mt-2 max-h-28 border border-[#e4e4e4] object-cover" />`
          : "";
        const bodyHtml = isEditing
          ? `
            <div class="mt-2 space-y-2">
              <textarea id="edit-note-text-${n.id}" rows="3" class="rw-textarea">${escapeHtml(n.content)}</textarea>
              <div class="flex justify-end gap-2">
                <button type="button" data-cancel-note-edit class="text-link-btn">Cancel</button>
                <button type="button" data-save-note="${n.id}" class="rw__cta" style="min-height:32px;padding:0 14px;font-size:11px;">Save</button>
              </div>
            </div>
          `
          : `<p class="mt-2 text-xs text-[#151413] leading-relaxed">${escapeHtml(n.content)}</p>`;

        return `
          <div id="ref-card-${n.refId}" class="rw__item ${checked ? "" : "is-dim"}">
            <div class="flex items-center justify-between gap-2">
              <label class="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" class="note-check accent-[#151413]" data-ref="${n.refId}" ${checked ? "checked" : ""} />
                <span class="rw__num">${n.refId}</span>
                ${modeBadge(n.sourceMode)}
                <span class="text-[10px] text-[#66625c] tabular">${formatShortDate(n.createdAt)}</span>
              </label>
              <div class="flex items-center gap-1">
                <button data-edit-note="${n.id}" class="text-[#66625c] hover:text-[#151413] text-xs px-1.5 py-0.5" title="Edit note / fix transcript">✎</button>
                <button data-delete-note="${n.id}" class="text-[#66625c] hover:text-[#151413] text-xs px-1.5 py-0.5" title="Delete note">×</button>
              </div>
            </div>
            ${bodyHtml}
            ${previewHtml}
            ${cluesHtml ? `<div class="mt-2 flex flex-wrap gap-1">${cluesHtml}</div>` : ""}
          </div>
        `;
      })
      .join("");
  }

  // Past gifts list
  const giftsEl = $("gifts-list");
  if (!f.pastGifts.length) {
    giftsEl.innerHTML = `<p class="text-xs text-[#66625c] py-3">No past gifts logged yet. Add one to teach JustGiftLah what landed or flopped.</p>`;
  } else {
    giftsEl.innerHTML = f.pastGifts
      .map((g) => {
        const checked = state.selectedGiftRefs.has(g.refId);
        const isEditing = state.editingGiftId === g.id;
        const costTag = g.cost != null ? `<span class="text-[10px] text-[#66625c] tabular">· $${g.cost}</span>` : "";
        const previewHtml = g.mediaPreview
          ? `<img src="${g.mediaPreview}" alt="Past gift image" class="mt-2 max-h-24 border border-[#e4e4e4] object-cover" />`
          : "";
        const bodyHtml = isEditing
          ? `
            <div class="mt-2 space-y-2">
              <div class="grid grid-cols-2 gap-2">
                <input id="edit-gift-item-${g.id}" type="text" value="${escapeHtml(g.item)}" class="rw-input" placeholder="Gift item" />
                <select id="edit-gift-sentiment-${g.id}" class="rw-select">
                  <option value="loved" ${g.sentiment === "loved" ? "selected" : ""}>😍 Loved</option>
                  <option value="liked" ${g.sentiment === "liked" ? "selected" : ""}>🙂 Liked</option>
                  <option value="meh" ${g.sentiment === "meh" ? "selected" : ""}>😐 Meh</option>
                  <option value="disliked" ${g.sentiment === "disliked" ? "selected" : ""}>😬 Disliked</option>
                </select>
              </div>
              <textarea id="edit-gift-reaction-${g.id}" rows="2" class="rw-textarea">${escapeHtml(g.reaction)}</textarea>
              <div class="flex items-center justify-between gap-2">
                <input id="edit-gift-cost-${g.id}" type="number" step="any" min="0" value="${g.cost ?? ""}" placeholder="Cost" class="rw-input w-24" />
                <div class="flex gap-2">
                  <button type="button" data-cancel-gift-edit class="text-link-btn">Cancel</button>
                  <button type="button" data-save-gift="${g.id}" class="rw__cta" style="min-height:32px;padding:0 14px;font-size:11px;">Save</button>
                </div>
              </div>
            </div>
          `
          : `
            <p class="mt-2 text-xs font-medium text-[#151413]">${escapeHtml(g.item)}</p>
            <p class="mt-1 text-xs text-[#66625c] leading-relaxed">${escapeHtml(g.reaction)}</p>
          `;

        return `
          <div id="ref-card-${g.refId}" class="rw__item ${checked ? "" : "is-dim"}">
            <div class="flex items-center justify-between gap-2">
              <label class="flex items-center gap-2 cursor-pointer flex-wrap">
                <input type="checkbox" class="gift-check accent-[#151413]" data-ref="${g.refId}" ${checked ? "checked" : ""} />
                <span class="rw__num rw__num--gift">${g.refId}</span>
                ${sentimentBadge(g.sentiment)}
                <span class="text-[10px] text-[#66625c] tabular">${formatShortDate(g.createdAt)}</span>
                ${costTag}
              </label>
              <div class="flex items-center gap-1">
                <button data-edit-gift="${g.id}" class="text-[#66625c] hover:text-[#151413] text-xs px-1.5 py-0.5" title="Edit past gift / fix transcript">✎</button>
                <button data-delete-gift="${g.id}" class="text-[#66625c] hover:text-[#151413] text-xs px-1.5 py-0.5" title="Delete past gift">×</button>
              </div>
            </div>
            ${bodyHtml}
            ${previewHtml}
          </div>
        `;
      })
      .join("");
  }

  // Bind note & gift actions
  notesEl.querySelectorAll(".note-check").forEach((cb) => {
    cb.addEventListener("change", () => {
      if (cb.checked) state.selectedNoteRefs.add(cb.dataset.ref);
      else state.selectedNoteRefs.delete(cb.dataset.ref);
      renderActiveFriend();
    });
  });
  giftsEl.querySelectorAll(".gift-check").forEach((cb) => {
    cb.addEventListener("change", () => {
      if (cb.checked) state.selectedGiftRefs.add(cb.dataset.ref);
      else state.selectedGiftRefs.delete(cb.dataset.ref);
      renderActiveFriend();
    });
  });

  notesEl.querySelectorAll("[data-edit-note]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.editingNoteId = Number(btn.dataset.editNote);
      renderActiveFriend();
    });
  });
  notesEl.querySelectorAll("[data-cancel-note-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.editingNoteId = null;
      renderActiveFriend();
    });
  });
  notesEl.querySelectorAll("[data-save-note]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const noteId = Number(btn.dataset.saveNote);
      const val = $(`edit-note-text-${noteId}`).value.trim();
      if (!val) return;
      await api(`/api/friends/${f.id}/notes/${noteId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: val }),
      });
      state.editingNoteId = null;
      showToast("Memory updated");
      await loadFriends(f.id, true);
    });
  });
  notesEl.querySelectorAll("[data-delete-note]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/friends/${f.id}/notes/${btn.dataset.deleteNote}`, { method: "DELETE" });
      await loadFriends(f.id, true);
    });
  });

  giftsEl.querySelectorAll("[data-edit-gift]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.editingGiftId = Number(btn.dataset.editGift);
      renderActiveFriend();
    });
  });
  giftsEl.querySelectorAll("[data-cancel-gift-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.editingGiftId = null;
      renderActiveFriend();
    });
  });
  giftsEl.querySelectorAll("[data-save-gift]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const giftId = Number(btn.dataset.saveGift);
      const itemVal = $(`edit-gift-item-${giftId}`).value.trim();
      const reactionVal = $(`edit-gift-reaction-${giftId}`).value.trim();
      const sentimentVal = $(`edit-gift-sentiment-${giftId}`).value;
      const costRaw = $(`edit-gift-cost-${giftId}`).value;
      if (!itemVal || !reactionVal) return;
      await api(`/api/friends/${f.id}/past-gifts/${giftId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          item: itemVal,
          reaction: reactionVal,
          sentiment: sentimentVal,
          cost: costRaw ? Number(costRaw) : null,
        }),
      });
      state.editingGiftId = null;
      showToast("Past gift reaction updated");
      await loadFriends(f.id, true);
    });
  });
  giftsEl.querySelectorAll("[data-delete-gift]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/friends/${f.id}/past-gifts/${btn.dataset.deleteGift}`, { method: "DELETE" });
      await loadFriends(f.id, true);
    });
  });
}

// --- Citation Cross-Highlighting ---

function highlightSourceRef(refId) {
  const el = document.getElementById(`ref-card-${refId}`);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.remove("citation-highlight");
  void el.offsetWidth;
  el.classList.add("citation-highlight");
}

// --- Composer Switching ---

function updateComposerVisibility() {
  const isNote = state.captureTarget === "note";
  $("target-note-btn").classList.toggle("is-active", isNote);
  $("target-gift-btn").classList.toggle("is-active", !isNote);

  document.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.mode === state.captureMode);
  });

  $("form-note-text").classList.toggle("hidden", !(isNote && state.captureMode === "text"));
  $("form-gift-text").classList.toggle("hidden", !(!isNote && state.captureMode === "text"));
  $("panel-audio").classList.toggle("hidden", state.captureMode !== "audio");
  $("form-image").classList.toggle("hidden", state.captureMode !== "image");

  $("audio-hint").textContent = isNote
    ? 'Speak naturally (e.g. "PG said they want to try pottery this month"). Gemini transcribes & extracts clues automatically.'
    : 'Describe a past gift & reaction (e.g. "Got PG a toaster last Christmas and it stayed in the box"). Gemini extracts item, reaction & sentiment.';
}

function setCaptureStatus(msg, isError = false) {
  const el = $("capture-status");
  if (!msg) {
    el.classList.add("hidden");
    return;
  }
  el.textContent = msg;
  el.className = `mt-2 text-xs font-medium ${isError ? "text-red-700" : "text-[#151413]"}`;
  el.classList.remove("hidden");
}

// --- Audio Recording ---

async function toggleRecording() {
  if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
    state.mediaRecorder.stop();
    return;
  }

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setCaptureStatus("Mic recording needs HTTPS or localhost. Use 'Upload Audio' instead.", true);
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioChunks = [];
    const mimeType = MediaRecorder.isTypeSupported("audio/webm")
      ? "audio/webm"
      : MediaRecorder.isTypeSupported("audio/mp4")
      ? "audio/mp4"
      : "";
    state.mediaRecorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);

    state.mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) state.audioChunks.push(e.data);
    };

    state.mediaRecorder.onstop = async () => {
      clearInterval(state.recInterval);
      stream.getTracks().forEach((t) => t.stop());
      $("rec-dot").classList.add("hidden");
      $("record-btn-label").textContent = "Start Recording";

      const blob = new Blob(state.audioChunks, {
        type: state.mediaRecorder.mimeType || "audio/webm",
      });
      await uploadAudioBlob(blob, "voice-memo.webm");
    };

    state.mediaRecorder.start();
    state.recSeconds = 0;
    $("rec-timer").textContent = "00:00";
    $("rec-dot").classList.remove("hidden");
    $("record-btn-label").textContent = "Stop & Transcribe";
    setCaptureStatus("Recording voice memo...");

    state.recInterval = setInterval(() => {
      state.recSeconds += 1;
      const mm = pad2(Math.floor(state.recSeconds / 60));
      const ss = pad2(state.recSeconds % 60);
      $("rec-timer").textContent = `${mm}:${ss}`;
    }, 1000);
  } catch (err) {
    setCaptureStatus(`Mic access error: ${err.message}`, true);
  }
}

async function uploadAudioBlob(blob, filename) {
  if (!state.activeFriend) return;
  const endpoint =
    state.captureTarget === "note"
      ? `/api/friends/${state.activeFriend.id}/notes/audio`
      : `/api/friends/${state.activeFriend.id}/past-gifts/audio`;

  const fd = new FormData();
  fd.append("audio", blob, filename);

  setCaptureStatus("Gemini Audio is transcribing & extracting clues...");
  try {
    await api(endpoint, { method: "POST", body: fd });
    setCaptureStatus("");
    showToast("Voice memory added to context");
    await loadFriends(state.activeFriend.id, true);
  } catch (err) {
    setCaptureStatus(err.message, true);
  }
}

// --- Recommendations & Side-by-Side Before/After ---

function readConstraintsPayload(noteRefIds, pastGiftRefIds) {
  const [currency, region] = $("locale-select").value.split("|");
  return {
    maxBudget: Number($("budget-input").value) || 80,
    currency,
    region,
    timeToBuy: $("time-select").value,
    occasion: $("occasion-input").value.trim() || "Birthday",
    extraConstraints: $("extra-constraints-input").value.trim(),
    noteRefIds,
    pastGiftRefIds,
  };
}

async function runBeforeAfterDemo() {
  const f = state.activeFriend;
  if (!f || !f.notes.length) return;

  const firstNoteRef = f.notes[0].refId;
  const allNoteRefs = f.notes.map((n) => n.refId);
  const allGiftRefs = f.pastGifts.map((g) => g.refId);

  showRecLoading("Running Before (N1 only) vs. After (Full Context) with Gemini Search Grounding...");
  try {
    const [beforeRes, afterRes] = await Promise.all([
      api(`/api/friends/${f.id}/recommend`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readConstraintsPayload([firstNoteRef], [])),
      }),
      api(`/api/friends/${f.id}/recommend`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(readConstraintsPayload(allNoteRefs, allGiftRefs)),
      }),
    ]);
    state.beforeResult = beforeRes;
    state.afterResult = afterRes;
    state.lastSingleResult = null;
    hideRecLoading();
    renderResults();
  } catch (err) {
    showRecError(err.message);
  }
}

async function runSelectedGenerate() {
  const f = state.activeFriend;
  if (!f) return;

  const noteRefs = Array.from(state.selectedNoteRefs);
  const giftRefs = Array.from(state.selectedGiftRefs);

  showRecLoading("Generating citation-verified gift ideas with Gemini Search Grounding...");
  try {
    const res = await api(`/api/friends/${f.id}/recommend`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readConstraintsPayload(noteRefs, giftRefs)),
    });
    if (state.beforeResult && !state.afterResult) {
      state.afterResult = res;
      state.lastSingleResult = null;
    } else {
      state.lastSingleResult = res;
      state.beforeResult = null;
      state.afterResult = null;
    }
    hideRecLoading();
    renderResults();
  } catch (err) {
    showRecError(err.message);
  }
}

function showRecLoading(msg) {
  $("rec-error").classList.add("hidden");
  $("rec-empty").classList.add("hidden");
  $("rec-loading-text").textContent = msg;
  $("rec-loading").classList.remove("hidden");
}

function hideRecLoading() {
  $("rec-loading").classList.add("hidden");
}

function showRecError(msg) {
  $("rec-loading").classList.add("hidden");
  $("rec-error").textContent = msg;
  $("rec-error").classList.remove("hidden");
}

function renderGiftCard(item, idx, colKey) {
  const badgeClass = item.fitsConstraints ? "rw__tag-text--ok" : "rw__tag-text--warn";
  const badgeIcon = item.fitsConstraints ? "✓" : "!";

  const refPills = (item.sourceNoteRefs || [])
    .map(
      (ref) => `
      <button
        type="button"
        data-cite-ref="${escapeHtml(ref)}"
        class="rw__pill"
        style="min-height:24px;padding:0 10px;font-size:10px;font-family:monospace;"
        title="Highlight ${escapeHtml(ref)} in Memory Context"
      >
        ${escapeHtml(ref)}
      </button>
    `
    )
    .join("");

  const buyLinkHtml = item.buyUrl
    ? `<a href="${escapeHtml(item.buyUrl)}" target="_blank" rel="noopener noreferrer" class="rw-link-underline font-medium text-[#151413]">${escapeHtml(item.whereToBuy)} ↗</a>`
    : `<a href="https://www.google.com/search?q=${encodeURIComponent(item.idea + " " + item.whereToBuy)}" target="_blank" rel="noopener noreferrer" class="rw-link-underline font-medium text-[#151413]">${escapeHtml(item.whereToBuy)} (Search) ↗</a>`;

  return `
    <article class="gift-card" style="animation-delay:${idx * 70}ms">
      <div class="flex items-start justify-between gap-3">
        <div class="flex items-start gap-2.5 min-w-0">
          <span class="rw__num shrink-0 mt-0.5">${pad2(idx + 1)}</span>
          <div class="min-w-0">
            <h4 class="text-sm font-medium text-[#151413] leading-snug m-0">${escapeHtml(item.idea)}</h4>
            <div class="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-[#66625c]">
              <span class="rw__tag-text ${badgeClass} tabular">${badgeIcon} ${escapeHtml(item.currency)} ${Number(item.estCost).toFixed(0)}</span>
              <span>${escapeHtml(item.estTimeToGet)}</span>
            </div>
          </div>
        </div>
        <button
          type="button"
          class="rw__add"
          data-save-bag="${colKey}:${idx}"
          aria-label="Save ${escapeHtml(item.idea)} to shortlist"
          title="Save to gift shortlist"
        >
          <svg class="icon-plus" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M12 4v16M4 12h16"/></svg>
          <svg class="icon-check" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M4.5 12.5l5 5L19.5 7"/></svg>
        </button>
      </div>

      <p class="text-xs text-[#151413] leading-relaxed m-0">${escapeHtml(item.reasoning)}</p>

      <div class="flex flex-wrap items-center gap-1.5">
        <span class="rw__label mr-1">Sources:</span>
        ${refPills || `<span class="text-[11px] text-[#66625c]">None verified</span>`}
      </div>

      <div class="text-[11px] text-[#66625c] space-y-1 pt-1">
        <div>
          <span class="text-[#151413] font-medium">Where to buy:</span>
          <span class="ml-1">${buyLinkHtml}</span>
          ${item.priceSourceNote ? `<span class="block text-[10px] text-[#66625c] mt-0.5">Price source: ${escapeHtml(item.priceSourceNote)}</span>` : ""}
        </div>
        <div><span class="text-[#151413] font-medium">Card note:</span> ${escapeHtml(item.personalizationTip)}</div>
      </div>

      <div class="flex items-center justify-between pt-1">
        <span class="text-[10px] text-[#66625c]">${escapeHtml(item.constraintNote)}</span>
        <button
          type="button"
          data-mark-given="${escapeHtml(item.idea)}"
          data-mark-cost="${Number(item.estCost)}"
          class="text-link-btn"
        >
          Mark as Given →
        </button>
      </div>
    </article>
  `;
}

function renderColumn(res, kickerText, colKey) {
  const capsHtml = (res.geminiCapabilitiesUsed || [])
    .map((c) => `<span class="text-[10px] px-2 py-0.5 border border-[#e4e4e4] text-[#66625c]">${escapeHtml(c)}</span>`)
    .join("");

  const avoidHtml = (res.avoidPatterns || []).length
    ? `<div class="mt-2 flex flex-wrap gap-1.5">${res.avoidPatterns
        .map((a) => `<span class="rw__tag-text rw__tag-text--warn">Avoid: ${escapeHtml(a)}</span>`)
        .join("")}</div>`
    : "";

  const groundingHtml = (res.groundingSources || []).length
    ? `
      <div class="pt-4">
        <span class="rw__label block mb-2">Verified Search Sources</span>
        <div class="flex flex-wrap gap-1.5">
          ${res.groundingSources
            .slice(0, 6)
            .map(
              (s) =>
                `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer" class="rw__pill" style="min-height:24px;padding:0 10px;font-size:10px;max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(s.title)} ↗</a>`
            )
            .join("")}
        </div>
      </div>
    `
    : "";

  return `
    <div class="border border-[#c8c8c8] p-5 bg-white">
      <div class="pb-4">
        <div class="flex items-center justify-between gap-2 flex-wrap">
          <span class="rw__tag-text">${escapeHtml(kickerText)}</span>
          <span class="rw__label">${escapeHtml(res.contextLabel)}</span>
        </div>
        <p class="mt-3 text-xs text-[#151413] leading-relaxed">${escapeHtml(res.tasteProfileSummary)}</p>
        ${avoidHtml}
        <div class="mt-2.5 flex flex-wrap gap-1">${capsHtml}</div>
      </div>
      <div>
        ${res.recommendations.map((item, idx) => renderGiftCard(item, idx, colKey)).join("")}
      </div>
      ${groundingHtml}
    </div>
  `;
}

function renderResults() {
  const container = $("rec-results");
  const empty = $("rec-empty");
  const pinBtn = $("pin-before-btn");

  const lookup = {};

  if (state.beforeResult && state.afterResult) {
    empty.classList.add("hidden");
    container.classList.remove("hidden");
    pinBtn.classList.add("hidden");
    lookup.before = state.beforeResult.recommendations;
    lookup.after = state.afterResult.recommendations;

    container.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[#151413]">
        <span class="text-xs font-medium text-[#151413]">Before vs. After Context Evolution</span>
        <span class="rw__label">Click any [N#] or [G#] pill to verify source</span>
      </div>
      <div class="grid grid-cols-1 xl:grid-cols-2 gap-5">
        ${renderColumn(state.beforeResult, "Before · Early Context (N1)", "before")}
        ${renderColumn(state.afterResult, "After · Full Memory + Reactions", "after")}
      </div>
    `;
  } else if (state.lastSingleResult) {
    empty.classList.add("hidden");
    container.classList.remove("hidden");
    pinBtn.classList.remove("hidden");
    lookup.single = state.lastSingleResult.recommendations;

    container.innerHTML = renderColumn(
      state.lastSingleResult,
      state.beforeResult ? "Pinned Baseline · Add a memory & regenerate" : "Curated Gift Edit",
      "single"
    );
  } else {
    container.classList.add("hidden");
    empty.classList.remove("hidden");
    pinBtn.classList.add("hidden");
    return;
  }

  container.querySelectorAll("[data-cite-ref]").forEach((btn) => {
    btn.addEventListener("click", () => highlightSourceRef(btn.dataset.citeRef));
  });

  container.querySelectorAll("[data-save-bag]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [colKey, idxStr] = btn.dataset.saveBag.split(":");
      const item = lookup[colKey]?.[Number(idxStr)];
      if (!item) return;
      addToBag(item);
      btn.classList.add("is-added");
    });
  });

  container.querySelectorAll("[data-mark-given]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.captureTarget = "gift";
      state.captureMode = "text";
      updateComposerVisibility();
      $("gift-item-input").value = btn.dataset.markGiven;
      $("gift-cost-input").value = btn.dataset.markCost || "";
      $("gift-reaction-input").focus();
      $("gift-item-input").scrollIntoView({ behavior: "smooth", block: "center" });
    });
  });
}

// --- Event Listeners ---

document.addEventListener("DOMContentLoaded", () => {
  $("dev-login-btn").addEventListener("click", async () => {
    try {
      state.user = await api("/api/auth/dev-login", { method: "POST" });
      showApp();
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("logout-btn").addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" });
    state.user = null;
    showAuthScreen();
  });

  $("reset-demo-btn").addEventListener("click", async () => {
    await api("/api/demo/reset", { method: "POST" });
    showToast("Demo reset to PG & Adeline");
    await loadFriends();
  });

  $("prev-person-btn").addEventListener("click", () => stepPerson(-1));
  $("next-person-btn").addEventListener("click", () => stepPerson(1));

  // Bag Dialog
  const bagDialog = $("bag-dialog");
  $("open-bag").addEventListener("click", () => {
    renderBagDialog();
    bagDialog.showModal();
  });
  $("close-bag").addEventListener("click", () => bagDialog.close());
  $("export-bag").addEventListener("click", exportBagTxt);
  bagDialog.addEventListener("click", (e) => {
    const r = bagDialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) {
      bagDialog.close();
    }
  });

  // Composer tabs
  $("target-note-btn").addEventListener("click", () => {
    state.captureTarget = "note";
    updateComposerVisibility();
  });
  $("target-gift-btn").addEventListener("click", () => {
    state.captureTarget = "gift";
    updateComposerVisibility();
  });
  document.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.captureMode = btn.dataset.mode;
      updateComposerVisibility();
    });
  });

  // Text Note Submit
  $("form-note-text").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeFriend) return;
    const content = $("note-text-input").value.trim();
    if (!content) return;
    setCaptureStatus("Extracting structured clues with Gemini...");
    try {
      await api(`/api/friends/${state.activeFriend.id}/notes/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content }),
      });
      $("note-text-input").value = "";
      setCaptureStatus("");
      showToast("Memory saved to context");
      await loadFriends(state.activeFriend.id, true);
    } catch (err) {
      setCaptureStatus(err.message, true);
    }
  });

  // Text Past Gift Submit
  $("form-gift-text").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeFriend) return;
    const costVal = $("gift-cost-input").value;
    setCaptureStatus("Saving past gift reaction...");
    try {
      await api(`/api/friends/${state.activeFriend.id}/past-gifts/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          item: $("gift-item-input").value.trim(),
          reaction: $("gift-reaction-input").value.trim(),
          sentiment: $("gift-sentiment-input").value,
          cost: costVal ? Number(costVal) : null,
        }),
      });
      $("gift-item-input").value = "";
      $("gift-reaction-input").value = "";
      $("gift-cost-input").value = "";
      setCaptureStatus("");
      showToast("Past gift reaction saved");
      await loadFriends(state.activeFriend.id, true);
    } catch (err) {
      setCaptureStatus(err.message, true);
    }
  });

  // Audio Controls
  $("record-btn").addEventListener("click", toggleRecording);
  $("audio-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (file) {
      await uploadAudioBlob(file, file.name);
      e.target.value = "";
    }
  });

  // Image / Screenshot Submit
  $("form-image").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeFriend) return;
    const file = $("image-file-input").files?.[0];
    if (!file) return;

    const endpoint =
      state.captureTarget === "note"
        ? `/api/friends/${state.activeFriend.id}/notes/image`
        : `/api/friends/${state.activeFriend.id}/past-gifts/image`;

    const fd = new FormData();
    fd.append("image", file);
    fd.append("caption", $("image-caption-input").value.trim());

    setCaptureStatus("Gemini Vision is analyzing the screenshot/photo...");
    try {
      await api(endpoint, { method: "POST", body: fd });
      $("image-file-input").value = "";
      $("image-caption-input").value = "";
      setCaptureStatus("");
      showToast("Visual memory saved");
      await loadFriends(state.activeFriend.id, true);
    } catch (err) {
      setCaptureStatus(err.message, true);
    }
  });

  // Context Quick Toggles
  $("select-n1-btn").addEventListener("click", () => {
    if (!state.activeFriend || !state.activeFriend.notes.length) return;
    state.selectedNoteRefs = new Set([state.activeFriend.notes[0].refId]);
    state.selectedGiftRefs = new Set();
    $("select-n1-btn").classList.add("is-active");
    $("select-all-btn").classList.remove("is-active");
    renderActiveFriend();
  });
  $("select-all-btn").addEventListener("click", () => {
    if (!state.activeFriend) return;
    state.selectedNoteRefs = new Set(state.activeFriend.notes.map((n) => n.refId));
    state.selectedGiftRefs = new Set(state.activeFriend.pastGifts.map((g) => g.refId));
    $("select-all-btn").classList.add("is-active");
    $("select-n1-btn").classList.remove("is-active");
    renderActiveFriend();
  });

  // Recommendation Buttons
  $("compare-demo-btn").addEventListener("click", runBeforeAfterDemo);
  $("generate-selected-btn").addEventListener("click", runSelectedGenerate);
  $("pin-before-btn").addEventListener("click", () => {
    if (!state.lastSingleResult) return;
    state.beforeResult = state.lastSingleResult;
    state.afterResult = null;
    $("pin-before-btn").textContent = "Pinned · Add memory & regenerate";
    showToast("Baseline pinned as Before");
  });

  // Add Person Modal
  $("open-add-friend-btn").addEventListener("click", () => {
    $("add-friend-modal").classList.remove("hidden");
    $("new-friend-name").focus();
  });
  $("cancel-add-friend").addEventListener("click", () => {
    $("add-friend-modal").classList.add("hidden");
  });
  $("add-friend-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const created = await api("/api/friends", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: $("new-friend-name").value.trim(),
        relationship: $("new-friend-rel").value.trim() || "Friend",
        upcomingOccasion: $("new-friend-occ").value.trim() || "Birthday",
      }),
    });
    $("new-friend-name").value = "";
    $("add-friend-modal").classList.add("hidden");
    showToast(`Added ${created.name}`);
    await loadFriends(created.id);
  });

  updateComposerVisibility();
  init();
});
