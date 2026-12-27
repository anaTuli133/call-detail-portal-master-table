/* Sign in. User: number, then SMS OTP or password. Admin: username + password, SMS code if forgotten. */
(() => {
  const $ = (id) => document.getElementById(id);
  const boxes = [...document.querySelectorAll("#otp-boxes input")];
  const who = document.body.dataset.who;      // from the address: /login/user or /login/admin
  let sent = null, timer = null;      // sent: what to verify the code against
  const msg = (t) => { $("msg").textContent = t || ""; $("msg").hidden = !t; };

  async function post(url, body) {
    msg("");
    const all = [...document.querySelectorAll(".login-card .btn")];
    all.forEach((b) => (b.disabled = true));
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json();
      if (!r.ok) msg(d.error);
      return r.ok ? d : null;
    } catch { msg("Couldn't reach the server. Check your network and try again."); return null; }
    finally { all.forEach((b) => (b.disabled = false)); }
  }
  function show(id) {
    ["user-form", "admin-form", "code-form"].forEach((f) => ($(f).hidden = f !== id));
  }
  function choose() {
    $("choose").hidden = false; $("user-pw").hidden = true; $("password").value = ""; $("password").type = "password";
    document.querySelector('[data-show="password"]').checked = false;
  }
  document.querySelectorAll("[data-show]").forEach((c) => c.addEventListener("change", () => {
    $(c.dataset.show).type = c.checked ? "text" : "password";
  }));
  const done = (d) => { if (d) location.href = d.admin ? "/admin" : "/"; };

  async function sendCode(body) {
    const d = await post("/auth/request", body);
    if (!d) return;
    sent = body.admin ? { admin: true } : { number: d.number };
    sent.request = body;
    $("sent-to").textContent = d.masked; boxes.forEach((b) => (b.value = ""));
    show("code-form"); boxes[0].focus();
    let s = d.resend; clearInterval(timer);
    const tick = () => {
      $("resend").disabled = s > 0; $("resend").textContent = s > 0 ? `Resend code in ${s--}s` : "Resend code";
      if (s <= 0 && !$("resend").disabled) clearInterval(timer);
    };
    tick(); timer = setInterval(tick, 1000);
  }
  const number = () => $("number").value.trim();
  $("by-otp").addEventListener("click", () => (number() ? sendCode({ number: number(), method: "otp" }) : msg("Enter your mobile number.")));
  $("by-pw").addEventListener("click", async () => {
    if (!number()) return msg("Enter your mobile number.");
    if (!(await post("/auth/request", { number: number(), method: "password" }))) return;
    $("choose").hidden = true; $("user-pw").hidden = false; $("password").focus();
  });
  $("pw-back").addEventListener("click", () => { msg(""); choose(); });
  $("number").addEventListener("input", () => { if (!$("user-pw").hidden) choose(); });
  $("user-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if ($("user-pw").hidden) return $("by-otp").click();
    if (!$("password").value) return msg("Enter your password.");
    done(await post("/auth/verify", { number: number(), password: $("password").value }));
  });
  $("admin-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!$("a-user").value.trim() || !$("a-pw").value) return msg("Enter the username and password.");
    done(await post("/auth/verify", { admin: true, username: $("a-user").value.trim(), password: $("a-pw").value }));
  });
  $("forgot").addEventListener("click", () => sendCode({ admin: true }));
  $("resend").addEventListener("click", () => sendCode(sent.request));
  $("code-back").addEventListener("click", () => { clearInterval(timer); msg(""); show(`${who}-form`); });

  boxes.forEach((b, i) => {
    b.addEventListener("input", () => {
      b.value = b.value.replace(/\D/g, "").slice(-1);
      if (b.value && i < boxes.length - 1) boxes[i + 1].focus();
      if (boxes.every((x) => x.value)) $("code-form").requestSubmit();
    });
    b.addEventListener("keydown", (e) => { if (e.key === "Backspace" && !b.value && i > 0) boxes[i - 1].focus(); });
    b.addEventListener("paste", (e) => {
      const t = (e.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, boxes.length);
      if (!t) return;
      e.preventDefault();
      [...t].forEach((c, k) => (boxes[k].value = c));
      if (t.length === boxes.length) $("code-form").requestSubmit();
    });
  });
  $("code-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = boxes.map((b) => b.value).join("");
    if (code.length < boxes.length) return msg(`Enter all ${boxes.length} digits.`);
    const d = await post("/auth/verify", { admin: sent.admin, number: sent.number, code });
    if (d) return done(d);
    boxes.forEach((b) => (b.value = "")); boxes[0].focus();
  });
})();
