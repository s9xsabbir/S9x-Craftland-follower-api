import asyncio
import hashlib
import json
import os
import random
import socket
import string
import threading
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import aiohttp
import httpx
import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

import DArK_MaJoR

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    import urllib3.util.connection as _u3_conn
    _u3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

try:
    _orig_aio_init = aiohttp.ClientSession.__init__
    def _patched_aio_init(self, *args, **kwargs):
        kwargs.setdefault("trust_env", True)
        return _orig_aio_init(self, *args, **kwargs)
    aiohttp.ClientSession.__init__ = _patched_aio_init
except Exception:
    pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_DIR = os.path.join(CURRENT_DIR, "ACCOUNT")
ACCOUNTS_FILE = os.path.join(ACCOUNTS_DIR, "anamul_account.json")
ACCOUNTS_TXT = os.path.join(ACCOUNTS_DIR, "anamul_account.txt")

S9X_GEN_API = os.environ.get(
    "S9X_GEN_API",
    "https://s9x-ff-guist-genaretor-v5-api.vercel.app"
).rstrip("/")


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    ACCOUNTS_TXT = ACCOUNTS_TXT
    API_SECRET_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    AES_KEY = b"4>!?DMF*4U+:T$.4"
    AES_IV = b"tru1*eN!tIC.b}j~"
    CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    APP_ID = 100067
    UNITY_VERSION = "2018.4.12f1"
    REGION_LANG = {
        "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
        "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
        "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en"
    }
    BRAND = "S9X"
    NICK_PREFIX = "S9X"


USER_AGENTS = [
    "GarenaMSDK/4.0.44(samsung SM-E135F;Android 14;bn;BD;app 1.135.3 2019121489;)",
    "GarenaMSDK/4.0.44(Samsung SM-E135F;Android 14;en;BD;app 1.135.3 2019121489;)",
]

FIELD_22 = bytes.fromhex(
    "474752450101010074020000a1c032da9739fca9d42675b36ae2d8bb1eb62363db9e9aacf5e31b69bba429f196af2a8d"
    "07fc613241718f7b614109fa3ad737f74ed07d8102719606abe4a08b9535b4edebc820f32a71b5ec6c13691b95ff26dc"
    "3fc04c7b56961743ba398580cc82fe653005f417a05814f4d9a724a4b0c88954c141c765de7ee4833cf72db56cb65b04"
    "1440fbc85cb901eb6a8c391989645e18233d40eb488411d71cda9af027b9746d05a8d4eafa737db9dd4a876eee8ccb5a"
    "7d76ae9ac3c786a2e601bc0ebd50696a34b3b0e0e6ba74b4608cd73b3a513acda9eddc05d23dad74b4840d99e1c7abb7"
    "d880c1519806124ba63aeda42a5658e45b7311d5a7d0e1d1e17c95bb83c9f23c6d5ffa32ef2aa1314084727fff95704f"
    "5194e2f79cd02c5dd5407a31fade65f53246d7f1f2672ebad8ecbd5cef2f55358f20307b80642f2b694bb34bb51a3eeb"
    "f615f9e0dc8157f15adea4fb1187daeaf11141c5f4299bdfebf5da802ffcaa2d2c1dcda0ecba2af2fb95a03a93a60189"
    "508f1d55a3e8759fc12f1589a40be776f941250127a3a4c50cfb3c5272201181c615a479ff73b269f4d0ad427ec9579fe"
    "c714ce46821db1285f3aa6c4ac08c18d209dd1db665c497f24926fb63ffc299236bc12b8b0a8eec7b02fa1bd2a0d163b"
    "52520706a96aeda5b715144ad6f43760ac1b8e64d5513c4eb0a7beb8f1fc45acc92a8f7cee77fee3e3411a94fb81921a"
    "b347a61284d2031899677a0efe11a4fa40a46e53ff3d9e1e333de215eeaab16d8f16885c45f1a11cf28d4fe3d08f58d3"
    "4a0a326bb9bc4374fc5ebf3f8df781630b04d106791397c26a37f891aeb1722b72c3c21789f0753d63d508b2705d62a4b"
    "5671aefae8e902c041dea04bdbf71523a85bbbb3798e162133017d4751665cd1f6f3959dd5d48d7873541b8c0ade5731"
    "e94b8177f6b089"
)

KEYSTREAM = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
])

DEFAULT_VERCFG_SIGN = "1.d730388340c30660"
_REAL_CLIENT_PROFILE_106 = (
    "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|"
    "https://core-bs.ggpolarbear.com/live/ABHotUpdates/|"
    "6a424c8e961f5b2ca2bb70259b5a2685"
)

_FILE_LOCK = threading.Lock()
_PRINT_LOCK = threading.Lock()
_DYN_CFG = None
_DYN_CFG_AT = 0.0
_DYN_LOCK = threading.Lock()


def log(*args):
    with _PRINT_LOCK:
        print(*args, flush=True)


def get_dynamic_config(region="BD"):
    global _DYN_CFG, _DYN_CFG_AT
    with _DYN_LOCK:
        if _DYN_CFG and (time.time() - _DYN_CFG_AT < 240):
            return _DYN_CFG
    try:
        res = asyncio.run(DArK_MaJoR.update())
        if res and res[1] and res[2]:
            cfg = {
                "app_version": str(res[0] or "1.135.8"),
                "release": str(res[1] or "OB56"),
                "login_url": str(res[2] or "https://loginbp.ppmainecoonghj.com/"),
                "vercfg_sign": str(res[5] or DEFAULT_VERCFG_SIGN),
                "field_106": str(res[6] or _REAL_CLIENT_PROFILE_106),
            }
            with _DYN_LOCK:
                _DYN_CFG = cfg
                _DYN_CFG_AT = time.time()
            log(f"[DYN] release={cfg['release']} gv={cfg['app_version']} login={cfg['login_url']}")
            return cfg
    except Exception as e:
        log(f"[DYN_ERR] {e}")
    return {
        "app_version": "1.135.8",
        "release": "OB56",
        "login_url": "https://loginbp.ppmainecoonghj.com/",
        "vercfg_sign": DEFAULT_VERCFG_SIGN,
        "field_106": _REAL_CLIENT_PROFILE_106,
    }


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def encode_varint(n: int) -> bytes:
    res = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        val = fields[fn] if fn in fields else fields.get(str(fn))
        if val is None:
            continue
        if isinstance(val, bool):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(int(val)))
        elif isinstance(val, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(val))
        elif isinstance(val, str):
            enc = val.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(val, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(val)))
            buf.extend(val)
    return bytes(buf)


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
                return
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
                "region": str(item.get("region", "BD")).strip().upper() or "BD",
                "Account_name": item.get("Account_name", ""),
                "open_id": item.get("open_id"),
                "access_token": item.get("access_token"),
                "platform": item.get("platform", 4),
            })
        return out
    except Exception as e:
        log(f"[LOAD_ERR] {e}")
        return []


def _extract_accounts(j: Any) -> List[Any]:
    if isinstance(j, list):
        return j
    if isinstance(j, dict):
        if ("uid" in j or "user_id" in j or "id" in j) and (
            "password" in j or "pass" in j or "pwd" in j
        ):
            return [j]
        for key in ("accounts", "account", "data", "result", "results", "list"):
            v = j.get(key)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                if ("uid" in v or "user_id" in v) and ("password" in v or "pass" in v):
                    return [v]
                for k2 in ("accounts", "list", "result", "account"):
                    if isinstance(v.get(k2), list):
                        return v[k2]
                    if isinstance(v.get(k2), dict):
                        return [v[k2]]
    return []


def _normalize_account(item: Any, region: str) -> Optional[Dict[str, Any]]:
    if isinstance(item, str):
        for sep in (":", "|", ","):
            if sep in item:
                parts = item.split(sep)
                if len(parts) >= 2:
                    uid = parts[0].strip()
                    pwd = parts[1].strip()
                    if uid and pwd:
                        return {
                            "uid": uid,
                            "password": pwd,
                            "region": region.upper(),
                            "Account_name": "",
                            "open_id": None,
                            "access_token": None,
                            "platform": 4,
                        }
        return None
    if isinstance(item, dict):
        uid = item.get("uid") or item.get("user_id") or item.get("account_id") or item.get("id")
        pwd = item.get("password") or item.get("pass") or item.get("pwd")
        if not uid or not pwd:
            return None
        return {
            "uid": str(uid),
            "password": str(pwd),
            "region": (item.get("region") or region).upper(),
            "Account_name": item.get("name") or item.get("nickname") or item.get("Account_name") or "",
            "open_id": item.get("open_id"),
            "access_token": item.get("access_token"),
            "platform": item.get("platform", 4),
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
                    log(f"[API_OK] {len(out)} accounts fetched")
                    return out
                log(f"[API_EMPTY] raw={str(j)[:400]}")
            else:
                log(f"[API_HTTP_{r.status_code}] {r.text[:200]}")
        except Exception as e:
            log(f"[API_ERR] {e}")
        time.sleep(1.5 * (attempt + 1))
    return []


class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()
        self.session.trust_env = True

    @staticmethod
    def _unity_headers(host_hdr: str, rver: str, auth_token: str = "") -> Dict[str, str]:
        hdrs = {
            "Host": host_hdr,
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Content-Type": "application/x-www-form-urlencoded",
            "ReleaseVersion": rver,
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": Config.UNITY_VERSION,
        }
        if auth_token:
            hdrs["Authorization"] = f"Bearer {auth_token}"
        return hdrs

    def major_register(self, release_v: str, access_token: str, open_id: str,
                       prefix: str, game_version: str, login_url: str, lang: str = "en") -> Optional[str]:
        base = login_url.rstrip("/")
        url = f"{base}/MajorRegister"
        host = base.replace("https://", "").replace("http://", "").split("/")[0]
        field14 = bytes(ord(c) ^ KEYSTREAM[i % 32] for i, c in enumerate(open_id))
        core = (prefix or "S9X").strip().upper()[:3]
        candidates = [
            f"{core}{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}",
            f"{core}{''.join(random.choices(string.digits, k=7))}",
        ]
        for cand in candidates:
            fields = {
                1: cand, 2: access_token, 3: open_id, 5: 102000007, 6: 4, 7: 1,
                13: 1, 14: field14, 15: lang, 16: 2, 20: game_version, 21: 1, 22: FIELD_22
            }
            proto = create_proto(fields)
            cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
            payload = cipher.encrypt(pad(proto, AES.block_size))
            hdrs = self._unity_headers(host, release_v)
            try:
                with httpx.Client(verify=False, follow_redirects=True, trust_env=True) as hx:
                    r = hx.post(url, headers=hdrs, content=payload, timeout=12.0)
                log(f"[MREG] {cand} HTTP {r.status_code}")
                if r.status_code == 200:
                    return cand
            except Exception as e:
                log(f"[MREG_ERR] {e}")
        return None

    def choose_region(self, region: str, jwt_token: str, login_url: str, release_v: str) -> bool:
        base = login_url.rstrip("/")
        url = f"{base}/ChooseRegion"
        host = base.replace("https://", "").replace("http://", "").split("/")[0]
        proto = create_proto({1: region.upper()})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        hdrs = self._unity_headers(host, release_v, jwt_token)
        try:
            with httpx.Client(verify=False, follow_redirects=True, trust_env=True) as hx:
                r = hx.post(url, headers=hdrs, content=payload, timeout=8.0)
            log(f"[CHREG] HTTP {r.status_code}")
            return r.status_code == 200
        except Exception as e:
            log(f"[CHREG_ERR] {e}")
            return False

    def choose_newbie_choice(self, access_token: str, jwt_token: str, login_url: str, release_v: str) -> bool:
        auth = jwt_token or access_token
        base = login_url.rstrip("/")
        url = f"{base}/ChooseNewbieChoice"
        host = base.replace("https://", "").replace("http://", "").split("/")[0]
        proto = create_proto({1: 1, 2: 1, 3: 1})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        hdrs = self._unity_headers(host, release_v, auth)
        try:
            with httpx.Client(verify=False, follow_redirects=True, trust_env=True) as hx:
                r = hx.post(url, headers=hdrs, content=payload, timeout=8.0)
            log(f"[NEWBIE] HTTP {r.status_code}")
            return r.status_code == 200
        except Exception as e:
            log(f"[NEWBIE_ERR] {e}")
            return False
