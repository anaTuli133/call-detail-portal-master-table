/* Active Subs tab: one number, fetched on demand (the query is heavy). */
(() => {
  const { $, fmt, showMessage, clearMessage, search } = P;
  let loaded = false;
  async function check() {
    clearMessage();
    const r = await search("/api/active/count", { fresh: loaded }, $("active-btn"));
    if (!r) return;
    if (!r.ok) return showMessage(r.data.error || "Couldn't get the count.");
    loaded = true;
    $("active-count").textContent = fmt(r.data.count);
    $("active-asof").textContent = `As of ${r.data.as_of}`;
    $("active-btn").textContent = "Refresh";
  }
  $("active-btn").addEventListener("click", check);
})();
