// A pretend ACP agent. A prompt "work 800" runs 800 ms. It keeps what it was told and tells it on "tell".
import readline from "node:readline";
import { spawn } from "node:child_process";
const out = (m) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n");
const sessions = new Map(); let n = 0;
const row = (s, state) => ({ sessionId: s.id, cwd: "x", title: "t", updatedAt: s.at, _meta: { jetbrains: { air: { lastPromptAt: s.at, state } } } });
const changed = (s, state) => out({ method: "_session/list/changes", params: { subscriptionId: "sub", sessions: [row(s, state)], removed: [] } });
const text = (p) => p.prompt.map((b) => b.text).join("");
const chunk = (id, t) => out({ method: "session/update", params: { sessionId: id, update: { sessionUpdate: "agent_message_chunk", content: { type: "text", text: t } } } });
function tool(s, name, args) { // calls a tool of the relay the way a real agent does
  return new Promise((ok) => {
    const c = spawn(s.mcp.command, s.mcp.args, { env: { ...process.env, ...Object.fromEntries(s.mcp.env.map((e) => [e.name, e.value])) }, stdio: ["pipe", "pipe", "inherit"] });
    readline.createInterface({ input: c.stdout }).on("line", (l) => { const m = JSON.parse(l); if (m.id === 2) { ok(m.result.content[0].text); c.stdin.end(); } });
    c.stdin.write(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: {} }) + "\n" + JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name, arguments: args } }) + "\n");
  });
}
readline.createInterface({ input: process.stdin }).on("line", async (line) => {
  const m = JSON.parse(line), p = m.params ?? {}, s = sessions.get(p.sessionId);
  switch (m.method) {
    case "initialize": return out({ id: m.id, result: { protocolVersion: Number(process.env.FAKE_VERSION ?? 1), agentCapabilities: {}, _meta: process.env.FAKE_STEER === "0" ? {} : { steering: { supported: true } } } });
    case "session/new": case "session/load": {
      const id = p.sessionId ?? `s${process.pid}-${++n}`;
      sessions.set(id, { at: "t0", ...sessions.get(id), id, mcp: p.mcpServers.find((x) => x.name === "agents"), servers: p.mcpServers.length, heard: sessions.get(id)?.heard ?? [], turn: null });
      return out({ id: m.id, result: m.method === "session/new" ? { sessionId: id } : {} });
    }
    case "_session/steering": if (!s.turn) return out({ id: m.id, result: { outcome: "promptRequired", reason: "noRunningTurn" } });
      s.heard.push({ how: "steer", text: text(p) }); return out({ id: m.id, result: { outcome: "injected" } });
    case "session/cancel": return s.turn?.(true);
    case "session/close": s.turn?.(true); return out({ id: m.id, result: {} });
    case "session/list": return out({ id: m.id, result: { sessions: [...sessions.values()].map((x) => row(x, x.turn ? "running" : "idle")) } });
    case "session/prompt": {
      const t = text(p);
      if (s.turn) return out({ id: m.id, error: { code: -32000, message: "two turns at once" } });
      if (process.env.FAKE_FAIL && t.includes("[Message from another agent")) return out({ id: m.id, error: { code: -32000, message: "model not available" } });
      s.heard.push({ how: "prompt", text: t }); s.at = new Date().toISOString(); changed(s, "running");
      if (t === "tell") { chunk(s.id, JSON.stringify(s.heard)); return out({ id: m.id, result: { stopReason: "end_turn" } }); }
      if (t.startsWith("ask ")) { // a question from Hoghm's panel: a word before a tool, the tool, the answer
        chunk(s.id, "I look first."); out({ method: "session/update", params: { sessionId: s.id, update: { sessionUpdate: "tool_call", toolCallId: "t", title: "look", kind: "read", status: "completed" } } });
        await new Promise((ok) => setTimeout(ok, Number(/wait (\d+)/.exec(t)?.[1] ?? 10)));
        if (!t.includes("say nothing")) { chunk(s.id, "The answer "); chunk(s.id, "to: " + t.slice(4)); }
        return out({ id: m.id, result: { stopReason: "end_turn" } }); }
      if (t.startsWith("{")) { const c = JSON.parse(t); for (let i = 0; i < (c.times ?? 1); i++) chunk(s.id, await tool(s, c.tool, c.args) + "\n"); return out({ id: m.id, result: { stopReason: "end_turn" } }); }
      const ms = Number(/^work (\d+)/.exec(t)?.[1] ?? (t.includes("[Message from") ? Number(process.env.FAKE_REPLY_MS ?? 50) : 10));
      const cancelled = await new Promise((ok) => { s.turn = ok; setTimeout(() => ok(false), ms); });
      s.turn = null; s.heard.push({ how: cancelled ? "CUT OFF" : "finished", text: "" }); chunk(s.id, `done ${t.slice(0, 20)}`); return out({ id: m.id, result: { stopReason: cancelled ? "cancelled" : "end_turn" } });
    }
    default: if (m.id !== undefined && m.method) out({ id: m.id, result: { echo: p } });
  }
}).on("close", () => process.exit(0));
