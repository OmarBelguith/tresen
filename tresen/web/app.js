const root = document.getElementById("app");
let me, company, timer, drawn = "";

// ---------- small helpers ----------

function h(tag, props = {}, ...children) {
  const [name, ...classes] = tag.split(".");
  const node = document.createElement(name || "div");
  if (classes.length) node.className = classes.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) node[k] = v;
    else if (k === "style") Object.assign(node.style, v);
    else if (k === "value" || k === "checked" || k === "selected") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, method = "GET", body) {
  const r = await fetch(`/api${path}`, { method, headers: { "x-tresen": "1", ...(body && { "content-type": "application/json" }) }, body: body && JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && me) { me = null; signIn(); }
  if (!r.ok) {
    const first = Array.isArray(data.detail) ? data.detail[0] : null;
    throw new Error(first ? `${first.loc.filter((l) => l !== "body").join(" ")}: ${first.msg}` : data.detail || "The server did not answer.");
  }
  return data;
}
const mine = (path, ...rest) => api(`/c/${company.id}${path}`, ...rest);

function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text; t.classList.add("on");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 4500);
}
const act = (work) => async (event) => {
  event?.preventDefault?.();
  const button = event?.submitter || event?.currentTarget;
  if (button?.tagName === "BUTTON") button.disabled = true;
  try { await work(event); } catch (e) { toast(e.message); } finally { if (button) button.disabled = false; }
};
function ago(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
const local = (iso, options) => new Date(iso).toLocaleString("en-GB", { timeZone: company.timezone, ...options });
const day = (iso) => local(iso, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const person = (c) => c.name || c.email || c.phone || "Visitor";
const field = (label, input, hint) => h("label.field", {}, h("span", {}, label), input, hint && h("small", {}, hint));

// ---------- sign in ----------

async function signIn() {
  clearInterval(timer);
  const { signup, demo } = await api("/start");
  let creating = signup;
  const draw = () => {
    const on = act(async (e) => {
      const f = Object.fromEntries(new FormData(e.target));
      await api(creating ? "/signup" : "/signin", "POST", creating ? { ...f, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone } : f);
      location.hash = creating ? "#/setup" : "#/inbox";
      await start();
    });
    root.replaceChildren(h("main.signin", {}, h("img", { src: "/web/icon.svg", alt: "", width: 44, height: 44 }), h("h1", {}, "Tresen"),
      h("p.soft", {}, "The front desk that answers, books and knows when to call a person."),
      demo && h("div.panel", {}, h("b", {}, "Try it with a made-up bicycle workshop"), h("p.soft", {}, "You get your own copy for 24 hours. Write as a customer, then see it here as the team. Please enter no real personal data."),
        h("button.main", { onclick: act(async () => { await api("/demo", "POST"); location.hash = "#/inbox"; await start(); }) }, "Open the demo")),
      h("form.panel", { onsubmit: on },
        creating && field("Company", h("input", { name: "company", required: true, maxlength: 120 })),
        creating && field("Your name", h("input", { name: "name", required: true, maxlength: 120, autocomplete: "name" })),
        field("Email", h("input", { name: "email", type: "email", required: true, autocomplete: "email" })),
        field("Password", h("input", { name: "password", type: "password", required: true, minlength: creating ? 10 : null, autocomplete: creating ? "new-password" : "current-password" }), creating && "At least 10 characters."),
        h("button.main", {}, creating ? "Open the front desk" : "Sign in")),
      signup && h("button.link", { onclick: () => { creating = !creating; draw(); } }, creating ? "I already have an account" : "Create a company")));
  };
  draw();
}

// ---------- frame ----------

const PAGES = { inbox: ["Inbox", inbox], calendar: ["Calendar", calendar], contacts: ["Contacts", contacts], setup: ["Front desk", setup] };

async function start() {
  try { me = await api("/me"); } catch { return signIn(); }
  company = me.companies.find((c) => c.id === Number(localStorage.getItem("tresen:company"))) || me.companies[0];
  route();
}

function route() {
  if (!me) return;
  clearInterval(timer); drawn = "";
  const [page, number] = location.hash.slice(2).split("/");
  const [, draw] = PAGES[page] || PAGES.inbox;
  const main = h("main", { id: "main" });
  root.replaceChildren(
    h("header.top", {}, h("a.name", { href: "#/inbox" }, h("img", { src: "/web/icon.svg", alt: "", width: 28, height: 28 }), "Tresen"),
      h("nav", {}, Object.entries(PAGES).map(([key, [label]]) => h("a", { href: `#/${key}`, "aria-current": (PAGES[page] ? page : "inbox") === key ? "page" : null }, label))),
      h("div.who", {}, me.companies.length > 1
        ? h("select", { "aria-label": "Company", onchange: (e) => { localStorage.setItem("tresen:company", e.target.value); location.hash = "#/inbox"; start(); } },
          me.companies.map((c) => h("option", { value: c.id, selected: c.id === company.id }, c.name)))
        : h("span", {}, company.name),
      company.demo_until && h("a", { href: `/chat/${company.slug}`, target: "_blank" }, "Write as a customer"),
      h("button.link", { onclick: act(async () => { await api("/signout", "POST"); me = null; signIn(); }) }, "Sign out"))), main);
  draw(main, Number(number) || null).catch((e) => main.replaceChildren(h("p.empty", {}, e.message)));
}
addEventListener("hashchange", route);

// ---------- inbox ----------

const STATUS = { agent: ["Agent", "calm"], waiting: ["Needs you", "ask"], person: ["With the team", "watch"], closed: ["Closed", ""] };
let filter = "open";

function statusTag(c) {
  if (c.status === "agent" && c.last?.author === "draft") return h("span.tag.ask", {}, "Draft to approve");
  return h(`span.tag.${STATUS[c.status][1] || "plain"}`, {}, STATUS[c.status][0]);
}

async function inbox(main, number) {
  const list = h("section.list"), thread = h("section.thread"), side = h("aside.side");
  main.className = number ? "desk open" : "desk";
  main.append(list, thread, side);
  const refresh = async () => {
    const all = await mine("/inbox");
    const c = number ? await mine(`/conversations/${number}`) : null;
    const next = JSON.stringify([all, c, filter]);
    if (next === drawn || !main.isConnected) return;
    const typing = main.contains(document.activeElement) && document.activeElement.matches("textarea, input") && document.activeElement.value !== document.activeElement.defaultValue;
    drawList(list, all, number);
    if (typing && inbox.count === c?.messages.length) return;
    drawn = next; inbox.count = c?.messages.length;
    if (c) { drawThread(thread, c, refresh); drawSide(side, c, refresh); }
    else { thread.replaceChildren(h("p.empty", {}, all.length ? "Pick a conversation." : "No conversations yet."),); side.replaceChildren(); }
  };
  await refresh();
  timer = setInterval(() => { if (!document.hidden) refresh().catch(() => {}); }, 2500);
}

function drawList(list, all, number) {
  const needs = (c) => c.status === "waiting" || c.last?.author === "draft";
  const kinds = { open: ["Open", (c) => c.status !== "closed"], needs: ["Needs you", needs], closed: ["Closed", (c) => c.status === "closed"] };
  const shown = all.filter(kinds[filter][1]);
  const top = list.querySelector("ul")?.scrollTop;
  list.replaceChildren(
    h("div.filters", {}, Object.entries(kinds).map(([k, [label, test]]) =>
      h("button", { "aria-pressed": String(filter === k), onclick: () => { filter = k; drawList(list, all, number); } }, `${label} ${all.filter(test).length}`))),
    shown.length ? h("ul", {}, shown.map((c) => h("li", {}, h("a", { href: `#/inbox/${c.id}`, "aria-current": c.id === number ? "true" : null },
      h("b", {}, person(c.contact), h("time", {}, ago(c.updated_at))), h("p", {}, c.last?.text || ""), statusTag(c)))))
      : h("p.empty", {}, filter === "needs" ? "Nothing is waiting for you." : "Nothing here."));
  if (top) list.querySelector("ul").scrollTop = top;
}

function drawThread(box, c, refresh) {
  const draft = c.messages.find((m) => m.author === "draft");
  const post = (path, body) => act(async () => { await mine(`/conversations/${c.id}${path}`, "POST", body?.() ?? {}); document.activeElement?.blur?.(); drawn = ""; await refresh(); });
  const isReply = draft?.detail.move === "reply";
  const edit = draft && isReply ? h("textarea", { rows: 4, value: draft.text, "aria-label": "Draft" }) : null;
  if (edit) edit.defaultValue = draft.text;
  const write = h("textarea", { rows: 2, placeholder: `Write to ${person(c.contact)}`, "aria-label": "Your answer" });
  const messages = h("div.messages", {}, c.messages.filter((m) => m.author !== "draft").map((m) => h(`div.message.${m.author}`, {},
    h("p", {}, m.text),
    h("small", {}, { visitor: person(c.contact), agent: "Agent", person: m.detail.name }[m.author], m.detail.approved_by ? `, approved by ${m.detail.approved_by}` : "", ` · ${day(m.at)}`),
    m.author === "agent" && notes(m.detail, c.facts))));
  box.replaceChildren(
    h("div.bar", {}, h("a.back", { href: "#/inbox" }, "Back"), h("h1", {}, person(c.contact)), statusTag({ ...c, last: c.messages.at(-1) }), h("span.grow"),
      c.status !== "agent" && c.status !== "closed" && h("button", { onclick: post("/status", () => ({ status: "agent" })) }, "Give back to agent"),
      c.status === "agent" && h("button", { onclick: post("/status", () => ({ status: "person" })) }, "Take over"),
      c.status !== "closed" && h("button", { onclick: post("/status", () => ({ status: "closed" })) }, "Close")),
    c.reason && h("p.reason", {}, h("b", {}, "Why it is with you: "), c.reason),
    messages,
    draft ? h("div.draft", {}, h("b", {}, isReply ? "The agent wants to answer" : "The agent wants to do this"), edit || h("p", {}, draft.text), notes(draft.detail, c.facts),
      h("div.row", {}, h("button.main", { onclick: post("/approve", () => ({ text: edit?.value ?? null })) }, isReply ? "Send" : "Approve"),
        h("button", { onclick: post("/status", () => ({ status: "person" })) }, "Answer myself")))
      : c.status === "agent" && c.messages.at(-1)?.author === "visitor" ? h("p.thinking", {}, "The agent is working on it…")
        : c.status !== "closed" && h("form.write", { onsubmit: post("/messages", () => ({ text: write.value })) }, write, h("button.main", {}, "Send")));
  messages.scrollTop = 1e9;
}

function notes(detail, names) {
  const parts = [];
  const sources = (detail.sources || []).map((s) => ({ HOURS: "opening hours", ABOUT: "company description" }[s] || names[s])).filter(Boolean);
  if (sources.length) parts.push(h("span", {}, "From: ", [...new Set(sources)].join(", ")));
  for (const stopped of detail.stopped || detail.objections || []) parts.push(h("span.stopped", {}, "Check stopped an earlier try: ", stopped));
  return parts.length ? h("div.notes", {}, parts) : null;
}

function drawSide(side, c, refresh) {
  const change = (key) => act(async (e) => { await mine(`/contacts/${c.contact.id}`, "PATCH", { [key]: e.target.value }); e.target.defaultValue = e.target.value; toast("Saved"); });
  const input = (key, type = "text") => { const i = h("input", { type, value: c.contact[key], onchange: change(key) }); i.defaultValue = c.contact[key]; return i; };
  const noted = h("textarea", { rows: 4, value: c.contact.notes, onchange: change("notes") }); noted.defaultValue = c.contact.notes;
  const coming = c.bookings.filter((b) => b.status === "booked");
  side.replaceChildren(
    h("h2", {}, "Contact"), field("Name", input("name")), field("Email", input("email", "email")), field("Phone", input("phone", "tel")),
    field("Stage", stageSelect(c.contact)), field("Notes", noted),
    h("h2", {}, "Appointments"),
    ...(coming.length ? coming.map((b) => h("div.booking", {}, h("b", {}, b.service), h("span", {}, day(b.start)),
      h("button.link", { onclick: act(async () => { if (await sure(`Cancel ${b.service} on ${day(b.start)}?`, "Cancel appointment")) { await mine(`/bookings/${b.id}/cancel`, "POST"); drawn = ""; await refresh(); } }) }, "Cancel")))
      : [h("p.soft", {}, "None")]),
    h("p.soft.small", {}, `AI cost of this conversation: $${c.cost_usd.toFixed(4)}`));
}

function stageSelect(p, done) {
  return h("select", { "aria-label": `Stage of ${person(p)}`, onchange: act(async (e) => { await mine(`/contacts/${p.id}`, "PATCH", { stage: e.target.value }); done?.(); }) },
    Object.entries(STAGES).map(([k, label]) => h("option", { value: k, selected: k === p.stage }, label)));
}

function sure(question, yes) {
  return new Promise((resolve) => {
    const box = h("dialog", { onclose: () => { box.remove(); resolve(box.returnValue === "yes"); } }, h("form", { method: "dialog" }, h("p", {}, question),
      h("div.row", {}, h("button.danger", { value: "yes" }, yes), h("button", { value: "no" }, "Keep"))));
    document.body.append(box); box.showModal();
  });
}

// ---------- calendar ----------

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], ROW = 52;
let monday;

async function calendar(main) {
  if (!monday) { monday = new Date(); monday.setHours(12, 0, 0, 0); monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7)); }
  const move = (days) => () => { monday.setDate(monday.getDate() + days); route(); };
  const data = await mine(`/calendar?start=${iso(monday)}`);
  const minute = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
  const spans = Object.values(data.hours).flat();
  const from = Math.floor(Math.min(540, ...spans.map((s) => minute(s[0])), ...data.bookings.map((b) => minute(b.start.slice(11)))) / 60);
  const to = Math.ceil(Math.max(1020, ...spans.map((s) => minute(s[1])), ...data.bookings.map((b) => minute(b.end.slice(11)))) / 60);
  const y = (m) => `${((m - from * 60) / 60) * ROW}px`;
  const columns = DAYS.map((key, i) => {
    const date = new Date(monday); date.setDate(date.getDate() + i);
    const bookings = data.bookings.filter((b) => b.start.slice(0, 10) === iso(date));
    const lanes = [];
    const placed = bookings.map((b) => { let l = lanes.findIndex((end) => end <= b.start); if (l < 0) l = lanes.length; lanes[l] = b.end; return [b, l]; });
    return h("div.day", {}, h("h2", { class: iso(date) === iso(new Date()) ? "today" : null }, date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })),
      h("div.hours", { style: { height: `${(to - from) * ROW}px`, backgroundSize: `100% ${ROW}px` } },
        (data.closed.includes(iso(date)) ? [] : data.hours[key] || []).map(([a, b]) => h("i", { style: { top: y(minute(a)), height: `${((minute(b) - minute(a)) / 60) * ROW}px` } })),
        placed.map(([b, l]) => h(b.conversation_id ? "a.slot" : "div.slot", { title: `${b.start.slice(11, 16)} ${person(b.contact)}, ${b.service}`, href: b.conversation_id ? `#/inbox/${b.conversation_id}` : null,
          style: { top: y(minute(b.start.slice(11))), height: `${((minute(b.end.slice(11)) - minute(b.start.slice(11))) / 60) * ROW - 3}px`, left: `${(l / lanes.length) * 100}%`, width: `calc(${100 / lanes.length}% - 4px)` } },
          h("b", {}, b.start.slice(11, 16), " ", person(b.contact)), h("span", {}, b.service)))));
  });
  main.className = "page wide";
  main.replaceChildren(h("div.head", {}, h("h1", {}, `Week of ${monday.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}`),
    h("div.row", {}, h("button", { onclick: move(-7), "aria-label": "Week before" }, "‹"), h("button", { onclick: () => { monday = null; route(); } }, "This week"),
      h("button", { onclick: move(7), "aria-label": "Week after" }, "›"), h("button.main", { onclick: () => addBooking(data.services) }, "Add appointment"))),
  h("div.week", {}, h("div.times", {}, Array.from({ length: to - from }, (_, i) => h("span", { style: { height: `${ROW}px` } }, `${String(from + i).padStart(2, "0")}:00`))), columns));
}

function addBooking(services) {
  if (!services.length) return toast("Add a service on the Front desk page first.");
  const service = h("select", {}, services.map((s) => h("option", { value: s.id }, `${s.name}, ${s.minutes} min`)));
  const date = h("input", { type: "date", required: true, value: iso(new Date()) }), time = h("select", { required: true });
  const name = h("input", { required: true, maxlength: 120 }), phone = h("input", { type: "tel" });
  const times = act(async () => { const free = date.value ? await mine(`/free?service_id=${service.value}&day=${date.value}`) : []; time.replaceChildren(...(free.length ? free.map((t) => h("option", {}, t)) : [h("option", { value: "" }, "Nothing free")])); });
  service.onchange = date.onchange = times; times();
  const box = h("dialog", { onclose: () => box.remove() }, h("form", { onsubmit: act(async () => {
    await mine("/bookings", "POST", { name: name.value, phone: phone.value, service_id: Number(service.value), start: `${date.value}T${time.value}` });
    box.close(); route();
  }) }, h("h2", {}, "Add appointment"), field("Name", name), field("Phone", phone), field("Service", service), field("Day", date), field("Free times", time),
    h("div.row", {}, h("button.main", {}, "Add"), h("button", { type: "button", onclick: () => box.close() }, "Cancel"))));
  document.body.append(box); box.showModal();
}

// ---------- contacts ----------

const STAGES = { new: "New", talking: "Talking", booked: "Booked", won: "Won", lost: "Lost" };

async function contacts(main) {
  const all = await mine("/contacts");
  main.className = "page wide";
  main.replaceChildren(h("div.head", {}, h("h1", {}, "Contacts")), h("div.board", {}, Object.entries(STAGES).map(([key, label]) => {
    const here = all.filter((p) => p.stage === key);
    return h("section", {}, h("h2", {}, label, h("span", {}, String(here.length))), here.map((p) => h("article", {},
      p.conversation ? h("a", { href: `#/inbox/${p.conversation}` }, person(p)) : h("b", {}, person(p)),
      [p.email, p.phone].filter((x) => x && x !== person(p)).map((x) => h("small", {}, x)), p.notes && h("p", {}, p.notes),
      h("div.row", {}, stageSelect(p, route), me.companies.find((c) => c.id === company.id).role === "owner" && h("button.link", { onclick: act(async () => {
        if (await sure(`Erase ${person(p)}, with all messages and appointments? This cannot be undone.`, "Erase")) { await mine(`/contacts/${p.id}`, "DELETE"); route(); }
      }) }, "Erase")))));
  })));
}

// ---------- setup ----------

async function setup(main) {
  const [s, team] = await Promise.all([mine("/settings"), mine("/team")]);
  const canEdit = company.role === "owner";
  const bind = (o, key, props = {}, tag = "input") => h(tag, { ...props, value: o[key], oninput: (e) => { o[key] = props.type === "number" ? Number(e.target.value) : e.target.value; } });
  const rows = (items, draw, blank, label) => {
    const box = h("div.rows");
    const redraw = () => box.replaceChildren(...items.map((x, i) => h("div.item", {}, draw(x), h("button.link", { type: "button", "aria-label": `Remove ${x.name || x.title || "entry"}`, onclick: () => { items.splice(i, 1); redraw(); } }, "Remove"))),
      h("button", { type: "button", onclick: () => { items.push({ ...blank }); redraw(); box.querySelectorAll(".item:last-of-type input")[0]?.focus(); } }, label));
    redraw(); return box;
  };
  const hours = DAYS.map((d, i) => {
    const input = h("input", { value: (s.hours[d] || []).map((x) => x.join("-")).join(", "), placeholder: "closed", oninput: () => {
      s.hours[d] = input.value.split(",").map((x) => x.trim()).filter(Boolean).map((x) => x.split(/\s*[-–]\s*/).map((t) => t.replace(/^(\d):/, "0$1:")));
    } });
    return field(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][i], input);
  });
  const closed = h("input", { value: s.closed.join(", "), oninput: () => { s.closed = closed.value.split(",").map((x) => x.trim()).filter(Boolean); } });
  const mode = (value, title, text) => h("label.choice", {}, h("input", { type: "radio", name: "mode", checked: s.mode === value, onchange: () => { s.mode = value; } }), h("span", {}, h("b", {}, title), text));
  const snippet = `<script src="${s.url}/widget.js" data-company="${s.slug}" async></script>`;
  const mateName = h("input", { "aria-label": "Name", placeholder: "Name" }), mateMail = h("input", { type: "email", "aria-label": "Email", placeholder: "Email" });
  const mate = h("p.soft", {});
  main.className = "page";
  main.replaceChildren(h("form", { onsubmit: act(async () => {
    const { name, about, timezone, hours, closed, parallel, notice_hours, mode, followup_hours, cap_usd, services, facts } = s;
    await mine("/settings", "PUT", { name, about, timezone, hours, closed, parallel, notice_hours, mode, followup_hours, cap_usd, services, facts });
    toast("Saved"); await start();
  }) }, h("fieldset", { disabled: !canEdit },
    h("div.head", {}, h("h1", {}, "Front desk"), h("div.row", {}, h("a.button", { href: `/chat/${s.slug}`, target: "_blank" }, "Try the chat"), h("button.main", {}, "Save"))),
    section("What may the agent do?", null, mode("draft", "Draft", "The agent prepares every answer and booking. Your team approves each one."), mode("live", "Live", "The agent answers and books by itself. It hands over when it is unsure.")),
    section("Company", null, field("Name", bind(s, "name", { required: true })), field("About", bind(s, "about", { rows: 3 }, "textarea"), "What you do, where you are, how to reach you.")),
    section("Services", "What people can book.", rows(s.services, (x) => [field("Service", bind(x, "name", { required: true })), field("Minutes", bind(x, "minutes", { type: "number", min: 5, max: 600, required: true })), field("Price", bind(x, "price")), field("Details", bind(x, "details"))], { name: "", minutes: 30, price: "", details: "" }, "Add service")),
    section("What the agent knows", "It answers only from here. Anything else goes to your team.", rows(s.facts, (x) => [field("Topic", bind(x, "title", { required: true })), field("Answer", bind(x, "text", { rows: 2, required: true }, "textarea"))], { title: "", text: "" }, "Add answer")),
    section("Opening hours", "For example 09:00-12:00, 13:00-17:00. Leave empty when closed.", h("div.grid", {}, hours), field("Closed days", closed, "Holidays and time off, for example 2027-01-01, 2027-04-02."),
      h("div.grid", {}, field("Time zone", bind(s, "timezone")), field("Appointments at the same time", bind(s, "parallel", { type: "number", min: 1, max: 50 })), field("Shortest notice in hours", bind(s, "notice_hours", { type: "number", min: 0, max: 720 })))),
    section("Limits", null, h("div.grid", {}, field("Monthly AI budget in USD", bind(s, "cap_usd", { type: "number", min: 0, step: "0.5" }), `$${s.spent_usd.toFixed(3)} used this month. When it runs out, your team gets the messages.`),
      field("Follow up after hours of silence", bind(s, "followup_hours", { type: "number", min: 0, max: 720 }), "One email to people who asked but did not book. 0 turns it off."))),
    !s.mail_ready && h("p.warn", {}, "No mail server is connected, so confirmations and follow-ups are not emailed. ", s.unsent_mails ? `${s.unsent_mails} are waiting in the database.` : "")),
  ), section("On your website", "Paste this before the closing body tag.", h("pre", {}, snippet), h("button", { type: "button", onclick: act(async () => { await navigator.clipboard.writeText(snippet); toast("Copied"); }) }, "Copy")),
  section("Team", null, h("ul.team", {}, team.map((m) => h("li", {}, h("b", {}, m.name), ` ${m.email}, ${m.role}`))),
    canEdit && h("form.row", { onsubmit: act(async () => {
      const { password } = await mine("/team", "POST", { name: mateName.value, email: mateMail.value });
      mate.textContent = `Give ${mateName.value} this password. It is shown only once: ${password}`; mateName.value = mateMail.value = "";
    }) }, mateName, mateMail, h("button", {}, "Add teammate")), mate));
}
const section = (title, text, ...children) => h("section.panel", {}, h("h2", {}, title), text && h("p.soft", {}, text), ...children);

start();
