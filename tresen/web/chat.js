const slug = location.pathname.split("/")[2], key = `tresen:${slug}`, $ = (id) => document.getElementById(id);
if (location.hash.length > 10) { localStorage.setItem(key, location.hash.slice(1)); history.replaceState(null, "", location.pathname); }
let token = localStorage.getItem(key), shown = "", wait = 1500, answering = null;

async function call(path, body) {
  const headers = { "content-type": "application/json", ...(token && { authorization: `Bearer ${token}` }) };
  const r = await fetch(`/api/public/${slug}${path}`, body ? { method: "POST", headers, body: JSON.stringify(body) } : { headers });
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : "That did not work."), { status: r.status });
  return data;
}

function show(chat) {
  const next = JSON.stringify(chat);
  if (next === shown) return;
  shown = next;
  const rows = chat.messages.map((m) => {
    const p = document.createElement("p");
    p.className = m.author;
    if (m.name) p.append(Object.assign(document.createElement("small"), { textContent: m.name }));
    p.append(m.text);
    return p;
  });
  const state = chat.typing ? "Writing…" : chat.with_team ? "Your message is with the team. You can leave this page and come back." : "";
  if (state) rows.push(Object.assign(document.createElement("p"), { className: "state", textContent: state }));
  $("messages").replaceChildren(...rows);
  $("messages").scrollTop = 1e9;
}

async function refresh() {
  if (!token) return;
  try {
    const chat = await call("/chat");
    show(chat);
    if (chat.due && !answering) answering = call("/chat/answer", {}).catch(() => {}).finally(() => { answering = null; refresh(); });
  } catch (e) { if (e.status === 409 || e.status === 404) { localStorage.removeItem(key); token = null; shown = ""; $("messages").replaceChildren(); } }
}
(async function poll() { if (!document.hidden) await refresh(); setTimeout(poll, wait = Math.min(wait * 1.05, 8000)); })();

$("write").onsubmit = async (event) => {
  event.preventDefault();
  const text = $("text").value.trim(), button = event.target.querySelector("button");
  if (!text || button.disabled) return;
  button.disabled = true; $("problem").textContent = "";
  try {
    if (token) await call("/chat", { text });
    else { token = (await call("/chats", { text })).token; localStorage.setItem(key, token); }
    $("text").value = ""; wait = 1000;
    await refresh();
  } catch (e) { $("problem").textContent = e.message; }
  button.disabled = false; $("text").focus();
};
$("text").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("write").requestSubmit(); } };
call("").then((c) => { $("company").textContent = c.name; document.title = c.name; }).catch((e) => { $("problem").textContent = e.message; });
