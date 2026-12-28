import asyncio
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict

import aiohttp
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from flask import Flask, Response, jsonify, request

try:
    _orig_aio_init = aiohttp.ClientSession.__init__

    def _patched_aio_init(self, *args, **kwargs):
        kwargs.setdefault("trust_env", True)
        return _orig_aio_init(self, *args, **kwargs)

    aiohttp.ClientSession.__init__ = _patched_aio_init
except Exception:
    pass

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
CONNECT_BASE = os.environ.get(
    "GARENA_CONNECT_URL", "https://100067.connect.garena.com"
).rstrip("/")

# সম্ভাব্য Craftland Follow এন্ডপয়েন্টগুলো
CANDIDATE_ENDPOINTS = [
    "/Follow",
    "/FollowCraftlandCreator",
    "/WorkshopFollow",
    "/CraftlandFollow",
    "/FollowCreator",
    "/Workshop/Follow",
    "/FollowProfile",
    "/FollowUser",
    "/FollowWorkshopCreator",
]


def get_config(region):
    return REGION_CONFIG.get((region or "ind").lower(), DEFAULT_CONFIG)


def encrypt_payload(data: bytes) -> bytes:
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data, AES.block_size))


def build_candidate_payloads(target_id: int):
    tid = int(target_id)
    return [
        ("field1_int", create_proto({1: tid})),
        ("field1_2_int", create_proto({1: tid, 2: 1})),
        ("field2_int", create_proto({2: tid})),
        ("field1_str", create_proto({1: str(tid)})),
        ("nested_1_1", create_proto({1: {1: tid}})),
    ]


def parse_response_strict(data: bytes):
    if not data:
        return False, "empty_response"

    try:
        d = decode_protobuf(data, raw_fields=set())
        account_bot.log(f"[DECODED] {d}")

        # সফল হলে field 1 = 1 বা True আসে
        if FOLLOW_RES_SUCCESS_FIELD in d:
            val = d[FOLLOW_RES_SUCCESS_FIELD]
            if isinstance(val, list):
                val = val[0] if val else None
            if val in (1, True, b"\x01", "1"):
                return True, "Success"
            # field 1 থাকলেও error text থাকতে পারে
            if 5 in d:
                return False, f"field5={d.get(5)}"
            return False, f"rejected_field1={val}"

        # error response
        if 2 in d or 5 in d:
            return False, f"code={d.get(2)} sub={d.get(3)} msg={d.get(5)}"

        return False, f"unknown_response={d}"
    except Exception as e:
        return False, f"decode_error={e}"


async def _activate_and_follow(acc: Dict[str, Any], target_id: int, cfg: Dict[str, str]):
    uid = str(acc.get("uid") or "").strip()
    password = str(acc.get("password") or "").strip()
    region = (acc.get("region") or "BD").upper()

    if not uid or not password:
        return False, "missing uid/password"

    # 1) token:grant
    access_token, open_id, platform = await DArK_MaJoR.token_grant(
        uid, password, CONNECT_BASE, cfg["app_version"]
    )
    if not access_token or not open_id:
        return False, "token:grant failed"

    # 2) MajorRegister (already registered হলে 400 আসবে — ignore)
    gc = account_bot.GarenaClient()
    lang = account_bot.Config.REGION_LANG.get(region, "en")
    try:
        gc.major_register(
            cfg["release"],
            access_token,
            open_id,
            "S9X",
            cfg["app_version"],
            cfg["login_url"],
            lang,
        )
    except Exception as e:
        account_bot.log(f"[MREG_WARN] uid={uid} {e}")

    # 3) MajorLogin
    mp, lp = await DArK_MaJoR.get_payload(
        access_token,
        open_id,
        platform,
        cfg["app_version"],
        cfg["field_106"],
        cfg["vercfg_sign"],
    )
    d = await DArK_MaJoR.major_login(mp, cfg["login_url"], cfg["release"])
    if not d or not d.get(8):
        return False, "MajorLogin failed"

    jwt = d.get(8)
    server_url = d.get(10)

    # 4) server_url না থাকলে ChooseRegion -> আবার MajorLogin
    if not server_url:
        account_bot.log(f"[REGION] uid={uid} no server_url, ChooseRegion={region}")
        try:
            gc.choose_region(region, jwt, cfg["login_url"], cfg["release"])
        except Exception as e:
            account_bot.log(f"[CHREG_WARN] {e}")

        mp, lp = await DArK_MaJoR.get_payload(
            access_token,
            open_id,
            platform,
            cfg["app_version"],
            cfg["field_106"],
            cfg["vercfg_sign"],
        )
        d = await DArK_MaJoR.major_login(mp, cfg["login_url"], cfg["release"])
        if not d or not d.get(8):
            return False, "MajorLogin#2 failed"
        jwt = d.get(8)
        server_url = d.get(10)

    if isinstance(server_url, bytes):
        server_url = server_url.decode("utf-8", errors="ignore")
    server_url = str(server_url or get_config(region)["base_url"])
    if not server_url.startswith(("http://", "https://")):
        server_url = "https://" + server_url

    # 5) GetLoginData
    try:
        ld = await DArK_MaJoR.get_login_data(lp, jwt, server_url, cfg["release"])
        account_bot.log(f"[GETLOGIN] uid={uid} url={server_url} ok={bool(ld)}")
        if not ld:
            return False, "GetLoginData failed"
    except Exception as e:
        return False, f"GetLoginData err={e}"

    # 6) ChooseNewbieChoice
    try:
        gc.choose_newbie_choice(
            access_token, jwt, cfg["login_url"], cfg["release"]
        )
    except Exception as e:
        account_bot.log(f"[NEWBIE_WARN] {e}")

    # Headers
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

    payloads = build_candidate_payloads(target_id)
    last_error = "all_attempts_failed"

    # 7) সব সম্ভাব্য endpoint + payload ট্রাই
    for ep in CANDIDATE_ENDPOINTS:
        url = f"{server_url.rstrip('/')}{ep}"

        # প্রতিটি endpoint-এ প্রথমে সবচেয়ে সম্ভাব্য payload.field1_int দিব,
        # আর /Follow হলে সব payload ট্রাই করব
        payloads_to_try = payloads if ep == "/Follow" else payloads[:1]

        for pname, proto_bytes in payloads_to_try:
            encrypted = encrypt_payload(proto_bytes)
            try:
                resp = requests.post(url, headers=headers, data=encrypted, timeout=15)
            except Exception as e:
                account_bot.log(f"[TRY_ERR] {ep} {pname} err={e}")
                last_error = f"{ep}: {e}"
                continue

            hex_body = resp.content.hex()
            account_bot.log(
                f"[TRY] ep={ep} payload={pname} uid={uid} target={target_id} "
                f"status={resp.status_code} len={len(resp.content)} hex={hex_body[:160]}"
            )

            if resp.status_code == 404:
                account_bot.log(f"[TRY_404] {ep} not found")
                break

            if resp.status_code == 200:
                ok, msg = parse_response_strict(resp.content)
                if ok:
                    account_bot.log(f"[SUCCESS_EP] {ep} payload={pname} uid={uid} target={target_id}")
                    return True, f"Success via {ep} ({pname})"

                last_error = f"{ep} ({pname}) -> {msg}"

                # BR_WORKSHOP_INSUFFICIENT_MAPS এলে অন্য endpoint/payload চেষ্টা করব
                if "BR_WORKSHOP_INSUFFICIENT_MAPS" in str(msg):
                    account_bot.log(f"[WORKSHOP_ERR] {ep} {pname} -> trying next...")
                    continue
            else:
                last_error = f"{ep} HTTP {resp.status_code}"

    return False, last_error


def follow_one(acc, target_id, cfg):
    try:
        return asyncio.run(_activate_and_follow(acc, target_id, cfg))
    except Exception as e:
        return False, str(e)


def _update_job(job_id: str, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def run_auto_job(job_id: str, target_id: int, desired: int, region: str, prefix: str, mode: str):
    try:
        cfg = account_bot.get_dynamic_config(region)
        details = []

        if mode == "existing":
            accs = account_bot.load_existing_accounts()[:desired]
            if not accs:
                _update_job(
                    job_id,
                    done=True,
                    status="failed",
                    message="ACCOUNT/anamul_account.json-এ কোনো অ্যাকাউন্ট নেই।",
                )
                return
            _update_job(
                job_id,
                generated=len(accs),
                message=f"Existing {len(accs)} accounts loaded",
            )
        else:
            _update_job(
                job_id, message=f"Calling S9X API for {desired} accounts..."
            )
            accs = account_bot.fetch_guest_accounts(desired, region, prefix)
            if not accs:
                _update_job(
                    job_id,
                    done=True,
                    status="failed",
                    message="S9X API থেকে অ্যাকাউন্ট পাওয়া যায়নি।",
                )
                return
            _update_job(
                job_id,
                generated=len(accs),
                message=f"API returned {len(accs)} accounts",
            )

        _update_job(job_id, message="Activating & Following...")
        workers = min(max(1, len(accs)), 3)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(follow_one, a, target_id, cfg): a for a in accs
            }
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

                    JOBS[job_id]["details"].append(
                        {"uid": a.get("uid"), "ok": ok, "message": msg}
                    )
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

  <label>Target UID & Count</label>
  <div class="row">
    <div><input id="uid" type="text" inputmode="numeric" placeholder="Target UID"></div>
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

    if (!uid) { setStatus("UID দিন", "err"); return; }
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
        return jsonify({"error": "uid and targets positive integers"}), 400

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
