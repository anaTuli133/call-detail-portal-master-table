/* ALARM tab (2G-NOK / 3G-NOK): alarms raised between two dates, newest first. */
(() => {
  const { $, fmt, showMessage, clearMessage, search } = P;
  const form = $("search-form"), KEY = form.dataset.key, LABEL = form.dataset.label;
  const state = { meta: null };

  const dp = P.dates({ today: true });                  // alarms are live, so today can be picked
  const tbl = P.table({
    numCols: {}, textCols: ["DN"], dateCols: ["ALARM_TIME", "CANCEL_TIME"], tagCol: null, addrCol: null,
    csvInfo: () => ({ head: [["Report", `ALARM - ${LABEL}`], ["Date range", `${state.meta.start} to ${state.meta.end}`]],
                      filters: ft.value.trim() ? `Search "${ft.value.trim()}"` : "" }),
    csvName: () => `alarm_${KEY}_${state.meta.start}_to_${state.meta.end}.csv`,
  });
  dp.applyChip(document.querySelector('.chip[data-days="7"]'));      // opens ready to go: last 7 days

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearMessage();
    const start = $("start").value, end = $("end").value;
    if (!start || !end) return showMessage("Choose a start date and an end date.");
    if (end < start) return showMessage("End date must be on or after the start date.");
    if (end > P.today()) return showMessage("You can't pick a date in the future.");
    const r = await search(`/api/alarm/${KEY}/search`, { start, end }, $("search-btn"));
    if (!r) return;
    if (!r.ok) { $("results").hidden = true; return showMessage(r.data.error || "Search failed."); }
    load(r.data);
  });

  function load(data) {
    state.meta = data;
    tbl.load(data.columns, data.rows);
    ft.value = "";
    if (!tbl.rows.length) {
      $("results").hidden = true;
      return showMessage(`No ${LABEL} alarms found between ${data.start} and ${data.end}.`, "warn");
    }
    if (data.truncated) showMessage(`Showing the latest ${fmt(data.max_rows)} alarms. Narrow the date range to see everything.`, "warn");
    $("results").hidden = false;
    applyFilters();
  }

  const ft = $("f-text");
  ft.addEventListener("input", applyFilters);
  $("f-reset").addEventListener("click", () => { ft.value = ""; applyFilters(); });

  function applyFilters() {
    const t = ft.value.trim().toLowerCase();
    const view = tbl.rows.filter((r) => !t || r.some((v) => String(v).toLowerCase().includes(t)));
    tbl.show(view);
    const iCancel = tbl.col("CANCEL_TIME"), cleared = view.filter((r) => r[iCancel] !== "").length;
    P.stats([
      { label: `${LABEL} alarms`, html: fmt(view.length) },
      { label: "Cleared", html: fmt(cleared) },
      { label: "Still active", html: fmt(view.length - cleared) },
    ]);
    $("count").textContent = [`${fmt(view.length)} of ${fmt(tbl.rows.length)} rows`, `${state.meta.start} to ${state.meta.end}`].join("  |  ");
  }
})();
