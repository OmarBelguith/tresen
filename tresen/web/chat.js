const slug = location.pathname.split("/")[2], key = `tresen:${slug}`, $ = (id) => document.getElementById(id);
if (location.hash.length > 10) { localStorage.setItem(key, location.hash.slice(1)); history.replaceState(null, "", location.pathname); }
const TEXTS = {
  en: { notice: "An AI assistant answers first. A person can take over at any time.", privacy: "Privacy policy", write: "Write a message", send: "Send", writing: "Writing…",
    with_team: "Your message is with the team. You can leave this page and come back.", failed: "That did not work. Please try again.", fast: "That was a bit fast. Please wait a moment.",
    many: "We cannot take this message right now. A colleague will get back to you.",
    ready: "Questions to try. Their answers are written in advance, the checks and the calendar are real.", team: "See it as the team" },
  de: { notice: "Hier antwortet zuerst eine KI. Ein Mensch kann jederzeit übernehmen.", privacy: "Datenschutz", write: "Nachricht schreiben", send: "Senden", writing: "Schreibt …",
    with_team: "Ihre Nachricht ist beim Team. Sie können diese Seite verlassen und später wiederkommen.", failed: "Das hat nicht geklappt. Bitte versuchen Sie es noch einmal.",
    fast: "Das war etwas schnell. Bitte warten Sie einen Moment.", many: "Wir können diese Nachricht gerade nicht annehmen. Jemand aus dem Team meldet sich bei Ihnen.",
    ready: "Fragen zum Ausprobieren. Die Antworten sind vorbereitet, die Prüfungen und der Kalender sind echt.", team: "Als Team ansehen" },
  fr: { notice: "Une IA répond en premier. Une personne peut prendre le relais à tout moment.", privacy: "Confidentialité", write: "Écrire un message", send: "Envoyer", writing: "Écrit…",
    with_team: "Votre message est transmis à l'équipe. Vous pouvez quitter cette page et revenir.", failed: "Cela n'a pas fonctionné. Veuillez réessayer.",
    fast: "C'était un peu rapide. Veuillez patienter un instant.", many: "Nous ne pouvons pas recevoir ce message pour le moment. Un collègue vous répondra." },
};
const PROBLEMS = { 409: "many", 429: "fast" };
let words = TEXTS.en;
let token = localStorage.getItem(key), shown = "", wait = 1500, answering = null;

async function call(path, body) {
  const headers = { "content-type": "application/json", ...(token && { authorization: `Bearer ${token}` }) };
  const r = await fetch(`/api/public/${slug}${path}`, body ? { method: "POST", headers, body: JSON.stringify(body) } : { headers });
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(PROBLEMS[r.status] ? words[PROBLEMS[r.status]] : words.failed), { status: r.status });
  return data;
}

/** The demo's questions. After a handover nobody answers in this chat, so a click starts a new one. */
function offer(questions, handedOver) {
  $("ready").hidden = !questions?.length;
  $("hint").textContent = words.ready || "";
  $("questions").replaceChildren(...(questions || []).map((text) => {
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: text });
    b.onclick = () => { if (handedOver) forget(); send(text, true); };
    return b;
  }));
}
function forget() { localStorage.removeItem(key); token = null; shown = ""; $("messages").replaceChildren(); }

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
  const state = chat.typing ? words.writing : chat.with_team ? words.with_team : "";
  if (state) rows.push(Object.assign(document.createElement("p"), { className: "state", textContent: state }));
  $("messages").replaceChildren(...rows);
  offer(chat.typing ? [] : chat.ready, chat.handed_over);
  $("messages").scrollTop = 1e9;
}

async function refresh() {
  if (!token) return;
  try {
    const chat = await call("/chat");
    show(chat);
    if (chat.due && !answering) answering = call("/chat/answer", {}).catch(() => {}).finally(() => { answering = null; refresh(); });
  } catch (e) { if (e.status === 409 || e.status === 404) forget(); }
}
(async function poll() { if (!document.hidden) await refresh(); setTimeout(poll, wait = Math.min(wait * 1.05, 8000)); })();

async function send(text, ready = false) {
  const button = $("send");
  if (!text || button.disabled) return false;
  button.disabled = true; $("problem").textContent = "";
  let sent = true;
  try {
    if (token) await call("/chat", { text, ready });
    else { token = (await call("/chats", { text, ready })).token; localStorage.setItem(key, token); }
    wait = 1000;
    await refresh();
  } catch (e) { $("problem").textContent = e.message; sent = false; }
  button.disabled = false;
  return sent;
}
$("write").onsubmit = async (event) => {
  event.preventDefault();
  if (await send($("text").value.trim())) $("text").value = "";
  $("text").focus();
};
$("text").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("write").requestSubmit(); } };
call("").then((c) => {
  words = TEXTS[c.language] || TEXTS.en;
  document.documentElement.lang = c.language; document.title = $("company").textContent = c.name;
  $("notice").textContent = words.notice; $("text").placeholder = words.write; $("text").ariaLabel = words.write; $("send").ariaLabel = words.send;
  if (c.privacy_url) Object.assign($("privacy"), { href: c.privacy_url, textContent: words.privacy, hidden: false });
  if (c.demo && parent === window) Object.assign($("team"), { textContent: words.team || TEXTS.en.team, hidden: false });
  shown = "";
  if (!token) offer(c.ready);
}).catch((e) => { $("problem").textContent = e.message; });
