let slug = location.pathname.split("/")[2];
const code = decodeURIComponent(location.hash.slice(1)), $ = (id) => document.getElementById(id);
const TEXTS = {
  en: { notice: "You will talk to an AI assistant, not to a person. The call is recorded and written down, and may be shared with ElevenLabs, which provides the voice, and with the providers of its AI models.",
    privacy: "Privacy policy", start: "I agree, start the call", end: "End the call", connecting: "Connecting…", listening: "Listening", speaking: "Speaking", ended: "The call has ended.",
    closed: "This link cannot start a call.", microphone: "The call needs your microphone. Please allow it and try again.", failed: "The call did not work. Please try again.", fast: "That was a bit fast. Please wait a moment.", team: "See it as the team" },
  de: { notice: "Sie sprechen mit einem KI-Assistenten, nicht mit einem Menschen. Das Gespräch wird aufgezeichnet und mitgeschrieben und kann an ElevenLabs, den Anbieter der Stimme, sowie an die Anbieter der KI-Modelle weitergegeben werden.",
    privacy: "Datenschutz", start: "Einverstanden, Gespräch starten", end: "Auflegen", connecting: "Verbindet …", listening: "Hört zu", speaking: "Spricht", ended: "Das Gespräch ist beendet.",
    closed: "Mit diesem Link lässt sich kein Gespräch starten.", microphone: "Für das Gespräch wird Ihr Mikrofon gebraucht. Bitte erlauben Sie es und versuchen Sie es noch einmal.", failed: "Das hat nicht geklappt. Bitte versuchen Sie es noch einmal.", fast: "Das war etwas schnell. Bitte warten Sie einen Moment.", team: "Als Team ansehen" },
  fr: { notice: "Vous allez parler à un assistant IA, pas à une personne. L'appel est enregistré et transcrit, et peut être transmis à ElevenLabs, qui fournit la voix, ainsi qu'aux fournisseurs des modèles d'IA.",
    privacy: "Confidentialité", start: "J'accepte, démarrer l'appel", end: "Raccrocher", connecting: "Connexion…", listening: "Écoute", speaking: "Parle", ended: "L'appel est terminé.",
    closed: "Ce lien ne permet pas de démarrer un appel.", microphone: "L'appel a besoin de votre micro. Veuillez l'autoriser et réessayer.", failed: "L'appel n'a pas fonctionné. Veuillez réessayer.", fast: "C'était un peu rapide. Veuillez patienter un instant.", team: "Voir côté équipe" },
};
const PROBLEMS = { 403: "closed", 404: "closed", 429: "fast" };
let words = TEXTS.en, session = null;

function show(state, on) {
  $("state").textContent = state;
  $("call").textContent = on ? words.end : words.start;
  $("call").classList.toggle("on", on);
  $("call").disabled = false;
  $("start").hidden = on;
}
function add(author, text) {
  $("messages").append(Object.assign(document.createElement("p"), { className: author, textContent: text }));
  $("messages").scrollTop = 1e9;
}

async function start() {
  $("problem").textContent = ""; $("messages").replaceChildren(); $("state").textContent = words.connecting; $("call").disabled = true;
  let problem = "microphone";
  try {
    const microphone = await navigator.mediaDevices.getUserMedia({ audio: true }); // asked first, so that a "no" uses up no call
    microphone.getTracks().forEach((t) => t.stop());
    problem = "failed";
    const r = await fetch(`/api/public/${slug}/calls`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ code }) });
    if (!r.ok) { problem = PROBLEMS[r.status] || "failed"; throw new Error(`${r.status}`); }
    const call = await r.json();
    let over = false;
    const started = await ElevenLabsClient.Conversation.startSession({
      agentId: call.agent, connectionType: "websocket", dynamicVariables: { greeting: call.greeting }, customLlmExtraBody: { company: slug, chat: call.chat },
      onMessage: ({ message, role }) => add(role === "user" ? "visitor" : "agent", message),
      onModeChange: ({ mode }) => { if (session) $("state").textContent = mode === "speaking" ? words.speaking : words.listening; },
      onDisconnect: (why) => { over = true; session = null; show(words.ended, false); if (why?.reason === "error") $("problem").textContent = words.failed; },
      onError: (e) => console.error("call", e),
    });
    if (!over) { session = started; show(words.listening, true); }
  } catch (e) { console.error("call", e); show("", false); $("problem").textContent = words[problem]; }
}
$("call").onclick = () => (session ? session.endSession() : start());

/** Without a company in the address: the one of whoever is signed in, or a new demo. The demo is the American one, because the voice speaks one language. */
async function mine() {
  const me = await fetch("/api/me"), companies = me.ok ? (await me.json()).companies : [];
  const found = companies.find((c) => !c.demo_until || c.timezone.startsWith("America/"));
  if (found) return found.slug;
  const made = await fetch("/api/demo", { method: "POST", headers: { "content-type": "application/json", "x-tresen": "1" }, body: JSON.stringify({ language: "en" }) });
  if (!made.ok) throw new Error(`${made.status}`);
  return (await (await fetch("/api/me")).json()).companies[0].slug;
}
(slug ? Promise.resolve(slug) : mine().then((s) => { Object.assign($("team"), { textContent: words.team, hidden: false }); return s; })).then((s) => {
  slug = s;
  return fetch(`/api/public/${slug}`);
}).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status}`)))).then((c) => {
  words = TEXTS[c.language] || TEXTS.en;
  document.documentElement.lang = c.language; document.title = $("company").textContent = c.name;
  $("notice").textContent = words.notice; $("team").textContent = words.team;
  if (c.privacy_url) Object.assign($("privacy"), { href: c.privacy_url, textContent: words.privacy, hidden: false });
  show("", false);
}).catch(() => { $("problem").textContent = words.failed; });
