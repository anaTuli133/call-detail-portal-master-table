/* Shared helpers + the results table (sorting, paging, CSV) used by every tab. */
window.P = (() => {
  const $ = (id) => document.getElementById(id);
  const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
  const today = () => iso(new Date());
  const latest = () => { const d = new Date(); d.setDate(d.getDate() - 1); return iso(d); };   // newest pickable date = yesterday
  const fmt = (n, dp = 0) => Number(n).toLocaleString("en-US", { maximumFractionDigits: dp, minimumFractionDigits: dp });
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const plural = (n, w) => `${fmt(n)} ${w}${n === 1 ? "" : "s"}`;

  function showMessage(text, kind = "error") {
    const m = $("message");
    m.className = "alert " + kind;
    m.textContent = text;
    m.hidden = false;
  }
  const clearMessage = () => { const m = $("message"); if (m) m.hidden = true; };

  /* POST JSON. A 401 sends the person back to sign in. */
  async function post(url, body, method = "POST") {
    const res = await fetch(url, {
      method, headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (res.status === 401) { location.href = "/login"; return { ok: false, data: {} }; }
    const data = await res.json().catch(() => ({ error: "Unexpected response from the server." }));
    return { ok: res.ok, data };
  }

  /* Run a search with the loading overlay; returns {ok,data} or null when the network fails. */
  async function search(url, body, btn) {
    $("overlay").classList.add("show");
    btn.disabled = true;
    try {
      return await post(url, body);
    } catch (e) {
      showMessage("Couldn't reach the portal server. Check your network and try again.");
      return null;
    } finally {
      $("overlay").classList.remove("show");
      btn.disabled = false;
    }
  }

  /* ---------- dates: own calendar, latest pickable date is yesterday (today and future are blocked), end >= start ---------- */
  function dates(opts = {}) {
    const lastDay = opts.today ? 0 : 1;                      // ALARM tab: today can be picked; every other tab stops at yesterday
    const cap = () => (opts.today ? today() : latest());
    const pick = { start: createDatePicker("start"), end: createDatePicker("end") };
    function syncLimits() {
      const s = $("start").value, e = $("end").value;
      $("start").max = cap();        // never capped by the end date: picking a later start simply moves the end date up
      $("end").max = cap();
      $("end").min = s || "";
      if (s && e && e < s) pick.end.set(s, false);
      syncActive();
    }
    /* highlight the quick-range chip whose dates are currently in the boxes (none if the dates were picked by hand) */
    function syncActive() {
      const s = $("start").value, e = $("end").value;
      let found = false;
      document.querySelectorAll(".chip").forEach((b) => {
        const [cs, ce] = chipRange(b);
        const on = !found && !b.closest("[hidden]") && s === iso(cs) && e === iso(ce);
        found = found || on;
        b.classList.toggle("active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }
    if (new Date().getDate() === 1) {           // on the 1st, yesterday belongs to last month: nothing to show for "This month" yet
      document.querySelectorAll(".chip[data-thismonth]").forEach((b) => { b.disabled = true; b.title = "No data for this month yet. Data comes up to yesterday."; });
    }
    syncLimits();
    $("start").addEventListener("change", syncLimits);
    $("end").addEventListener("change", syncLimits);

    function setRange(start, end) {
      $("start").max = cap(); $("end").min = ""; $("end").max = cap();
      pick.start.set(iso(start), false);
      pick.end.set(iso(end), false);
      syncLimits();
    }
    /* chip attributes: data-yesterday | data-days=N | data-months=N (same day N months ago)
       | data-fullmonths=N (the N whole calendar months before this one, e.g. on 3 Dec: 1 -> 01 Nov..30 Nov) */
    function chipRange(b) {
      const now = new Date(), end = new Date(now), start = new Date(now);
      end.setDate(end.getDate() - 1); start.setDate(start.getDate() - 1);          // every range ends yesterday
      if (b.dataset.today) {                  // ALARM tab only: today .. today (the other chips still count up to yesterday)
        end.setDate(end.getDate() + 1); start.setDate(start.getDate() + 1);
      } else if (b.dataset.yesterday) {
        /* yesterday .. yesterday */
      } else if (b.dataset.thismonth) {       // 1st of this month .. yesterday (the running month so far)
        start.setTime(new Date(now.getFullYear(), now.getMonth(), 1).getTime());
        if (start > end) start.setTime(end.getTime());          // on the 1st there is no data yet; the chip is disabled then
      } else if (b.dataset.fullmonths) {      // N whole calendar months before this one: 1st of that month .. last day of last month
        const n = +b.dataset.fullmonths, y = now.getFullYear(), m = now.getMonth();
        start.setTime(new Date(y, m - n, 1).getTime());
        end.setTime(new Date(y, m, 0).getTime());
      } else if (b.dataset.months) {
        start.setMonth(end.getMonth() - +b.dataset.months);
        if (start.getDate() !== end.getDate()) start.setDate(0);     // e.g. 31 Aug - 6 months -> last day of Feb
      } else {
        start.setDate(end.getDate() - (+b.dataset.days - 1));
      }
      return [start, end];
    }
    const applyChip = (b) => setRange(...chipRange(b));
    document.addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (b) applyChip(b);
    });
    return { pick, setRange, applyChip };
  }

  /* ---------- results table ----------
     cfg: numCols {COL: decimals}, textCols [cols that must stay text in Excel], dateCols [sort as dates],
          tagCol, addrCol, csvName() */
  function table(cfg) {
    const t = { cols: [], rows: [], view: [], page: 1, sortCol: null, sortDir: 1 };
    const isNum = (c) => c in cfg.numCols;
    const dateKey = (s) => { const m = /^(\d\d)\/(\d\d)\/(\d{4}) ?(.*)$/.exec(s); return m ? m[3] + m[2] + m[1] + m[4].padStart(2, "0") : s; };

    function sortView() {
      const i = t.sortCol, name = t.cols[i], d = t.sortDir;
      t.view.sort((a, b) => {
        let x = a[i], y = b[i];
        if (isNum(name)) return (+x - +y) * d;
        if ((cfg.dateCols || []).includes(name)) { x = dateKey(String(x)); y = dateKey(String(y)); }
        return String(x).localeCompare(String(y), undefined, { numeric: true }) * d;
      });
    }
    function markSort() {
      $("thead").querySelectorAll("th").forEach((th) => {
        th.querySelector(".arrow").textContent = +th.dataset.i === t.sortCol ? (t.sortDir === 1 ? " ▲" : " ▼") : "";
      });
    }
    function renderHead() {
      $("thead").innerHTML = "<tr>" + t.cols.map((c, i) =>
        `<th data-i="${i}" class="${isNum(c) ? "num" : ""}" title="Sort by ${esc(c)}">${esc(c.replace(/_/g, " "))}<span class="arrow"></span></th>`).join("") + "</tr>";
      $("thead").querySelectorAll("th").forEach((th) => th.addEventListener("click", () => {
        const i = +th.dataset.i;
        t.sortDir = t.sortCol === i ? -t.sortDir : 1;
        t.sortCol = i; t.page = 1;
        sortView(); render(); markSort();
      }));
      markSort();
    }
    function render() {
      const size = +$("page-size").value, pages = Math.max(1, Math.ceil(t.view.length / size));
      t.page = Math.min(t.page, pages);
      const slice = t.view.slice((t.page - 1) * size, t.page * size);
      const iTag = t.cols.indexOf(cfg.tagCol), iAddr = t.cols.indexOf(cfg.addrCol);
      $("tbody").innerHTML = slice.length ? slice.map((r) => "<tr>" + r.map((v, i) => {
        const name = t.cols[i];
        if (i === iTag) return `<td><span class="tag ${v === "INCOMING" ? "in" : ""}">${esc(v)}</span></td>`;
        if (isNum(name)) return `<td class="num">${v === "" ? "" : fmt(v, cfg.numCols[name])}</td>`;
        if (i === iAddr) return `<td class="addr" title="${esc(v)}">${esc(v)}</td>`;
        return `<td>${esc(v)}</td>`;
      }).join("") + "</tr>").join("")
        : `<tr><td colspan="${t.cols.length}"><div class="empty"><b>No records match these filters</b>Change or reset the filters above.</div></td></tr>`;
      if (cfg.totalRow && cfg.totalRow() && t.view.length) {       // TOTAL row at the bottom: sums over every row shown, not just this page
        const firstText = t.cols.findIndex((c) => !isNum(c));
        $("tbody").insertAdjacentHTML("beforeend", "<tr class=\"totalrow\">" + t.cols.map((c, i) =>
          isNum(c) ? `<td class="num">${fmt(t.view.reduce((a, r) => a + (+r[i] || 0), 0), cfg.numCols[c])}</td>` : `<td>${i === Math.max(firstText, 0) ? "Total" : ""}</td>`).join("") + "</tr>");
      }
      $("page-info").textContent = `Page ${t.page} of ${pages}`;
      $("prev").disabled = t.page <= 1;
      $("next").disabled = t.page >= pages;
    }

    t.load = (cols, rows) => { t.cols = cols; t.rows = rows; t.view = rows; t.sortCol = null; t.page = 1; renderHead(); };
    t.col = (name) => t.cols.indexOf(name);
    t.show = (view, resetPage = true) => { t.view = view; if (resetPage) t.page = 1; if (t.sortCol !== null) sortView(); render(); };

    $("prev").addEventListener("click", () => { t.page--; render(); });
    $("next").addEventListener("click", () => { t.page++; render(); });
    $("page-size").addEventListener("change", () => { t.page = 1; render(); });

    /* CSV = a short header block (what was searched, the filters, the 4 cards) + a blank line + the table rows
       exactly as the filters show them. Long digit strings are written as ="..." so Excel keeps them as text. */
    $("download").addEventListener("click", cfg.download ? () => cfg.download("csv") : () => {
      const keep = new Set(cfg.textCols || []);
      const quote = (s) => (/[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
      const cell = (v, name) => {
        const s = String(v ?? "");
        if (keep.has(name) && /^\d{10,}$/.test(s)) return `"=""${s}"""`;
        return quote(s);
      };
      const infoCell = (v) => {
        let s = String(v ?? "");
        if (/^\d{10,}$/.test(s)) return `"=""${s}"""`;      // a single long number stays text in Excel
        if (/^[=+@]/.test(s)) s = "'" + s;                   // never let typed text turn into a formula
        return quote(s);
      };
      const d = new Date(), pad = (n) => String(n).padStart(2, "0");
      const info = cfg.csvInfo ? cfg.csvInfo() : null;
      const head = info ? info.head.concat([["Filters", info.filters || "None"], ["Rows", fmt(t.view.length)]], statCards,
        [["Downloaded", `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`]]) : [];
      const lines = head.map((r) => r.map(infoCell).join(",")).concat(head.length ? [""] : [])
        .concat([t.cols.join(",")], t.view.map((r) => r.map((v, i) => cell(v, t.cols[i])).join(",")));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }));
      a.download = cfg.csvName();
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
    return t;
  }

  /* stat cards: [{label, html, title?}]. The plain-text values are kept for the CSV header block. */
  let statCards = [];
  function stats(items) {
    statCards = items.map((c) => [c.label, String(c.html).replace(/<small>/g, " ").replace(/<[^>]+>/g, "")]);
    $("stats").innerHTML = items.map((c) =>
      `<div class="stat"><div class="k">${esc(c.label)}</div><div class="v"${c.title ? ` title="${esc(c.title)}"` : ""}>${c.html}</div></div>`).join("");
  }

  /* auto-growing textarea with a live "N items" hint */
  function listBox(box, hint, clearBtn, what, idleText, splitter) {
    const items = () => box.value.split(splitter).map((x) => x.trim()).filter(Boolean);
    function update(msg, isErr = false) {
      const n = items().length;
      box.style.height = "auto";
      box.style.height = Math.min(box.scrollHeight + 2, 132) + "px";
      clearBtn.hidden = !n;
      hint.classList.toggle("err", isErr);
      hint.textContent = msg || (n ? `${plural(n, what)} entered` : idleText);
    }
    box.addEventListener("input", () => { box.classList.remove("invalid"); update(); });
    box.addEventListener("keydown", (e) => {            // Enter = search, Shift+Enter = new line
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); box.form.requestSubmit(); }
    });
    clearBtn.addEventListener("click", () => { box.value = ""; update(); box.focus(); });
    return { items, update };
  }

  return { $, iso, today, latest, fmt, esc, plural, showMessage, clearMessage, post, search, dates, table, stats, listBox };
})();