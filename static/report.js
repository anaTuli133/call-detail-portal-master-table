/* SIM report tabs (SIM Activation / DLR Activation / Zone Activation / Dereg): month-wise or day-wise over a date range. */
(() => {
  const { $, fmt, esc, showMessage, clearMessage, search } = P;
  const form = $("search-form"), KEY = form.dataset.key, TOTAL_LABEL = form.dataset.total;
  const state = { meta: null };
  const radio = (name) => document.querySelector(`input[name="${name}"]:checked`).value;
  const PERIOD_TEXT = { month: "Month-wise", day: "Day-wise" };

  const dp = P.dates();
  const numCols = {};                                   // filled from the search result (channel / zone columns differ)
  const tbl = P.table({
    numCols, textCols: [], dateCols: ["DAY"], tagCol: null, addrCol: null,
    totalRow: () => form.dataset.totalrow === "1",
    download: (fmt) => download(fmt),                   // Excel / CSV are built on the server (formatted, with a TOTAL row)
  });

  /* ---------- Month-wise / Day-wise: different quick ranges, sensible default range ---------- */
  function applyPeriod(prefill) {
    const p = radio("period");
    document.querySelectorAll(".presets[data-group]").forEach((g) => { g.hidden = g.dataset.group !== p; });
    if (prefill) dp.applyChip(document.querySelector(p === "month" ? '.chip[data-fullmonths="1"]' : '.chip[data-months="1"]'));
  }
  document.querySelectorAll('input[name="period"]').forEach((r) => r.addEventListener("change", () => { applyPeriod(true); resetResults(); }));
  applyPeriod(true);        // opens ready to go: Month-wise, last full month
  function resetResults() { $("results").hidden = true; clearMessage(); }

  /* ---------- search ---------- */
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearMessage();
    const period = radio("period"), start = $("start").value, end = $("end").value;
    if (!start || !end) return showMessage("Choose a start date and an end date.");
    if (end < start) return showMessage("End date must be on or after the start date.");
    if (end > P.latest()) return showMessage("Data is available up to yesterday. The latest date you can pick is yesterday.");
    const r = await search(`/api/report/${KEY}/search`, { period, start, end }, $("search-btn"));
    if (!r) return;
    if (!r.ok) { $("results").hidden = true; return showMessage(r.data.error || "Search failed."); }
    load(r.data);
  });

  function load(data) {
    state.meta = data;
    Object.keys(numCols).forEach((k) => delete numCols[k]);
    data.numeric.forEach((c) => { numCols[c] = 0; });
    tbl.load(data.columns, data.rows);
    if (ft) ft.value = "";
    if (!tbl.rows.length) {
      $("results").hidden = true;
      return showMessage(`No records found between ${data.start} and ${data.end}.`, "warn");
    }
    const notes = [];
    if (data.period === "month") {          // a month cut short by the dates chosen: say so, so a small total isn't misread
      const [sy, sm, sd] = data.start.split("-").map(Number), [ey, em, ed] = data.end.split("-").map(Number);
      const name = (y, m) => new Date(y, m - 1, 1).toLocaleString("en-GB", { month: "long", year: "numeric" });
      const part = [], last = (y, m) => new Date(y, m, 0).getDate();
      if (sy === ey && sm === em) { if (sd !== 1 || ed !== last(ey, em)) part.push(`${name(sy, sm)} (day ${sd} to ${ed})`); }
      else {
        if (sd !== 1) part.push(`${name(sy, sm)} (from day ${sd})`);
        if (ed !== last(ey, em)) part.push(`${name(ey, em)} (up to day ${ed})`);
      }
      if (part.length) notes.push(`Partial month: ${part.join(" and ")}. Only the days in the date range are counted.`);
    }
    if (data.truncated) notes.push(`Showing the first ${fmt(data.max_rows)} rows. Narrow the date range to see everything.`);
    if (notes.length) showMessage(notes.join(" "), "warn");
    $("results").hidden = false;
    applyFilters();
  }

  /* ---------- filter ---------- */
  const ft = $("f-text");                       // missing on the channel / zone tabs (nothing to filter there)
  if (ft) {
    ft.addEventListener("input", applyFilters);
    $("f-reset").addEventListener("click", () => { ft.value = ""; applyFilters(); });
  }

  function applyFilters() {
    const t = ft ? ft.value.trim().toLowerCase() : "";
    const view = tbl.rows.filter((r) => !t || r.some((v) => String(v).toLowerCase().includes(t)));
    tbl.show(view);
    const m = state.meta, iTotal = tbl.col(m.total_col);
    P.stats([
      { label: TOTAL_LABEL, html: fmt(view.reduce((a, r) => a + (+r[iTotal] || 0), 0)) },
      { label: "Rows shown", html: fmt(view.length) },
    ]);
    $("count").textContent = [`${fmt(view.length)} of ${fmt(tbl.rows.length)} rows`, PERIOD_TEXT[m.period], `${m.start} to ${m.end}`].join("  |  ");
  }

  /* ---------- Excel / CSV download: same search + same filter as on screen, built by the server ---------- */
  async function download(fmt) {
    const m = state.meta; if (!m) return;
    clearMessage();
    const btns = [$("download"), $("download-xlsx")].filter(Boolean);
    btns.forEach((b) => (b.disabled = true));
    $("overlay-title").textContent = "Preparing your file";
    $("overlay").classList.add("show");
    try {
      const res = await fetch(`/api/report/${KEY}/export`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ period: m.period, start: m.start, end: m.end, fmt, text: ft ? ft.value.trim() : "" }),
      });
      if (res.status === 401) return (location.href = "/login");
      if (!res.ok) { const d = await res.json().catch(() => ({})); return showMessage(d.error || "Couldn't prepare the file."); }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = `${KEY}_${m.period}_${m.start}_to_${m.end}.${fmt}`;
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
})();
