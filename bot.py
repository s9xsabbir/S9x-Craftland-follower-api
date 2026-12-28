import hashlib
import json
import os
import random
import string
import threading
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_DIR = os.path.join(CURRENT_DIR, "ACCOUNT")
ACCOUNTS_FILE = os.path.join(ACCOUNTS_DIR, "anamul_account.json")
ACCOUNTS_TXT = os.path.join(ACCOUNTS_DIR, "anamul_account.txt")

S9X_GEN_API = os.environ.get(
    "S9X_GEN_API",
    "https://s9x-ff-guist-genaretor-v5-api.vercel.app"
).rstrip("/")

DEFAULT_VERCFG_SIGN = "1.d730388340c30660"
_REAL_CLIENT_PROFILE_106 = (
    "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|"
    "https://core-bs.ggpolarbear.com/live/ABHotUpdates/|"
    "6a424c8e961f5b2ca2bb70259b5a2685"
)

_FILE_LOCK = threading.Lock()
_PRINT_LOCK = threading.Lock()


def log(*args):
    with _PRINT_LOCK:
        print(*args, flush=True)


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    ACCOUNTS_TXT = ACCOUNTS_TXT
    REGION_LANG = {
        "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
        "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
        "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en"
    }


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_dynamic_config(region="BD"):
    return {
        "app_version": "1.135.8",
        "release": "OB56",
        "login_url": "https://loginbp.ppmainecoonghj.com/",
        "vercfg_sign": DEFAULT_VERCFG_SIGN,
        "field_106": _REAL_CLIENT_PROFILE_106,
    }


def _ensure_account_dir():
    os.makedirs(ACCOUNTS_DIR, exist_ok=True)


def _save_account_record(data: Dict[str, Any]):
    _ensure_account_dir()
    with _FILE_LOCK:
        existing = []
        if os.path.exists(ACCOUNTS_FILE):
            try:
                with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                    content = json.load(f)
                    if isinstance(content, list):
                        existing = content
            except Exception:
                existing = []
        for acc in existing:
            if str(acc.get("uid")) == str(data.get("uid")):
                # Update existing record with new fields
                acc.update(data)
                break
        else:
            existing.append(data)
        tmp = ACCOUNTS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
        os.replace(tmp, ACCOUNTS_FILE)


def _save_account_txt(uid: str, password: str):
    _ensure_account_dir()
    with _FILE_LOCK:
        try:
            exists = False
            if os.path.exists(ACCOUNTS_TXT):
                with open(ACCOUNTS_TXT, "r", encoding="utf-8") as f:
                    for l in f:
                        if l.strip().split(":")[0] == str(uid):
                            exists = True
                            break
            if not exists:
                with open(ACCOUNTS_TXT, "a", encoding="utf-8") as f:
                    f.write(f"{uid}:{password}\n")
        except Exception:
            pass


def load_existing_accounts() -> List[Dict[str, Any]]:
    if not os.path.exists(ACCOUNTS_FILE):
        return []
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            uid = str(item.get("uid", "")).strip()
            pwd = str(item.get("password", "")).strip()
            if not uid or not pwd:
                continue
            out.append({
                "uid": uid,
                "password": pwd,
                "account_id": str(item.get("account_id", "") or ""),
                "Account_name": item.get("Account_name", ""),
                "region": str(item.get("region", "BD")).strip().upper() or "BD",
                "access_token": item.get("access_token"),
                "jwt_token": item.get("jwt_token"),
                "status": item.get("status", "ACTIVE"),
            })
        return out
    except Exception as e:
        log(f"[LOAD_ERR] {e}")
        return []


def _extract_accounts(j: Any) -> List[Any]:
    if isinstance(j, list):
        return j
    if isinstance(j, dict):
        if ("uid" in j or "account_id" in j) and ("password" in j):
            return [j]
        for key in ("accounts", "account", "data", "result", "results", "list"):
            v = j.get(key)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                if ("uid" in v or "account_id" in v) and ("password" in v):
                    return [v]
                for k2 in ("accounts", "list", "result", "account"):
                    if isinstance(v.get(k2), list):
                        return v[k2]
                    if isinstance(v.get(k2), dict):
                        return [v[k2]]
    return []


def _normalize_account(item: Any, region: str) -> Optional[Dict[str, Any]]:
    if isinstance(item, dict):
        uid = item.get("uid") or item.get("user_id")
        acc_id = item.get("account_id") or item.get("accountId") or ""
        pwd = item.get("password") or item.get("pass") or item.get("pwd")
        if not uid or not pwd:
            return None
        return {
            "uid": str(uid),
            "password": str(pwd),
            "account_id": str(acc_id),
            "Account_name": item.get("Account_name") or item.get("name") or item.get("nickname") or "",
            "region": str(item.get("region") or region).upper(),
            "access_token": item.get("access_token"),
            "status": item.get("status", "ACTIVE"),
            "jwt_token": item.get("jwt_token"),
            "created": item.get("created") or now_str(),
        }
    return None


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
                    acc = _normalize_account(item, region)
                    if acc:
                        out.append(acc)
                        _save_account_record(acc)
                        _save_account_txt(acc["uid"], acc["password"])
                if out:
                    log(f"[API_OK] {len(out)} accounts fetched (with account_id & jwt)")
                    return out
                log(f"[API_EMPTY] raw={str(j)[:400]}")
            else:
                log(f"[API_HTTP_{r.status_code}] {r.text[:200]}")
        except Exception as e:
            log(f"[API_ERR] {e}")
        time.sleep(1.5 * (attempt + 1))
    return []
