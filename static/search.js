/* Voice (outgoing / incoming) and Data tabs: search by mobile number(s). */
(() => {
  const { $, fmt, esc, plural, showMessage, clearMessage, search } = P;

  const hms = (s) => { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return `${h}h ${m}m ${s % 60}s`; };
  const bytes = (b) => {
    const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
    while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
    return `${fmt(b, i ? 2 : 0)}<small>${u[i]}</small>`;
  };
  const sum = (view, i) => view.reduce((a, r) => a + (+r[i] || 0), 0);

  /* everything that differs between the three result types lives here */
  const MODES = {
    outgoing: {
      api: "/api/voice/search", noun: "outgoing calls", file: "outgoing_calls",
      owner: "CALLING_NUMBER", ownerLabel: "Calling number", site: "CALLING_SITE_ID", amt: "CHARGED_AMOUNT", dur: "CALL_DURATION_SEC",
      numCols: { CALL_DURATION_SEC: 0, CHARGED_AMOUNT: 2, MAIN_BALANCE: 2 },
      textCols: ["CALLING_NUMBER", "CALLED_NUMBER", "CALLING_CELL_ID"], tagCol: "CALL_TYPE", addrCol: "SITE_ADDRESS", dateCols: ["DATE"],
      search: "Called number, site, cell, address",
      stats: (t) => { const v = t.view, dur = sum(v, t.col("CALL_DURATION_SEC")), c = t.col("CALLED_NUMBER");
        return [{ label: "Calls", html: fmt(v.length) },
                { label: "Total talk time", html: `${fmt(dur)}<small>sec</small>`, title: hms(dur) },
                { label: "Total charged", html: fmt(sum(v, t.col("CHARGED_AMOUNT")), 2) },
                { label: "Unique numbers called", html: fmt(new Set(v.map((r) => r[c])).size) }]; },
    },
    incoming: {
      api: "/api/voice/search", noun: "incoming calls", file: "incoming_calls",
      owner: "CALLED_NUMBER", ownerLabel: "Called number", site: "CALLED_SITE_ID", amt: "CHARGED_AMOUNT", dur: "CALL_DURATION_SEC",
      numCols: { CALL_DURATION_SEC: 0, CHARGED_AMOUNT: 2, MAIN_BALANCE: 2 },
      textCols: ["CALLING_NUMBER", "CALLED_NUMBER", "CALLED_CELL_ID"], tagCol: "CALL_TYPE", addrCol: "SITE_ADDRESS", dateCols: ["DATE"],
      search: "Calling number, site, cell, address",
      stats: (t) => { const v = t.view, dur = sum(v, t.col("CALL_DURATION_SEC")), c = t.col("CALLING_NUMBER");
        return [{ label: "Calls", html: fmt(v.length) },
                { label: "Total talk time", html: `${fmt(dur)}<small>sec</small>`, title: hms(dur) },
                { label: "Total charged", html: fmt(sum(v, t.col("CHARGED_AMOUNT")), 2) },
                { label: "Unique callers", html: fmt(new Set(v.map((r) => r[c])).size) }]; },
    },
    data: {
      api: "/api/data/search", noun: "data sessions", file: "data_usage",
      owner: "CALLING_NUMBER", ownerLabel: "Number", site: "SITE_ID", amt: "CHARGE_AMOUNT", dur: null,
      numCols: { TOTAL_USAGE_BYTE: 0, USAGE_FROM_DATA_ACCOUNT: 0, CHARGE_AMOUNT: 2, PREPAID_BALANCE: 2 },
      textCols: ["CALLING_NUMBER", "IMSI", "CALLING_CELL_ID", "IMEI"], tagCol: null, addrCol: "SITE_ADDRESS", dateCols: ["DATE"],
      search: "IMEI, IMSI, site, cell",
      stats: (t) => { const v = t.view;
        return [{ label: "Records", html: fmt(v.length) },
                { label: "Total usage", html: bytes(sum(v, t.col("TOTAL_USAGE_BYTE"))) },
                { label: "From data account", html: bytes(sum(v, t.col("USAGE_FROM_DATA_ACCOUNT"))) },
                { label: "Total charged", html: fmt(sum(v, t.col("CHARGE_AMOUNT")), 2) }]; },
    },
  };

  const isVoice = window.TAB === "voice";
  const direction = () => (isVoice ? document.querySelector('input[name="direction"]:checked').value : "data");
  const mode = () => MODES[state.mode];
  const state = { mode: isVoice ? "outgoing" : "data", meta: null };

  const dp = P.dates();
  const tbl = P.table({
    get numCols() { return mode().numCols; }, get textCols() { return mode().textCols; },
    get tagCol() { return mode().tagCol; }, get addrCol() { return mode().addrCol; }, get dateCols() { return mode().dateCols; },
    csvInfo: () => { const m = mode(), n = state.meta.numbers;
      return { head: [["Report", state.mode === "data" ? "Data usage" : `Voice - ${state.mode === "incoming" ? "Incoming" : "Outgoing"} calls`],
                      [n.length > 1 ? `Numbers (${n.length})` : "Number", n.join(" ")],
                      ["Date range", `${state.meta.start} to ${state.meta.end}`]], filters: activeFilters() }; },
    csvName: () => {
      const n = state.meta.numbers;
      return `${mode().file}_${n.length > 1 ? n.length + "_numbers" : n[0]}_${state.meta.start}_to_${state.meta.end}.csv`;
    },
  });

  /* ---------- Outgoing / Incoming switch ---------- */
  function applyMode() {
    state.mode = direction();
    $("f-text").placeholder = mode().search;
    $("f-calling-label").textContent = mode().ownerLabel;
  }
  document.querySelectorAll('input[name="direction"]').forEach((r) => r.addEventListener("change", () => {
    applyMode(); $("results").hidden = true; clearMessage();      // old table belongs to the other call type
  }));
  applyMode();

  /* ---------- number box + file upload + drag & drop ---------- */
  const numBox = $("number");
  const box = P.listBox(numBox, $("num-hint"), $("clear-nums"), "number",
    "Separate numbers with commas, or drag & drop a file here", /[,;\n\r\t]+/);

  $("upload-btn").addEventListener("click", () => $("num-file").click());
  $("num-file").addEventListener("change", (e) => {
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
      const res = await fetch("/api/extract-numbers", { method: "POST", body: fd });
      if (res.status === 401) return (location.href = "/login");
      const data = await res.json().catch(() => ({ error: "Unexpected response from the server." }));
      if (!res.ok) return box.update(data.error || "Couldn't read the file.", true);
      const have = box.items(), seen = new Set(have);
      data.numbers.forEach((n) => { if (!seen.has(n)) { seen.add(n); have.push(n); } });
      numBox.value = have.join(", ");
      box.update(`${plural(data.numbers.length, "number")} loaded from ${file.name}` +
        (data.ignored ? ` · ${plural(data.ignored, "non-phone value")} ignored` : "") + ` · ${fmt(have.length)} total`);
    } catch (err) {
      box.update("Couldn't upload the file. Check your network and try again.", true);
    } finally { btn.disabled = false; }
  }

  const dropZone = $("search-form");
  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  const endDrag = () => { dragDepth = 0; dropZone.classList.remove("dragging"); };
  dropZone.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth++; dropZone.classList.add("dragging"); });
  dropZone.addEventListener("dragover", (e) => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = "copy"; });
  dropZone.addEventListener("dragleave", (e) => { if (!hasFiles(e)) return; if (--dragDepth <= 0) endDrag(); });
  dropZone.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); endDrag();
    const files = [...e.dataTransfer.files];
    if (files.length > 1) box.update("Drop one file at a time. Using the first file.", true);
    if (files[0]) uploadFile(files[0]);
  });
  ["dragover", "drop"].forEach((ev) => window.addEventListener(ev, (e) => { if (hasFiles(e)) e.preventDefault(); }));

  /* ---------- search ---------- */
  $("search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    clearMessage();
    applyMode();
    const number = numBox.value.trim(), start = $("start").value, end = $("end").value;
    numBox.classList.toggle("invalid", !number);
    if (!number || !start || !end) return showMessage("Enter at least one mobile number, a start date and an end date.");
    if (end < start) return showMessage("End date must be on or after the start date.");
    if (end > P.latest()) return showMessage("Data is available up to yesterday. The latest date you can pick is yesterday.");

    const r = await search(mode().api, { numbers: number, start, end, direction: state.mode }, $("search-btn"));
    if (!r) return;
    if (!r.ok) { $("results").hidden = true; return showMessage(r.data.error || "Search failed."); }
    load(r.data);
  });

  function load(data) {
    state.meta = data;
    state.mode = isVoice ? data.direction : "data";
    const m = mode();
    tbl.load(data.columns, data.rows);
    resetFilters(false);

    const col = tbl.col, rows = tbl.rows;
    const opts = (id, all, vals) => { $(id).innerHTML = `<option value="">${all}</option>` + vals.map((v) => `<option>${esc(v)}</option>`).join(""); };
    const uniq = (name) => [...new Set(rows.map((r) => String(r[col(name)])).filter((v) => v !== ""))].sort();
    opts("f-site", "All sites", uniq(m.site));
    if ($("f-rat")) opts("f-rat", "All", uniq("RAT_TYPE"));
    const owners = uniq(m.owner);
    opts("f-calling", "All numbers", owners);
    $("f-calling-wrap").hidden = owners.length < 2;

    const nums = data.numbers, multi = nums.length > 1;
    const missing = nums.filter((n) => !owners.includes(n));
    if (!rows.length) {
      $("results").hidden = true;
      return showMessage(multi
        ? `No ${m.noun} found for any of the ${fmt(nums.length)} numbers between ${data.start} and ${data.end}.`
        : `No ${m.noun} found for ${nums[0]} between ${data.start} and ${data.end}.`, "warn");
    }
    const notes = [];
    if (data.truncated) notes.push(`Showing the first ${fmt(data.max_rows)} records. Narrow the date range or use fewer numbers to see everything.`);
    if (multi && missing.length) notes.push(`No ${m.noun} in this range for ${plural(missing.length, "number")}: ` +
      missing.slice(0, 10).join(", ") + (missing.length > 10 ? ` and ${fmt(missing.length - 10)} more` : "") + ".");
    if (notes.length) showMessage(notes.join(" "), "warn");
    $("results").hidden = false;
    applyFilters();
  }

  if ($("download-xlsx")) $("download-xlsx").addEventListener("click", () => {
    const m = mode(), blob = VoiceXlsx.build({ cols: tbl.cols, rows: tbl.view, owner: m.owner, ownerLabel: m.ownerLabel.replace("number", "Number"), site: m.site, numCols: m.numCols,
      countLabel: isVoice ? "Number of Calls" : "Number of Sessions", sheetName: isVoice ? "Calls" : "Records" });
    const a = document.createElement("a"), n = state.meta.numbers;
    a.href = URL.createObjectURL(blob);
    a.download = `${m.file}_${n.length > 1 ? n.length + "_numbers" : n[0]}_${state.meta.start}_to_${state.meta.end}.xlsx`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  /* ---------- filters ---------- */
  const filterIds = ["f-text", "f-calling", "f-site", "f-min", "f-max", "f-rat", "f-charged"].filter((id) => $(id));
  filterIds.forEach((id) =>
    $(id).addEventListener(id === "f-text" || id.startsWith("f-m") ? "input" : "change", applyFilters));
  $("f-reset").addEventListener("click", () => resetFilters(true));
  function resetFilters(apply) {
    filterIds.forEach((id) => { if ($(id).type === "checkbox") $(id).checked = false; else $(id).value = ""; });
    if (apply) applyFilters();
  }
  const num = (id) => ($(id) && $(id).value !== "" ? +$(id).value : null);

  function activeFilters() {
    const m = mode(), f = [], t = $("f-text").value.trim();
    if (t) f.push(`Search "${t}"`);
    if ($("f-calling").value) f.push(`${m.ownerLabel} ${$("f-calling").value}`);
    if ($("f-site").value) f.push(`Site ID ${$("f-site").value}`);
    if ($("f-rat") && $("f-rat").value) f.push(`RAT type ${$("f-rat").value}`);
    if (num("f-min") !== null) f.push(`Min duration ${num("f-min")} sec`);
    if (num("f-max") !== null) f.push(`Max duration ${num("f-max")} sec`);
    if ($("f-charged").checked) f.push(isVoice ? "Charged calls only" : "Charged sessions only");
    return f.join("; ");
  }

  function applyFilters() {
    const m = mode(), col = tbl.col;
    const t = $("f-text").value.trim().toLowerCase(), site = $("f-site").value, owner = $("f-calling").value;
    const rat = $("f-rat") ? $("f-rat").value : "", charged = $("f-charged").checked, min = num("f-min"), max = num("f-max");
    const iOwner = col(m.owner), iSite = col(m.site), iDur = m.dur ? col(m.dur) : -1, iAmt = col(m.amt), iRat = col("RAT_TYPE");

    const view = tbl.rows.filter((r) =>
      (!owner || String(r[iOwner]) === owner) &&
      (!site || String(r[iSite]) === site) &&
      (!rat || String(r[iRat]) === rat) &&
      (min === null || +r[iDur] >= min) &&
      (max === null || +r[iDur] <= max) &&
      (!charged || +r[iAmt] > 0) &&
      (!t || r.some((v) => String(v).toLowerCase().includes(t))));
    tbl.show(view);

    P.stats(m.stats(tbl));
    const n = state.meta.numbers, who = n.length > 1 ? plural(n.length, "number") : n[0];
    $("count").textContent = [`${fmt(view.length)} of ${fmt(tbl.rows.length)} records`, who, `${state.meta.start} to ${state.meta.end}`].join("  |  ");
  }
})();