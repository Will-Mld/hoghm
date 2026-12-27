// node agent-relay.mjs codex|agy|grok|copilot|claude        started by Air as an agent
// node agent-relay.mjs list|log|pause|resume   for the user
// node agent-relay.mjs send <agent> <text>     a message from the user
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import { Hub, LIMITS, agentName } from "./lib/hub.mjs";
import { Relay } from "./lib/relay.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const hub = new Hub(process.env.AGENT_RELAY_DATA ?? path.join(HERE, "data"));
const [cmd, ...rest] = process.argv.slice(2);
const ADAPTERS = { codex: ["codex-acp", "@agentclientprotocol/codex-acp"], claude: ["claude-acp", "@agentclientprotocol/claude-agent-acp"] };

// Where Air keeps the agent programs that it has installed.
export function caches(system = process.platform, home = os.homedir()) {
  if (system === "win32") return [process.env.LOCALAPPDATA ?? ""];
  return [process.env.XDG_CACHE_HOME || path.join(home, ".cache"), ...(system === "darwin" ? [path.join(home, "Library", "Caches")] : [])];
}
// The newest adapter that Air itself has installed. Nothing is downloaded.
export function findAdapter(kind) {
  const [folder, pkg] = ADAPTERS[kind];
  return newest(folder, ["node_modules", ...pkg.split("/"), "dist", "index.js"]);
}
function newest(folder, inside) {
  const found = [];
  for (const jb of caches().map((x) => path.join(x, "JetBrains"))) for (const ide of fs.existsSync(jb) ? fs.readdirSync(jb) : []) {
    const dir = path.join(jb, ide, "acp-agents", folder);
    for (const v of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
      const js = path.join(dir, v, ...inside);
      if (/^\d+(\.\d+)*$/.test(v) && fs.existsSync(js)) found.push({ v: v.split(".").map(Number), js });
    }
  }
  found.sort((a, b) => { for (let i = 0; i < 4; i++) { const d = (b.v[i] ?? 0) - (a.v[i] ?? 0); if (d) return d; } return 0; });
  return found[0]?.js;
}

// What passes through, without any text: the direction, the kind of message and its size.
function tracer(file) {
  return (way, l) => {
    let m = {}; try { m = JSON.parse(l) ?? {}; } catch { /* not JSON */ }
    const sid = m.params?.sessionId, u = m.params?.update?.sessionUpdate;
    const e = { at: new Date().toISOString(), way, method: m.method, id: m.id, chat: typeof sid === "string" ? agentName(kindNow, sid) : undefined, update: u, stop: m.result?.stopReason, error: m.error?.code, size: l.length };
    fs.appendFile(file, JSON.stringify(e) + "\n", () => {});
  };
}
let kindNow;

const env = (n) => process.env[n] ?? "";
// agy keeps the chats of "Antigravity + messages" in a folder of their own (in ~/.gemini), as Codex does in .codex-air:
// Air's own agent "Antigravity" lists the chats of agy's usual folder, and each of ours would be there a second time. The sign-in is the same for both.
export const AGY_DATA = "antigravity-air";
export function agyApart(gemini = path.join(env("USERPROFILE"), ".gemini")) { // agy's settings, once, before the first start there
  const to = path.join(gemini, AGY_DATA, "settings.json"), from = path.join(gemini, "antigravity-cli", "settings.json");
  try { if (fs.existsSync(from) && !fs.existsSync(to)) { fs.mkdirSync(path.dirname(to), { recursive: true }); fs.copyFileSync(from, to, fs.constants.COPYFILE_EXCL); } } catch { /* agy starts with its defaults */ }
}
const OWN = process.platform !== "win32" ? { // on Linux and macOS: what Air has installed
  agy: () => ({ file: newest("antigravity-acp", ["antigravity"]) ?? "", args: ["acp", "--process-per-session"] }),
  grok: () => ({ file: newest("grok-build", ["node_modules", "@xai-official", "grok", "bin", "grok"]) ?? "", args: ["agent", "stdio"] }),
  copilot: () => null,
} : {
  agy: () => ({ file: path.join(env("LOCALAPPDATA"), "agy", "bin", "agy.exe"), args: ["acp", "--process-per-session", "--app-data-dir", AGY_DATA], before: agyApart }),
  grok: () => ({ file: path.join(env("USERPROFILE"), ".grok", "bin", "grok.exe"), args: ["agent", "stdio"] }),
  copilot: () => { const js = path.join(env("APPDATA"), "npm", "node_modules", "@github", "copilot", "npm-loader.js"); return { file: js, command: process.execPath, args: [js, "--acp"] }; },
};
// The program that speaks Air's protocol for this kind of agent.
export function program(kind) {
  if (process.env.AGENT_RELAY_ADAPTER) return { command: process.execPath, args: [process.env.AGENT_RELAY_ADAPTER], name: process.env.AGENT_RELAY_ADAPTER }; // for tests
  const own = OWN[kind]?.(); // programs that have the protocol built in; the user's own installation and sign-in are used
  if (OWN[kind]) return own && fs.existsSync(own.file) ? { command: own.command ?? own.file, args: own.args, name: own.file, before: own.before } : null;
  const js = findAdapter(kind);
  return js ? { command: process.execPath, args: [js], name: js } : null;
}

async function run(kind) {
  kindNow = kind;
  const prog = program(kind);
  if (!prog) { process.stderr.write(`agent-relay: no program found for ${kind}. For codex and claude: start such a chat in Air once, then try again. For agy, grok and copilot: install the program.\n`); process.exit(1); }
  prog.before?.();
  const child = spawn(prog.command, [...prog.args, ...rest], { stdio: ["pipe", "pipe", "inherit"], windowsHide: true });
  const warn = (t) => process.stderr.write(`agent-relay: ${t}\n`);
  const trace = process.env.AGENT_RELAY_TRACE === "1" ? tracer(path.join(hub.dir, "trace.jsonl")) : () => {};
  const relay = new Relay({ kind, hub, warn, show: process.env.AGENT_RELAY_SHOW,
    toAgent: (l) => { trace("to agent", l); child.stdin.write(l + "\n"); }, toClient: (l) => { trace("to Air", l); process.stdout.write(l + "\n"); } });
  await relay.start();
  hub.log({ event: "relay started", kind, pid: process.pid, adapter: prog.name });
  readline.createInterface({ input: process.stdin, crlfDelay: Infinity }).on("line", (l) => relay.fromClient(l)).on("close", () => child.stdin.end());
  const lines = readline.createInterface({ input: child.stdout, crlfDelay: Infinity }).on("line", (l) => relay.fromAgent(l));
  child.stdin.on("error", () => {}); process.stdout.on("error", () => child.kill());
  const end = (code) => { relay.stop(); hub.log({ event: "relay ended", kind, pid: process.pid, code }); process.exitCode = code ?? 1; setTimeout(() => process.exit(), 200); };
  child.on("error", (e) => { warn(String(e.message)); end(1); });
  child.on("exit", (code) => { lines.on("close", () => end(code)); setTimeout(() => end(code), 1000).unref(); });
  for (const s of ["SIGINT", "SIGTERM"]) process.on(s, () => child.kill());
}

if (cmd in ADAPTERS || cmd in OWN) await run(cmd);
else if (cmd === "list") {
  const a = hub.agents();
  console.log(hub.paused ? "Messages are PAUSED." : "Messages are on.");
  console.log(a.length ? a.map((x) => `${x.name.padEnd(12)} ${x.status.padEnd(8)} ${x.project}\n             ${x.title}`).join("\n") : "No agents now.");
} else if (cmd === "log") {
  for (const e of hub.history(Number(rest[0]) || 40)) {
    const t = new Date(e.at).toLocaleTimeString("en-GB");
    if (e.event === "sent") console.log(`${t}  ${e.from} -> ${e.to}: ${e.text}`);
    else if (e.event === "delivered") console.log(`${t}     delivered to ${e.to} (${e.how})`);
    else console.log(`${t}  ${e.event} ${[e.agent, e.kind, e.why].filter(Boolean).join(" ")}`);
  }
} else if (cmd === "pause" || cmd === "resume") { hub.pause(cmd === "pause"); console.log(cmd === "pause" ? "Messages are paused." : "Messages are on again."); }
else if (cmd === "send") {
  const [to, ...words] = rest, text = words.join(" ").trim();
  if (!text || text.length > LIMITS.textLength) { console.error("Usage: send <agent> <text>"); process.exit(2); }
  if (!hub.agents().some((a) => a.name === to)) { console.error(`There is no agent "${to}" now. See: list`); process.exit(1); }
  hub.post({ from: "user", to, text }); console.log(`Sent to ${to}.`);
} else { console.error("Usage: agent-relay.mjs codex|agy|grok|copilot|claude|list|log|pause|resume|send <agent> <text>"); process.exit(2); }
