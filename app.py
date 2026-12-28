import asyncio
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from flask import Flask, Response, jsonify, request

import DArK_MaJoR
from DArK_MaJoR import create_proto, decode_protobuf
import bot as account_bot

app = Flask(__name__)

KEY = b"4>!?DMF*4U+:T$.4"
IV = b"tru1*eN!tIC.b}j~"
FOLLOW_REQ_TARGET_FIELD = 1
FOLLOW_RES_SUCCESS_FIELD = 1

REGION_CONFIG = {
    "ind": {"base_url": "https://client.ind.freefiremobile.com"},
    "br": {"base_url": "https://client.us.freefiremobile.com"},
    "us": {"base_url": "https://client.us.freefiremobile.com"},
    "sac": {"base_url": "https://client.us.freefiremobile.com"},
    "na": {"base_url": "https://client.us.freefiremobile.com"},
}
DEFAULT_CONFIG = {"base_url": "https://clientbp.ppmainecoonghj.com"}

JOBS: Dict[str, Dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()


def get_config(region):
    return REGION_CONFIG.get((region or "ind").lower(), DEFAULT_CONFIG)


def encrypt_payload(data: bytes) -> bytes:
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data, AES.block_size))


def build_target_req(target_id: int) -> bytes:
    return create_proto({str(FOLLOW_REQ_TARGET_FIELD): int(target_id)})


def parse_res(data: bytes) -> bool:
    try:
        d = decode_protobuf(data, raw_fields=set())
        val = d.get(FOLLOW_RES_SUCCESS_FIELD)
        if val is None:
            return True
        if isinstance(val, list):
            val = val[0]
        return bool(val)
    except Exception:
        return True


async def _fast_follow_async(uid: str, password: str, region: str, target_id: int, cfg: Dict[str, str]):
    # 1) token grant
    access_token, open_id, platform = await DArK_MaJoR.token_grant(
        uid, password, cfg["gop_url"], cfg["app_version"]
    )
    if not access_token:
        access_token, open_id, platform = await DArK_MaJoR.token_grant(
            uid, password, "https://100067.connect.garena.com", cfg["app_version"]
        )
    if not access_token:
        return False, "token_grant failed"

    # 2) major login payload
    mp, _ = await DArK_MaJoR.get_payload(
        access_token, open_id, platform,
        cfg["game_version"], cfg["field_106"], cfg["vercfg_sign"]
    )
    d = await DArK_MaJoR.major_login(mp, cfg["login_url"], cfg["release"])
    if not d or not d.get(8):
        return False, "major_login failed"

    jwt = d.get(8)
    server_url = d.get(10) or get_config(region)["base_url"]
    if isinstance(server_url, bytes):
        server_url = server_url.decode("utf-8", errors="ignore")
    server_url = str(server_url)
    if not server_url.startswith(("http://", "https://")):
        server_url = "https://" + server_url

    # 3) Follow request
    encrypted = encrypt_payload(build_target_req(target_id))
    url = f"{server_url.rstrip('/')}/Follow"
    headers = {
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt}",
        "X-Ga": "v1 1",
        "Releaseversion": cfg["release"],
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    try:
        resp = requests.post(url, headers=headers, data=encrypted, timeout=15)
    except Exception as e:
        return False, f"Network: {e}"
    if resp.status_code != 200:
        return False, f"HTTP {resp.status_code}"
    ok = parse_res(resp.content)
    return ok, "Success" if ok else "Rejected"


def follow_one(uid: str, password: str, region: str, target_id: int, cfg: Dict[str, str]):
    try:
        return asyncio.run(_fast_follow_async(uid, password, region, target_id, cfg))
    except Exception as e:
        return False, str(e)


def _update_job(job_id: str, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def run_auto_job(job_id: str, target_id: int, desired: int, region: str, prefix: str):
    try:
        cfg = account_bot.get_dynamic_config(region)
        workers = min(max(1, desired), 5)
        details = []

        def worker(idx: int):
            acc = account_bot.AccountGenerator.create_one(
                region=region, prefix=prefix, active_mode=False
            )
            if not acc:
                return idx, False, None, "Account generation failed"

            _update_job(job_id, generated=JOBS[job_id]["generated"] + 1)

            ok, msg = follow_one(acc["uid"], acc["password"], region, target_id, cfg)
            return idx, ok, acc["uid"], msg

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(worker, i) for i in range(1, desired + 1)]
            for fut in as_completed(futs):
                try:
                    idx, ok, uid, msg = fut.result()
                except Exception as e:
                    _update_job(job_id, failed=JOBS[job_id]["failed"] + 1, message=str(e))
                    continue

                with JOBS_LOCK:
                    if uid:
                        details.append({"uid": uid, "followed": ok, "message": msg})
                    if ok:
                        JOBS[job_id]["followed"] += 1
                        JOBS[job_id]["message"] = f"Following... {JOBS[job_id]['followed']}/{desired}"
                    else:
                        JOBS[job_id]["failed"] += 1
                        JOBS[job_id]["message"] = msg

        _update_job(job_id, done=True, status="finished", message="Completed")
    except Exception as e:
        _update_job(job_id, done=True, status="failed", message=str(e))


# ==================== HTML ====================
HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>S9X Auto Follow</title>
<style>
  *{box-sizing:border-box}
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:18px;
    background:radial-gradient(circle at 20% 15%,rgba(0,255,255,.12),transparent 45%),
               radial-gradient(circle at 85% 85%,rgba(255,0,200,.12),transparent 45%),#05060a;
    color:#e8f6ff;font-family:system-ui,sans-serif}
  .card{width:100%;max-width:420px;background:rgba(10,14,24,.9);border:1px solid rgba(0,255,255,.35);
    border-radius:18px;padding:22px 20px 26px;box-shadow:0 0 12px rgba(0,255,255,.35)}
  .title{text-align:center;font-size:21px;font-weight:800;letter-spacing:2px;margin:0 0 18px;color:#00f0ff}
  .title span{color:#ff3df0}
  label{display:block;font-size:12px;letter-spacing:1px;text-transform:uppercase;color:#7fdfff;margin:12px 0 6px}
  select,input{width:100%;padding:12px 14px;font-size:15px;color:#e8f6ff;background:rgba(0,20,30,.75);
    border:1px solid rgba(0,240,255,.45);border-radius:12px;outline:none}
  .row{display:flex;gap:10px}.row>div{flex:1}
  .btn{width:100%;margin-top:22px;padding:14px;font-size:16px;font-weight:700;letter-spacing:1.5px;
    text-transform:uppercase;color:#05060a;background:linear-gradient(90deg,#00f0ff,#ff3df0);
    border:none;border-radius:12px;cursor:pointer}
  .btn:disabled{opacity:.55;cursor:not-allowed}
  .status{margin-top:16px;min-height:22px;font-size:13px;text-align:center;color:#7fdfff}
  .ok{color:#4dffb0}.err{color:#ff5d7a}
  .spinner{display:inline-block;width:14px;height:14px;border:2px solid rgba(0,240,255,.3);
    border-top-color:#00f0ff;border-radius:50%;vertical-align:middle;margin-right:6px;
    animation:spin .7s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
</style>
</head>
<body>
<div class="card">
  <div class="title">S9X <span>AUTO FLOW</span></div>

  <label>Select Region</label>
  <select id="region">
    <option value="BD" selected>BD — Bangladesh</option>
    <option value="IND">IND — India</option>
    <option value="PK">PK — Pakistan</option>
    <option value="SG">SG — Singapore</option>
    <option value="ID">ID — Indonesia</option>
    <option value="ME">ME — Middle East</option>
    <option value="TH">TH — Thailand</option>
    <option value="EU">EU — Europe</option>
    <option value="US">US — United States</option>
    <option value="BR">BR — Brazil</option>
    <option value="NA">NA — North America</option>
    <option value="SAC">SAC — South America</option>
  </select>

  <label>Target UID & Count</label>
  <div class="row">
    <div><input id="uid" type="text" inputmode="numeric" placeholder="Target UID"></div>
    <div style="flex:0 0 105px"><input id="targets" type="number" min="1" value="5"></div>
  </div>

  <label>Account Name Prefix</label>
  <input id="prefix" type="text" value="S9X">

  <button id="sendBtn" class="btn">Start Auto Flow</button>
  <div id="status" class="status"></div>
</div>

<script>
(function(){
  const btn = document.getElementById("sendBtn");
  const statusEl = document.getElementById("status");
  let timer = null;

  function setStatus(msg, cls){
    statusEl.className = "status" + (cls ? " " + cls : "");
    statusEl.innerHTML = msg;
  }

  btn.addEventListener("click", async function(){
    if (timer) clearInterval(timer);
    const uid = document.getElementById("uid").value.trim();
    const region = document.getElementById("region").value;
    const targets = parseInt(document.getElementById("targets").value, 10);
    const prefix = document.getElementById("prefix").value.trim() || "S9X";

    if (!uid) { setStatus("UID দিন", "err"); return; }
    if (!targets || targets < 1) { setStatus("Count 1+ হতে হবে", "err"); return; }

    btn.disabled = true;
    setStatus('<span class="spinner"></span>Starting job...');

    try {
      const r = await fetch(`/api/auto?uid=${encodeURIComponent(uid)}&region=${encodeURIComponent(region)}&targets=${targets}&prefix=${encodeURIComponent(prefix)}`);
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      const jobId = d.job_id;

      timer = setInterval(async () => {
        try {
          const sr = await fetch(`/api/status/${jobId}`);
          const sd = await sr.json();

          setStatus(`⏳ Generated: ${sd.generated || 0} | Followed: ${sd.followed || 0} | Failed: ${sd.failed || 0}<br>${sd.message || ""}`);

          if (sd.done) {
            clearInterval(timer);
            btn.disabled = false;
            if (sd.status === "failed") {
              setStatus(`❌ ${sd.message || "Failed"}`, "err");
            } else {
              setStatus(`✔ Generated: ${sd.generated} | Followed: ${sd.followed} | Failed: ${sd.failed}`, "ok");
            }
          }
        } catch (e) {
          clearInterval(timer);
          btn.disabled = false;
          setStatus("Polling error: " + e.message, "err");
        }
      }, 1500);
    } catch (e) {
      btn.disabled = false;
      setStatus("Error: " + e.message, "err");
    }
  });
})();
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return Response(HTML_PAGE, mimetype="text/html")


@app.route("/api/auto", methods=["GET"])
def api_auto():
    try:
        target_id = int(request.args.get("uid") or 0)
        desired = int(request.args.get("targets") or 0)
        region = (request.args.get("region") or "BD").upper()
        prefix = request.args.get("prefix") or "S9X"
        if target_id <= 0 or desired <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "uid and targets must be positive integers"}), 400

    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "target_uid": target_id,
            "desired": desired,
            "region": region,
            "prefix": prefix,
            "generated": 0,
            "followed": 0,
            "failed": 0,
            "done": False,
            "status": "running",
            "message": "Starting...",
            "details": [],
        }

    t = threading.Thread(
        target=run_auto_job,
        args=(job_id, target_id, desired, region, prefix),
        daemon=True,
    )
    t.start()
    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>", methods=["GET"])
def api_status(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "job not found"}), 404
        return jsonify(job)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
