import logging
import os
import random
import threading
from urllib.parse import quote
from flask import Flask
from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

TOKEN = os.environ.get("TOKEN")
CHANNEL_ID = os.environ.get("CHANNEL_ID", "")
PORT = int(os.environ.get("PORT", 10000))

app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is running perfectly!"

def start_server():
    app.run(host='0.0.0.0', port=PORT)

def format_channel_handle(channel_id: str) -> str:
    value = (channel_id or "").strip()
    if not value:
        return ""
    if value.startswith("-100"):
        return value
    return value if value.startswith("@") else f"@{value}"

def build_proxy_link(proxy_entry: str) -> str:
    raw = proxy_entry.strip()
    if raw.startswith(('https://', 'http://', 'tg://')):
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
        if link.startswith(('https://', 'http://', 'tg://')):
            lines.append(f"[{label}]({link})")
        else:
            lines.append(f"`{link}`")
    return "\n".join(lines)

BOT_PROXIES = [
    "192.168.1.11:1080",
    "192.168.1.12:1080",
    "192.168.1.13:1080",
    "192.168.1.14:1080",
    "192.168.1.15:1080",
    "192.168.1.16:1080"
]

CHANNEL_PROXIES = [
    "192.168.1.21:1080",
    "192.168.1.22:1080",
    "192.168.1.23:1080",
    "192.168.1.24:1080",
    "192.168.1.25:1080",
    "192.168.1.26:1080",
    "192.168.1.27:1080"
]

QUOTES = [
    "یخی عاشق شد، اما برکه کم‌آب\nو ماهی در تقلا بود و بی‌تاب\nبه لبخندی تنش را کرد قربان\nکه ماهی جان بگیرد از همین آب",
    "در راه عشق، عقل را جای ماندن نیست.\nهر که آمد، از سرِ جان درگذشت.",
    "هرگاه گلی دیدی، به یاد آور که زیبایی ماندنی نیست.\nدر لحظه زندگی کن و قدر زیبایی‌ها را بدان.",
    "آزادی یعنی خواستنِ آنچه که مسئولیتش با توست؛\nنه فرار از انتخاب، که ایستادن پای آن.",
    "حقیقت همیشه در سادگی یافت می‌شود،\nنه در پیچیدگی کلمات."
]

PHOTO_URLS = [
    "https://images.unsplash.com/photo-1518770660439-4636190af475?w=500",
    "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=500"
]

MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["⚡ دریافت پروکسی اختصاصی", "🔒 دریافت کانفیگ امن"],
        ["📌 راهنما و کانال ما"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

async def is_user_subscribed(bot, user_id: int) -> bool:
    if not CHANNEL_ID:
        return True
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ['member', 'administrator', 'creator']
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
            f"پس از عضویت، مجدداً /start را بفرستید.",
            reply_markup=ReplyKeyboardRemove()
        )
        return
        
    await update.message.reply_text(
        "سلام! خوش آمدید.\n"
        "عضویت شما تأیید شد. از دکمه‌های زیر در پایین صفحه استفاده کنید:",
        reply_markup=MAIN_KEYBOARD
    )

async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user
    bot = context.bot
    
    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⛔ ابتدا باید در کانال عضو شوید. سپس /start را بزنید.",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    if text == "⚡ دریافت پروکسی اختصاصی":
        selected_proxies = random.sample(BOT_PROXIES, k=min(4, len(BOT_PROXIES)))
        quote = random.choice(QUOTES)
        proxies_block = format_clickable_proxies(selected_proxies)
        handle = format_channel_handle(CHANNEL_ID)
        footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""
        
        keyboard = [[
            InlineKeyboardButton("👍 سالم", callback_data="working"),
            InlineKeyboardButton("👎 خراب", callback_data="not_working")
        ]]
        
        response_text = f"{quote}\n\n{proxies_block}{footer}"
        await update.message.reply_text(
            response_text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='Markdown',
            disable_web_page_preview=True
        )

    elif text == "🔒 دریافت کانفیگ امن":
        sample_config = "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#MyConfig"
        response_text = (
            "🔒 *کانفیگ اختصاصی شما*\n\n"
            f"`{sample_config}`\n\n"
            "💡 برای کپی کردن روی کد ضربه بزنید."
        )
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode='Markdown'
        )

    elif text == "📌 راهنما و کانال ما":
        handle = format_channel_handle(CHANNEL_ID)
        channel_line = f"📢 کانال رسمی: {handle}\n" if handle.startswith("@") else ""
        await update.message.reply_text(
            f"{channel_line}"
            f"⏱ ارسال خودکار پروکسی در کانال هر ۲ ساعت یک‌بار انجام می‌شود.\n"
            f"برای دریافت پروکسی یا کانفیگ مستقیم از دکمه‌های پایین استفاده کنید.",
            reply_markup=MAIN_KEYBOARD
        )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "working":
        await query.edit_message_text(text=query.message.text + "\n\n✔️ فیدبک شما ثبت شد: پروکسی سالم است.", parse_mode='Markdown', disable_web_page_preview=True)
    elif query.data == "not_working":
        await query.edit_message_text(text=query.message.text + "\n\n❌ فیدبک شما ثبت شد: پروکسی خراب است.", parse_mode='Markdown', disable_web_page_preview=True)

async def send_to_channel(context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        logging.warning("CHANNEL_ID تنظیم نشده است.")
        return

    bot = context.bot
    selected_proxies = random.sample(CHANNEL_PROXIES, k=min(5, len(CHANNEL_PROXIES)))
    quote = random.choice(QUOTES)
    proxies_block = format_clickable_proxies(selected_proxies)
    handle = format_channel_handle(CHANNEL_ID)
    footer = f"\n\n🔥 {handle}" if handle.startswith("@") else ""
    
    keyboard = [[
        InlineKeyboardButton("👍 سالم", callback_data="working"),
        InlineKeyboardButton("👎 خراب", callback_data="not_working")
    ]]

    text = f"{quote}\n\n{proxies_block}{footer}"

    try:
        await bot.send_message(
            chat_id=CHANNEL_ID,
            text=text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='Markdown',
            disable_web_page_preview=True
        )
    except Exception as e:
        logging.error(f"خطا در ارسال پست کانال: {e}")

async def send_random_post(context: ContextTypes.DEFAULT_TYPE):
    if not CHANNEL_ID:
        return

    bot = context.bot
    quote = random.choice(QUOTES)
    handle = format_channel_handle(CHANNEL_ID)
    footer = f"\n\n✨ {handle}" if handle.startswith("@") else ""

    try:
        # ۵۰٪ احتمال ارسال همراه با عکس
        if random.choice([True, False]):
            photo_url = random.choice(PHOTO_URLS)
            await bot.send_photo(
                chat_id=CHANNEL_ID,
                photo=photo_url,
                caption=f"{quote}{footer}"
            )
        else:
            await bot.send_message(
                chat_id=CHANNEL_ID,
                text=f"{quote}{footer}"
            )
    except Exception as e:
        logging.error(f"خطا در ارسال پست تصادفی: {e}")

def main():
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()

    application = ApplicationBuilder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_buttons))
    application.add_handler(CallbackQueryHandler(button_handler))

    job_queue = application.job_queue
    # ارسال پروکسی‌ها هر ۲ ساعت (۷۲۰۰ ثانیه)
    job_queue.run_repeating(send_to_channel, interval=7200, first=10)
    # ارسال متن/عکس تصادفی هر ۱ ساعت (۳۶۰۰ ثانیه)
    job_queue.run_repeating(send_random_post, interval=3600, first=1800)

    application.run_polling()

if __name__ == '__main__':
    main()
