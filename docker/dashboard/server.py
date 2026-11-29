#!/usr/bin/env python3
"""Solo45CK dashboard. Reads the files the local CKPool process writes and
the Umbrel node's height. It never talks to solo.ckpool.org, and it never
submits shares or blocks."""

import json
import os
import signal
import threading
import time
import urllib.request
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG_DIR = os.environ.get("LOG_DIR", "/data/logs")
BOOT = os.environ.get("BOOT_FILE", "/data/boot.json")
PORT = int(os.environ.get("DASHBOARD_PORT", "8080"))
STRATUM_PORT = os.environ.get("STRATUM_PORT", "3345")
HOST_NAME = os.environ.get("DEVICE_DOMAIN_NAME", "umbrel.local")
POOL_SIG = os.environ.get("POOL_SIG", "/Solo45CK/")
DONATION = os.environ.get("DONATION", "0")


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pool_status():
    path = os.path.join(LOG_DIR, "pool", "pool.status")
    merged = {}
    age = None
    try:
        st = os.stat(path)
        age = max(0, time.time() - st.st_mtime)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    merged.update(obj)
    except OSError:
        pass
    return merged, age


def users():
    folder = os.path.join(LOG_DIR, "users")
    found = []
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        data = read_json(path)
        if not isinstance(data, dict):
            continue
        data["user"] = name
        found.append(data)
    found.sort(key=lambda u: hs_value(u.get("hashrate1m")), reverse=True)
    return found


def hs_value(text):
    s = str(text or "0").strip()
    mult = {"K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18}
    if not s or s == "0":
        return 0.0
    unit = s[-1]
    try:
        if unit in mult:
            return float(s[:-1]) * mult[unit]
        return float(s)
    except ValueError:
        return 0.0


def blocks():
    """Confirmed solves CKPool logged, newest last in the file, returned newest first."""
    path = os.path.join(LOG_DIR, "ckpool.log")
    out = []
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if size > 400_000:
                f.seek(size - 400_000)
                f.readline()
            for line in f:
                if "Solved and confirmed block" in line or "FAILED TO SUBMIT BLOCK" in line:
                    out.append(line.strip())
    except OSError:
        pass
    # Also note saved block hex, in case the node was down and the log line scrolled away.
    saved = []
    try:
        for name in os.listdir(LOG_DIR):
            if name.startswith("block-") and name.endswith(".hex"):
                saved.append(name)
    except OSError:
        pass
    saved.sort()
    return out[-40:][::-1], saved[-20:][::-1]


def node_height():
    host = os.environ.get("BITCOIN_RPC_HOST", "").strip()
    port = os.environ.get("BITCOIN_RPC_PORT", "8332").strip() or "8332"
    user = os.environ.get("BITCOIN_RPC_USER", "")
    password = os.environ.get("BITCOIN_RPC_PASS", "")
    if host.startswith("http://"):
        host = host[7:]
    elif host.startswith("https://"):
        host = host[8:]
    host = host.split("/")[0]
    if ":" in host:
        host = host.rsplit(":", 1)[0]
    if not host or not user:
        return None, "RPC settings are not in the environment"
    url = "http://%s:%s/" % (host, port)
    token = base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
    body = json.dumps({
        "jsonrpc": "1.0", "id": "solo45ck", "method": "getblockchaininfo", "params": [],
    }).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Authorization": "Basic " + token,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            payload = json.loads(res.read().decode())
    except Exception as exc:
        return None, str(exc)
    if payload.get("error"):
        return None, str(payload["error"])
    info = payload.get("result") or {}
    return {
        "blocks": info.get("blocks"),
        "headers": info.get("headers"),
        "verification": (info.get("verificationprogress") or 0),
        "initialblockdownload": bool(info.get("initialblockdownload")),
    }, None


_NODE = {"info": None, "error": "not checked yet"}
_NODE_LOCK = threading.Lock()


def node_loop():
    """RPC stays off the request path. A slow node must not hang the page."""
    while True:
        info, err = node_height()
        with _NODE_LOCK:
            _NODE["info"] = info
            _NODE["error"] = err
        time.sleep(8)


def cached_node():
    with _NODE_LOCK:
        return _NODE["info"], _NODE["error"]


def tail_text(path, lines=30, max_bytes=12000):
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                f.readline()
            data = f.read().splitlines()
        return "\n".join(data[-lines:])
    except OSError:
        return ""


def snapshot():
    pool, age = pool_status()
    height, node_err = cached_node()
    found, saved = blocks()
    boot = read_json(BOOT) or {}
    alive = age is not None and age < 150
    console = ""
    if not alive:
        console = "\n".join(part for part in (
            tail_text(os.path.join(LOG_DIR, "ckpool.console")),
            tail_text(os.path.join(LOG_DIR, "ckpool.log"), lines=15),
        ) if part)
    return {
        "now": time.time(),
        "host": HOST_NAME,
        "stratum_port": int(STRATUM_PORT) if str(STRATUM_PORT).isdigit() else STRATUM_PORT,
        "fee_percent": DONATION,
        "coinbase_tag": POOL_SIG,
        "ckpool_alive": alive,
        "status_age_s": age,
        "boot": boot,
        "pool": pool,
        "users": users(),
        "blocks": found,
        "saved_blocks": saved,
        "node": height,
        "node_error": node_err,
        "console": console,
        "engine": "ckpool bb7991c (solo, -B)",
    }


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solo45CK</title>
<style>
  :root {
    --bg: #101310;
    --card: #181c18;
    --line: #2a322b;
    --text: #e8efe6;
    --muted: #8d9a8c;
    --gold: #e2a53a;
    --green: #3ddc97;
    --red: #e15d4c;
    --dim: #6c786c;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font: 15px/1.45 ui-sans-serif, system-ui, sans-serif;
  }
  header, main { width: min(1100px, calc(100% - 32px)); margin: 0 auto; }
  header { display: flex; justify-content: space-between; align-items: flex-end; padding: 28px 0 16px; gap: 16px; }
  h1 { font-size: 22px; font-weight: 650; margin: 0; letter-spacing: -0.02em; }
  h1 span { color: var(--gold); }
  .sub { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .live { display: flex; align-items: center; gap: 8px; color: var(--muted); font-size: 13px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--dim); }
  .dot.on { background: var(--green); box-shadow: 0 0 0 4px rgba(61,220,151,.15); }
  .dot.wait { background: var(--gold); }
  .dot.off { background: var(--red); }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px; }
  .connect { display: grid; grid-template-columns: 1.4fr repeat(3, 1fr); gap: 12px; }
  .k { color: var(--dim); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; }
  .v { margin-top: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 14px; word-break: break-all; }
  button.copy {
    margin-top: 8px; background: transparent; color: var(--gold); border: 1px solid var(--line);
    border-radius: 8px; padding: 4px 8px; cursor: pointer; font: inherit; font-size: 12px;
  }
  .hero { display: grid; grid-template-columns: 1.3fr repeat(4, 1fr); gap: 12px; margin-top: 12px; }
  .big { font-family: ui-monospace, Menlo, monospace; font-size: 40px; letter-spacing: -0.03em; color: var(--gold); }
  .big small { font-size: 16px; color: var(--muted); margin-left: 4px; }
  .win { font-family: ui-monospace, Menlo, monospace; font-size: 22px; margin-top: 6px; }
  .meta { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 12px; }
  .meta .win { font-size: 18px; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  th { text-align: left; color: var(--dim); font-size: 11px; letter-spacing: .06em; text-transform: uppercase; font-weight: 600; padding: 8px 8px; border-bottom: 1px solid var(--line); }
  td { padding: 9px 8px; border-bottom: 1px solid #222822; font-variant-numeric: tabular-nums; vertical-align: top; }
  td.mono, .mono { font-family: ui-monospace, Menlo, monospace; font-size: 13px; }
  tr.idle td { color: var(--dim); }
  h2 { font-size: 15px; margin: 22px 0 8px; font-weight: 650; }
  .note { color: var(--muted); font-size: 13px; }
  pre.console {
    display: none; white-space: pre-wrap; word-break: break-word;
    background: #141814; border: 1px solid var(--line); border-radius: 14px;
    padding: 10px 12px; color: var(--muted); font: 12px/1.4 ui-monospace, Menlo, monospace;
    max-height: 180px; overflow: auto; margin: 8px 0 0;
  }
  .warn { color: var(--gold); }
  .bad { color: var(--red); }
  ul.blocks { list-style: none; padding: 0; margin: 8px 0 0; }
  ul.blocks li { font-family: ui-monospace, Menlo, monospace; font-size: 12px; padding: 6px 0; border-bottom: 1px solid #222822; color: var(--muted); }
  footer { color: var(--dim); font-size: 12px; padding: 22px 0 40px; }
  @media (max-width: 800px) {
    .connect, .hero, .meta { grid-template-columns: 1fr 1fr; }
    .big { font-size: 32px; }
  }
</style>
</head>
<body>
<header>
  <div>
    <h1>Solo<span>45</span>CK</h1>
    <div class="sub">Your Umbrel node. Solo mining. The block pays the address in the username.</div>
  </div>
  <div class="live"><span id="dot" class="dot"></span><span id="live">loading</span></div>
</header>
<main>
  <section class="card connect">
    <div>
      <div class="k">Stratum</div>
      <div class="v" id="url">—</div>
      <button class="copy" id="copy">Copy URL</button>
    </div>
    <div><div class="k">Port</div><div class="v" id="port">3345</div></div>
    <div><div class="k">Username</div><div class="v">yourAddress.worker</div></div>
    <div><div class="k">Password</div><div class="v">x</div></div>
  </section>
  <p class="note" id="boot"></p>
  <pre class="console" id="console"></pre>

  <section class="hero">
    <div class="card">
      <div class="k">Hashrate 1 minute</div>
      <div class="big" id="h1">—</div>
    </div>
    <div class="card"><div class="k">5 min</div><div class="win" id="h5">—</div></div>
    <div class="card"><div class="k">1 hour</div><div class="win" id="h1h">—</div></div>
    <div class="card"><div class="k">1 day</div><div class="win" id="h1d">—</div></div>
    <div class="card"><div class="k">7 day</div><div class="win" id="h7">—</div></div>
  </section>

  <section class="meta">
    <div class="card"><div class="k">Node height</div><div class="win" id="height">—</div><div class="note" id="ibd"></div></div>
    <div class="card"><div class="k">Workers</div><div class="win" id="workers">—</div></div>
    <div class="card"><div class="k">Best share</div><div class="win" id="best">—</div><div class="note">highest this run / ever is per worker</div></div>
    <div class="card"><div class="k">Round vs network</div><div class="win" id="effort">—</div><div class="note">accepted share difficulty, CKPool's own percent</div></div>
  </section>

  <h2>Workers</h2>
  <div class="card" style="padding: 8px 12px 12px; overflow-x: auto">
    <table>
      <thead>
        <tr>
          <th>Worker</th><th>1m</th><th>5m</th><th>1h</th><th>1d</th><th>7d</th>
          <th>Shares</th><th>Best</th><th>Best ever</th><th>Last share</th>
        </tr>
      </thead>
      <tbody id="rows"><tr><td class="note" colspan="10">No shares yet. Point a miner at the stratum URL above.</td></tr></tbody>
    </table>
  </div>

  <h2>Blocks</h2>
  <div class="card">
    <div class="note">A confirmed line means your node accepted the block. A saved <span class="mono">block-*.hex</span> is a block CKPool still has on disk.</div>
    <ul class="blocks" id="blocks"><li>None yet.</li></ul>
  </div>
  <footer id="foot"></footer>
</main>
<script>
const $ = (id) => document.getElementById(id);

function ago(ts) {
  if (!ts) return "—";
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m";
  if (s < 86400) return Math.floor(s / 3600) + "h";
  return Math.floor(s / 86400) + "d";
}

function num(n) {
  if (n === undefined || n === null || n === "") return "—";
  const x = Number(n);
  if (!isFinite(x)) return String(n);
  if (x >= 1e12) return (x / 1e12).toFixed(2) + "T";
  if (x >= 1e9) return (x / 1e9).toFixed(2) + "G";
  if (x >= 1e6) return (x / 1e6).toFixed(2) + "M";
  if (x >= 1000) return Math.round(x).toLocaleString();
  return (Math.round(x * 100) / 100).toString();
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
    return "&#" + c.charCodeAt(0) + ";";
  });
}

async function tick() {
  let data;
  try {
    const res = await fetch(new URL("api/status", location.href), { cache: "no-store", credentials: "same-origin" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    data = await res.json();
  } catch (err) {
    const seen = $("height").textContent && $("height").textContent !== "—";
    $("live").textContent = seen ? "status not updating" : "dashboard unreachable";
    $("dot").className = "dot off";
    return;
  }
  const pool = data.pool || {};
  const alive = !!data.ckpool_alive;
  $("dot").className = "dot " + (alive ? "on" : (data.boot && data.boot.phase === "waiting-for-node" ? "wait" : "off"));
  $("live").textContent = alive ? "ckpool live" : ((data.boot && data.boot.detail) || "ckpool not reporting");
  const host = data.host || location.hostname;
  const port = data.stratum_port || 3345;
  $("url").textContent = "stratum+tcp://" + host + ":" + port;
  $("port").textContent = port;
  $("h1").innerHTML = esc(pool.hashrate1m || "0") + "<small>H/s</small>";
  $("h5").textContent = pool.hashrate5m || "—";
  $("h1h").textContent = pool.hashrate1hr || "—";
  $("h1d").textContent = pool.hashrate1d || "—";
  $("h7").textContent = pool.hashrate7d || "—";
  const node = data.node;
  if (node && node.blocks != null) {
    $("height").textContent = Number(node.blocks).toLocaleString();
    const behind = (node.headers || 0) - node.blocks;
    $("ibd").textContent = node.initialblockdownload
      ? ("still syncing, " + behind.toLocaleString() + " headers ahead")
      : "synced";
  } else {
    $("height").textContent = "—";
    $("ibd").textContent = data.node_error ? "node not answering" : "";
  }
  $("workers").textContent = pool.Workers != null ? pool.Workers : "0";
  $("best").textContent = num(pool.bestshare);
  $("effort").textContent = pool.diff != null ? (Number(pool.diff).toFixed(2) + "%") : "—";
  const boot = data.boot || {};
  $("boot").textContent = boot.detail && !alive ? boot.detail : "";
  $("boot").className = boot.phase === "error" ? "note bad" : "note warn";
  const consoleText = data.console || "";
  $("console").textContent = consoleText;
  $("console").style.display = consoleText ? "block" : "none";

  const rows = [];
  for (const user of data.users || []) {
    const workers = user.worker || [];
    if (!workers.length) {
      workers.push({
        workername: user.user, hashrate1m: user.hashrate1m, hashrate5m: user.hashrate5m,
        hashrate1hr: user.hashrate1hr, hashrate1d: user.hashrate1d, hashrate7d: user.hashrate7d,
        shares: user.shares, bestshare: user.bestshare, bestever: user.bestever, lastshare: user.lastshare,
      });
    }
    for (const w of workers) {
      const idle = !w.hashrate1m || w.hashrate1m === "0";
      rows.push(`<tr class="${idle ? "idle" : ""}">
        <td class="mono">${esc(w.workername)}</td>
        <td>${esc(w.hashrate1m || "0")}</td>
        <td>${esc(w.hashrate5m || "0")}</td>
        <td>${esc(w.hashrate1hr || "0")}</td>
        <td>${esc(w.hashrate1d || "0")}</td>
        <td>${esc(w.hashrate7d || "0")}</td>
        <td>${num(w.shares)}</td>
        <td>${num(w.bestshare)}</td>
        <td>${num(w.bestever)}</td>
        <td>${ago(w.lastshare)}</td>
      </tr>`);
    }
  }
  $("rows").innerHTML = rows.join("") || `<tr><td class="note" colspan="10">No shares yet. Point a miner at the stratum URL above. Username must be a real Bitcoin address.</td></tr>`;

  const lines = [];
  for (const b of data.blocks || []) lines.push(`<li>${esc(b)}</li>`);
  for (const name of data.saved_blocks || []) lines.push(`<li>saved ${esc(name)}</li>`);
  $("blocks").innerHTML = lines.join("") || "<li>None yet.</li>";
  $("foot").textContent = "your Umbrel node · fee " + (data.fee_percent || "0") + "% · coinbase " + (data.coinbase_tag || "") + " · not connected to solo.ckpool.org";
}

$("copy").onclick = async () => {
  const text = $("url").textContent;
  try { await navigator.clipboard.writeText(text); $("copy").textContent = "Copied"; }
  catch (e) { $("copy").textContent = text; }
  setTimeout(() => { $("copy").textContent = "Copy URL"; }, 1500);
};

tick();
setInterval(tick, 5000);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code, body, content_type):
        raw = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        try:
            self._route()
        except Exception as exc:
            try:
                self._send(500, json.dumps({"error": str(exc)}), "application/json")
            except Exception:
                pass

    def _route(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
            return
        if path == "/api/status":
            self._send(200, json.dumps(snapshot()), "application/json")
            return
        if path == "/api/health":
            self._send(200, '{"ok":true}', "application/json")
            return
        self._send(404, "not found", "text/plain; charset=utf-8")


def main():
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    threading.Thread(target=node_loop, daemon=True).start()
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("dashboard on :%s" % PORT, flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
