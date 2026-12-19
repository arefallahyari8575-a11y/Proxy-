import asyncio
import logging
import os
import random
import re
import socket
import threading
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

# بازه ارسال به کانال: هر ۳ ساعت یک‌بار (۱۰۸۰۰ ثانیه)
CHANNEL_POST_INTERVAL_SECONDS = 3 * 60 * 60

# لیست‌های دستی/پشتیبان (در صورت نیاز از Environment Variables رندر)
ENV_BOT_PROXIES = os.environ.get("BOT_PROXIES", "")
ENV_CHANNEL_PROXIES = os.environ.get("CHANNEL_PROXIES", "")
ENV_CONFIGS = os.environ.get("CONFIGS", "")
ENV_PHOTO_URLS = os.environ.get("PHOTO_URLS", "")

# منابع آنلاین برای جستجوی خودکار پروکسی و کانفیگ (با کاما یا خط جدید جدا کنید)
ENV_PROXY_SOURCES = os.environ.get("PROXY_SOURCES", "")
ENV_CONFIG_SOURCES = os.environ.get("CONFIG_SOURCES", "")

DEFAULT_PROXY_SOURCES = [
    "https://raw.githubusercontent.com/SoliSpirit/mtproto/master/all_proxies.txt",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt",
]

DEFAULT_CONFIG_SOURCES = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/vmess.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/Splitted-By-Protocol/trojan.txt",
    "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
]

app = Flask(__name__)


@app.route("/")
def health_check():
    return "Bot is running perfectly!"


def start_server():
    app.run(host="0.0.0.0", port=PORT)


def parse_env_items(raw_text: str) -> list[str]:
    if not raw_text.strip():
        return []
    parts = [line.strip() for line in raw_text.replace(",", "\n").splitlines()]
    return [p for p in parts if p]


def format_channel_handle(channel_id: str) -> str:
    value = (channel_id or "").strip()
    if not value:
        return ""
    if value.startswith("-100"):
        return value
    return value if value.startswith("@") else f"@{value}"


def fetch_url_text_sync(url: str, timeout: float = 8.0) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; ProxyBot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def extract_proxies_from_text(raw_text: str) -> list[str]:
    found = []
    for match in re.findall(
        r"(?:https://t\.me/(?:proxy|socks)\?[^\s\"'<>]+|tg://(?:proxy|socks)\?[^\s\"'<>]+)",
        raw_text,
    ):
        found.append(match.strip())

    for line in raw_text.splitlines():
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
    found = []
    for line in raw_text.splitlines():
        clean = line.strip()
        if clean.startswith(("vless://", "vmess://", "trojan://", "ss://")):
            found.append(clean)
    return found


async def fetch_pool_from_sources(sources: list[str], kind: str) -> list[str]:
    collected = []
    for url in sources:
        try:
            text = await asyncio.to_thread(fetch_url_text_sync, url, 8.0)
            if kind == "proxy":
                items = extract_proxies_from_text(text)
            else:
                items = extract_configs_from_text(text)
            collected.extend(items)
            logging.info(f"منبع {url}: {len(items)} مورد دریافت شد.")
        except Exception as e:
            logging.warning(f"خطا در دریافت از منبع {url}: {e}")

    return list(dict.fromkeys(collected))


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


def tcp_check_sync(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


async def filter_healthy_items(
    items: list[str], limit: int, max_checks: int = 40
) -> list[str]:
    shuffled = items[:]
    random.shuffle(shuffled)
    candidates = shuffled[:max_checks]
    healthy = []

    for item in candidates:
        host, port = extract_host_port(item)
        if not host or not port:
            continue
        is_ok = await asyncio.to_thread(tcp_check_sync, host, port, 1.8)
        if is_ok:
            healthy.append(item)
            if len(healthy) >= limit:
                break

    return healthy if healthy else candidates[:limit]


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


def format_clickable_proxies(
    proxies: list[str], label: str = "پروکسی | پروکسی"
) -> str:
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
]

PHOTO_URLS = parse_env_items(ENV_PHOTO_URLS) or [
    "https://images.unsplash.com/photo-1518770660439-4636190af475?w=800",
    "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=800",
]

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["⚡ دریافت پروکسی اختصاصی", "🔒 دریافت کانفیگ امن"],
        ["📌 راهنما و کانال ما"],
    ],
    resize_keyboard=True,
    one_time_keyboard=False,
)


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
    online_pool = await fetch_pool_from_sources(PROXY_SOURCES, "proxy")
    pool = online_pool if online_pool else fallback_list
    return await filter_healthy_items(pool, limit=limit)


async def get_fresh_configs(limit: int) -> list[str]:
    online_pool = await fetch_pool_from_sources(CONFIG_SOURCES, "config")
    pool = online_pool if online_pool else CONFIG_LIST
    
