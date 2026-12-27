/* Revenue tab: month-wise / day-wise, per site / selected sites total / all sites total. */
(() => {
  const { $, fmt, esc, plural, showMessage, clearMessage, search } = P;
  const state = { meta: null };
  const radio = (name) => document.querySelector(`input[name="${name}"]:checked`).value;
  const REV = ["TOTAL_REVENUE", "VOICE_REVENUE", "DATA_REVENUE", "SMS_REVENUE"];
  const PERIOD_TEXT = { month: "Month-wise", day: "Day-wise" };
  const SCOPE_TEXT = { per_site: "each site", all: "all sites total" };

  const dp = P.dates();
  const tbl = P.table({
    numCols: { NO_OF_DAYS: 0, TOTAL_REVENUE: 0, AVG_REV: 0, VOICE_REVENUE: 0, DATA_REVENUE: 0, SMS_REVENUE: 0 },
    textCols: [], dateCols: ["DAY"], tagCol: null, addrCol: null,
    download: (fmt) => download(fmt),      // Excel / CSV are built on the server (formatted, with a TOTAL row)
  });

  /* ---------- Excel / CSV download: same search + same filters as on screen, built by the server ---------- */
  async function download(fmt) {
    const m = state.meta; if (!m) return;
    clearMessage();
    const btns = [$("download"), $("download-xlsx")].filter(Boolean);
    btns.forEach((b) => (b.disabled = true));
    $("overlay-title").textContent = "Preparing your file";
    $("overlay").classList.add("show");
    try {
      const res = await fetch("/api/revenue/export", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ period: m.period, scope: m.scope, sites: (m.sites || []).join(","), start: m.start, end: m.end,
                               fmt, text: $("f-text").value.trim(), site: $("f-site").value }),
      });
      if (res.status === 401) return (location.href = "/login");
      if (!res.ok) { const d = await res.json().catch(() => ({})); return showMessage(d.error || "Couldn't prepare the file."); }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = `site_revenue_${m.period}_${m.scope}_${m.start}_to_${m.end}.${fmt}`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (err) {
      showMessage("Couldn't reach the portal server. Check your network and try again.");
    } finally {
      $("overlay").classList.remove("show");
      $("overlay-title").textContent = "Fetching records";
      btns.forEach((b) => (b.disabled = false));
    }
  }
  if ($("download-xlsx")) $("download-xlsx").addEventListener("click", () => download("xlsx"));

  /* ---------- Month-wise / Day-wise: different quick ranges, sensible default range ---------- */
  function applyPeriod(prefill) {
    const p = radio("period");
    document.querySelectorAll(".presets[data-group]").forEach((g) => { g.hidden = g.dataset.group !== p; });
    if (prefill) dp.applyChip(document.querySelector(p === "month" ? '.chip[data-fullmonths="1"]' : '.chip[data-months="1"]'));
  }
  document.querySelectorAll('input[name="period"]').forEach((r) => r.addEventListener("change", () => { applyPeriod(true); resetResults(); }));
  applyPeriod(true);        // opens ready to go: Month-wise, last full month (e.g. on 3 Dec: 01 Nov to 30 Nov)

  /* ---------- sites box ---------- */
  const sitesBox = $("sites");
  const box = P.listBox(sitesBox, $("sites-hint"), $("clear-sites"), "Site ID", "Separate Site IDs with commas, or drag & drop a file here", /[,;\s]+/);
  function applyScope() {
    const all = radio("scope") === "all";
    sitesBox.disabled = all;                         // also stops file drops, which need Site IDs
    $("sites-field").hidden = all;                   // "All sites total" needs no Site IDs, so no Site ID box
    $("sites-tools").hidden = all;
    document.querySelector(".search").classList.toggle("no-sites", all);
    sitesBox.classList.remove("invalid");
  }
  /* switching View / Sites changes what a search means: drop the old table so it can't be mistaken for the new one */
  function resetResults() { $("results").hidden = true; clearMessage(); }
  document.querySelectorAll('input[name="scope"]').forEach((r) => r.addEventListener("change", () => { applyScope(); resetResults(); }));
  applyScope();

  /* ---------- file upload + drag & drop (.txt / .csv / .xlsx with Site IDs) ---------- */
  $("upload-btn").addEventListener("click", () => $("sites-file").click());
  $("sites-file").addEventListener("change", (e) => {
    const file = e.target.files[0];
    e.target.value = "";                                   // allows picking the same file again
    if (file) uploadFile(file);
  });

  async function uploadFile(file) {
    clearMessage();
    const btn = $("upload-btn");
    btn.disabled = true; box.update(`Reading ${file.name}…`);
    try {
      const fd = new FormData(); fd.append("file", file);
      const res = await fetch("/api/extract-sites", { method: "POST", body: fd });
      if (res.status === 401) return (location.href = "/login");
      const data = await res.json().catch(() => ({ error: "Unexpected response from the server." }));
      if (!res.ok) return box.update(data.error || "Couldn't read the file.", true);
      const have = box.items(), seen = new Set(have.map((s) => s.toUpperCase()));
      data.sites.forEach((s) => { if (!seen.has(s)) { seen.add(s); have.push(s); } });
      sitesBox.value = have.join(", ");
      box.update(`${plural(data.sites.length, "Site ID")} loaded from ${file.name}` +
        (data.ignored ? ` · ${plural(data.ignored, "non-Site ID value")} ignored` : "") + ` · ${fmt(have.length)} total`);
    } catch (err) {
      box.update("Couldn't upload the file. Check your network and try again.", true);
    } finally { btn.disabled = false; }
  }

  const dropZone = $("search-form");
  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  const canDrop = (e) => hasFiles(e) && !sitesBox.disabled;   // "All sites total" needs no Site IDs
  const endDrag = () => { dragDepth = 0; dropZone.classList.remove("dragging"); };
  dropZone.addEventListener("dragenter", (e) => { if (!canDrop(e)) return; e.preventDefault(); dragDepth++; dropZone.classList.add("dragging"); });
  dropZone.addEventListener("dragover", (e) => { if (!canDrop(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = "copy"; });
  dropZone.addEventListener("dragleave", (e) => { if (!canDrop(e)) return; if (--dragDepth <= 0) endDrag(); });
  dropZone.addEventListener("drop", (e) => {
    if (!canDrop(e)) return;
    e.preventDefault(); endDrag();
    const files = [...e.dataTransfer.files];
    if (files.length > 1) box.update("Drop one file at a time. Using the first file.", true);
    if (files[0]) uploadFile(files[0]);
  });
  ["dragover", "drop"].forEach((ev) => window.addEventListener(ev, (e) => { if (hasFiles(e)) e.preventDefault(); }));  // never let the browser open a dropped file

  /* ---------- search ---------- */
  $("search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    clearMessage();
    const period = radio("period"), scope = radio("scope");
    const sites = sitesBox.value.trim(), start = $("start").value, end = $("end").value;
    sitesBox.classList.toggle("invalid", scope !== "all" && !sites);
    if (scope !== "all" && !sites) return showMessage("Enter at least one Site ID, or choose \"All sites total\".");
    if (!start || !end) return showMessage("Choose a start date and an end date.");
    if (end < start) return showMessage("End date must be on or after the start date.");
    if (end > P.latest()) return showMessage("Data is available up to yesterday. The latest date you can pick is yesterday.");

    const r = await search("/api/revenue/search", { period, scope, sites, start, end }, $("search-btn"));
    if (!r) return;
    if (!r.ok) { $("results").hidden = true; return showMessage(r.data.error || "Search failed."); }
    load(r.data);
  });

  function load(data) {
    state.meta = data;
    tbl.load(data.columns, data.rows);
    $("f-text").value = ""; $("f-site").value = "";

    const iSite = tbl.col("SITE_ID");
    const found = [...new Set(tbl.rows.map((r) => String(r[iSite])))].sort();
    $("f-site").innerHTML = '<option value="">All sites</option>' + found.map((s) => `<option>${esc(s)}</option>`).join("");
    $("f-site-wrap").hidden = !(data.scope === "per_site" && found.length > 1);
    /* "All sites total" rows are just ALL SITES per month/day, so searching them is pointless: offer a site check instead */
    $("tb-filter").hidden = data.scope === "all";
    $("tb-lookup").hidden = data.scope !== "all";
    clearLookup();

    if (!tbl.rows.length) {
      $("results").hidden = true;
      return showMessage(`No revenue found between ${data.start} and ${data.end}` +
        (data.scope === "all" ? "." : " for the Site ID(s) entered. Check the Site ID(s)."), "warn");
    }
    const notes = [];
    if (data.period === "month") {          // a month that is cut short by the dates chosen: say so, so a small total isn't misread
      const [sy, sm, sd] = data.start.split("-").map(Number), [ey, em, ed] = data.end.split("-").map(Number);
      const name = (y, m) => new Date(y, m - 1, 1).toLocaleString("en-GB", { month: "long", year: "numeric" });
      const part = [], last = (y, m) => new Date(y, m, 0).getDate();
      if (sy === ey && sm === em) { if (sd !== 1 || ed !== last(ey, em)) part.push(`${name(sy, sm)} (day ${sd} to ${ed})`); }
      else {
        if (sd !== 1) part.push(`${name(sy, sm)} (from day ${sd})`);
        if (ed !== last(ey, em)) part.push(`${name(ey, em)} (up to day ${ed})`);
      }
      if (part.length) notes.push(`Partial month: ${part.join(" and ")}. Only the days in the date range are counted; see the Days column.`);
    }
    if (data.truncated) notes.push(`Showing the first ${fmt(data.max_rows)} rows. Narrow the date range or use fewer sites to see everything.`);
    const missing = data.scope === "per_site" ? data.sites.filter((s) => !found.includes(s)) : [];
    if (missing.length) notes.push(`No revenue in this range for ${plural(missing.length, "site")}: ` + missing.slice(0, 10).join(", ") + (missing.length > 10 ? ` and ${fmt(missing.length - 10)} more` : "") + ".");
    if (notes.length) showMessage(notes.join(" "), "warn");
    $("results").hidden = false;
    applyFilters();
  }

  /* ---------- All sites total: check one site's share of the total ---------- */
  function clearLookup() { $("lk-site").value = ""; $("lk-out").hidden = true; $("lk-out").innerHTML = ""; $("lk-clear").hidden = true; }
  async function lookupSite() {
    const m = state.meta, site = $("lk-site").value.trim();
    clearMessage();
    if (!site) return showMessage("Enter a Site ID to check.");
    $("lk-btn").disabled = true;
    const r = await P.post("/api/revenue/site", { period: m.period, site, start: m.start, end: m.end });
    $("lk-btn").disabled = false;
    if (r.status === 401) return (location.href = "/login");
    if (!r.ok) return showMessage(r.data.error || "Couldn't check the site.");
    const d = r.data, out = $("lk-out");
    out.hidden = false; $("lk-clear").hidden = false;
    if (!d.rows.length) {
      out.innerHTML = `<p class="note"><b>${esc(d.site)}</b> has no revenue between ${esc(m.start)} and ${esc(m.end)}, so it is not part of this total. Check the Site ID.</p>`;
      return;
    }
    const idx = (n) => d.columns.indexOf(n);
    const sum = (n) => d.rows.reduce((a, row) => a + (+row[idx(n)] || 0), 0);
    const allTotal = tbl.rows.reduce((a, row) => a + (+row[tbl.col("TOTAL_REVENUE")] || 0), 0);
    const mine = sum("TOTAL_REVENUE");
    const share = !m.truncated && allTotal ? ` That is ${(mine / allTotal * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })}% of the all-sites total (${fmt(allTotal)}).` : "";
    const cols = d.columns.filter((c) => c !== "SITE_ID");
    out.innerHTML = `<p class="note"><b>${esc(d.site)}</b> is part of this total: ${fmt(mine)} revenue (voice ${fmt(sum("VOICE_REVENUE"))}, data ${fmt(sum("DATA_REVENUE"))}, SMS ${fmt(sum("SMS_REVENUE"))}).${share}</p>
      <div class="table-wrap static"><table><thead><tr>${cols.map((c) => `<th${c === "DAY" || c === "MONTH" ? "" : ' class="num"'}>${esc(c.replace(/_/g, " "))}</th>`).join("")}</tr></thead>
      <tbody>${d.rows.map((row) => `<tr>${cols.map((c) => { const v = row[idx(c)]; return c === "DAY" || c === "MONTH" ? `<td>${esc(v)}</td>` : `<td class="num">${fmt(+v || 0)}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  $("lk-btn").addEventListener("click", lookupSite);
  $("lk-site").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); lookupSite(); } });
  $("lk-clear").addEventListener("click", clearLookup);

  /* ---------- filters ---------- */
  $("f-text").addEventListener("input", applyFilters);
  $("f-site").addEventListener("change", applyFilters);
  $("f-reset").addEventListener("click", () => { $("f-text").value = ""; $("f-site").value = ""; applyFilters(); });

  function activeFilters() {
    const f = [], t = $("f-text").value.trim(), site = $("f-site").value;
    if (t) f.push(`Search "${t}"`);
    if (site) f.push(`Site ID ${site}`);
    return f.join("; ");
  }

  function applyFilters() {
    const t = $("f-text").value.trim().toLowerCase(), site = $("f-site").value, iSite = tbl.col("SITE_ID");
    const view = tbl.rows.filter((r) => (!site || String(r[iSite]) === site) &&
      (!t || r.some((v) => String(v).toLowerCase().includes(t))));
    tbl.show(view);

    const total = (name) => view.reduce((a, r) => a + (+r[tbl.col(name)] || 0), 0);
    P.stats([
      { label: "Total revenue", html: fmt(total("TOTAL_REVENUE")) },
      { label: "Voice revenue", html: fmt(total("VOICE_REVENUE")) },
      { label: "Data revenue", html: fmt(total("DATA_REVENUE")) },
      { label: "SMS revenue", html: fmt(total("SMS_REVENUE")) },
    ]);
    const m = state.meta;
    $("count").textContent = [`${fmt(view.length)} of ${fmt(tbl.rows.length)} rows`, `${PERIOD_TEXT[m.period]}, ${SCOPE_TEXT[m.scope]}`,
      `${m.start} to ${m.end}`].join("  |  ");
  }
})();