const $ = (id) => document.getElementById(id);
const language = navigator.language.toLowerCase().startsWith("fr") ? "fr" : "en";
const texts = await (await fetch(`/web/locales/${language}.json`)).json();
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

document.documentElement.lang = language;
for (const node of document.querySelectorAll("[data-text]")) node.textContent = texts[node.dataset.text];
$("text").placeholder = texts.placeholder;
$("text").setAttribute("aria-label", texts.placeholder);

function line(kind, text) {
  const node = document.createElement("p");
  node.className = kind;
  node.textContent = text;      // never HTML: an answer cannot run code in the page
  return node;
}

function showState(state) {
  $("state").className = state;
  $("state").textContent = state === "closed" ? texts.studio_closed : texts[`claude_${state}`];
  $("restart").hidden = state !== "not_listening";
}

function showMessages(messages) {
  const nodes = [];
  for (const message of messages) {
    nodes.push(line("user", message.text));
    if (message.reply !== null) {
      const seconds = (message.answered_at - message.created_at).toLocaleString(language, { maximumFractionDigits: 1 });
      nodes.push(line("claude", message.reply), line("note", texts.seconds.replace("{n}", seconds)));
    } else nodes.push(line("note", message.delivered_at ? texts.working : texts.waiting));
  }
  $("messages").replaceChildren(...(nodes.length ? nodes : [line("empty", texts.empty)]));
  $("messages").scrollTop = $("messages").scrollHeight;
}

async function send() {
  const text = $("text").value.trim();
  if (!text) return;
  try {
    const response = await fetch("/api/messages", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    if (!response.ok) throw new Error();
    $("text").value = "";
    $("error").textContent = "";
  } catch { $("error").textContent = texts.not_sent; }   // the text stays in the box
}

$("form").addEventListener("submit", (event) => { event.preventDefault(); send(); });
$("text").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); send(); }
});
$("restart").addEventListener("click", () => fetch("/api/restart-claude", { method: "POST" }));

let known = { version: -1, claude: "" };
let closed = false;
while (true) {
  try {
    const response = await fetch(`/api/updates?version=${known.version}&claude=${known.claude}`);
    if (response.status === 403) { location.reload(); break; }     // the Studio restarted
    const next = await response.json();
    showState(next.claude);
    if (next.version !== known.version) showMessages(next.messages);
    known = next;
    closed = false;
  } catch {
    if (!closed) showState("closed");
    closed = true;
    known = { version: -1, claude: "" };
    await pause(1000);
  }
}
