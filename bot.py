import asyncio
import hashlib
import hmac
import json
import os
import random
import re
import socket
import string
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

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

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_DIR = os.path.join(CURRENT_DIR, "ACCOUNT")
ACCOUNTS_FILE = os.path.join(ACCOUNTS_DIR, "anamul_account.json")
ACCOUNTS_TXT = os.path.join(ACCOUNTS_DIR, "anamul_account.txt")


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


REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.205.180.12", "103.108.144.50"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ME": ["178.130.120.15", "82.167.12.33", "212.100.220.14"],
    "SG": ["103.252.112.5", "118.189.15.22", "165.225.112.44"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
}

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

KEYSTREAM = bytes([0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
                   0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30])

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
    """DArK_MaJoR.update() থেকে ডাইনামিক version/sign/field106 নেয়"""
    global _DYN_CFG, _DYN_CFG_AT
    with _DYN_LOCK:
        if _DYN_CFG and (time.time() - _DYN_CFG_AT < 240):
            return _DYN_CFG
    try:
        res = asyncio.run(DArK_MaJoR.update())
        if res and res[1] and res[2] and res[3]:
            cfg = {
                "app_version": str(res[0] or "1.135.3"),
                "release": str(res[1] or "OB56"),
                "login_url": str(res[2] or "https://loginbp.ppmainecoonghj.com/"),
                "gop_url": str(res[3] or "https://100067.connect.garena.com"),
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
        "app_version": "1.135.3",
        "release": "OB56",
        "login_url": "https://loginbp.ppmainecoonghj.com/",
        "gop_url": "https://100067.connect.garena.com",
        "vercfg_sign": DEFAULT_VERCFG_SIGN,
        "field_106": _REAL_CLIENT_PROFILE_106,
    }


def generate_s9x_name(prefix="S9X") -> str:
    """ক্লিন S9X নাম — সিম্বল ছাড়া, যাতে MajorRegister রিজেক্ট না করে"""
    base = (prefix or "S9X").strip().upper()
    if not base.startswith("S9X"):
        base = "S9X"
    core = base[:3]
    tail = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"{core}{tail}"


def generate_password() -> str:
    return hashlib.sha256((str(uuid.uuid4()) + str(time.time()) + str(random.random())).encode()).hexdigest().upper()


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


def build_login_payloads(
    access_token: str, open_id: str, platform: Any, game_version: str,
    lang: str = "en", region: str = "BD", vercfg_sign: str = None,
    field_106: str = None
) -> bytes:
    reg_upper = region.upper()
    client_ip = random.choice(REGIONAL_IPS.get(reg_upper, REGIONAL_IPS["BD"]))
    device_id = f"Google|{uuid.uuid4()}"
    now_val = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    plat_str = str(platform)
    plat_int = int(platform) if str(platform).isdigit() else 4

    major = {
        3: now_val,
        4: "free fire",
        5: 1 if plat_str in ("1", "4") else plat_int,
        7: game_version,
        8: "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
        9: "Handheld",
        10: "airtel",
        11: "CarrierDataNetwork",
        12: 1672,
        13: 750,
        14: "338",
        15: "ARMv7 VFPv3 NEON | 2002 | 8",
        16: 3702,
        17: "Mali-G52",
        18: "OpenGL ES 3.2 v1.r38p1-01bet0-mbs2v41_0.6d20ec041e51b2f2d25dfc265586ebe8",
        19: device_id,
        20: client_ip,
        21: lang,
        22: str(open_id),
        23: plat_str,
        24: "Handheld",
        25: "samsung SM-E135F",
        26: reg_upper,
        29: str(access_token),
        30: 1,
        41: "airtel",
        42: "Cellular",
        57: "7428b253defc164018c604a1ebbfebdf",
        60: 52037,
        61: 5355,
        62: 3723,
        63: 3,
        64: 5483,
        65: 52037,
        66: 5483,
        67: 52037,
        73: 1,
        74: "/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/lib/arm64",
        76: 1,
        77: "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/base.apk",
        78: 3,
        79: 2,
        81: "64",
        83: "2019121489",
        85: 3,
        86: "OpenGLES2",
        87: 8191,
        88: plat_int,
        92: random.randint(8000, 18000),
        93: "android",
        94: "KqsHT3Yeqo3RLRl8efNiL3aL/1SHwlSrtK0DwNAqdkNBQz70TeVy+icaIwuR3UK4b65Uf3IG5xBFEv0uu+jQZI+rOYCmNCsXjJT4QcZaYgoaaUGG",
        95: 111107,
        96: '{"cur_rate":null,"support_etc2":false}',
        97: 1,
        98: 1,
        99: plat_str,
        100: plat_str,
        104: 53792,
        105: 1,
        106: field_106 or _REAL_CLIENT_PROFILE_106,
        107: vercfg_sign or DEFAULT_VERCFG_SIGN,
        108: FIELD_22,
    }
    proto = create_proto(major)
    cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
    return cipher.encrypt(pad(proto, AES.block_size))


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


class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()

    def register_account(self, password: str, gop_url: str, app_version: str) -> Optional[int]:
        bases = []
        if gop_url:
            bases.append(gop_url.rstrip("/"))
        if "https://100067.connect.garena.com" not in bases:
            bases.append("https://100067.connect.garena.com")

        body = {"app_id": Config.APP_ID, "client_type": 2, "password": password, "source": 2}
        data_str = json.dumps(body, separators=(",", ":"))
        sig = hmac.new(Config.API_SECRET_KEY.encode(), data_str.encode(), hashlib.sha256).hexdigest()

        for base in bases:
            url = f"{base}/api/v2/oauth/guest:register"
            host = base.replace("https://", "").replace("http://", "").split("/")[0]
            headers = {
                "Host": host,
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "Connection": "Keep-Alive",
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": random.choice(USER_AGENTS),
                "Authorization": f"Signature {sig}",
            }
            for att in range(2):
                try:
                    r = self.session.post(url, headers=headers, data=data_str, verify=False, timeout=10)
                    log(f"[REG] {host} HTTP {r.status_code}")
                    if r.status_code == 200:
                        rj = r.json()
                        uid = rj.get("data", {}).get("uid") or rj.get("uid")
                        if uid:
                            return int(uid)
                    elif r.status_code == 429:
                        time.sleep(0.8)
                        continue
                except Exception as e:
                    log(f"[REG_ERR] {e}")
                time.sleep(0.2)
        return None

    def grant_token(self, uid: int, password: str, gop_url: str, app_version: str) -> Optional[Dict[str, Any]]:
        bases = []
        if gop_url:
            bases.append(gop_url.rstrip("/"))
        if "https://100067.connect.garena.com" not in bases:
            bases.append("https://100067.connect.garena.com")

        body = {
            "uid": int(uid), "password": str(password), "client_id": Config.APP_ID,
            "client_secret": Config.CLIENT_SECRET, "client_type": 2, "response_type": "token"
        }
        for base in bases:
            url = f"{base}/api/v2/oauth/guest/token:grant"
            host = base.replace("https://", "").replace("http://", "").split("/")[0]
            headers = {
                "Host": host,
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "Connection": "Keep-Alive",
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": random.choice(USER_AGENTS),
            }
            for att in range(2):
                try:
                    r = self.session.post(url, headers=headers, json=body, verify=False, timeout=10)
                    log(f"[TOK] {host} HTTP {r.status_code}")
                    if r.status_code == 200:
                        rj = r.json()
                        d = rj.get("data", {})
                        if "open_id" in d and "access_token" in d:
                            return d
                    elif r.status_code == 429:
                        time.sleep(0.8)
                        continue
                except Exception as e:
                    log(f"[TOK_ERR] {e}")
                time.sleep(0.2)
        return None

    def major_register(
        self, release_v: str, access_token: str, open_id: str,
        prefix: str, game_version: str, login_url: str, lang: str = "en"
    ) -> Optional[str]:
        base = login_url.rstrip("/")
        url = f"{base}/MajorRegister"
        host = base.replace("https://", "").replace("http://", "").split("/")[0]
        field14 = bytes(ord(c) ^ KEYSTREAM[i % 32] for i, c in enumerate(open_id))

        core = (prefix or "S9X").strip().upper()[:3]
        candidates = [
            f"{core}{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}",
            f"{core}{''.join(random.choices(string.digits, k=7))}",
            f"{core}_{''.join(random.choices(string.ascii_uppercase + string.digits, k=5))}",
        ]

        for cand in candidates:
            fields = {
                1: cand, 2: access_token, 3: open_id, 5: 102000007, 6: 4, 7: 1,
                13: 1, 14: field14, 15: lang, 16: 2, 20: game_version, 21: 1, 22: FIELD_22
            }
            proto = create_proto(fields)
            cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
            payload = cipher.encrypt(pad(proto, AES.block_size))

            headers = {
                "Host": host,
                "Accept": "*/*",
                "Accept-Encoding": "deflate, gzip",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": release_v,
                "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())),
                "X-Unity-Version": Config.UNITY_VERSION,
            }
            for _ in range(2):
                try:
                    with httpx.Client(verify=False, follow_redirects=True) as hx:
                        r = hx.post(url, headers=headers, content=payload, timeout=10.0)
                    log(f"[MREG] {cand} HTTP {r.status_code}")
                    if r.status_code == 200:
                        return cand
                    low = r.text.lower()
                    if any(x in low for x in ("dirty", "exist", "invalid", "taken")):
                        break
                except Exception as e:
                    log(f"[MREG_ERR] {e}")
                time.sleep(0.15)
        return None


class AccountGenerator:
    @classmethod
    def create_one(
        cls, region: str = "BD", prefix: str = "S9X",
        custom_password: Optional[str] = None,
        active_mode: bool = False, callback=None,
    ) -> Optional[Dict[str, Any]]:
        api = GarenaClient()
        cfg = get_dynamic_config(region)
        lang = Config.REGION_LANG.get(region.upper(), "en")

        for _attempt in range(2):
            try:
                password = custom_password or generate_password()
                uid = api.register_account(password, cfg["gop_url"], cfg["app_version"])
                if not uid:
                    continue

                tok = api.grant_token(uid, password, cfg["gop_url"], cfg["app_version"])
                if not tok:
                    continue

                open_id = tok["open_id"]
                access_token = tok["access_token"]
                platform = tok.get("platform", 4)

                nick = generate_s9x_name(prefix)
                mreg_nick = api.major_register(
                    cfg["release"], access_token, open_id,
                    prefix, cfg["game_version"], cfg["login_url"], lang
                )
                if not mreg_nick:
                    continue
                nick = mreg_nick

                # ডাইনামিক payload দিয়ে MajorLogin চেষ্টা
                jwt_token = ""
                account_id = ""
                server_url = ""
                try:
                    async def _ml():
                        mp, _ = await DArK_MaJoR.get_payload(
                            access_token, open_id, platform,
                            cfg["game_version"], cfg["field_106"], cfg["vercfg_sign"]
                        )
                        return await DArK_MaJoR.major_login(mp, cfg["login_url"], cfg["release"])

                    d = asyncio.run(_ml())
                    if d:
                        account_id = str(d.get(1, "") or "")
                        jwt_token = str(d.get(8, "") or "")
                        server_url = str(d.get(10, "") or "")
                except Exception as e:
                    log(f"[ML_ERR] {e}")

                record = {
                    "uid": str(uid),
                    "password": password,
                    "account_id": str(account_id),
                    "Account_name": nick,
                    "created": now_str(),
                    "region": region.upper(),
                    "access_token": access_token,
                    "status": "ACTIVE" if jwt_token else "REGISTERED",
                    "jwt_token": jwt_token,
                }
                _save_account_record(record)
                _save_account_txt(str(uid), password)
                log(f"[GEN_OK] uid={uid} nick={nick}")
                return record
            except Exception as e:
                log(f"[GEN_ERR] {e}")
                time.sleep(0.1)
        return None


# ==================== UI HELPERS ====================
LINE_W = 37


def print_input_box(title: str, hint: str):
    border = "\033[96m\033[1m"
    safe_print(f"{border}╭{'─' * LINE_W}╮\033[0m")
    safe_print(f"{border}│\033[0m {title:<{LINE_W}} {border}│\033[0m")
    safe_print(f"{border}├{'─' * LINE_W}┤\033[0m")
    safe_print(f"{border}│\033[0m {hint:<{LINE_W}} {border}│\033[0m")
    safe_print(f"{border}╰{'─' * LINE_W}╯\033[0m")


if __name__ == "__main__":
    print_input_box("STEP 01: HOW MANY ACCOUNTS?", "Enter count (default 10)")
    cnt_in = input("COUNT [10]: ").strip()
    count = int(cnt_in) if cnt_in.isdigit() and int(cnt_in) > 0 else 10
    reg_in = input("REGION [BD]: ").strip().upper() or "BD"
    pfx_in = input("PREFIX [S9X]: ").strip() or "S9X"

    for i in range(1, count + 1):
        acc = AccountGenerator.create_one(region=reg_in, prefix=pfx_in)
        if acc:
            safe_print(f"[{i}/{count}] OK -> UID={acc['uid']} NAME={acc['Account_name']}")
        else:
            safe_print(f"[{i}/{count}] FAILED")
