// Connects the planner to Google Firebase (free Spark plan): sign in, load, save, and sync between phone and computer.
// It uses Firebase's official web addresses directly, so no extra library is needed.
(() => {
  const C = window.PLANNER_CONFIG, $ = (i) => document.getElementById(i), KEY = "planner-auth";
  const AUTH = C.AUTH_URL || "https://identitytoolkit.googleapis.com", TOKEN = C.TOKEN_URL || "https://securetoken.googleapis.com";
  const ROOT = `projects/${C.FIREBASE_PROJECT_ID}/databases/(default)/documents`, DB = "https://firestore.googleapis.com/v1/" + ROOT;
  let me = null, signedIn, refreshing = null; const user = new Promise((r) => (signedIn = r));
  try { me = JSON.parse(localStorage.getItem(KEY)); } catch {}
  const keep = (id, idToken, refresh, seconds) => { me = { id, idToken, refresh, until: Date.now() + (seconds - 300) * 1000 }; try { localStorage.setItem(KEY, JSON.stringify(me)); } catch {} };
  const show = (on) => { $("login").hidden = !on; document.body.classList.toggle("locked", on); };
  const send = async (url, body, headers = {}) => {
    const form = body instanceof URLSearchParams;
    const r = await fetch(url, { method: "POST", headers: form ? headers : { "Content-Type": "application/json", ...headers }, body: form ? body : JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { const e = (Array.isArray(j) ? j[0] : j) || {}; throw Object.assign(new Error((e.error && e.error.message) || "Error " + r.status), { status: r.status }); }
    return j;
  };
  const token = async () => {
    if (!me) throw new Error("signed out");
    if (Date.now() < me.until) return me.idToken;
    refreshing = refreshing || send(`${TOKEN}/v1/token?key=${C.FIREBASE_API_KEY}`, new URLSearchParams({ grant_type: "refresh_token", refresh_token: me.refresh }))
      .then((j) => keep(j.user_id, j.id_token, j.refresh_token, +j.expires_in))
      .catch((e) => { if (/TOKEN_EXPIRED|USER_DISABLED|USER_NOT_FOUND|INVALID_REFRESH_TOKEN/.test(e.message)) { me = null; localStorage.removeItem(KEY); show(true); } throw e; })
      .finally(() => (refreshing = null));
    await refreshing; return me.idToken;
  };
  const db = async (path, body) => {
    const go = async () => send(DB + path, body, { Authorization: "Bearer " + (await token()) });
    try { return await go(); } catch (e) { if (e.status !== 401 || !me) throw e; me.until = 0; return go(); }
  };
  if (me && me.id) { show(false); signedIn(me.id); } else show(true);
  const ready = C.FIREBASE_PROJECT_ID && C.FIREBASE_API_KEY;
  if (!ready) $("loginMsg").textContent = "The database is not connected yet. Do step 1 in the setup guide.";
  $("loginForm").onsubmit = async (e) => {
    e.preventDefault(); if (!ready) return; $("loginMsg").textContent = "Signing in...";
    try {
      const j = await send(`${AUTH}/v1/accounts:signInWithPassword?key=${C.FIREBASE_API_KEY}`, { email: $("email").value.trim(), password: $("password").value, returnSecureToken: true });
      const before = await Promise.race([user, null]);
      keep(j.localId, j.idToken, j.refreshToken, +j.expiresIn);
      if (before && before !== me.id) { localStorage.removeItem("planner2027"); localStorage.removeItem("planner2027pics"); location.reload(); return; }
      $("password").value = ""; $("loginMsg").textContent = ""; show(false); signedIn(me.id); dispatchEvent(new Event("planner-again"));
    } catch (x) {
      $("loginMsg").textContent = /INVALID_LOGIN_CREDENTIALS|INVALID_PASSWORD|EMAIL_NOT_FOUND|INVALID_EMAIL/.test(x.message) ? "The email or password is not correct."
        : /TOO_MANY_ATTEMPTS/.test(x.message) ? "Too many tries. Wait a few minutes and try again."
        : x.status ? "Could not sign in: " + x.message : "No internet. Try again when you are online.";
    }
  };
  // Every entry is one small document: users/<my id>/docs/<name>. The content is saved as one JSON text.
  const col = () => ({
    doc: (id) => ({ set: async (body) => {
      const name = `${ROOT}/users/${await user}/docs/${id}`;
      await db(":commit", { writes: [{ update: { name, fields: { data: { stringValue: JSON.stringify(body) } } }, updateTransforms: [{ fieldPath: "updated_at", setToServerValue: "REQUEST_TIME" }] }] });
    } }),
    onSnapshot(ok, fail) {
      let last = null, busy = false;
      const load = async () => {
        if (busy) return; busy = true;
        try {
          const q = { from: [{ collectionId: "docs" }], orderBy: [{ field: { fieldPath: "updated_at" }, direction: "ASCENDING" }] };
          // after the first load, ask only for what changed, so the free limits are never a problem
          if (last) q.where = { fieldFilter: { field: { fieldPath: "updated_at" }, op: "GREATER_THAN_OR_EQUAL", value: { timestampValue: last } } };
          const rows = (await db(`/users/${await user}:runQuery`, { structuredQuery: q })).filter((r) => r.document).map((r) => r.document);
          if (rows.length) last = rows[rows.length - 1].fields.updated_at.timestampValue;
          ok({ metadata: { fromCache: false }, docs: rows.map((d) => ({ id: d.name.split("/").pop(), data: () => JSON.parse(d.fields.data.stringValue) })) });
        } catch (e) { console.warn("planner sync:", e.message || e); fail(e); }
        busy = false;
      };
      load();
      const again = () => { if (!document.hidden) load(); };
      addEventListener("online", again); addEventListener("focus", again); addEventListener("planner-again", again); document.addEventListener("visibilitychange", again); setInterval(again, 60000);
    },
  });
  window.planCloud = {
    use: async (n) => (n === "user" ? { id: () => user } : { collection: col }),
    signOut: async () => { try { localStorage.removeItem(KEY); localStorage.removeItem("planner2027"); localStorage.removeItem("planner2027pics"); } catch {} location.reload(); },
  };
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
