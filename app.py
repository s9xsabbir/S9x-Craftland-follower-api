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

from DArK_MaJoR import (
    LoginSession,
    create_proto,
    decode_protobuf,
)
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
    "bd": {"base_url": "https://clientbp.ppmainecoonghj.com"},
}
DEFAULT_CONFIG = {"base_url": "https://clientbp.ppmainecoonghj.com"}

JOBS: Dict[str, Dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()


def get_config(region):
    return REGION_CONFIG.get((region or "bd").lower(), DEFAULT_CONFIG)


def encrypt_payload(data: bytes) -> bytes:
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data, AES.block_size))


def build_target_req(target_account_id: int) -> bytes:
    return create_proto({str(FOLLOW_REQ_TARGET_FIELD): int(target_account_id)})


def parse_strict(data: bytes):
    if not data:
        return False, "empty_response"
    try:
        d = decode_protobuf(data, raw_fields=set())
        account_bot.log(f"[DECODED] {d}")

        if FOLLOW_RES_SUCCESS_FIELD in d:
            val = d[FOLLOW_RES_SUCCESS_FIELD]
            if isinstance(val, list):
                val = val[0] if val else None
            if val in (1, True, b"\x01", "1"):
                return True, "Success"
            return False, f"rejected_field1={val}"

        if 5 in d:
            return False, f"{d.get(2)}/{d.get(3)}: {d.get(5)}"

        return False, f"unknown={d}"
    except Exception as e:
        return False, f"decode_error={e}"


async def login_with_backoff(uid, password, tag):
    for attempt in range(1, 4):
        sess = None
        try:
            sess = LoginSession(uid=uid, password=password, tag=tag)
            ok = await sess.login()
            if ok and getattr(sess, "jwt_token", None):
                return sess
            if sess:
                try:
                    sess.stop()
                except Exception:
                    pass
        except Exception as e:
            account_bot.log(f"[LOGIN_ERR] {tag} attempt {attempt}: {e}")
        await asyncio.sleep(1.0 * attempt)
    return None


async def follow_for_account(acc: Dict[str, Any], target_account_id: int):
    uid = str(acc.get("uid") or "").strip()
    password = str(acc.get("password") or "").strip()
    region = (acc.get("region") or "BD").upper()
    tag = f"{uid}@{region}"

    sess = await login_with_backoff(uid, password, tag)
    if not sess:
        return False, "login failed"

    try:
        encrypted = encrypt_payload(build_target_req(target_account_id))
        server_url = (sess.server_url or get_config(region)["base_url"]).rstrip("/")
        url = f"{server_url}/Follow"
        headers = {
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {sess.jwt_token}",
            "X-Ga": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "Releaseversion": "OB56",
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": "2018.4.12f1",
        }
        resp = requests.post(url, headers=headers, data=encrypted, timeout=20)
        account_bot.log(
            f"[FOLLOW] src_uid={uid} src_acc={sess.account_id} "
            f"target_acc={target_account_id} status={resp.status_code} "
            f"hex={resp.content.hex()[:160]}"
        )
        if resp.status_code != 200:
            return False, f"HTTP {resp.status_code}"

        ok, msg = parse_strict(resp.content)
        if ok:
            return True, "Success"
        if "BR_WORKSHOP_INSUFFICIENT_MAPS" in str(msg):
            return False, "Target creator has insufficient maps (use a big creator's 11-digit Account ID)"
        return False, msg
    finally:
        try:
            sess.stop()
        except Exception:
            pass


def _update_job(job_id: str, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def run_auto_job(job_id: str, target_account_id: int, desired: int, region: str, prefix: str):
    try:
        accs = account_bot.fetch_guest_accounts(desired, region, prefix)
        if not accs:
            _update_job(job_id, done=True, status="failed", message="S9X API failed")
            return

        _update_job(job_id, generated=len(accs), message=f"API returned {len(accs)} accounts")

        followed = 0
        failed = 0
        details = []

        for i, acc in enumerate(accs, 1):
            try:
                ok, msg = asyncio.run(follow_for_account(acc, target_account_id))
            except Exception as e:
                ok, msg = False, str(e)

            if ok:
                followed += 1
            else:
                failed += 1

            details.append({
                "uid": acc.get("uid"),
                "account_id": acc.get("account_id"),
                "ok": ok,
                "message": msg,
            })
            _update_job(
                job_id,
                followed=followed,
                failed=failed,
                details=details,
                message=f"Processed {i}/{len(accs)} - {msg}",
            )

        _update_job(job_id, done=True, status="finished", message="Completed")
    except Exception as e:
        _update_job(job_id, done=True, status="failed", message=str(e))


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
  .status{margin-top:16px;min-height:22px;font-size:13px;text-align:center;color:#7fdfff;word-break:break-word}
  .ok{color:#4dffb0}.err{color:#ff5d7a}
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

  <label>Target Account ID (গেমের ১১ ডিজিটের UID, যেমন 19594336993)</label>
  <div class="row">
    <div><input id="uid" type="text" inputmode="numeric" placeholder="যেমন 19594336993"></div>
    <div style="flex:0 0 105px"><input id="targets" type="number" min="1" value="1"></div>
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
    if (!uid) { setStatus("Target Account ID দিন", "err"); return; }
    if (!targets || targets < 1) { setStatus("Count 1+ হতে হবে", "err"); return; }
    btn.disabled = true;
    setStatus("Starting...");
    try {
      const r = await fetch(`/api/auto?uid=${encodeURIComponent(uid)}&region=${encodeURIComponent(region)}&targets=${targets}&prefix=${encodeURIComponent(prefix)}`);
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      const jobId = d.job_id;
      timer = setInterval(async () => {
        const sr = await fetch(`/api/status/${jobId}`);
        const sd = await sr.json();
        setStatus(`⏳ Generated: ${sd.generated || 0} | Followed: ${sd.followed || 0} | Failed: ${sd.failed || 0}<br>${sd.message || ""}`);
        if (sd.done) {
          clearInterval(timer);
          btn.disabled = false;
          if (sd.status === "failed") setStatus(`❌ ${sd.message || "Failed"}`, "err");
          else setStatus(`✔ Generated: ${sd.generated} | Followed: ${sd.followed} | Failed: ${sd.failed}`, "ok");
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
        return jsonify({"error": "uid and targets positive integers"}), 400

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

    threading.Thread(
        target=run_auto_job,
        args=(job_id, target_id, desired, region, prefix),
        daemon=True,
    ).start()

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
