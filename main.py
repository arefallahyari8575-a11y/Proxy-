import asyncio
import base64
import json
import logging
import os
import random
import re
import socket
import threading
import time
import traceback
import urllib.request
from urllib.parse import quote, urlparse
from flask import Flask
from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

TOKEN = (os.environ.get("TOKEN") or "").strip()
CHANNEL_ID = (os.environ.get("CHANNEL_ID") or "").strip()
PORT = int(os.environ.get("PORT", 10000))
KEEPALIVE_URL = (
    os.environ.get("KEEPALIVE_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or "https://proxy-un8e.onrender.com"
).strip()

ENV_ADMIN_IDS = os.environ.get("ADMIN_IDS", "")
ENV_BOT_PROXIES = os.environ.get("BOT_PROXIES", "")
ENV_CHANNEL_PROXIES = os.environ.get("CHANNEL_PROXIES", "")
ENV_CONFIGS = os.environ.get("CONFIGS", "")
ENV_PHOTO_URLS = os.environ.get("PHOTO_URLS", "")
ENV_PROXY_SOURCES = os.environ.get("PROXY_SOURCES", "")
ENV_CONFIG_SOURCES = os.environ.get("CONFIG_SOURCES", "")

DEFAULT_PROXY_SOURCES = [
    "https://raw.githubusercontent.com/SoliSpirit/mtproto/master/all_proxies.txt",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/socks5/data.txt",
    "https://raw.githubusercontent.com/officialputuid/KangProxy/KangProxy/socks5/socks5.txt",
    "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks5.txt",
    "https://raw.githubusercontent.com/roosterkid/openproxylist/main/SOCKS5_RAW.txt",
]

DEFAULT_CONFIG_SOURCES = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/vmess.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/trojan.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/ss.txt",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
    "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/sub.txt",
]

flask_app = Flask(__name__)


@flask_app.route("/")
def health_check():
    return "OK", 200


def run_flask_server():
    flask_app.run(host="0.0.0.0", port=PORT, use_reloader=False, threaded=True)


def parse_env_items(raw_text: str) -> list[str]:
    if not raw_text.strip():
        return []
    parts = [line.strip() for line in raw_text.replace(",", "\n").splitlines()]
    return [p for p in parts if p]


def parse_admin_ids(raw_text: str) -> set[int]:
    admins: set[int] = set()
    for item in parse_env_items(raw_text):
        try:
            admins.add(int(item))
        except ValueError:
            continue
    return admins


ADMIN_IDS = parse_admin_ids(ENV_ADMIN_IDS)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def format_channel_handle(channel_id: str) -> str:
    value = (channel_id or "").strip()
    if not value:
        return ""
    if value.startswith("-100"):
        return value
    return value if value.startswith("@") else f"@{value}"


def fetch_url_text_sync(url: str, timeout: float = 5.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/plain,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def try_decode_base64_blob(text: str) -> str:
    compact = "".join(text.strip().split())
    if len(compact) < 32 or re.search(r"[a-zA-Z0-9]+://", text):
        return text
    if not re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact):
        return text
    try:
        padded = compact + "=" * ((4 - len(compact) % 4) % 4)
        decoded = base64.b64decode(padded, altchars=b"-_", validate=False)
        decoded_str = decoded.decode("utf-8", errors="ignore")
        if any(p in decoded_str for p in ("vless://", "vmess://", "trojan://", "ss://", "socks")):
            return f"{text}\n{decoded_str}"
    except Exception:
        pass
    return text


def extract_proxies_from_text(raw_text: str) -> list[str]:
    expanded = try_decode_base64_blob(raw_text)
    found: list[str] = []

    for match in re.findall(
        r"(?:https://t\.me/(?:proxy|socks)\?[^\s\"'<>]+|tg://(?:proxy|socks)\?[^\s\"'<>]+)",
        expanded,
    ):
        found.append(match.strip())

    for line in expanded.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        if re.match(
            r"^(?:socks[45]?://)?(?:[^@\s]+@)?(?:\d{1,3}\.){3}\d{1,3}:\d{2,5}$",
            clean,
        ):
            found.append(clean)

    return found


def extract_configs_from_text(raw_text: str) -> list[str]:
    expanded = try_decode_base64_blob(raw_text)
    found: list[str] = []
    for line in expanded.splitlines():
        clean = line.strip()
        if clean.startswith(("vless://", "vmess://", "trojan://", "ss://")):
            found.append(clean)
    return found


async def fetch_pool_from_sources(sources: list[str], kind: str) -> tuple[list[str], int]:
    collected: list[str] = []
    active_sources = 0

    for url in sources:
        try:
            text = await asyncio.wait_for(
                asyncio.to_thread(fetch_url_text_sync, url, 4.5),
                timeout=6.0,
            )
            items = (
                extract_proxies_from_text(text)
                if kind == "proxy"
                else extract_configs_from_text(text)
            )
            if items:
                active_sources += 1
                collected.extend(items)
        except Exception:
            continue

    unique_items = list(dict.fromkeys(collected))
    return unique_items, active_sources


def extract_host_port(entry: str) -> tuple[str | None, int | None]:
    raw = entry.strip()
    try:
        if raw.startswith(("tg://", "https://", "http://")):
            parsed = urlparse(raw)
            if parsed.hostname and parsed.port:
                return parsed.hostname, int(parsed.port)
            if "server=" in raw and "port=" in raw:
                q = dict(
                    item.split("=", 1)
                    for item in raw.split("?", 1)[-1].split("&")
                    if "=" in item
                )
                if "server" in q and "port" in q:
                    return q["server"], int(q["port"])
            return None, None

        if "://" in raw:
            after_scheme = raw.split("://", 1)[1]
            host_part = after_scheme.split("?", 1)[0].split("#", 1)[0]
            if "@" in host_part:
                host_part = host_part.split("@", 1)[1]
            if ":" in host_part:
                host, port_str = host_part.rsplit(":", 1)
                return host.strip("[]"), int(port_str.split("/")[0])
            return None, None

        clean = raw
        if "@" in clean:
            clean = clean.split("@", 1)[1]
        parts = clean.split(":")
        if len(parts) >= 2:
            return parts[0].strip(), int(parts[1].strip())
    except Exception:
        return None, None
    return None, None


def tcp_check_sync(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def build_proxy_link(proxy_entry: str) -> str:
    raw = proxy_entry.strip()
    if raw.startswith(("https://", "http://", "tg://")):
        return raw

    clean = raw.replace("socks5://", "").replace("socks4://", "")
    user = ""
    password = ""
    host_port = clean

    if "@" in clean:
        creds, host_port = clean.split("@", 1)
        if ":" in creds:
            user, password = creds.split(":", 1)
        else:
            user = creds

    parts = host_port.split(":")
    if len(parts) >= 2:
        server = parts[0].strip()
        port = parts[1].strip()
        if len(parts) >= 4 and not user and not password:
            user = parts[2].strip()
            password = parts[3].strip()

        url = f"https://t.me/socks?server={quote(server)}&port={quote(port)}"
        if user:
            url += f"&user={quote(user)}"
        if password:
            url += f"&pass={quote(password)}"
        return url

    return raw


def format_clickable_proxies(proxies: list[str], label: str = "پروکسی | پروکسی") -> str:
    lines = []
    for p in proxies:
        link = build_proxy_link(p)
        if link.startswith(("https://", "http://", "tg://")):
            lines.append(f"[{label}]({link})")
        else:
            lines.append(f"`{link}`")
    return "\n".join(lines)


BOT_PROXIES = parse_env_items(ENV_BOT_PROXIES) or [
    "192.168.1.11:1080",
    "192.168.1.12:1080",
]

CHANNEL_PROXIES = parse_env_items(ENV_CHANNEL_PROXIES) or [
    "192.168.1.21:1080",
    "192.168.1.22:1080",
]

CONFIG_LIST = parse_env_items(ENV_CONFIGS) or [
    "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#Config1",
]

PROXY_SOURCES = parse_env_items(ENV_PROXY_SOURCES) or DEFAULT_PROXY_SOURCES
CONFIG_SOURCES = parse_env_items(ENV_CONFIG_SOURCES) or DEFAULT_CONFIG_SOURCES

QUOTES = [
    "یخی عاشق شد، اما برکه کم‌آب\nو ماهی در تقلا بود و بی‌تاب\nبه لبخندی تنش را کرد قربان\nکه ماهی جان بگیرد از همین آب",
    "در راه عشق، عقل را جای ماندن نیست.\nهر که آمد، از سرِ جان درگذشت.",
    "هرگاه گلی دیدی، به یاد آور که زیبایی ماندنی نیست.\nدر لحظه زندگی کن و قدر زیبایی‌ها را بدان.",
    "آزادی یعنی خواستنِ آنچه که مسئولیتش با توست؛\nنه فرار از انتخاب، که ایستادن پای آن.",
    "حقیقت همیشه در سادگی یافت می‌شود،\nنه در پیچیدگی کلمات.",
    "گاهی سکوت، بلندترین و صادقانه‌ترین پاسخِ یک دلِ خسته است.",
    "طلوع هر روز یعنی فرصتی تازه برای شروع دوباره، حتی اگر دیروز سخت گذشته باشد.",
    "درختان تنومند نیز روزی دانه‌های کوچکی بوده‌اند که تسلیم تاریکی خاک نشدند.",
]

PHOTO_URLS = parse_env_items(ENV_PHOTO_URLS) or [
    "https://images.unsplash.com/photo-1518770660439-4636190af475?w=800",
    "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=800",
    "https://images.unsplash.com/photo-1506744038136-46273834b3fb?w=800",
    "https://images.unsplash.com/photo-1469474968028-56623f02e42e?w=800",
    "https://images.unsplash.com/photo-1470071459604-3b5ec3a7fe05?w=800",
]

SOURCE_CACHE = {
    "proxies": [],
    "configs": [],
    "active_proxy_sources": 0,
    "active_config_sources": 0,
    "last_updated": 0.0,
}
CACHE_LOCK = asyncio.Lock()
CACHE_TTL_SECONDS = 1800

SEEN_HISTORY: dict[str, list[str]] = {
    "proxies": [],
    "configs": [],
    "quotes": [],
    "photos": [],
}
HISTORY_LOCK = asyncio.Lock()


async def pick_unique_item(bucket: str, pool: list[str]) -> str | None:
    if not pool:
        return None
    async with HISTORY_LOCK:
        seen = SEEN_HISTORY.setdefault(bucket, [])
        unseen = [item for item in pool if item not in seen]
        if not unseen:
            seen.clear()
            unseen = pool[:]
        chosen = random.choice(unseen)
        seen.append(chosen)
        return chosen


async def pick_unique_healthy_items(
    bucket: str,
    pool: list[str],
    limit: int,
    max_checks: int = 35,
    concurrency: int = 15,
) -> list[str]:
    if not pool:
        return []

    async with HISTORY_LOCK:
        seen = SEEN_HISTORY.setdefault(bucket, [])
        unseen = [item for item in pool if item not in seen]
        if len(unseen) < limit:
            seen.clear()
            unseen = pool[:]

    candidates = unseen[:]
    random.shuffle(candidates)
    candidates = candidates[:max_checks]

    semaphore = asyncio.Semaphore(concurrency)
    healthy: list[str] = []
    stop_event = asyncio.Event()

    async def worker(candidate: str):
        if stop_event.is_set():
            return
        host, port = extract_host_port(candidate)
        if not host or not port:
            return
        async with semaphore:
            if stop_event.is_set():
                return
            try:
                ok = await asyncio.wait_for(
                    asyncio.to_thread(tcp_check_sync, host, port, 1.0),
                    timeout=1.5,
                )
            except Exception:
                ok = False
            if ok and not stop_event.is_set():
                healthy.append(candidate)
                if len(healthy) >= limit:
                    stop_event.set()

    tasks = [asyncio.create_task(worker(c)) for c in candidates]
    try:
        await asyncio.wait_for(
            asyncio.gather(*tasks, return_exceptions=True),
            timeout=6.0,
        )
    except Exception:
        pass

    chosen_list = healthy[:limit] if healthy else candidates[:limit]

    async with HISTORY_LOCK:
        seen = SEEN_HISTORY.setdefault(bucket, [])
        for item in chosen_list:
            if item not in seen:
                seen.append(item)

    return chosen_list


async def refresh_source_cache(force: bool = False):
    async with CACHE_LOCK:
        now = time.time()
        if (
            not force
            and SOURCE_CACHE["last_updated"] > 0
            and (now - SOURCE_CACHE["last_updated"]) < CACHE_TTL_SECONDS
        ):
            return

        proxies, active_p = await fetch_pool_from_sources(PROXY_SOURCES, "proxy")
        configs, active_c = await fetch_pool_from_sources(CONFIG_SOURCES, "config")

        if proxies:
            SOURCE_CACHE["proxies"] = proxies
            SOURCE_CACHE["active_proxy_sources"] = active_p
        if configs:
            SOURCE_CACHE["configs"] = configs
            SOURCE_CACHE["active_config_sources"] = active_c
        SOURCE_CACHE["last_updated"] = time.time()
        logging.info(
            f"کش منابع به‌روز شد | پروکسی: {len(SOURCE_CACHE['proxies'])} | کانفیگ: {len(SOURCE_CACHE['configs'])}"
        )


async def background_cache_updater(context: ContextTypes.DEFAULT_TYPE):
    try:
        await refresh_source_cache(force=True)
    except Exception as e:
        logging.error(f"خطا در به‌روزرسانی پس‌زمینه: {e}")


async def keepalive_pinger(context: ContextTypes.DEFAULT_TYPE):
    if not KEEPALIVE_URL:
        return

    def ping_sync():
        target = KEEPALIVE_URL.rstrip("/") + "/"
        req = urllib.request.Request(target, headers={"User-Agent": "Render-KeepAlive/1.0"})
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            return resp.status

    try:
        status = await asyncio.to_thread(ping_sync)
        logging.info(f"KeepAlive ping موفق | status={status}")
    except Exception as e:
        logging.warning(f"KeepAlive ping ناموفق بود: {e}")


def build_user_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    rows = [
        ["⚡ دریافت پروکسی اختصاصی", "🔒 دریافت کانفیگ امن"],
        ["📌 راهنما و کانال ما"],
    ]
    if is_admin(user_id):
        rows.append(["🔄 بروزرسانی فوری منابع", "📊 وضعیت منابع"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, one_time_keyboard=False)


async def is_user_subscribed(bot, user_id: int) -> bool:
    if not CHANNEL_ID:
        return True
    try:
        member = await asyncio.wait_for(
            bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id),
            timeout=5.0,
        )
        return member.status in ["member", "administrator", "creator"]
    except Exception as e:
        logging.warning(f"بررسی عضویت ناموفق بود (اجازه دسترسی موقت): {e}")
        return True


async def get_fresh_proxies(fallback_list: list[str], limit: int) -> list[str]:
    if not SOURCE_CACHE["proxies"]:
        await refresh_source_cache(force=False)
    pool = SOURCE_CACHE["proxies"] or fallback_list
    return await pick_unique_healthy_items("proxies", pool, limit=limit)


async def get_fresh_configs(limit: int) -> list[str]:
    if not SOURCE_CACHE["configs"]:
        await refresh_source_cache(force=False)
    pool = SOURCE_CACHE["configs"] or CONFIG_LIST
    return await pick_unique_healthy_items("configs", pool, limit=limit)


async def log_any_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id if update.effective_user else "unknown"
    msg_text = update.message.text if (update.message and update.message.text) else "<non-text>"
    logging.info(f"آپدیت دریافت شد | user={user_id} | text={msg_text}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    user = update.effective_user
    bot = context.bot
    kb = build_user_keyboard(user.id)
    logging.info(f"درخواست /start از کاربر {user.id}")

    if not await is_user_subscribed(bot, user.id):
        handle = format_channel_handle(CHANNEL_ID)
        channel_hint = f"\nکانال ما: {handle}" if handle.startswith("@") else ""
        await update.message.reply_text(
            f"⚠️ برای استفاده از ربات، ابتدا باید در کانال ما عضو شوید.{channel_hint}\n"
            "پس از عضویت، مجدداً /start را بفرستید.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    await update.message.reply_text(
        "سلام! خوش آمدید.\n"
        "ربات آماده است؛ از دکمه‌های زیر استفاده کنید:",
        reply_markup=kb,
    )


async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    text = (update.message.text or "").strip()
    user = update.effective_user
    bot = context.bot
    kb = build_user_keyboard(user.id)

    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⛔ ابتدا باید در کانال عضو شوید. سپس /start را بزنید.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if text == "⚡ دریافت پروکسی اختصاصی":
        status_msg = await update.message.reply_text(
            "⏳ در حال انتخاب پروکسی‌های جدید و تست اتصال...",
            reply_markup=kb,
        )
        selected_proxies = await get_fresh_proxies(BOT_PROXIES, limit=4)
        quote = await pick_unique_item("quotes", QUOTES) or ""
        proxies_block = format_clickable_proxies(selected_proxies)
        handle = format_channel_handle(CHANNEL_ID)
        footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""

        response_text = f"{quote}\n\n{proxies_block}{footer}"
        try:
            await status_msg.edit_text(
                response_text,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        except Exception:
            await update.message.reply_text(
                response_text,
                reply_markup=kb,
                disable_web_page_preview=True,
            )

    elif text == "🔒 دریافت کانفیگ امن":
        status_msg = await update.message.reply_text(
            "⏳ در حال انتخاب کانفیگ‌های جدید و تست اتصال...",
            reply_markup=kb,
        )
        healthy_configs = await get_fresh_configs(limit=2)
        configs_block = "\n\n".join(f"`{c}`" for c in healthy_configs)
        response_text = (
            "🔒 *کانفیگ‌های پیشنهادی شما*\n\n"
            f"{configs_block}\n\n"
            "💡 برای کپی کردن روی هر کد ضربه بزنید."
        )
        try:
            await status_msg.edit_text(response_text, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(response_text, reply_markup=kb)

    elif text == "📌 راهنما و کانال ما":
        handle = format_channel_handle(CHANNEL_ID)
        channel_line = f"📢 کانال رسمی: {handle}\n" if handle.startswith("@") else ""
        await update.message.reply_text(
            f"{channel_line}"
            "⏱ ارسال خودکار پست پروکسی همراه با متن و عکس غیرتکراری در کانال هر ۳ ساعت یک‌بار انجام می‌شود.\n"
            f"🌐 تعداد منابع جستجو: {len(PROXY_SOURCES)} منبع پروکسی و {len(CONFIG_SOURCES)} منبع کانفیگ.",
            reply_markup=kb,
        )

    elif text == "🔄 بروزرسانی فوری منابع" and is_admin(user.id):
        await update.message.reply_text("🔄 در حال بروزرسانی منابع...", reply_markup=kb)
        await refresh_source_cache(force=True)
        await update.message.reply_text(
            f"✅ بروزرسانی انجام شد.\n"
            f"• پروکسی‌های یکتا: {len(SOURCE_CACHE['proxies'])}\n"
            f"• کانفیگ‌های یکتا: {len(SOURCE_CACHE['configs'])}",
            reply_markup=kb,
        )

    elif text == "📊 وضعیت منابع" and is_admin(user.id):
        age_sec = (
            int(time.time() - SOURCE_CACHE["last_updated"])
            if SOURCE_CACHE["last_updated"] > 0
            else -1
        )
        age_text = f"{age_sec // 60} دقیقه قبل" if age_sec >= 0 else "هنوز انجام نشده"
        await update.message.reply_text(
            "📊 *وضعیت مخزن*\n\n"
            f"• منابع پروکسی: {len(PROXY_SOURCES)} (فعال: {SOURCE_CACHE['active_proxy_sources']})\n"
            f"• منابع کانفیگ: {len(CONFIG_SOURCES)} (فعال: {SOURCE_CACHE['active_config_sources']})\n"
            f"• پروکسی در کش: {len(SOURCE_CACHE['proxies'])}\n"
            f"• کانفیگ در کش: {len(SOURCE_CACHE['configs'])}\n"
            f"• مصرف‌شده (پروکسی/کانفیگ/متن/عکس): "
            f"{len(SEEN_HISTORY['proxies'])}/{len(SEEN_HISTORY['configs'])}/{len(SEEN_HISTORY['quotes'])}/{len(SEEN_HISTORY['photos'])}\n"
            f"• آخرین بروزرسانی: {age_text}",
            reply_markup=kb,
            parse_mode="Markdown",
        )


async def send_combined_channel_post(context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        return

    bot = context.bot
    selected_proxies = await get_fresh_proxies(CHANNEL_PROXIES, limit=5)
    quote = await pick_unique_item("quotes", QUOTES) or ""
    proxies_block = format_clickable_proxies(selected_proxies)
    handle = format_channel_handle(CHANNEL_ID)
    footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""

    full_text = f"{quote}\n\n{proxies_block}{footer}"
    photo_url = await pick_unique_item("photos", PHOTO_URLS) if PHOTO_URLS else None
    use_photo = bool(photo_url) and random.choice([True, False])

    try:
        if use_photo and photo_url and len(full_text) <= 1024:
            await bot.send_photo(
                chat_id=CHANNEL_ID,
                photo=photo_url,
                caption=full_text,
                parse_mode="Markdown",
            )
        else:
            await bot.send_message(
                chat_id=CHANNEL_ID,
                text=full_text,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
    except Exception as e:
        logging.error(f"خطا در ارسال به کانال: {e}")


async def post_init(application):
    try:
        await application.bot.delete_webhook(drop_pending_updates=True)
        logging.info("Webhook بررسی و پاکسازی شد.")
    except Exception as e:
        logging.warning(f"خطا در حذف Webhook: {e}")

    def check_direct_updates():
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates?timeout=5"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                count = len(data.get("result", []))
                logging.info(f"تست مستقیم getUpdates: ok={data.get('ok')} | count={count}")
        except Exception as e:
            logging.error(f"خطا در تست مستقیم getUpdates: {e}")

    await asyncio.to_thread(check_direct_updates)


def main():
    if not TOKEN:
        raise RuntimeError("متغیر محیطی TOKEN تنظیم نشده است!")

    flask_thread = threading.Thread(target=run_flask_server, daemon=True)
    flask_thread.start()

    application = (
        ApplicationBuilder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    if application.job_queue is None:
        raise RuntimeError(
            "JobQueue در دسترس نیست. در requirements.txt از python-telegram-bot[job-queue]>=21.0 استفاده کنید."
        )

    application.add_handler(MessageHandler(filters.ALL, log_any_update), group=-1)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_buttons)
    )

    job_queue = application.job_queue
    job_queue.run_repeating(keepalive_pinger, interval=300, first=20)
    job_queue.run_repeating(background_cache_updater, interval=1800, first=10)
    job_queue.run_repeating(send_combined_channel_post, interval=10800, first=30)

    logging.info("ربات آماده است و polling آغاز شد.")
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.error("خطای بحرانی:\n%s", traceback.format_exc())
        raise
