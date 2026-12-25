#!/usr/bin/env node
/**
 * WhatsApp relay: one always-on process on a home box (kenji-jetson) that holds two linked WhatsApp
 * accounts through Baileys.
 *
 *   main  Kenji's own account: every message it sees is saved to messages/<day>.jsonl (read side).
 *   bot   Kenji's second account: sends notifications, and only ever to the main account (notify side).
 *
 * Commands (state in $WA_RELAY_DIR, default ~/.farplane/whatsapp-relay):
 *   relay.mjs serve                       the service (systemd user unit); HTTP API on 127.0.0.1:$WA_RELAY_PORT
 *   relay.mjs link <main|bot> [--fresh]   ask the service for a QR code; open http://127.0.0.1:8790/link/<acct>
 *   relay.mjs send [--image file]         text on stdin -> bot sends it to the main account
 *   relay.mjs read [--since 24h] [--chat text] [--json]   saved messages, grouped by chat
 *   relay.mjs status                      both accounts: linked, connected, last event, messages in 24 h
 *
 * The API binds to loopback only; reach it from the Mac with `ssh -L 8790:127.0.0.1:8790 kenji-jetson`.
 * Recipient rule: the bot can message the main account and nobody else (no recipient argument exists).
 */

import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

const DIR = process.env.WA_RELAY_DIR || path.join(os.homedir(), ".farplane", "whatsapp-relay");
const PORT = Number(process.env.WA_RELAY_PORT || 8790);
const RETAIN_DAYS = Number(process.env.WA_RELAY_RETAIN_DAYS || 14);
const ACCOUNTS = ["main", "bot"];
const LINK_WINDOW_MS = 10 * 60_000; // an unlinked account makes QR codes only this long after someone asks

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    since: { type: "string", default: "24h" },
    chat: { type: "string" },
    json: { type: "boolean" },
    image: { type: "string" },
    fresh: { type: "boolean" },
  },
});
const [command, arg] = positionals;

const log = (line) => console.log(`${new Date().toISOString()} ${line}`);
const mask = (jid) => (jid ? String(jid).split("@")[0].split(":")[0].replace(/\d(?=\d{2})/g, "*") : null);
const dayOf = (ms) => new Date(ms).toISOString().slice(0, 10);
const msgDir = path.join(DIR, "messages");
const namesFile = path.join(DIR, "names.json");

function sinceMs(text) {
  const m = /^(\d+)\s*([hd])$/.exec(text || "");
  if (!m) throw new Error(`--since wants e.g. 24h or 7d, got ${text}`);
  return Date.now() - Number(m[1]) * (m[2] === "h" ? 3_600_000 : 86_400_000);
}

async function api(method, route, body) {
  const res = await fetch(`http://127.0.0.1:${PORT}${route}`, {
    method,
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  }).catch(() => null);
  if (!res) throw new Error(`relay service not running on 127.0.0.1:${PORT} (systemctl --user status farplane-whatsapp-relay)`);
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error || `relay HTTP ${res.status}`);
  return json;
}

// ---------- read side (works without the service) ----------

function readMessages(fromMs) {
  if (!fs.existsSync(msgDir)) return [];
  const out = [];
  for (const file of fs.readdirSync(msgDir).filter((f) => f.endsWith(".jsonl")).sort()) {
    if (file.slice(0, 10) < dayOf(fromMs)) continue;
    for (const line of fs.readFileSync(path.join(msgDir, file), "utf8").split("\n")) {
      if (!line) continue;
      try {
        const m = JSON.parse(line);
        if (m.ts >= fromMs) out.push(m);
      } catch {}
    }
  }
  return out.sort((a, b) => a.ts - b.ts);
}

function printRead() {
  const names = fs.existsSync(namesFile) ? JSON.parse(fs.readFileSync(namesFile, "utf8")) : {};
  let msgs = readMessages(sinceMs(values.since));
  const chatName = (m) => names[m.chat] || m.chat_name || mask(m.chat);
  if (values.chat) msgs = msgs.filter((m) => chatName(m).toLowerCase().includes(values.chat.toLowerCase()));
  if (values.json) {
    for (const m of msgs) console.log(JSON.stringify({ ...m, chat_name: chatName(m) }));
    return;
  }
  const byChat = new Map();
  for (const m of msgs) byChat.set(m.chat, [...(byChat.get(m.chat) || []), m]);
  const chats = [...byChat.values()].sort((a, b) => b.at(-1).ts - a.at(-1).ts);
  console.log(`# WhatsApp since ${values.since}: ${msgs.length} messages in ${chats.length} chats\n`);
  for (const list of chats) {
    console.log(`## ${chatName(list[0])}${list[0].group ? " (group)" : ""} - ${list.length}`);
    for (const m of list) {
      const who = m.from_me ? "me" : names[m.sender] || m.sender_name || mask(m.sender);
      const at = new Date(m.ts).toLocaleString("en-GB", { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
      console.log(`- ${at} ${who}: ${m.text || `[${m.type}]`}`);
    }
    console.log("");
  }
}

// ---------- the service ----------

async function serve() {
  const { default: makeWASocket, DisconnectReason, jidNormalizedUser, useMultiFileAuthState, Browsers } = await import("@whiskeysockets/baileys");
  const { default: pino } = await import("pino");
  const QRCode = (await import("qrcode")).default;

  fs.mkdirSync(msgDir, { recursive: true, mode: 0o700 });
  fs.chmodSync(DIR, 0o700);
  const names = fs.existsSync(namesFile) ? JSON.parse(fs.readFileSync(namesFile, "utf8")) : {};
  let namesDirty = false;
  const setName = (jid, name) => {
    if (!jid || !name || names[jid] === name) return;
    names[jid] = name;
    namesDirty = true;
  };
  setInterval(() => {
    if (!namesDirty) return;
    fs.writeFileSync(namesFile, JSON.stringify(names), { mode: 0o600 });
    namesDirty = false;
  }, 5000).unref();

  const seen = new Set(readMessages(Date.now() - 3 * 86_400_000).map((m) => `${m.chat}/${m.id}`));
  const prune = () => {
    const keep = dayOf(Date.now() - RETAIN_DAYS * 86_400_000);
    for (const f of fs.readdirSync(msgDir)) if (f.endsWith(".jsonl") && f.slice(0, 10) < keep) fs.rmSync(path.join(msgDir, f));
  };
  prune();
  setInterval(prune, 6 * 3_600_000).unref();

  const unwrap = (message) => {
    let m = message || {};
    for (let i = 0; i < 4; i++) {
      const inner = m.ephemeralMessage?.message || m.viewOnceMessage?.message || m.viewOnceMessageV2?.message || m.documentWithCaptionMessage?.message || m.editedMessage?.message;
      if (!inner) break;
      m = inner;
    }
    return m;
  };
  const textOf = (m) =>
    m.conversation || m.extendedTextMessage?.text || m.imageMessage?.caption || m.videoMessage?.caption || m.documentMessage?.caption || m.pollCreationMessage?.name || m.reactionMessage?.text || "";
  const typeOf = (m) => Object.keys(m).find((k) => k !== "messageContextInfo" && k !== "senderKeyDistributionMessage") || "unknown";

  const groupNames = new Map();
  const state = Object.fromEntries(ACCOUNTS.map((a) => [a, { sock: null, connected: false, me: null, lastEvent: null, qr: null, wantLinkUntil: 0, starting: false }]));

  function store(acct, raw) {
    const jid = raw.key?.remoteJid;
    if (!jid || jid === "status@broadcast" || jid.endsWith("@newsletter") || !raw.message) return;
    const m = unwrap(raw.message);
    const type = typeOf(m);
    if (type === "protocolMessage" || type === "senderKeyDistributionMessage") return;
    const id = raw.key.id;
    if (!id || seen.has(`${jid}/${id}`)) return;
    seen.add(`${jid}/${id}`);
    const group = jid.endsWith("@g.us");
    const sender = raw.key.fromMe ? state[acct].me : group ? raw.key.participant || raw.participant : jid;
    if (!raw.key.fromMe && raw.pushName) setName(group ? sender : jid, raw.pushName);
    const ts = Number(raw.messageTimestamp || 0) * 1000 || Date.now();
    const row = { id, ts, chat: jid, group, sender, sender_name: raw.key.fromMe ? "me" : raw.pushName || null, from_me: !!raw.key.fromMe, type: type.replace(/Message$/, ""), text: textOf(m).slice(0, 4000) };
    if (group && !groupNames.has(jid) && state[acct].sock) {
      groupNames.set(jid, null);
      state[acct].sock.groupMetadata(jid).then((g) => setName(jid, g.subject)).catch(() => {});
    }
    fs.appendFileSync(path.join(msgDir, `${dayOf(ts)}.jsonl`), JSON.stringify(row) + "\n", { mode: 0o600 });
  }

  async function start(acct, { fresh = false } = {}) {
    const st = state[acct];
    if (st.starting) return;
    st.starting = true;
    const sessionDir = path.join(DIR, "sessions", acct);
    if (fresh) {
      const old = st.sock;
      Object.assign(st, { sock: null, qr: null, connected: false, me: null });
      clearTimeout(st.retry);
      st.retry = null;
      try { old?.end(undefined); } catch {}
      fs.rmSync(sessionDir, { recursive: true, force: true });
    }
    fs.mkdirSync(sessionDir, { recursive: true, mode: 0o700 });
    let auth = await useMultiFileAuthState(sessionDir);
    const linked = () => !!auth.state.creds.me;
    if (!linked() && Date.now() > st.wantLinkUntil) {
      st.starting = false;
      st.lastEvent = "not linked";
      return; // waits for /link/<acct>
    }
    // A half-finished link leaves creds WhatsApp rejects: each new link attempt starts clean.
    if (!linked()) {
      fs.rmSync(sessionDir, { recursive: true, force: true });
      fs.mkdirSync(sessionDir, { recursive: true, mode: 0o700 });
      auth = await useMultiFileAuthState(sessionDir);
    }
    const sock = makeWASocket({
      auth: auth.state,
      logger: pino({ level: "silent" }),
      browser: Browsers?.ubuntu ? Browsers.ubuntu(acct === "main" ? "Farplane reader" : "Farplane notify") : ["Farplane", "Chrome", "1.0"],
      markOnlineOnConnect: false,
      syncFullHistory: false,
    });
    st.sock = sock;
    st.starting = false;
    sock.ev.on("creds.update", auth.saveCreds);
    sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
      if (sock !== st.sock) return; // a relink already replaced this socket
      if (qr) {
        const image = await QRCode.toDataURL(qr, { width: 420, margin: 2 });
        if (sock !== st.sock) return;
        st.qr = image;
        st.lastEvent = "showing QR code";
      }
      if (connection === "open") {
        st.connected = true;
        st.qr = null;
        st.wantLinkUntil = 0;
        st.me = sock.user?.id ? jidNormalizedUser(sock.user.id) : null;
        st.lastEvent = `connected ${new Date().toISOString()}`;
        st.delay = 1000;
        log(`${acct}: connected as ${mask(st.me)}`);
      }
      if (connection === "close") {
        // Drop the dead socket and its QR code, so the link page can never show a code nobody answers.
        Object.assign(st, { sock: null, qr: null, connected: false });
        const code = lastDisconnect?.error?.output?.statusCode;
        st.lastEvent = `disconnected (${code ?? "?"}) ${new Date().toISOString()}`;
        log(`${acct}: disconnected (${code ?? "?"})`);
        if (code === DisconnectReason.loggedOut) {
          fs.renameSync(sessionDir, `${sessionDir}.logged-out-${Date.now()}`);
          st.lastEvent = "logged out by WhatsApp: link again";
          st.me = null;
          return;
        }
        if (code === DisconnectReason.connectionReplaced) {
          st.lastEvent = "replaced by another copy of this session: stopped";
          return;
        }
        // Only a failed connection of a linked account backs off. An unscanned QR code timing out is not a
        // failure, and "restart required" (sent right after a scan) must be answered at once: WhatsApp drops
        // a new link that takes about a minute to come back.
        const restart = code === DisconnectReason.restartRequired;
        const wait = restart ? 0 : linked() ? (st.delay = Math.min((st.delay || 1000) * 2, 60_000)) : 1000;
        st.retry = setTimeout(() => {
          st.retry = null;
          void start(acct);
        }, wait);
      }
    });
    if (acct !== "main") return;
    sock.ev.on("messages.upsert", ({ messages }) => messages.forEach((m) => store(acct, m)));
    sock.ev.on("messaging-history.set", ({ messages = [], chats = [], contacts = [] }) => {
      for (const c of chats) setName(c.id, c.name);
      for (const c of contacts) setName(c.id, c.name || c.notify);
      for (const m of messages) store(acct, m);
    });
    sock.ev.on("contacts.upsert", (contacts) => contacts.forEach((c) => setName(c.id, c.name || c.notify)));
    sock.ev.on("groups.upsert", (groups) => groups.forEach((g) => setName(g.id, g.subject)));
  }

  const ownerJid = () => {
    if (state.main.me) return state.main.me;
    try {
      const creds = JSON.parse(fs.readFileSync(path.join(DIR, "sessions", "main", "creds.json"), "utf8"));
      return creds.me?.id ? jidNormalizedUser(creds.me.id) : null;
    } catch {
      return null;
    }
  };

  const page = (acct) => {
    const st = state[acct];
    const body = st.connected
      ? `<h2>${acct}: linked ✓</h2><p>Connected as ${mask(st.me)}. You can close this page.</p>`
      : st.qr
        ? `<h2>Link the ${acct === "main" ? "MAIN Kenji account (the one to read)" : "OTHER Kenji account (the sender)"}</h2><p>WhatsApp → Settings → Linked devices → Link a device, then scan. The code changes every ~20 s; this page refreshes itself.</p><img src="${st.qr}" width="420" height="420">`
        : `<h2>${acct}: preparing a QR code…</h2><p>${st.lastEvent || ""}</p>`;
    return `<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="4"><title>WhatsApp relay · ${acct}</title><body style="font-family:system-ui;margin:40px;background:#f4f4f2;color:#222">${body}</body>`;
  };

  const server = http.createServer(async (req, res) => {
    const send = (code, obj, type = "application/json") => {
      res.writeHead(code, { "content-type": type });
      res.end(type === "application/json" ? JSON.stringify(obj) : obj);
    };
    try {
      const url = new URL(req.url, "http://x");
      const linkMatch = /^\/link\/(main|bot)$/.exec(url.pathname);
      if (linkMatch) {
        const acct = linkMatch[1];
        const st = state[acct];
        const fresh = url.searchParams.get("fresh") === "1" && req.method === "POST";
        if (!st.connected || fresh) {
          st.wantLinkUntil = Date.now() + LINK_WINDOW_MS; // an open page keeps asking, so its code stays live
          if (fresh || (!st.sock && !st.retry && !st.starting)) void start(acct, { fresh });
        }
        return req.method === "POST" ? send(200, { ok: true, open: `http://127.0.0.1:${PORT}/link/${acct}` }) : send(200, page(acct), "text/html; charset=utf-8");
      }
      if (url.pathname === "/status") {
        const day = readMessages(Date.now() - 86_400_000);
        return send(200, {
          accounts: Object.fromEntries(ACCOUNTS.map((a) => [a, { connected: state[a].connected, me: mask(state[a].me), last_event: state[a].lastEvent }])),
          owner: mask(ownerJid()),
          messages_24h: day.length,
          chats_24h: new Set(day.map((m) => m.chat)).size,
        });
      }
      if (url.pathname === "/send" && req.method === "POST") {
        let raw = "";
        for await (const chunk of req) raw += chunk;
        const { text, image_path } = JSON.parse(raw || "{}");
        if (!text?.trim() && !image_path) return send(400, { error: "empty message" });
        const to = ownerJid();
        if (!to) return send(409, { error: "main account not linked: the bot only sends to the main account" });
        if (!state.bot.connected) return send(503, { error: `bot account not connected (${state.bot.lastEvent || "never linked"})` });
        const content = image_path ? { image: fs.readFileSync(image_path), caption: text || undefined } : { text };
        const sent = await state.bot.sock.sendMessage(to, content);
        log(`bot: sent ${image_path ? "image" : "text"} to owner`);
        return send(200, { ok: true, message_id: sent?.key?.id ?? null, to: mask(to) });
      }
      send(404, { error: "not found" });
    } catch (e) {
      send(500, { error: String(e?.message || e) });
    }
  });
  server.listen(PORT, "127.0.0.1", () => log(`relay API on 127.0.0.1:${PORT}`));

  for (const acct of ACCOUNTS) await start(acct);
  for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => process.exit(0));
}

// ---------- CLI ----------

try {
  if (command === "serve") await serve();
  else if (command === "read") printRead();
  else if (command === "status") console.log(JSON.stringify(await api("GET", "/status"), null, 2));
  else if (command === "link" && ACCOUNTS.includes(arg)) {
    const r = await api("POST", `/link/${arg}${values.fresh ? "?fresh=1" : ""}`);
    console.log(`QR page: ${r.open} (from the Mac: ssh -L ${PORT}:127.0.0.1:${PORT} kenji-jetson)`);
  } else if (command === "send") {
    const text = fs.readFileSync(0, "utf8").trim();
    const r = await api("POST", "/send", { text, image_path: values.image ? path.resolve(values.image) : undefined });
    console.log(JSON.stringify(r));
  } else {
    console.error("Usage: relay.mjs serve | link <main|bot> [--fresh] | send [--image f] < text | read [--since 24h] [--chat x] [--json] | status");
    process.exit(2);
  }
} catch (e) {
  console.error(String(e?.message || e));
  process.exit(1);
}
