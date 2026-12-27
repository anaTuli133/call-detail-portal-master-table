/* Admin tab: add, change or delete a customer care / point (the CRM VISIT dropdown). */
(() => {
  const { $, esc, post, showMessage } = P;
  let points = window.POINTS, editing = null, before = {};
  const KEYS = ["name", "district", "upazila", "address"];
  const LABELS = { name: "Name", district: "District", upazila: "Upazila / area", address: "Address" };
  const tidy = (v) => v.split(/\s+/).filter(Boolean).join(" ");
  const changes = () => KEYS.filter((k) => tidy($(`p_${k}`).value) !== tidy(before[k]));

  function draw() {
    const q = $("p_q").value.trim().toLowerCase(), div = $("p_division").value;
    const rows = points.filter((p) => (!div || p.division === div) && `${p.name} ${p.district} ${p.upazila} ${p.address}`.toLowerCase().includes(q));
    $("p-count").textContent = `${rows.length} of ${points.length}`;
    $("p-table").innerHTML = `<thead><tr><th>Name</th><th>District</th><th>Upazila / area</th><th>Address</th><th></th></tr></thead><tbody>` +
      (rows.map((p) => `<tr data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td>${esc(p.district)}</td><td>${esc(p.upazila)}</td><td class="addr">${esc(p.address)}</td>` +
        `<td class="act"><button type="button" class="btn small ghost" data-edit>Edit</button> <button type="button" class="btn small danger" data-del>Delete</button></td></tr>`).join("") ||
        `<tr><td colspan="5">Nothing found.</td></tr>`) + "</tbody>";
  }
  function edit(p) {
    editing = p ? p.id : null;
    $("p-title").textContent = p ? "Change care / point" : "Add care / point";
    KEYS.forEach((k) => ($(`p_${k}`).value = p ? p[k] : ""));
    KEYS.forEach((k) => (before[k] = $(`p_${k}`).value));
    $("p-msg").hidden = true; $("p-dlg").showModal();
  }
  $("p_q").addEventListener("input", draw);
  $("p_division").addEventListener("change", draw);
  $("p-add").addEventListener("click", () => edit(null));
  /* Save, Close or Esc after typing: show old and new, then ask */
  function confirmChanges(list) {
    $("p-diff").innerHTML = list.map((k) => `<dt>${LABELS[k]}</dt>` +
      (before[k] ? `<dd class="old">Before: ${esc(before[k])}</dd>` : `<dd class="old">Before: (empty)</dd>`) +
      `<dd class="new">Now: ${esc($(`p_${k}`).value) || "(empty)"}</dd>`).join("");
    $("p-msg").hidden = true; $("p-ask").showModal();
  }
  function close() {
    const list = changes();
    if (list.length) confirmChanges(list); else $("p-dlg").close();
  }
  $("p-close").addEventListener("click", close);
  $("p-dlg").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } });
  $("p-back").addEventListener("click", () => $("p-ask").close());
  $("p-no").addEventListener("click", () => { $("p-ask").close(); $("p-dlg").close(); });
  $("p-yes").addEventListener("click", () => { $("p-ask").close(); save(); });
  $("p-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const list = changes();
    if (list.length) confirmChanges(list);
    else if (editing) $("p-dlg").close();          // nothing to save
    else save();                                   // empty "Add": the server says what is missing
  });
  $("p-ok").addEventListener("click", () => $("p-done").close());
  async function save() {
    const body = Object.fromEntries(KEYS.map((k) => [k, $(`p_${k}`).value]));
    const r = editing ? await post(`/api/crm/points/${editing}`, body, "PUT") : await post("/api/crm/points", body);
    if (!r.ok) { $("p-msg").textContent = r.data.error || "Couldn't save."; $("p-msg").hidden = false; return; }
    points = r.data.points; $("p-dlg").close(); draw(); $("p-done").showModal();
  }
  $("p-table").addEventListener("click", async (e) => {
    const b = e.target.closest("button"), tr = e.target.closest("tr[data-id]"); if (!b || !tr) return;
    const p = points.find((x) => String(x.id) === tr.dataset.id);
    if (b.hasAttribute("data-edit")) return edit(p);
    if (!confirm(`Delete "${p.name}" from the list? Saved visits are not changed.`)) return;
    const r = await post(`/api/crm/points/${p.id}`, undefined, "DELETE");
    if (!r.ok) return showMessage(r.data.error || "Couldn't delete it.");
    points = r.data.points; draw(); showMessage("Deleted.", "ok");
  });
  draw();
})();
