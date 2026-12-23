// node install-air.mjs [codex agy grok copilot ...] [--remove] [--file <acp.json>]
// Adds an agent such as "Codex + messages" to Air's own list of agents, or removes it. One entry per kind; other entries stay as they are.
// Without a kind it does codex only.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
const HERE = path.dirname(fileURLToPath(import.meta.url)), args = process.argv.slice(2), at = args.indexOf("--file");
const file = at >= 0 ? args[at + 1] : path.join(os.homedir(), ".jetbrains", "acp.json");
const KINDS = {
  // No fixed model here: Air reloads a chat after each message, and a model in CODEX_CONFIG would replace the one chosen in Air (test/model-after-reload.mjs).
  codex: { name: "Codex + messages", env: {} },
  agy: { name: "Antigravity + messages", env: {} },
  grok: { name: "Grok + messages", env: {} },
  copilot: { name: "Copilot + messages", env: {} },
};
const kinds = args.filter((a, i) => !a.startsWith("--") && args[i - 1] !== "--file"), want = kinds.length ? kinds : ["codex"];
for (const k of want) if (!KINDS[k]) { console.error(`Unknown kind "${k}". Known: ${Object.keys(KINDS).join(", ")}. Nothing changed.`); process.exit(2); }
const had = fs.existsSync(file), old = had ? fs.readFileSync(file, "utf8") : "";
let d = {}; if (old.trim()) try { d = JSON.parse(old.replace(/^﻿/, "")); } catch { console.error(`${file} is not plain JSON. Nothing changed.`); process.exit(1); }
if (d === null || Array.isArray(d) || typeof d !== "object") { console.error(`${file} has an unexpected form. Nothing changed.`); process.exit(1); }
d.agent_servers ??= {};
const remove = args.includes("--remove");
for (const k of want) {
  const { name, env } = KINDS[k];
  if (remove) delete d.agent_servers[name];
  else d.agent_servers[name] = { command: process.execPath, args: [path.join(HERE, "agent-relay.mjs"), k], env: { AGENT_RELAY_TRACE: "1", ...env }, use_idea_mcp: false, use_custom_mcp: false };
}
if (had) fs.writeFileSync(`${file}.${new Date().toISOString().replace(/[:.]/g, "-")}.bak`, old);
fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, JSON.stringify(d, null, 2) + "\n");
console.log(`${remove ? "Removed" : "Added"} ${want.map((k) => `"${KINDS[k].name}"`).join(", ")} in ${file}${had ? " (a backup is next to it)" : ""}. Restart IDEA.`);
