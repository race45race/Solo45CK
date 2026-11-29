#!/bin/sh
# Write ckpool.conf once the node answers, then run CKPool in solo mode.
# The dashboard starts immediately so the Umbrel page is not blank.
set -eu

mkdir -p /data/logs
python3 /opt/solo45ck/server.py &

python3 - << 'PY'
import json, os, time, urllib.request, base64

host = os.environ.get("BITCOIN_RPC_HOST", "").strip()
port = os.environ.get("BITCOIN_RPC_PORT", "8332").strip() or "8332"
user = os.environ.get("BITCOIN_RPC_USER", "")
password = os.environ.get("BITCOIN_RPC_PASS", "")
zmq_port = os.environ.get("BITCOIN_ZMQ_PORT", "28332").strip() or "28332"
stratum = os.environ.get("STRATUM_PORT", "3345").strip() or "3345"
mindiff = float(os.environ.get("MIN_DIFF", "512"))
startdiff = float(os.environ.get("START_DIFF", "2048"))
maxdiff = float(os.environ.get("MAX_DIFF", "0"))
sig = os.environ.get("POOL_SIG", "/Solo45CK/")
try:
    donation = float(os.environ.get("DONATION", "0"))
except ValueError:
    donation = 0.0

boot = "/data/boot.json"

def write_boot(phase, detail):
    tmp = boot + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"phase": phase, "detail": detail, "at": time.time()}, f)
    os.replace(tmp, boot)

if host.startswith("http://"):
    host = host[len("http://"):]
elif host.startswith("https://"):
    host = host[len("https://"):]
host = host.split("/")[0]
if ":" in host:
    host = host.rsplit(":", 1)[0]

if not host or not user:
    write_boot("error", "Bitcoin RPC host or user is missing. Install the Bitcoin app and restart Solo45CK.")
    raise SystemExit("missing bitcoin RPC settings")

url = "http://%s:%s/" % (host, port)
token = base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
body = json.dumps({"jsonrpc": "1.0", "id": "solo45ck", "method": "getblockcount", "params": []}).encode()

# Umbrel's node returns -28 while it is opening the chain. Keep asking.
# CKPool is not started until this works, so it does not exit on the first miss.
deadline_log = 0
while True:
    req = urllib.request.Request(url, data=body, headers={
        "Authorization": "Basic " + token,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            payload = json.loads(res.read().decode())
        if payload.get("error"):
            raise RuntimeError(payload["error"])
        height = payload.get("result")
        write_boot("starting-ckpool", "node is at block %s" % height)
        break
    except Exception as exc:
        now = time.time()
        if now - deadline_log > 60:
            deadline_log = now
            write_boot("waiting-for-node", "Bitcoin RPC is not answering yet: %s" % exc)
            print("waiting for bitcoin RPC: %s" % exc, flush=True)
        time.sleep(5)

conf = {
    "btcd": [{
        "url": "%s:%s" % (host, port),
        "auth": user,
        "pass": password,
        "notify": True,
    }],
    # No btcaddress: in solo mode (-B) the miner username is the payout
    # address. CKPool uses its built-in donation address only to test
    # address decoding at startup, and does not mine to it.
    "donation": donation,
    "btcsig": sig,
    "blockpoll": 100,
    "nonce1length": 4,
    "nonce2length": 8,
    "update_interval": 15,
    "version_mask": "1fffe000",
    "mindiff": mindiff,
    "startdiff": startdiff,
    "maxdiff": maxdiff,
    "serverurl": ["0.0.0.0:%s" % stratum],
    "zmqblock": "tcp://%s:%s" % (host, zmq_port),
    "logdir": "/data/logs",
}
# A port above 4000 is a high-diff port inside CKPool (minimum about 1e6).
if int(stratum) > 4000:
    print("WARNING: stratum port %s is above 4000, CKPool will treat it as high-diff" % stratum, flush=True)

path = "/data/ckpool.conf"
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(conf, f, indent=2)
    f.write("\n")
os.replace(tmp, path)
print("wrote %s, starting ckpool -B" % path, flush=True)
PY

exec /usr/local/bin/ckpool -B -c /data/ckpool.conf
