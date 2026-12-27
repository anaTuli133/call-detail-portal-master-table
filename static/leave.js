/* LEAVE tab: count days, submit, cancel. */
(() => {
  const { showMessage, clearMessage, post } = P;
  const form = document.getElementById("leave-form"), f = form.elements;
  const from = createDatePicker("d_from"), to = createDatePicker("d_to");
  const count = () => {
    if (!f.d_from.value) return;
    if (!f.d_to.value || f.d_to.value < f.d_from.value) to.set(f.d_from.value, false);
    let n = 0;
    for (let d = new Date(f.d_from.value), end = new Date(f.d_to.value); d <= end && n < 366; d.setUTCDate(d.getUTCDate() + 1))
      if (d.getUTCDay() !== 5 && d.getUTCDay() !== 6) n++;
    f.days.value = n;
  };
  const other = () => {
    const on = f.special.value === "Others";
    document.getElementById("other-box").hidden = !on;
    if (!on) f.special_note.value = "";
  };
  f.special.addEventListener("change", other);
  other();      // the browser may restore the old choice after Back
  f.d_from.addEventListener("change", count);
  f.d_to.addEventListener("change", count);
  form.addEventListener("change", () => { f.station_days.disabled = f.station.value !== "Yes"; if (f.station_days.disabled) f.station_days.value = ""; });

  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clearMessage();
    form.querySelectorAll(".miss").forEach((x) => x.classList.remove("miss"));
    const need = [[f.days.value, f.days, "Number of Days Leave Seeking"], [f.d_from.value, document.getElementById("d_from_view"), "Leave Required: from"],
                  [f.d_to.value, document.getElementById("d_to_view"), "Leave Required: to"]].filter((x) => !x[0]);
    if (need.length) {
      need.forEach((x) => x[1].classList.add("miss"));
      showMessage(`Please fill in: ${need.map((x) => x[2]).join(", ")}.`);
      return need[0][1].focus();
    }
    const btn = form.querySelector("button"); btn.disabled = true;
    const r = await post("/api/leave", Object.fromEntries(new FormData(form)));
    if (!r.ok) { btn.disabled = false; showMessage(r.data.error || "Couldn't submit."); return scrollTo(0, 0); }
    location.href = `/leave?done=${r.data.id}`;
  });

  const box = document.getElementById("edit-box");     // admin only
  if (box) {
    const ef = document.getElementById("edit-form"), e_ = ef.elements, msg = document.getElementById("edit-msg");
    let id = null;
    document.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
      const d = JSON.parse(b.dataset.edit), other = /^Others(?: \((.*)\))?$/.exec(d.special);
      id = d.id; msg.hidden = true;
      document.getElementById("edit-name").textContent = d.name;
      ["kind", "details", "d_from", "d_to", "days", "status"].forEach((k) => (e_[k].value = d[k]));
      e_.special.value = other ? "Others" : d.special;
      e_.special_note.value = (other && other[1]) || "";
      box.showModal();
    }));
    document.getElementById("edit-close").addEventListener("click", () => box.close());
    ef.addEventListener("submit", async (e) => {
      e.preventDefault();
      const r = await post(`/api/leave/${id}`, Object.fromEntries(new FormData(ef)), "PUT");
      if (!r.ok) { msg.textContent = r.data.error || "Couldn't save."; msg.hidden = false; return; }
      location.reload();
    });
  }

  document.querySelectorAll("[data-quota]").forEach((i) => i.addEventListener("change", async () => {   // admin: yearly leave
    if (!confirm(`Set total leave of ${i.dataset.name} to ${i.value}?`)) return (i.value = i.defaultValue);
    const r = await post(`/api/admin/profile/${i.dataset.quota}`, { field: "quota", value: i.value }, "PUT");
    if (!r.ok) { i.value = i.defaultValue; showMessage(r.data.error || "Couldn't save."); return scrollTo(0, 0); }
    location.reload();
  }));

  document.querySelectorAll("[data-cancel]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Cancel this leave? The days go back to the balance.")) return;
    const r = await post(`/api/leave/${b.dataset.cancel}/cancel`, {});
    if (!r.ok) return showMessage(r.data.error || "Couldn't cancel.");
    location.reload();
  }));
})();
