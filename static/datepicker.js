/* Own calendar: looks and works the same in every browser. Format is always DD/MM/YYYY.
   The real value lives in a hidden input as YYYY-MM-DD, with .min / .max set by app.js. */
(() => {
  const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  const pad = (n) => String(n).padStart(2, "0");
  const toISO = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
  const fromISO = (s) => { const [y, m, d] = s.split("-").map(Number); return { y, m: m - 1, d }; };
  const show = (iso) => { const { y, m, d } = fromISO(iso); return `${pad(d)}/${pad(m + 1)}/${y}`; };
  const todayISO = () => { const t = new Date(); return toISO(t.getFullYear(), t.getMonth(), t.getDate()); };
  const yesterdayISO = () => { const t = new Date(); t.setDate(t.getDate() - 1); return toISO(t.getFullYear(), t.getMonth(), t.getDate()); };
  let openPicker = null;

  function create(id) {
    const root = document.getElementById("dp-" + id);
    const view = root.querySelector(".dp-input"), hidden = document.getElementById(id), pop = root.querySelector(".dp-pop");
    let mode = "days", cy, cm;

    const lo = () => hidden.min || "";
    const hi = () => hidden.max || "";
    const allowed = (iso) => (!lo() || iso >= lo()) && (!hi() || iso <= hi());

    function set(iso, fire = true) {
      hidden.value = iso || "";
      view.value = iso ? show(iso) : "";
      view.classList.remove("invalid");
      if (fire) hidden.dispatchEvent(new Event("change"));
    }

    function open() {
      if (openPicker && openPicker !== api) openPicker.close();
      const base = hidden.value ? fromISO(hidden.value) : fromISO(hi() && hi() < yesterdayISO() ? hi() : yesterdayISO());
      cy = base.y; cm = base.m; mode = "days";
      render(); pop.hidden = false; openPicker = api;
    }
    function close() { pop.hidden = true; if (openPicker === api) openPicker = null; }

    function render() {
      const sel = hidden.value, today = todayISO();
      let html = "";
      if (mode === "days") {
        const first = new Date(cy, cm, 1).getDay(), days = new Date(cy, cm + 1, 0).getDate();
        const prevOk = !lo() || toISO(cy, cm, 1) > lo(), nextOk = !hi() || toISO(cy, cm, days) < hi();
        html += `<div class="dp-head"><button type="button" class="dp-nav" data-a="prev" ${prevOk ? "" : "disabled"} aria-label="Previous month">‹</button>
          <button type="button" class="dp-title" data-a="months">${MONTHS[cm]} ${cy}</button>
          <button type="button" class="dp-nav" data-a="next" ${nextOk ? "" : "disabled"} aria-label="Next month">›</button></div>
          <div class="dp-grid dp-dow">${["Su","Mo","Tu","We","Th","Fr","Sa"].map((d) => `<span>${d}</span>`).join("")}</div><div class="dp-grid">`;
        for (let i = 0; i < first; i++) html += "<span></span>";
        for (let d = 1; d <= days; d++) {
          const iso = toISO(cy, cm, d), ok = allowed(iso);
          html += `<button type="button" class="dp-day${iso === sel ? " sel" : ""}${iso === today ? " today" : ""}" data-iso="${iso}" ${ok ? "" : "disabled"}>${d}</button>`;
        }
        html += "</div>";
        html += `<div class="dp-foot"><button type="button" class="textbtn" data-a="clear">Clear</button>
          <button type="button" class="textbtn" data-a="yesterday" ${allowed(yesterdayISO()) ? "" : "disabled"}>Yesterday</button></div>`;
      } else {
        const minY = lo() ? fromISO(lo()).y : 2000, maxY = hi() ? fromISO(hi()).y : new Date().getFullYear();
        html += `<div class="dp-head"><button type="button" class="dp-nav" data-a="py" ${cy <= minY ? "disabled" : ""} aria-label="Previous year">‹</button>
          <button type="button" class="dp-title" data-a="days">${cy}</button>
          <button type="button" class="dp-nav" data-a="ny" ${cy >= maxY ? "disabled" : ""} aria-label="Next year">›</button></div><div class="dp-months">`;
        MONTHS.forEach((n, i) => {
          const ok = allowed(toISO(cy, i, 1)) || allowed(toISO(cy, i, new Date(cy, i + 1, 0).getDate()));
          html += `<button type="button" class="dp-mon${cy === (hidden.value ? fromISO(hidden.value).y : -1) && i === (hidden.value ? fromISO(hidden.value).m : -1) ? " sel" : ""}" data-m="${i}" ${ok ? "" : "disabled"}>${n.slice(0, 3)}</button>`;
        });
        html += "</div>";
      }
      pop.innerHTML = html;
    }

    pop.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b || b.disabled) return;
      const a = b.dataset.a;
      if (b.dataset.iso) { set(b.dataset.iso); close(); view.focus(); return; }
      if (b.dataset.m !== undefined) { cm = +b.dataset.m; mode = "days"; return render(); }
      if (a === "prev") { cm--; if (cm < 0) { cm = 11; cy--; } }
      else if (a === "next") { cm++; if (cm > 11) { cm = 0; cy++; } }
      else if (a === "months") mode = "months";
      else if (a === "days") mode = "days";
      else if (a === "py") cy--;
      else if (a === "ny") cy++;
      else if (a === "yesterday") { set(yesterdayISO()); close(); return; }
      else if (a === "clear") { set(""); close(); return; }
      render();
    });

    root.querySelector(".dp-icon").addEventListener("click", () => (pop.hidden ? open() : close()));
    view.addEventListener("click", () => pop.hidden && open());
    view.addEventListener("focus", () => pop.hidden && open());
    view.addEventListener("keydown", (e) => {
      if (e.key === "Escape") close();
      if (e.key === "Enter") { e.preventDefault(); commit(); }
    });
    view.addEventListener("input", () => {            // auto-insert slashes while typing
      const d = view.value.replace(/\D/g, "").slice(0, 8);
      view.value = d.length > 4 ? `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4)}` : d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
    });
    view.addEventListener("blur", () => setTimeout(commit, 120));
    function commit() {
      const m = /^(\d\d)\/(\d\d)\/(\d{4})$/.exec(view.value);
      if (!m) { view.value = hidden.value ? show(hidden.value) : ""; return; }
      const [, d, mo, y] = m.map(Number), dt = new Date(y, mo - 1, d);
      const iso = toISO(y, mo - 1, d);
      if (dt.getMonth() !== mo - 1 || !allowed(iso)) { view.classList.add("invalid"); view.value = hidden.value ? show(hidden.value) : ""; return; }
      if (iso !== hidden.value) set(iso);
      close();
    }

    const api = { set, close };
    return api;
  }

  document.addEventListener("mousedown", (e) => { if (openPicker && !e.target.closest(".dp")) openPicker.close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && openPicker) openPicker.close(); });
  window.createDatePicker = create;
})();