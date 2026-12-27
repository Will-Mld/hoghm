// The hub: a folder on this PC. No server, no ports. Messages stay on disk until they are delivered.
//   agents/<name>.json   who is there (written by the relay that runs the agent)
//   inbox/<name>/*.json  messages that wait for this agent
//   log.jsonl            everything that happened
//   open/<name>.json     every chat that is open in Air, also one that the others don't see
//   PAUSED               while this file exists, nothing is sent or delivered
import fs from "node:fs";
import path from "node:path";
import { randomUUID, createHash } from "node:crypto";

export const LIMITS = { textLength: 8000, sentSinceUser: 10, staleMs: 15000 };

const NAME = /^[a-z][a-z0-9-]{1,40}$/;

export function projectKey(cwd) {
  let real = String(cwd ?? "");
  if (process.platform !== "win32" && real) try { real = fs.realpathSync(real); } catch { /* the folder is not there now */ } // the same folder can also be reached through a link
  const p = real.replace(/\\/g, "/").replace(/\/+$/, "");
  return /^[a-z]:/i.test(p) ? p.toLowerCase() : p;
}

export function agentName(kind, sessionId) {
  return `${kind}-${createHash("sha256").update(String(sessionId)).digest("hex").slice(0, 4)}`;
}

export class Hub {
  constructor(dir) {
    this.dir = path.resolve(dir);
    for (const d of ["agents", "inbox", "open"]) fs.mkdirSync(path.join(this.dir, d), { recursive: true });
    this.seq = 0;
  }
  get paused() { return fs.existsSync(path.join(this.dir, "PAUSED")); }
  pause(on) {
    const f = path.join(this.dir, "PAUSED");
    if (on) fs.writeFileSync(f, new Date().toISOString() + "\n"); else fs.rmSync(f, { force: true });
    this.log({ event: on ? "paused" : "resumed" });
  }
  log(entry) {
    try { fs.appendFileSync(path.join(this.dir, "log.jsonl"), JSON.stringify({ at: new Date().toISOString(), ...entry }) + "\n"); }
    catch { /* a full disk or a locked log must never stop an agent */ }
  }
  #write(file, value) {
    const tmp = `${file}.${process.pid}.${++this.seq}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(value, null, 1));
    for (let i = 0; ; i++) {
      try { fs.renameSync(tmp, file); return; }
      catch (e) {
        // Windows refuses a rename for a moment while another process reads the file.
        if (i >= 20 || !["EPERM", "EACCES", "EBUSY"].includes(e.code)) { fs.rmSync(tmp, { force: true }); throw e; }
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10);
      }
    }
  }
  #read(file) { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return null; } }
  check(name) { if (!NAME.test(name ?? "")) throw new Error(`"${name}" is not the name of an agent`); return name; }

  register(entry) { this.#write(path.join(this.dir, "agents", `${this.check(entry.name)}.json`), { ...entry, seen: Date.now() }); }
  unregister(name) { fs.rmSync(path.join(this.dir, "agents", `${this.check(name)}.json`), { force: true }); }
  opened(name, session) { this.#write(path.join(this.dir, "open", `${this.check(name)}.json`), { name, session, pid: process.pid, seen: Date.now() }); }
  closed(name) { fs.rmSync(path.join(this.dir, "open", `${this.check(name)}.json`), { force: true }); }
  agents(project) {
    const out = [];
    for (const f of fs.readdirSync(path.join(this.dir, "agents"))) {
      if (!f.endsWith(".json")) continue;
      const a = this.#read(path.join(this.dir, "agents", f));
      if (!a || Date.now() - a.seen > LIMITS.staleMs) continue;
      if (project === undefined || a.project === project) out.push(a);
    }
    return out.sort((x, y) => x.name.localeCompare(y.name));
  }

  // question: the sender wants the end of the turn as an answer (Hoghm's console). replyTo: this is such an answer. problem: why there is none.
  post({ from, fromTitle, to, text, system, replyTo, problem }) {
    const dir = path.join(this.dir, "inbox", this.check(to));
    fs.mkdirSync(dir, { recursive: true });
    const id = `${String(Date.now()).padStart(14, "0")}-${String(++this.seq).padStart(5, "0")}-${randomUUID().slice(0, 8)}`;
    const m = { id, at: new Date().toISOString(), from, fromTitle, to, text, ...(system ? { system: true } : {}), ...(replyTo ? { replyTo } : {}), ...(problem ? { problem } : {}) };
    this.#write(path.join(dir, `${id}.json`), m);
    this.log({ event: "sent", id, from, to, text });
    return m;
  }
  waiting(name, max = 5) {
    let files;
    try { files = fs.readdirSync(path.join(this.dir, "inbox", this.check(name))); } catch { return []; }
    return files.filter((f) => f.endsWith(".json")).sort().slice(0, max)
      .map((f) => this.#read(path.join(this.dir, "inbox", name, f))).filter(Boolean);
  }
  done(name, messages, how) {
    for (const m of messages) {
      fs.rmSync(path.join(this.dir, "inbox", this.check(name), `${m.id}.json`), { force: true });
      this.log({ event: "delivered", id: m.id, from: m.from, to: name, how });
    }
  }
  history(max = 50) {
    try {
      return fs.readFileSync(path.join(this.dir, "log.jsonl"), "utf8").trimEnd().split("\n").slice(-max)
        .map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
    } catch { return []; }
  }
}
