import asyncio
import base64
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
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = os.environ.get("TOKEN")
CHANNEL_ID = os.environ.get("CHANNEL_ID", "")
PORT = int(os.environ.get("PORT", 10000))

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
    "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/Splitted-By-Protocol/trojan.txt",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
    "https://raw.githubusercontent.com/peasftw/v2ray-configs/main/vless.txt",
    "https://raw.githubusercontent.com/mheidari98/.your-freedom-config/main/config.txt",
    "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/sub.txt",
]

app = Flask(__name__)


@app.route("/")
def health_check():
    return "Bot is running perfectly!"


def start_server():
    app.run(host="0.0.0.0", port=PORT, use_reloader=False)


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


def fetch_url_text_sync(url: str, timeout: float = 9.0) -> str:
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
            text = await asyncio.to_thread(fetch_url_text_sync, url, 9.0)
            items = (
                extract_proxies_from_text(text)
                if kind == "proxy"
                else extract_configs_from_text(text)
            )
            if items:
                active_sources += 1
                collected.extend(items)
            logging.info(f"منبع [{kind}] {url}: {len(items)} مورد استخراج شد.")
        except Exception as e:
            logging.warning(f"خطا در دریافت از منبع {url}: {e}")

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


def tcp_check_sync(host: str, port: int, timeout: float = 1.6) -> bool:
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
]

PHOTO_URLS = parse_env_items(ENV_PHOTO_URLS) or [
    "https://images.unsplash.com/photo-1518770660439-4636190af475?w=800",
    "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=800",
    "https://images.unsplash.com/photo-1506744038136-46273834b3fb?w=800",
    "https://images.unsplash.com/photo-1469474968028-56623f02e42e?w=800",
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

# حافظه برای جلوگیری از تکرار پروکسی، کانفیگ، متن و عکس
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
            # همه گزینه‌های این مخزن استفاده شده‌اند؛ ریست چرخه برای شروع دور جدید
            seen.clear()
            unseen = pool[:]
        chosen = random.choice(unseen)
        seen.append(chosen)
        return chosen


async def pick_unique_healthy_items(
    bucket: str,
    pool: list[str],
    limit: int,
    max_checks: int = 100,
    concurrency: int = 20,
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
            ok = await asyncio.to_thread(tcp_check_sync, host, port, 1.6)
            if ok and not stop_event.is_set():
                healthy.append(candidate)
                if len(healthy) >= limit:
                    stop_event.set()

    tasks = [asyncio.create_task(worker(c)) for c in candidates]
    await asyncio.gather(*tasks, return_exceptions=True)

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


async def background_cache_updater(context: ContextTypes.DEFAULT_TYPE):
    await refresh_source_cache(force=True)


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
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ["member", "administrator", "creator"]
    except Exception as e:
        logging.error(f"خطا در بررسی عضویت: {e}")
        return False


async def get_fresh_proxies(fallback_list: list[str], limit: int) -> list[str]:
    await refresh_source_cache(force=False)
    pool = SOURCE_CACHE["proxies"] or fallback_list
    return await pick_unique_healthy_items("proxies", pool, limit=limit)


async def get_fresh_configs(limit: int) -> list[str]:
    await refresh_source_cache(force=False)
    pool = SOURCE_CACHE["configs"] or CONFIG_LIST
    return await pick_unique_healthy_items("configs", pool, limit=limit)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot
    kb = build_user_keyboard(user.id)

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
        "عضویت شما تأیید شد. از دکمه‌های زیر در پایین صفحه استفاده کنید:",
        reply_markup=kb,
    )


async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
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
        await update.message.reply_text(
            "⏳ در حال جستجو و انتخاب پروکسی‌های جدید و سالم...",
            reply_markup=kb,
        )
        selected_proxies = await get_fresh_proxies(BOT_PROXIES, limit=4)
        quote = await pick_unique_item("quotes", QUOTES) or ""
        proxies_block = format_clickable_proxies(selected_proxies)
        handle = format_channel_handle(CHANNEL_ID)
        footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""

        response_text = f"{quote}\n\n{proxies_block}{footer}"
        await update.message.reply_text(
            response_text,
            reply_markup=kb,
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )

    elif text == "🔒 دریافت کانفیگ امن":
        await update.message.reply_text(
            "⏳ در حال جستجو و انتخاب کانفیگ‌های جدید و سالم...",
            reply_markup=kb,
        )
        healthy_configs = await get_fresh_configs(limit=2)
        configs_block = "\n\n".join(f"`{c}`" for c in healthy_configs)
        response_text = (
            "🔒 *کانفیگ‌های پیشنهادی شما*\n\n"
            f"{configs_block}\n\n"
            "💡 برای کپی کردن روی هر کد ضربه بزنید."
        )
        await update.message.reply_text(
            response_text,
            reply_markup=kb,
            parse_mode="Markdown",
        )

    elif text == "📌 راهنما و کانال ما":
        handle = format_channel_handle(CHANNEL_ID)
        channel_line = f"📢 کانال رسمی: {handle}\n" if handle.startswith("@") else ""
        await update.message.reply_text(
            f"{channel_line}"
            "⏱ ارسال خودکار پست پروکسی همراه با متن و عکس غیرتکراری در کانال هر ۳ ساعت یک‌بار انجام می‌شود.\n"
            f"🌐 تعداد منابع فعال جستجو: {len(PROXY_SOURCES)} منبع پروکسی و {len(CONFIG_SOURCES)} منبع کانفیگ.",
            reply_markup=kb,
        )

    elif text == "🔄 بروزرسانی فوری منابع" and is_admin(user.id):
        await update.message.reply_text("🔄 در حال دریافت مجدد از تمام منابع...", reply_markup=kb)
        await refresh_source_cache(force=True)
        await update.message.reply_text(
            f"✅ منابع بروزرسانی شدند.\n"
            f"• پروکسی‌های کش‌شده: {len(SOURCE_CACHE['proxies'])}\n"
            f"• کانفیگ‌های کش‌شده: {len(SOURCE_CACHE['configs'])}",
            reply_markup=kb,
        )

    elif text == "📊 وضعیت منابع" and is_admin(user.id):
        age_sec = (
            int(time.time() - SOURCE_CACHE["last_updated"])
            if SOURCE_CACHE["last_updated"] > 0
            else -1
        )
        age_text = f"{age_sec // 60} دقیقه قبل" if age_sec >= 0 else "هنوز بروزرسانی نشده"
        await update.message.reply_text(
            "📊 *وضعیت مخزن و جلوگیری از تکرار*\n\n"
            f"• منابع پروکسی: {len(PROXY_SOURCES)} (فعال: {SOURCE_CACHE['active_proxy_sources']})\n"
            f"• منابع کانفیگ: {len(CONFIG_SOURCES)} (فعال: {SOURCE_CACHE['active_config_sources']})\n"
            f"• پروکسی‌های یکتا در کش: {len(SOURCE_CACHE['proxies'])}\n"
            f"• کانفیگ‌های یکتا در کش: {len(SOURCE_CACHE['configs'])}\n"
            f"• پروکسی‌های مصرف‌شده در چرخه فعلی: {len(SEEN_HISTORY['proxies'])}\n"
            f"• کانفیگ‌های مصرف‌شده در چرخه فعلی: {len(SEEN_HISTORY['configs'])}\n"
            f"• متن‌های مصرف‌شده در چرخه فعلی: {len(SEEN_HISTORY['quotes'])}\n"
            f"• عکس‌های مصرف‌شده در چرخه فعلی: {len(SEEN_HISTORY['photos'])}\n"
            f"• آخرین بروزرسانی: {age_text}",
            reply_markup=kb,
            parse_mode="Markdown",
        )


async def send_combined_channel_post(context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        logging.warning("CHANNEL_ID تنظیم نشده است.")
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
        logging.error(f"خطا در ارسال پست ترکیبی به کانال: {e}")
        if use_photo:
            try:
                await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=full_text,
                    parse_mode="Markdown",
                    disable_web_page_preview=True,
                )
            except Exception as fallback_err:
                logging.error(f"خطا در ارسال جایگزین متنی به کانال: {fallback_err}")


def main():
    if not TOKEN:
        raise RuntimeError("متغیر محیطی TOKEN تنظیم نشده است!")

    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    application = ApplicationBuilder().token(TOKEN).build()

    if application.job_queue is None:
        raise RuntimeError(
            "JobQueue در دسترس نیست. مطمئن شوید در requirements.txt عبارت "
            "python-telegram-bot[job-queue] قرار دارد."
        )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_buttons)
    )

    job_queue = application.job_queue
    job_queue.run_repeating(background_cache_updater, interval=1800, first=5)
    job_queue.run_repeating(send_combined_channel_post, interval=10800, first=20)

    application.run_polling()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.error("خطای بحرانی در اجرای ربات:\n%s", traceback.format_exc())
        raise
