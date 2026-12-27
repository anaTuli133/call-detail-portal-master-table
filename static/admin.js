/* Admin page: admin account, designation and department lists, users. */
(() => {
  const { $, esc, post, showMessage, clearMessage } = P;
  const tabs = [...document.querySelectorAll("th[data-tab]")].map((h) => h.dataset.tab);
  let d = {}, editing = null, listKind = "";
  const pretty = (n) => `0${n.slice(3)}`;
  const lists = () => ({ designation: d.desigs, department: d.depts });

  /* one small dialog for every question. Resolves to true / the typed text, or null for "No". */
  function ask(title, text, { input, value = "", yes = "Confirm", no = "No" } = {}) {
    return new Promise((done) => {
      const box = $("ask"), field = $("ask-input");
      $("ask-title").textContent = title; $("ask-text").textContent = text;
      field.hidden = !input; field.value = value; $("ask-yes").textContent = yes; $("ask-no").hidden = no === null; $("ask-no").textContent = no || "";
      const end = (v) => { box.close(); done(v); };
      $("ask-yes").onclick = () => end(input ? field.value.trim() : true);
      $("ask-no").onclick = () => end(null);
      box.oncancel = () => done(null);
      field.onkeydown = (e) => { if (e.key === "Enter") end(field.value.trim()); };
      box.showModal(); if (input) field.focus();
    });
  }
  const saved = () => ask("Saved!", "Your change has been saved.", { yes: "OK", no: null });
  async function send(url, body, method) {
    clearMessage();
    const r = await post(url, body, method);
    if (!r.ok) { await ask("Not saved", r.data.error || "Couldn't save.", { yes: "OK", no: null }); return false; }
    return true;
  }

  async function load() {
    const res = await fetch("/api/admin/users");
    if (!res.ok) return (location.href = res.status === 401 ? "/login" : "/");
    d = await res.json();
    render();
  }
  const options = (list, cur) => `<option value="">Choose</option>` + list.map((v) => `<option${v === cur ? " selected" : ""}>${esc(v)}</option>`).join("");

  function row(n, u) {
    const p = d.profiles[n] || {}, main = !u, name = main ? p.name || "" : u.name, edit = !main && editing === n;
    const own = !main && n === d.admin;      // the admin listed again as a user
    const twin = d.users.find((x) => x.number === d.admin), paired = main && !!twin;   // admin row is then fixed text
    const opening = p.opening_year === new Date().getFullYear() ? p.opening : 0;
    const who = edit ? `<input type="text" data-f="name" value="${esc(u.name)}" placeholder="Name"><br><input type="text" data-f="number" value="${esc(pretty(n))}"${own ? " readonly" : ""}>`
      : paired ? `<span class="tag admin" style="margin:0">ADMIN</span><br><b>${esc(twin.name || name || "No name")}</b><div class="sub">${pretty(n)}</div>`
      : main ? `<span class="tag admin" style="margin:0">ADMIN</span><br><input type="text" data-p="name" value="${esc(name)}" placeholder="Admin name"><div class="sub">${pretty(n)}</div>`
        : `<b>${esc(name || "No name")}</b><div class="sub">${pretty(n)}</div>`;
    const sign = main ? "Username and password" : own ? "SMS OTP only"
      : edit ? `<select data-f="auth"><option value="otp">SMS OTP only</option><option value="password"${u.auth === "password" ? " selected" : ""}>SMS OTP or password</option></select><br><input type="text" data-f="pw" placeholder="${u.auth === "password" ? "New password (blank = keep)" : "Set a password"}">`
        : u.auth === "password" ? `SMS OTP or password<br><button type="button" class="linkbtn" data-show="${n}">Show password</button>` : "SMS OTP only";
    const act = main ? "" : edit ? `<button type="button" class="btn small" data-save>Save</button> <button type="button" class="btn small ghost" data-cancel>Cancel</button>`
      : `<button type="button" class="btn small ghost" data-edit>Edit</button> <button type="button" class="btn small danger" data-remove>Remove</button>`;
    const plain = (v) => `<td class="c-emp plain">${esc(v ?? "")}</td>`;
    return `<tr data-n="${n}"><td>${who}</td>
      ${paired ? plain(p.designation) + plain(p.department) + plain(opening) : `
      <td class="c-emp"><select data-p="designation">${options(d.desigs, p.designation)}</select></td>
      <td class="c-emp"><select data-p="department">${options(d.depts, p.department)}</select></td>
      <td class="c-emp"><input type="number" data-p="opening" min="0" max="${p.quota ?? 20}" value="${opening}" style="width:80px"></td>
      
      `}
      <td class="c-emp">${sign}</td><td class="c-emp actions">${act}</td>
      ${tabs.map((t) => `<td class="c-tab mid"><input type="checkbox" data-tab="${t}" ${main || u.tabs.includes(t) ? "checked" : ""} ${main ? "disabled" : ""}></td>`).join("")}</tr>`;
  }

  function render() {
    $("admin-now").textContent = pretty(d.admin);
    $("admin-pw").textContent = "••••"; $("pw-show").textContent = "Show";
    for (const [kind, list] of Object.entries(lists())) $(`chips-${kind}`).innerHTML = list.map((v) => kind === "department"
      ? `<span${d.addresses[v] && d.addresses[v] !== d.default_address ? ` class="custom" title="${esc(d.addresses[v])}"` : ""}>${esc(v)}</span>` : `<span>${esc(v)}</span>`).join("");
    $("addr-note").innerHTML = `Address on the leave form: <b>${esc(d.default_address)}</b>` + d.depts.filter((v) => d.addresses[v] && d.addresses[v] !== d.default_address)
      .map((v) => `<br>${esc(v)}: <b>${esc(d.addresses[v])}</b>`).join("");
    $("a-designation").innerHTML = options(d.desigs); $("a-department").innerHTML = options(d.depts);
    $("a-body").innerHTML = row(d.admin) + [...d.users].sort((x, y) => (y.number === d.admin) - (x.number === d.admin)).map((u) => row(u.number, u)).join("");
    $("approver-pick").checked = d.approver_pick;
    if ($("list-dlg").open) drawList();
  }

  /* ---------- designation / department editor ---------- */
  function drawList() {
    const dept = listKind === "department";
    $("list-items").innerHTML = lists()[listKind].map((v) => `<div class="item${dept ? " withaddr" : ""}"><input type="text" maxlength="60" data-old="${esc(v)}" value="${esc(v)}" aria-label="Name">${dept ? `<input type="text" maxlength="160" data-addr="${esc(v)}" value="${esc(d.addresses[v] || "")}" aria-label="Address of ${esc(v)}" placeholder="Address on the leave form">` : ""}<button type="button" class="btn small danger" data-del="${esc(v)}">Delete</button></div>`).join("");
  }
  async function change(old, name, title, text) {
    $("list-dlg").close();                       // so the question is on top
    let ok = false;
    if (await ask(title, text)) ok = await send("/api/admin/lists", { kind: listKind, old, new: name });
    if (ok) { await load(); await saved(); }
    drawList(); $("list-dlg").showModal();
    return ok;
  }
  document.querySelectorAll("[data-edit-list]").forEach((b) => b.addEventListener("click", () => {
    listKind = b.dataset.editList; $("list-title").textContent = `Edit ${listKind}`; $("list-new").value = ""; drawList(); $("list-dlg").showModal();
  }));
  $("list-close").addEventListener("click", () => $("list-dlg").close());
  $("list-items").addEventListener("change", async (e) => {
    const dep = e.target.dataset.addr;
    if (dep !== undefined) {                                  // address of one department
      $("list-dlg").close();
      let ok = false;
      if (await ask("Change the address?", `Do you want to save this address for ${dep}? Leave forms made from now on will show it. Empty = the default address.`))
        ok = await send("/api/admin/address", { department: dep, address: e.target.value }, "PUT");
      if (ok) { await load(); await saved(); }
      drawList(); $("list-dlg").showModal();
      return;
    }
    const old = e.target.dataset.old, name = e.target.value.trim();
    if (!name || name === old) return (e.target.value = old);
    change(old, name, "Change the name?", `Do you want to keep "${name}" instead of "${old}"?`);
  });
  $("list-items").addEventListener("click", (e) => {
    const old = e.target.dataset.del;
    if (old) change(old, "", "Delete?", `Do you want to delete "${old}"?`);
  });
  $("list-add").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("list-new").value.trim();
    if (name && (await change("", name, `Add ${listKind}?`, `Do you want to add "${name}"?`))) $("list-new").value = "";
  });

  /* ---------- users ---------- */
  document.querySelectorAll("[data-view]").forEach((b) => b.tagName === "BUTTON" && b.addEventListener("click", () => {
    $("people").dataset.view = b.dataset.view;
    document.querySelectorAll(".views button").forEach((x) => x.classList.toggle("on", x === b));
  }));
  $("a-body").addEventListener("change", async (e) => {
    const t = e.target, n = t.closest("tr").dataset.n;
    const who = (d.users.find((x) => x.number === n) || {}).name || (d.profiles[n] || {}).name || pretty(n);
    if (t.dataset.p) {
      const label = { designation: "designation", department: "department", opening: "opening leave taken", name: "name" }[t.dataset.p];
      if (!(await ask("Save the change?", `Do you want to change the ${label} of ${who} to "${t.value || "none"}"?`))) return load();
      if (await send(`/api/admin/profile/${n}`, { field: t.dataset.p, value: t.value }, "PUT")) showMessage("Saved!", "ok");
      return load();
    }
    if (t.dataset.tab) {
      const chosen = [...t.closest("tr").querySelectorAll("input[data-tab]:checked")].map((c) => c.dataset.tab);
      const word = t.checked ? "give" : "take away";
      if (!(await ask("Save the change?", `Do you want to ${word} ${t.dataset.tab.toUpperCase()} access ${t.checked ? "to" : "from"} ${who}?`))) return load();
      if (await send(`/api/admin/users/${n}`, { tabs: chosen }, "PUT")) showMessage("Saved!", "ok");
      return load();
    }
  });
  $("a-body").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const tr = b.closest("tr"), n = tr.dataset.n, u = d.users.find((x) => x.number === n);
    if (b.hasAttribute("data-edit")) { editing = n; return render(); }
    if (b.hasAttribute("data-cancel")) { editing = null; return render(); }
    if (b.dataset.show) {
      if (b.dataset.open) { delete b.dataset.open; return (b.textContent = "Show password"); }
      let r = {};
      try { r = await (await fetch(`/api/admin/password/${n}`)).json(); } catch (_) { r = { error: "Couldn't load it. Try again." }; }
      if (!r.password) return ask("Password not readable", r.error || "This password was saved before it could be shown. Click Edit, type the password again and Save, then it can be shown.", { yes: "OK", no: null });
      b.dataset.open = "1"; return (b.textContent = `${r.password}  (hide)`);
    }
    if (b.hasAttribute("data-remove")) {
      if (await ask("Remove user?", `${u.name || pretty(n)} will no longer be able to sign in.`) && await send(`/api/admin/users/${n}`, undefined, "DELETE")) await load();
      return;
    }
    const f = (k) => tr.querySelector(`[data-f="${k}"]`).value.trim();
    const own = n === d.admin, auth = own ? u.auth : f("auth"), password = own ? "" : f("pw"), name = f("name"), number = f("number");
    if (!(await ask("Save changes?", `Do you want to save the changes for ${name || number}?`))) return;
    if ((auth !== u.auth || password) && !(await send(`/api/admin/auth/${n}`, { auth, password }, "PUT"))) return;
    if (!(await send(`/api/admin/users/${n}`, { name, new_number: number }, "PUT"))) return;
    if (own && name) await send(`/api/admin/profile/${n}`, { field: "name", value: name }, "PUT");     // one name for the one person
    editing = null; await load(); await saved();
  });
  $("a-auth").addEventListener("change", () => ($("a-pass-wrap").hidden = $("a-auth").value !== "password"));
  $("add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const number = $("a-number").value.trim(), name = $("a-name").value.trim();
    const chosen = [...document.querySelectorAll("#a-tabs input:checked")].map((c) => c.value);
    const extra = { designation: $("a-designation").value, department: $("a-department").value };
    if (!(await ask("Add user?", `Do you want to add ${name || number}?`))) return;
    if (!(await send("/api/admin/users", { number, name, tabs: chosen, auth: $("a-auth").value, password: $("a-pass").value.trim() }))) return;
    const own = number.replace(/\D/g, "").slice(-10) === d.admin.slice(-10);      // keep the admin's profile
    for (const [field, value] of Object.entries(extra)) if (value && !own) await send(`/api/admin/profile/${number}`, { field, value }, "PUT");
    e.target.reset(); $("a-pass-wrap").hidden = true; await load(); await saved();
  });

  $("approver-pick").addEventListener("change", async (e) => {
    if (await send("/api/admin/approver", { on: e.target.checked }, "PUT")) showMessage("Saved!", "ok");
    load();
  });

  /* ---------- admin account ---------- */
  $("pw-show").addEventListener("click", async () => {
    if ($("pw-show").textContent === "Hide") { $("admin-pw").textContent = "••••"; return ($("pw-show").textContent = "Show"); }
    let r = {};
    try { r = await (await fetch(`/api/admin/password/${d.admin}`)).json(); } catch (_) { r = { error: "Couldn't load it." }; }
    if (!r.password) return ask("Password not readable", r.error || "Use Change password once, then it can be shown.", { yes: "OK", no: null });
    $("admin-pw").textContent = r.password; $("pw-show").textContent = "Hide";
  });
  $("pw-change").addEventListener("click", async () => {
    const password = await ask("Change password", "Type the new admin password (at least 4 characters).", { input: true, yes: "Next", no: "Cancel" });
    if (!password || !(await ask("Keep this password?", `Do you want "${password}" as the new admin password?`))) return;
    if (await send(`/api/admin/auth/${d.admin}`, { auth: "password", password }, "PUT")) { await load(); await saved(); }
  });
  $("admin-change").addEventListener("click", async () => {
    const number = await ask("Change admin number", "A code will be sent to the new number. You will then be a normal user.", { input: true, yes: "Send code", no: "Cancel" });
    if (!number || !(await send("/api/admin/transfer/request", { number }))) return;
    const code = await ask("Enter the code", `Type the code sent to ${number}.`, { input: true, yes: "Confirm", no: "Cancel" });
    if (code && (await send("/api/admin/transfer/confirm", { code }))) location.href = "/";
  });

  load();
})();
