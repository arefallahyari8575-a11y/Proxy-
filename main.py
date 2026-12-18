import asyncio
import logging
import os
import random
import socket
import threading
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

# اختیاری: لیست‌های واقعی را می‌توان از Environment Variables رندر هم داد
ENV_BOT_PROXIES = os.environ.get("BOT_PROXIES", "")
ENV_CHANNEL_PROXIES = os.environ.get("CHANNEL_PROXIES", "")
ENV_CONFIGS = os.environ.get("CONFIGS", "")
ENV_PHOTO_URLS = os.environ.get("PHOTO_URLS", "")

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


async def filter_healthy_items(items: list[str], limit: int) -> list[str]:
    shuffled = items[:]
    random.shuffle(shuffled)
    healthy = []

    for item in shuffled:
        host, port = extract_host_port(item)
        if not host or not port:
            continue
        is_ok = await asyncio.to_thread(tcp_check_sync, host, port, 2.0)
        if is_ok:
            healthy.append(item)
            if len(healthy) >= limit:
                break

    return healthy if healthy else shuffled[:limit]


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
    "192.168.1.13:1080",
    "192.168.1.14:1080",
    "192.168.1.15:1080",
    "192.168.1.16:1080",
]

CHANNEL_PROXIES = parse_env_items(ENV_CHANNEL_PROXIES) or [
    "192.168.1.21:1080",
    "192.168.1.22:1080",
    "192.168.1.23:1080",
    "192.168.1.24:1080",
    "192.168.1.25:1080",
    "192.168.1.26:1080",
    "192.168.1.27:1080",
]

CONFIG_LIST = parse_env_items(ENV_CONFIGS) or [
    "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#Config1",
]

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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot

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
        reply_markup=MAIN_KEYBOARD,
    )


async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user
    bot = context.bot

    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⛔ ابتدا باید در کانال عضو شوید. سپس /start را بزنید.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if text == "⚡ دریافت پروکسی اختصاصی":
        await update.message.reply_text(
            "⏳ در حال تست و انتخاب پروکسی‌های سالم...",
            reply_markup=MAIN_KEYBOARD,
        )
        selected_proxies = await filter_healthy_items(BOT_PROXIES, limit=4)
        quote = random.choice(QUOTES)
        proxies_block = format_clickable_proxies(selected_proxies)
        handle = format_channel_handle(CHANNEL_ID)
        footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""

        response_text = f"{quote}\n\n{proxies_block}{footer}"
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )

    elif text == "🔒 دریافت کانفیگ امن":
        healthy_configs = await filter_healthy_items(CONFIG_LIST, limit=1)
        chosen_config = healthy_configs[0] if healthy_configs else random.choice(CONFIG_LIST)
        response_text = (
            "🔒 *کانفیگ اختصاصی شما*\n\n"
            f"`{chosen_config}`\n\n"
            "💡 برای کپی کردن روی کد ضربه بزنید."
        )
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="Markdown",
        )

    elif text == "📌 راهنما و کانال ما":
        handle = format_channel_handle(CHANNEL_ID)
        channel_line = f"📢 کانال رسمی: {handle}\n" if handle.startswith("@") else ""
        await update.message.reply_text(
            f"{channel_line}"
            "⏱ ارسال خودکار پست پروکسی همراه با متن و عکس تصادفی در کانال هر ۳ ساعت یک‌بار انجام می‌شود.\n"
            "برای دریافت پروکسی یا کانفیگ مستقیم از دکمه‌های پایین استفاده کنید.",
            reply_markup=MAIN_KEYBOARD,
        )


async def send_combined_channel_post(context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        logging.warning("CHANNEL_ID تنظیم نشده است.")
        return

    bot = context.bot
    selected_proxies = await filter_healthy_items(CHANNEL_PROXIES, limit=5)
    quote = random.choice(QUOTES)
    proxies_block = format_clickable_proxies(selected_proxies)
    handle = format_channel_handle(CHANNEL_ID)
    footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""

    full_text = f"{quote}\n\n{proxies_block}{footer}"
    use_photo = bool(PHOTO_URLS) and random.choice([True, False])

    try:
        # محدودیت کپشن عکس در تلگرام ۱۰۲۴ کاراکتر است
        if use_photo and len(full_text) <= 1024:
            photo_url = random.choice(PHOTO_URLS)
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
        # اگر ارسال با عکس خطا داد، تلاش برای ارسال به‌صورت متن ساده/مارک‌داون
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
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()

    application = ApplicationBuilder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_buttons)
    )

    job_queue = application.job_queue
    # ارسال ترکیبی (متن تصادفی + پروکسی‌های تست‌شده + عکس تصادفی) هر ۳ ساعت (۱۰۸۰۰ ثانیه)
    job_queue.run_repeating(send_combined_channel_post, interval=10800, first=10)

    application.run_polling()


if __name__ == "__main__":
    main()
