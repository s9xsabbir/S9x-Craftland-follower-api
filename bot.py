import json
import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_DIR = os.path.join(CURRENT_DIR, "ACCOUNT")
ACCOUNTS_FILE = os.path.join(ACCOUNTS_DIR, "anamul_account.json")

S9X_GEN_API = os.environ.get(
    "S9X_GEN_API",
    "https://s9x-ff-guist-genaretor-v5-api.vercel.app"
).rstrip("/")

_FILE_LOCK = threading.Lock()


def log(*args):
    print(*args, flush=True)


def _ensure_dir():
    os.makedirs(ACCOUNTS_DIR, exist_ok=True)


def _save_account(acc: Dict[str, Any]):
    _ensure_dir()
    with _FILE_LOCK:
        existing = []
        if os.path.exists(ACCOUNTS_FILE):
            try:
                with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        existing = data
            except Exception:
                existing = []
        for item in existing:
            if str(item.get("uid")) == str(acc.get("uid")):
                item.update(acc)
                break
        else:
            existing.append(acc)
        tmp = ACCOUNTS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
        os.replace(tmp, ACCOUNTS_FILE)


def _extract_accounts(j: Any) -> List[Any]:
    if isinstance(j, list):
        return j
    if isinstance(j, dict):
        for key in ("accounts", "data", "result", "list"):
            v = j.get(key)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                for k2 in ("accounts", "list", "result"):
                    if isinstance(v.get(k2), list):
                        return v[k2]
    return []


def fetch_guest_accounts(count: int = 1, region: str = "BD", prefix: str = "S9X") -> List[Dict[str, Any]]:
    url = f"{S9X_GEN_API}/gen"
    params = {"region": region.upper(), "count": int(count)}
    if prefix:
        params["prefix"] = prefix

    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=60, verify=False)
            log(f"[API] {url} params={params} HTTP {r.status_code}")
            if r.status_code == 200:
                j = r.json()
                raw = _extract_accounts(j)
                out = []
                for item in raw:
                    if not isinstance(item, dict):
                        continue
                    uid = str(item.get("uid") or "").strip()
                    pwd = str(item.get("password") or "").strip()
                    if not uid or not pwd:
                        continue
                    acc = {
                        "uid": uid,
                        "password": pwd,
                        "account_id": str(item.get("account_id") or ""),
                        "Account_name": item.get("Account_name") or item.get("name") or "",
                        "region": (item.get("region") or region).upper(),
                        "access_token": item.get("access_token"),
                        "jwt_token": item.get("jwt_token"),
                        "status": item.get("status", "ACTIVE"),
                        "created": item.get("created") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    out.append(acc)
                    _save_account(acc)
                if out:
                    log(f"[API_OK] {len(out)} accounts fetched")
                    return out
            else:
                log(f"[API_ERR] HTTP {r.status_code}: {r.text[:200]}")
        except Exception as e:
            log(f"[API_EXC] {e}")
        time.sleep(1.5 * (attempt + 1))
    return []
