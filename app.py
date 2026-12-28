import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from flask import Flask, request, jsonify, Response

from DArK_MaJoR import (
    LoginSession,
    create_proto,
    decode_protobuf,
)
import bot as account_bot

app = Flask(__name__)

# ============================================================
#  CONFIG
# ============================================================
KEY = b"4>!?DMF*4U+:T$.4"
IV  = b"tru1*eN!tIC.b}j~"

FOLLOW_REQ_TARGET_FIELD = 1
FOLLOW_RES_SUCCESS_FIELD = 1

UNFOLLOW_ENDPOINT = "/Unfollow"

REGION_CONFIG = {
    "ind": {"base_url": "https://client.ind.freefiremobile.com"},
    "br":  {"base_url": "https://client.us.freefiremobile.com"},
    "us":  {"base_url": "https://client.us.freefiremobile.com"},
    "sac": {"base_url": "https://client.us.freefiremobile.com"},
    "na":  {"base_url": "https://client.us.freefiremobile.com"},
}
DEFAULT_CONFIG = {"base_url": "https://clientbp.ppmainecoonghj.com"}

ACCOUNTS_FILE = "accounts.json"

MAX_CONCURRENT_LOGINS = 15
LOGIN_STAGGER_SEC = 2.0
MAX_RETRIES = 4
BACKOFF_BASE = 1.0


def get_config(region):
    return REGION_CONFIG.get((region or "ind").lower(), DEFAULT_CONFIG)


def encrypt_payload(data: bytes) -> bytes:
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data, AES.block_size))


# ============================================================
#  PROTOBUF
# ============================================================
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


# ============================================================
#  ACCOUNTS
# ============================================================
def load_accounts():
    """bot.py-তে সেভ করা ACCOUNT/anamul_account.json থেকে অ্যাকাউন্ট লোড করে"""
    acc_file = account_bot.Config.ACCOUNTS_FILE
    if not os.path.exists(acc_file):
        print(f"[WARN] {acc_file} not found")
        return []
    try:
        with open(acc_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[ERROR] {acc_file} parse fail: {e}")
        return []
    if not isinstance(data, list):
        return []
    accounts = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if "uid" not in item or "password" not in item:
            continue
        accounts.append({
            "uid": str(item["uid"]).strip(),
            "password": str(item["password"]).strip(),
            "region": str(item.get("region", "BD")).strip().lower() or "bd",
        })
    print(f"[INFO] {len(accounts)} accounts loaded from {acc_file}")
    return accounts


# ============================================================
#  LOGIN WITH BACKOFF
# ============================================================
async def login_account_with_retry(uid, password, tag, semaphore):
    async with semaphore:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                sess = LoginSession(uid=uid, password=password, tag=tag)
                ok = await sess.login()
                if ok:
                    return sess
                if attempt < MAX_RETRIES:
                    delay = BACKOFF_BASE * (2 ** (attempt - 1))
                    await asyncio.sleep(delay)
                    continue
                return None
            except Exception as e:
                err = str(e).lower()
                if "429" in err or "rate" in err or "too many" in err:
                    if attempt < MAX_RETRIES:
                        delay = BACKOFF_BASE * (2 ** (attempt - 1))
                        await asyncio.sleep(delay)
                        continue
                print(f"[ERR] {tag}: {e}")
                return None
        return None


async def run_follows_for_accounts(target_id, accounts, desired, max_workers, action="follow"):
    endpoint = "/Follow" if action == "follow" else UNFOLLOW_ENDPOINT

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_LOGINS)
    login_tasks = []
    for i, acc in enumerate(accounts):
        tag = f"{acc['uid']}@{acc['region']}"
        login_tasks.append(login_account_with_retry(acc["uid"], acc["password"], tag, semaphore))
        if i < len(accounts) - 1:
            await asyncio.sleep(LOGIN_STAGGER_SEC)

    sessions = await asyncio.gather(*login_tasks, return_exceptions=True)

    valid = []
    details = []
    for acc, sess in zip(accounts, sessions):
        if isinstance(sess, Exception) or sess is None:
            details.append({
                "uid": acc["uid"],
                "status": "login_failed",
                "message": "login failed",
            })
        else:
            valid.append({
                "uid": acc["uid"],
                "jwt": sess.jwt_token,
                "base_url": sess.server_url or get_config(acc["region"])["base_url"],
                "session": sess,
            })

    if not valid:
        return 0, len(accounts), details

    success = 0
    failed = 0
    lock = threading.Lock()
    stop_event = threading.Event()

    def worker(item):
        if stop_event.is_set():
            return None
        req_bytes = build_target_req(target_id)
        encrypted = encrypt_payload(req_bytes)
        url = f"{item['base_url'].rstrip('/')}{endpoint}"
        headers = {
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {item['jwt']}",
            "X-Ga": "v1 1",
            "Releaseversion": "OB56",
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": "2018.4.12f1",
        }
        try:
            resp = requests.post(url, headers=headers, data=encrypted, timeout=20)
        except Exception as e:
            return item["uid"], False, f"Network: {e}"
        if resp.status_code != 200:
            return item["uid"], False, f"HTTP {resp.status_code}"
        ok = parse_res(resp.content)
        return item["uid"], ok, "Success" if ok else "Rejected"

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(worker, v): v for v in valid}
        for fut in as_completed(futs):
            if stop_event.is_set():
                continue
            try:
                res = fut.result()
            except Exception as e:
                with lock:
                    failed += 1
                    details.append({"status": "failed", "message": str(e)})
                continue
            if res is None:
                continue
            uid, ok, msg = res
            with lock:
                if ok:
                    success += 1
                    details.append({"uid": uid, "status": "success", "message": msg})
                    if success >= desired:
                        stop_event.set()
                else:
                    failed += 1
                    details.append({"uid": uid, "status": "failed", "message": msg})
            if stop_event.is_set():
                break

    for v in valid:
        try:
            v["session"].stop()
        except Exception:
            pass

    return success, failed, details


# ============================================================
#  AUTO FLOW: Generate Accounts + Follow
# ============================================================
async def auto_generate_and_follow(target_id, desired, region, prefix, max_workers):
    """
    ১) desired পরিমাণ S9X গেস্ট অ্যাকাউন্ট জেনারেট করে (bot.py)
    ২) সেই অ্যাকাউন্টগুলো দিয়ে টার্গেট UID-কে ফলো করে
    """
    # ধাপ ১: অ্যাকাউন্ট জেনারেট
    region_upper = (region or "BD").upper()
    existing_accounts = load_accounts()
    existing_uids = {a["uid"] for a in existing_accounts}

    loop = asyncio.get_event_loop()
    print(f"[AUTO] Generating {desired} accounts (prefix={prefix}, region={region_upper})...")

    # ThreadPoolExecutor-এ bot.generate_batch চালাই
    with ThreadPoolExecutor(max_workers=min(desired, 20)) as pool:
        fut = pool.submit(
            account_bot.AccountGenerator.generate_batch,
            count=desired,
            region=region_upper,
            prefix=prefix,
            active_mode=True,
            max_workers=min(desired, 20),
        )
        generated = await loop.run_in_executor(None, fut.result)

    print(f"[AUTO] Generated {len(generated)} accounts")

    # ধাপ ২: নতুন অ্যাকাউন্ট লোড করে ফলো
    all_accounts = load_accounts()
    new_accounts = [a for a in all_accounts if a["uid"] not in existing_uids]
    print(f"[AUTO] {len(new_accounts)} new accounts ready for follow")

    if not new_accounts:
        return {
            "generated": len(generated),
            "followed": 0,
            "failed": 0,
            "details": [],
        }

    success, failed, details = await run_follows_for_accounts(
        target_id, new_accounts, desired, max_workers=min(max_workers, len(new_accounts)), action="follow"
    )

    return {
        "generated": len(generated),
        "followed": success,
        "failed": failed,
        "details": details[:100],
    }


# ============================================================
#  HTML PAGE
# ============================================================
HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>S9X Auto Follow</title>
<style>
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body { margin:0; padding:0; min-height:100%; background:#05060a;
    font-family:'Segoe UI',system-ui,sans-serif; color:#e8f6ff; }
  body { display:flex; align-items:center; justify-content:center; padding:18px;
    background: radial-gradient(circle at 20% 15%, rgba(0,255,255,0.10), transparent 45%),
                radial-gradient(circle at 85% 85%, rgba(255,0,200,0.10), transparent 45%), #05060a; }
  .card { width:100%; max-width:420px; background:rgba(10,14,24,0.85);
    border:1px solid rgba(0,255,255,0.35); border-radius:18px; padding:22px 20px 26px;
    box-shadow:0 0 12px rgba(0,255,255,0.35), inset 0 0 18px rgba(0,255,255,0.06); position:relative; }
  .card::before { content:""; position:absolute; top:0; left:12%; right:12%; height:2px;
    background:linear-gradient(90deg,transparent,#00f0ff,#ff00d4,transparent);
    border-radius:2px; box-shadow:0 0 8px #00f0ff; }
  .title { text-align:center; font-size:22px; font-weight:800; letter-spacing:2px; margin:4px 0 20px;
    color:#00f0ff; text-shadow:0 0 6px rgba(0,240,255,0.9), 0 0 14px rgba(0,240,255,0.5); }
  .title span { color:#ff3df0; text-shadow:0 0 8px rgba(255,61,240,0.8); }
  label { display:block; font-size:12px; letter-spacing:1.2px; text-transform:uppercase;
    color:#7fdfff; margin:14px 0 6px; text-shadow:0 0 4px rgba(0,240,255,0.4); }
  select, input[type="text"], input[type="number"] { width:100%; padding:12px 14px; font-size:15px;
    color:#e8f6ff; background:rgba(0,20,30,0.75); border:1px solid rgba(0,240,255,0.45);
    border-radius:12px; outline:none; transition:border-color .18s, box-shadow .18s; }
  select:focus, input:focus { border-color:#00f0ff; box-shadow:0 0 10px rgba(0,240,255,0.55); }
  select option { background:#0a0e18; color:#e8f6ff; }
  .row { display:flex; gap:10px; }
  .row > div { flex:1; }
  .btn { width:100%; margin-top:24px; padding:14px; font-size:16px; font-weight:700;
    letter-spacing:1.5px; text-transform:uppercase; color:#05060a;
    background:linear-gradient(90deg,#00f0ff,#ff3df0); border:none; border-radius:12px;
    cursor:pointer; box-shadow:0 0 12px rgba(0,240,255,0.6), 0 0 18px rgba(255,61,240,0.35); }
  .btn:active { transform:scale(0.97); }
  .btn:disabled { opacity:0.55; cursor:not-allowed; }
  .status { margin-top:16px; min-height:20px; font-size:13px; text-align:center; color:#7fdfff; }
  .status.ok { color:#4dffb0; }
  .status.err { color:#ff5d7a; }
  .spinner { display:inline-block; width:14px; height:14px; border:2px solid rgba(0,240,255,0.3);
    border-top-color:#00f0ff; border-radius:50%; vertical-align:middle; margin-right:6px;
    animation:spin 0.7s linear infinite; }
  @keyframes spin { to { transform:rotate(360deg); } }
</style>
</head>
<body>
  <div class="card">
    <div class="title">S9X <span>AUTO FLOW</span></div>

    <label for="region">Select Region</label>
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
      <option value="SAC">SAC — South America</option>
      <option value="BR">BR — Brazil</option>
      <option value="NA">NA — North America</option>
    </select>

    <label for="uid">Target UID</label>
    <div class="row">
      <div><input id="uid" type="text" inputmode="numeric" placeholder="e.g. 123456789" autocomplete="off"></div>
      <div style="flex:0 0 110px;"><input id="targets" type="number" min="1" value="10" placeholder="Count"></div>
    </div>

    <label for="prefix">Account Name Prefix</label>
    <input id="prefix" type="text" value="S9X" placeholder="S9X" autocomplete="off">

    <button id="sendBtn" class="btn">Start Auto Flow</button>
    <div id="status" class="status"></div>
  </div>

<script>
(function () {
  const btn = document.getElementById("sendBtn");
  const statusEl = document.getElementById("status");
  const regionEl = document.getElementById("region");
  const uidEl = document.getElementById("uid");
  const targetsEl = document.getElementById("targets");
  const prefixEl = document.getElementById("prefix");

  function setStatus(msg, cls) {
    statusEl.className = "status" + (cls ? " " + cls : "");
    statusEl.innerHTML = msg;
  }

  btn.addEventListener("click", async function () {
    const uid = uidEl.value.trim();
    const region = regionEl.value;
    const targets = parseInt(targetsEl.value, 10);
    const prefix = prefixEl.value.trim() || "S9X";

    if (!uid) { setStatus("UID দিতে হবে।", "err"); uidEl.focus(); return; }
    if (!targets || targets < 1) { setStatus("Targets 1+ হতে হবে।", "err"); return; }

    btn.disabled = true;
    setStatus('<span class="spinner"></span> Generating accounts & following...', "");

    try {
      const url = `/api/auto?uid=${encodeURIComponent(uid)}&region=${encodeURIComponent(region)}&targets=${targets}&prefix=${encodeURIComponent(prefix)}`;
      const resp = await fetch(url);
      const data = await resp.json().catch(() => ({}));

      if (!resp.ok) { setStatus("Error: " + (data.error || resp.status), "err"); return; }

      const gen = data.generated ?? 0;
      const ok = data.followed ?? 0;
      setStatus(`✔ Generated: ${gen} | Followed: ${ok}`, "ok");
    } catch (e) {
      setStatus("Network error: " + e.message, "err");
    } finally {
      btn.disabled = false;
    }
  });
})();
</script>
</body>
</html>
"""


# ============================================================
#  ROUTES
# ============================================================
@app.route('/')
def index():
    return Response(HTML_PAGE, mimetype='text/html')


@app.route('/api/auto', methods=['GET'])
def auto_flow():
    """
    এক ক্লিকেই অ্যাকাউন্ট জেনারেট + ফলো।
    Query params:
      uid     : target UID (required)
      targets : how many accounts to generate & follow
      region  : BD/IND/PK...
      prefix  : account name prefix (default S9X)
    """
    targets_str = request.args.get('targets')
    region = request.args.get('region', 'BD')
    prefix = request.args.get('prefix', 'S9X') or 'S9X'

    if not targets_str:
        return jsonify({"error": "Missing targets"}), 400

    try:
        target_id = int(request.args.get('uid') or 0)
        desired = int(targets_str)
        if desired <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "uid, targets positive integers"}), 400

    if target_id <= 0:
        return jsonify({"error": "uid required"}), 400

    max_workers = min(desired, 20)

    result = asyncio.run(
        auto_generate_and_follow(
            target_id=target_id,
            desired=desired,
            region=region,
            prefix=prefix,
            max_workers=max_workers,
        )
    )

    return jsonify({
        "action": "auto_follow",
        "target_uid": target_id,
        "desired": desired,
        "region": region.upper(),
        "prefix": prefix,
        "generated": result["generated"],
        "followed": result["followed"],
        "failed": result["failed"],
        "details": result["details"],
    })


@app.route('/api/<action>', methods=['GET'])
def action_endpoint(action):
    """পুরনো follow/unfollow endpoint — শুধু আগে থেকেই থাকা অ্যাকাউন্ট ব্যবহার করে"""
    if action not in ("follow", "unfollow"):
        return jsonify({"error": "action must be follow or unfollow"}), 400

    targets_str = request.args.get('targets')
    threads_str = request.args.get('threads', '20')
    region_filter = request.args.get('region')

    if not targets_str:
        return jsonify({"error": "Missing targets"}), 400

    try:
        target_id = int(request.args.get('uid') or 0)
        desired = int(targets_str)
        max_workers = int(threads_str)
        if desired <= 0 or max_workers <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "uid, targets, threads positive integers"}), 400

    if target_id <= 0:
        return jsonify({"error": "uid required"}), 400

    accounts = load_accounts()
    if region_filter:
        accounts = [a for a in accounts if a["region"] == region_filter.lower()]

    if not accounts:
        return jsonify({"error": "No accounts found"}), 404

    max_workers = min(max_workers, len(accounts))

    success, failed, details = asyncio.run(
        run_follows_for_accounts(target_id, accounts, desired, max_workers, action=action)
    )

    return jsonify({
        "action": action,
        "target_uid": target_id,
        "desired_successes": desired,
        "achieved_successes": success,
        "failed_attempts": failed,
        "accounts_tried": len(accounts),
        "details": details[:100],
    })


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"})


if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port, debug=False)