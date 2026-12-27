/* CRM VISIT: district list, floor, and the customer care / point dropdown (pick from the list only). */
window.CRMPoints = (() => {
  const { $, esc } = P;
  const points = CRM.points;
  let shown = [], active = -1, picked = "";          // picked = the name chosen from the list
  const districtsOf = (v) => (v ? CRM.districts[v] || [] : Object.values(CRM.districts).flat()).slice().sort();
  const divisionOf = (d) => Object.keys(CRM.districts).find((v) => CRM.districts[v].includes(d)) || "";

  /* ---------- district and floor ---------- */
  function fillDistricts(current = "") {
    const list = districtsOf($("division").value);
    if (current && !list.includes(current)) list.unshift(current);       // older visits with a typed district
    $("district").innerHTML = `<option value="">All districts</option>` + list.map((d) => `<option>${esc(d)}</option>`).join("");
    $("district").value = current;
  }
  const otherFloor = () => { $("floor_other").hidden = $("floor").value !== "Others"; };
  function set(o) {                              // after the form is filled or cleared
    fillDistricts(o.district || "");
    const floor = o.floor || "", known = [...$("floor").options].some((x) => x.value === floor && floor !== "Others");
    $("floor").value = known ? floor : "Others";
    $("floor_other").value = known ? "" : floor;
    otherFloor(); picked = o.point_name || ""; close();
  }
  const drop = () => { picked = ""; input.value = ""; };                     // the area changed: choose again
  $("division").addEventListener("change", () => { drop(); fillDistricts(districtsOf($("division").value).includes($("district").value) ? $("district").value : ""); });
  $("district").addEventListener("change", drop);
  $("district").addEventListener("change", () => { const v = divisionOf($("district").value); if (v) $("division").value = v; });
  $("floor").addEventListener("change", () => { $("floor_other").value = ""; otherFloor(); if (!$("floor_other").hidden) $("floor_other").focus(); });

  /* ---------- point dropdown ---------- */
  const input = $("point_name"), pop = $("point-pop"), list = $("point-list");
  function draw(search) {
    const all = $("point-all").checked, div = all ? "" : $("division").value, dist = all ? "" : $("district").value;
    const q = search ? input.value.trim().toLowerCase() : "";
    shown = points.filter((p) => (!div || p.division === div) && (!dist || p.district === dist) &&
      (!q || `${p.name} ${p.district} ${p.upazila} ${p.address}`.toLowerCase().includes(q)));
    active = -1;
    $("point-count").textContent = `${shown.length} in ${dist || (div ? div + " division" : "all divisions")}`;
    let last = "";
    list.innerHTML = shown.map((p, i) => {
      const group = p.district === last ? "" : `<div class="combo-group">${esc((last = p.district))}</div>`;
      return `${group}<div class="combo-item" role="option" id="point-${i}" data-i="${i}"><b>${esc(p.name)}</b><small>${esc(p.address)}</small></div>`;
    }).join("") || `<div class="combo-none">Not found. Tick “Show all”, or ask the admin to add it.</div>`;
  }
  function open(search) {
    draw(search); pop.hidden = false; input.setAttribute("aria-expanded", "true");
    pop.style.left = "0"; pop.style.right = "auto";                 // open leftwards when it would leave the screen
    if (pop.getBoundingClientRect().right > document.documentElement.clientWidth) { pop.style.left = "auto"; pop.style.right = "0"; }
  }
  function close() {
    pop.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    input.value = picked;                                           // typing only searches
  }
  function choose(p) {
    picked = input.value = p.name; input.classList.remove("miss");
    $("division").value = p.division; fillDistricts(p.district);
    $("upazila").value = p.upazila; $("address").value = p.address;
    close();
  }
  input.addEventListener("focus", () => open(false));
  input.addEventListener("click", () => pop.hidden && open(false));
  input.addEventListener("input", () => open(true));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape" || e.key === "Tab") return close();
    if (e.key === "Enter" && !pop.hidden) { e.preventDefault(); return active >= 0 ? choose(shown[active]) : close(); }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    if (pop.hidden) open(false);
    if (!shown.length) return;
    active = (active + (e.key === "ArrowDown" ? 1 : active < 0 ? 0 : -1) + shown.length) % shown.length;
    list.querySelectorAll(".combo-item").forEach((x) => x.classList.toggle("on", Number(x.dataset.i) === active));
    input.setAttribute("aria-activedescendant", `point-${active}`);
    $(`point-${active}`).scrollIntoView({ block: "nearest" });
  });
  list.addEventListener("click", (e) => { const x = e.target.closest(".combo-item"); if (x) choose(shown[x.dataset.i]); });
  $("point-all").addEventListener("change", () => draw(false));
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest(".combo")) close(); });

  return { set };
})();
