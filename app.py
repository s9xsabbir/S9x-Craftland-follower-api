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
    "bd": {"base_url": "https://clientbp.ppmainecoonghj.com"},
    "pk": {"base_url": "https://clientbp.ppmainecoonghj.com"},
    "sg": {"base_url": "https://clientbp.ppmainecoonghj.com"},
}
DEFAULT_CONFIG = {"base_url": "https://clientbp.ppmainecoonghj.com"}

JOBS: Dict[str, Dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
CONNECT_BASE = os.environ.get("GARENA_CONNECT_URL", "https://100067.connect.garena.com").rstrip("/")


def get_config(region):
    return REGION_CONFIG.get((region or "bd").lower(), DEFAULT_CONFIG)


def encrypt_payload(data: bytes) -> bytes:
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data, AES.block_size))


def build_target_req(target_account_id: int) -> bytes:
    return create_proto({str(FOLLOW_REQ_TARGET_FIELD): int(target_account_id)})


def parse_follow_response(data: bytes):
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

        if 2 in d or 5 in d:
            return False, f"code={d.get(2)} sub={d.get(3)} msg={d.get(5)}"

        return False, f"unknown_response={d}"
    except Exception as e:
        return False, f"decode_error={e}"


async def _login_fallback(acc: Dict[str, Any], cfg: Dict[str, str]):
    """যদি API থেকে jwt_token না থাকে, তখন uid/password দিয়ে লগইন করে jwt ও account_id আনে"""
    uid = str(acc.get("uid") or "").strip()
    password = str(acc.get("password") or "").strip()
    region = (acc.get("region") or "BD").upper()
    if not uid or not password:
        return None, None, None

    access_token, open_id, platform = await DArK_MaJoR.token_grant(
        uid, password, CONNECT_BASE, cfg["app_version"]
    )
    if not access_token or not open_id:
        return None, None, None

    mp, lp = await DArK_MaJoR.get_payload(
        access_token, open_id, platform,
        cfg["app_version"], cfg["field_106"], cfg["vercfg_sign"]
    )
    d = await DArK_MaJoR.major_login(mp, cfg["login_url"], cfg["release"])
    if not d or not d.get(8):
        return None, None, None

    jwt = d.get(8)
    account_id = str(d.get(1) or "")
    server_url = d.get(10)
    if isinstance(server_url, bytes):
        server_url = server_url.decode("utf-8", errors="ignore")
    server_url = str(server_url or get_config(region)["base_url"])
    if not server_url.startswith(("http://", "https://")):
        server_url = "https://" + server_url

    return jwt, account_id, server_url


async def _follow_one_async(acc: Dict[str, Any], target_account_id: int, cfg: Dict[str, str]):
    uid = str(acc.get("uid") or "").strip()
    account_id = str(acc.get("account_id") or "").strip()
    jwt = acc.get("jwt_token")
    region = (acc.get("region") or "BD").upper()
    server_url = get_config(region)["base_url"]

    # API থেকে পাওয়া jwt_token এবং account_id সরাসরি ব্যবহার করি
    if not jwt or not account_id:
        account_bot.log(f"[FALLBACK_LOGIN] uid={uid} missing jwt/account_id, logging in...")
        jwt, account_id, server_url = await _login_fallback(acc, cfg)
        if not jwt or not account_id:
            return False, "login failed (no jwt/account_id)"

    headers = {
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt}",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "ReleaseVersion": cfg["release"],
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }

    encrypted = encrypt_payload(build_target_req(target_account_id))
    url = f"{server_url.rstrip('/')}/Follow"

    try:
        resp = requests.post(url, headers=headers, data=encrypted, timeout=20)
    except Exception as e:
        return False, f"Network: {e}"

    hex_body = resp.content.hex()
    account_bot.log(
        f"[FOLLOW] src_uid={uid} src_acc={account_id} target_acc={target_account_id} "
        f"status={resp.status_code} len={len(resp.content)} hex={hex_body[:160]}"
    )

    if resp.status_code != 200:
        return False, f"HTTP {resp.status_code}"

    ok, msg = parse_follow_response(resp.content)
    if ok:
        return True, "Follow Success"

    if "BR_WORKSHOP_INSUFFICIENT_MAPS" in str(msg):
        return False, (
            "BR_WORKSHOP_INSUFFICIENT_MAPS: আপনি সম্ভবত Target-এ UID দিয়েছেন, Account ID নয়। "
            "গেমে যে নম্বর দিয়ে সার্চ করলে প্লেয়ার আসে সেটাই Account ID (যেমন 19594336993)। "
            "সেই Account ID দিন।"
        )

    return False, msg


def follow_one(acc, target_account_id, cfg):
    try:
        return asyncio.run(_follow_one_async(acc, target_account_id, cfg))
    except Exception as e:
        return False, str(e)


def _update_job(job_id: str, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def run_auto_job(job_id: str, target_account_id: int, desired: int, region: str, prefix: str, mode: str):
    try:
        cfg = account_bot.get_dynamic_config(region)
        details = []

        if mode == "existing":
            accs = account_bot.load_existing_accounts()[:desired]
            if not accs:
                _update_job(
                    job_id, done=True, status="failed",
                    message="ACCOUNT/anamul_account.json-এ কোনো অ্যাকাউন্ট নেই।"
                )
                return
            _update_job(job_id, generated=len(accs), message=f"Existing {len(accs)} accounts loaded")
        else:
            _update_job(job_id, message=f"Calling S9X API for {desired} accounts...")
            accs = account_bot.fetch_guest_accounts(desired, region, prefix)
            if not accs:
                _update_job(
                    job_id, done=True, status="failed",
                    message="S9X API থেকে অ্যাকাউন্ট পাওয়া যায়নি।"
                )
                return
            _update_job(job_id, generated=len(accs), message=f"API returned {len(accs)} accounts")

        _update_job(job_id, message="Following with account_id...")
        workers = min(max(1, len(accs)), 5)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(follow_one, a, target_account_id, cfg): a for a in accs}
            for fut in as_completed(futs):
                a = futs[fut]
                try:
                    ok, msg = fut.result()
                except Exception as e:
                    ok, msg = False, str(e)

                with JOBS_LOCK:
                    if ok:
                        JOBS[job_id]["followed"] += 1
                    else:
                        JOBS[job_id]["failed"] += 1
                    JOBS[job_id]["details"].append({
                        "uid": a.get("uid"),
                        "account_id": a.get("account_id"),
                        "ok": ok,
                        "message": msg,
                    })
                    JOBS[job_id]["message"] = (
                        f"Followed {JOBS[job_id]['followed']}/{len(accs)} "
                        f"(failed {JOBS[job_id]['failed']}) - {msg}"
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
  .spinner{display:inline-block;width:14px;height:14px;border:2px solid rgba(0,240,255,.3);
    border-top-color:#00f0ff;border-radius:50%;vertical-align:middle;margin-right:6px;
    animation:spin .7s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
</style>
</head>
<body>
<div class="card">
  <div class="title">S9X <span>AUTO FLOW</span></div>

  <label>Account Source</label>
  <select id="mode">
    <option value="api" selected>S9X API (Auto Generate)</option>
    <option value="existing">Existing JSON</option>
  </select>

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

  <label>Target Account ID & Count (গেমে যে ID দিয়ে সার্চ করলে প্লেয়ার আসে)</label>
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
    const mode = document.getElementById("mode").value;

    if (!uid) { setStatus("Target Account ID দিন", "err"); return; }
    if (!targets || targets < 1) { setStatus("Count 1+ হতে হবে", "err"); return; }

    btn.disabled = true;
    setStatus('<span class="spinner"></span>Starting...');

    try {
      const r = await fetch(`/api/auto?uid=${encodeURIComponent(uid)}&region=${encodeURIComponent(region)}&targets=${targets}&prefix=${encodeURIComponent(prefix)}&mode=${encodeURIComponent(mode)}`);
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
        mode = request.args.get("mode") or "api"

        if target_id <= 0 or desired <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "uid (target account_id) and targets positive integers"}), 400

    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "target_uid": target_id,
            "desired": desired,
            "region": region,
            "prefix": prefix,
            "mode": mode,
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
        args=(job_id, target_id, desired, region, prefix, mode),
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
