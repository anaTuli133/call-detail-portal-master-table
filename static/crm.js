/* CRM VISIT: entry form, list with filters, summary. Everything is saved on the portal server (crm.db). */
(() => {
  const { $, esc, fmt, showMessage, clearMessage, post, iso } = P;
  const META = CRM.meta, today = CRM.today;
  const show = (d) => (d ? d.split("-").reverse().join("/") : "");
  const clock = (t) => { if (!t) return ""; const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
  const pretty = (key, kind, v) => (kind === "date" ? show(v) : kind === "time" ? clock(v) : v);
  const RATED = ["Excellent", "Good", "Satisfactory", "Poor", "Yes", "No"];
  const badge = (v) => (v ? `<span class="badge ${RATED.includes(v) ? v : ""}">${esc(v)}</span>` : "");
  let editing = null;                                            // id of the visit being changed, or null for a new one

  /* ---------- the three views ---------- */
  const views = { new: $("v-new"), list: $("v-list"), sum: $("v-sum") };
  function go(name) {
    Object.entries(views).forEach(([k, el]) => (el.hidden = k !== name));
    document.querySelector(`input[name=crm-view][value=${name}]`).checked = true;
    clearMessage();
    if (name === "list") loadList();
    if (name === "sum") loadSummary();
    history.replaceState(null, "", name === "new" ? location.pathname : `#${name}`);
  }
  document.querySelectorAll("input[name=crm-view]").forEach((r) => r.addEventListener("change", () => go(r.value)));

  /* ---------- date pickers ---------- */
  const dp = {};
  ["visit_date", "f_from", "f_to", "s_from", "s_to"].forEach((id) => { $(id).max = today; dp[id] = createDatePicker(id); });
  dp.visit_date.set(today, false);
  document.querySelector("label[for=visit_date_view]").insertAdjacentHTML("beforeend", ' <span class="rq">*</span>');

  /* ---------- the form ---------- */
  const el = (k) => $(k) || null;
  const radios = (k) => document.querySelectorAll(`input[type=radio][name=${k}]`);
  function collect() {
    const o = {};
    META.forEach(([k]) => {
      if (radios(k).length) { const c = document.querySelector(`input[type=radio][name=${k}]:checked`); o[k] = c ? c.value : ""; }
      else o[k] = el(k) ? el(k).value.trim() : "";
    });
    if (o.floor === "Others") o.floor = $("floor_other").value.trim();
    return o;
  }
  function fill(o) {
    META.forEach(([k]) => {
      const v = o[k] ?? "";
      if (radios(k).length) radios(k).forEach((r) => (r.checked = r.value === v));
      else if (k === "visit_date") dp.visit_date.set(v || today, false);
      else if (el(k)) el(k).value = v;
    });
    CRMPoints.set(o);                       // district options and "Others" floor
  }
  const mine = () => { $("visitor").value = CRM.me.name; $("mobile4").value = CRM.me.mobile4; };   // the signed-in user
  const KEEP = ["visit_date", "visitor", "mobile4", "zone"];      // the same visitor often enters several points in a row
  function reset(keep) {
    const old = collect();
    fill({}); dp.visit_date.set(today, false); mine();
    if (keep) KEEP.forEach((k) => { if (k === "visit_date") dp.visit_date.set(old.visit_date || today, false); else el(k).value = old[k]; });
    editing = null; $("editing").hidden = true; $("save-btn").textContent = "Save visit";
    document.querySelectorAll(".miss").forEach((x) => x.classList.remove("miss"));
  }
  $("clear-btn").addEventListener("click", () => { reset(false); clearMessage(); });

  $("v-new").addEventListener("submit", async (e) => {
    e.preventDefault(); clearMessage();
    document.querySelectorAll(".miss").forEach((x) => x.classList.remove("miss"));
    const v = collect();
    const need = [["visit_date", "visit_date_view", "Visit date"], ["visitor", "visitor", "Zonal incharge / visitor"], ["point_name", "point_name", "Customer care / point name"]].filter((x) => !v[x[0]]);
    if (need.length) {
      need.forEach((x) => $(x[1]).classList.add("miss"));
      showMessage(`Please fill in: ${need.map((x) => x[2]).join(", ")}.`);
      return $(need[0][1]).focus();
    }
    if ($("floor").value === "Others" && !v.floor) { $("floor_other").classList.add("miss"); showMessage("Please write the floor."); return $("floor_other").focus(); }
    const btn = $("save-btn"); btn.disabled = true;
    const r = editing ? await post(`/api/crm/visits/${editing}`, v, "PUT") : await post("/api/crm/visits", v);
    btn.disabled = false;
    if (!r.ok) { showMessage(r.data.error || "Couldn't save the visit."); return window.scrollTo({ top: 0, behavior: "smooth" }); }
    const wasEdit = !!editing;
    reset(!wasEdit);                        // after an edit, go back to the signed-in user's own name
    if (wasEdit) { go("list"); showMessage("Visit updated.", "ok"); }
    else {
      showMessage("Visit saved. The visitor, date and mobile stay filled for the next point.", "ok");
      const n = document.querySelector("#visitor-list"); if (v.visitor && ![...n.options].some((o) => o.value === v.visitor)) n.insertAdjacentHTML("beforeend", `<option value="${esc(v.visitor)}">`);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });

  /* ---------- list ---------- */
  let items = [];
  const qs = () => new URLSearchParams({ from: $("f_from").value, to: $("f_to").value, visitor: $("f_visitor").value, q: $("f_q").value.trim() });
  async function loadList() {
    const res = await fetch("/api/crm/visits?" + qs()); if (res.status === 401) return (location.href = "/login");
    items = (await res.json()).items || [];
    $("list-count").textContent = items.length ? `${fmt(items.length)} visit${items.length === 1 ? "" : "s"}` : "No visits found";
    $("dl-btn").href = "/crm/export.xlsx?" + qs();
    $("list-table").innerHTML = items.length
      ? `<thead><tr><th>Date</th><th>Visitor</th><th>Point</th><th>District</th><th class="num">Staff (present/total)</th><th>Cleaning</th><th>Overall</th><th>Entered by</th><th></th></tr></thead><tbody>` +
        items.map((r) => `<tr data-id="${r.id}"><td>${show(r.visit_date)}</td><td>${esc(r.visitor)}</td><td><b>${esc(r.point_name)}</b></td><td>${esc(r.district)}</td>` +
          `<td class="num">${esc(r.present_staff || "-")} / ${esc(r.total_staff || "-")}</td><td>${badge(r.cleaning)}</td><td>${badge(r.overall)}</td><td>${esc(r.created_name)}</td>` +
          `<td class="act"><button type="button" class="btn small ghost" data-view>View</button>${r.can_edit ? ` <button type="button" class="btn small ghost" data-edit>Edit</button> <button type="button" class="btn small danger" data-del>Delete</button>` : ""}</td></tr>`).join("") + "</tbody>"
      : `<tbody><tr><td class="empty">No visits yet for these filters. Use “New visit” to add one.</td></tr></tbody>`;
  }
  ["f_from", "f_to"].forEach((id) => $(id).addEventListener("change", loadList));
  $("f_visitor").addEventListener("change", loadList);
  let t; $("f_q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(loadList, 300); });

  function ask(title, text, yes) {
    return new Promise((done) => {
      const box = $("ask"); $("ask-title").textContent = title; $("ask-text").textContent = text; $("ask-yes").textContent = yes;
      const end = (v) => { box.close(); done(v); };
      $("ask-yes").onclick = () => end(true); $("ask-no").onclick = () => end(false); box.oncancel = () => done(false);
      box.showModal();
    });
  }
  $("list-table").addEventListener("click", async (e) => {
    const b = e.target.closest("button"), tr = e.target.closest("tr[data-id]"); if (!b || !tr) return;
    const r = items.find((x) => String(x.id) === tr.dataset.id); if (!r) return;
    if (b.hasAttribute("data-view")) {
      $("view-title").textContent = `${r.point_name}, ${show(r.visit_date)}`;
      $("view-body").innerHTML = META.filter(([k]) => r[k] !== "").map(([k, h, kind]) => `<dt>${esc(h)}</dt><dd>${esc(pretty(k, kind, r[k]))}</dd>`).join("") +
        `<dt>Entered by</dt><dd>${esc(r.created_name)} (${esc(r.created_at)})</dd>`;
      $("view-dlg").showModal();
    } else if (b.hasAttribute("data-edit")) {
      fill(r); editing = r.id; $("save-btn").textContent = "Save changes";
      $("editing").textContent = `You are changing the visit to ${r.point_name} (${show(r.visit_date)}).`; $("editing").hidden = false;
      go("new"); window.scrollTo({ top: 0 });
    } else if (b.hasAttribute("data-del")) {
      if (!(await ask("Delete this visit?", `${r.point_name}, ${show(r.visit_date)} (${r.visitor}). This can't be undone.`, "Delete"))) return;
      const d = await post(`/api/crm/visits/${r.id}`, undefined, "DELETE");
      if (!d.ok) return showMessage(d.data.error || "Couldn't delete it.");
      showMessage("Visit deleted.", "ok"); loadList();
    }
  });
  $("view-close").addEventListener("click", () => $("view-dlg").close());

  /* ---------- summary ---------- */
  async function loadSummary() {
    const res = await fetch("/api/crm/summary?" + new URLSearchParams({ from: $("s_from").value, to: $("s_to").value }));
    if (res.status === 401) return (location.href = "/login");
    const rows = (await res.json()).rows || [], sum = (k) => rows.reduce((a, r) => a + r[k], 0);
    $("sum-table").innerHTML = `<thead><tr><th>Zonal incharge / visitor</th><th class="num">Previous visited</th><th class="num">Visited in range</th><th class="num">Total visited</th><th class="num">Points visited</th><th>Last visit</th></tr></thead><tbody>` +
      rows.map((r) => `<tr><td>${esc(r.visitor)}</td><td class="num">${r.previous}</td><td class="num">${r.between}</td><td class="num"><b>${r.total}</b></td><td class="num">${r.points}</td><td>${show(r.last)}</td></tr>`).join("") +
      `<tr style="font-weight:700;background:#f7faf4"><td>Total</td><td class="num">${sum("previous")}</td><td class="num">${sum("between")}</td><td class="num">${sum("total")}</td><td class="num">${sum("points")}</td><td></td></tr></tbody>`;
  }
  ["s_from", "s_to"].forEach((id) => $(id).addEventListener("change", () => { document.querySelectorAll("[data-range]").forEach((c) => c.classList.remove("active")); loadSummary(); }));
  document.querySelectorAll("[data-range]").forEach((c) => c.addEventListener("click", () => {
    const d = new Date(), y = d.getFullYear(), m = d.getMonth(), pick = (a, b) => { dp.s_from.set(a, false); dp.s_to.set(b, false); };
    const day = (yy, mm, dd) => iso(new Date(yy, mm, dd));
    ({ month: () => pick(day(y, m, 1), today), last: () => pick(day(y, m - 1, 1), day(y, m, 0)), year: () => pick(day(y, 0, 1), today), all: () => pick("", "") })[c.dataset.range]();
    document.querySelectorAll("[data-range]").forEach((x) => x.classList.toggle("active", x === c));
    loadSummary();
  }));

  mine(); CRMPoints.set({});

  const fromHash = () => { const h = location.hash.slice(1); if (views[h]) go(h); };
  window.addEventListener("hashchange", fromHash);
  fromHash();
})();
