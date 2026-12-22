// Real screenshots of a running demo (tests/demo.py), with Chrome. Only for the documents: users never need Node.
// node tests/screens.mjs fr docs/screens [--size=1440x900] home=/ "images=/#/p/duel-au-sommet/images|javascript to run first"
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [language, folder, ...rest] = process.argv.slice(2);
const [width, height] = (rest.find((a) => a.startsWith("--size="))?.slice(7) ?? "1440x900").split("x").map(Number);
const pages = rest.filter((a) => !a.startsWith("--size="));
const browser = ["C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/usr/bin/chromium"].find(existsSync);
const base = `http://127.0.0.1:${language === "fr" ? 47850 : 47851}`;      // opened at once: a browser started on an empty page gives white pictures
const port = 9300 + Math.floor(Math.random() * 500), pause = (ms) => new Promise((done) => setTimeout(done, ms));
const program = spawn(browser, ["--headless=new", "--hide-scrollbars", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--no-first-run", "--autoplay-policy=no-user-gesture-required",
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "studio-screens-"))}`, `--remote-debugging-port=${port}`, `--window-size=${width},${height}`, base], { stdio: "ignore" });
let tabs;
for (let i = 0; i < 60 && !tabs; i++) { await pause(200); tabs = await fetch(`http://127.0.0.1:${port}/json`).then((r) => r.json()).catch(() => null); }
const link = new WebSocket(tabs.find((tab) => tab.type === "page").webSocketDebuggerUrl), waiting = new Map();
await new Promise((done) => { link.onopen = done; });
link.onmessage = ({ data }) => { const message = JSON.parse(data); waiting.get(message.id)?.(message.result ?? message); };
let number = 0;
const ask = (method, params = {}) => new Promise((done) => { waiting.set(++number, done); link.send(JSON.stringify({ id: number, method, params })); });
await ask("Page.bringToFront");
await ask("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
mkdirSync(folder, { recursive: true });
for (const page of pages) {
  const at = page.indexOf("="), name = page.slice(0, at), [path, script] = page.slice(at + 1).split("|");
  await ask("Page.navigate", { url: `${base}/?page=${encodeURIComponent(name)}${path.slice(1)}` });
  await pause(2000);
  if (script) {
    const result = await ask("Runtime.evaluate", { expression: `(async()=>{${script}})()`, awaitPromise: true, returnByValue: true, userGesture: true });
    if (result.exceptionDetails) console.log(name, result.exceptionDetails.exception?.description);
    else if (result.result?.value !== undefined) console.log(name, JSON.stringify(result.result.value));
    await pause(1000);
  }
  const { data } = await ask("Page.captureScreenshot", { format: "jpeg", quality: 82 });
  writeFileSync(join(folder, `${language}-${name}.jpg`), Buffer.from(data, "base64"));
}
program.kill();
process.exit();
