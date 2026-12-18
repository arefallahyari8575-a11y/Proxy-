import logging
import os
import random
import threading
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    filters,
)

# تنظیمات لاگ‌گیری
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# دریافت متغیرهای محیطی از رندر
TOKEN = os.environ.get("TOKEN")
CHANNEL_ID = os.environ.get("@ProxyDailyIR")
PORT = int(os.environ.get("PORT", 10000))

# راه‌اندازی وب‌سرور برای جلوگیری از خطای پورت رندر
app = Flask(__name__)


@app.route("/")
def health_check():
    return "Bot is running perfectly!"


def start_server():
    app.run(host="0.0.0.0", port=PORT)


# لیست جداگانه پروکسی‌های ربات و کانال
BOT_PROXIES = [
    "socks5://proxy1.bot.com:1080",
    "socks5://proxy2.bot.com:1080",
    "socks5://proxy3.bot.com:1080",
    "socks5://proxy4.bot.com:1080",
    "socks5://proxy5.bot.com:1080",
    "socks5://proxy6.bot.com:1080",
]

CHANNEL_PROXIES = [
    "socks5://proxy1.chan.com:1080",
    "socks5://proxy2.chan.com:1080",
    "socks5://proxy3.chan.com:1080",
    "socks5://proxy4.chan.com:1080",
    "socks5://proxy5.chan.com:1080",
    "socks5://proxy6.chan.com:1080",
    "socks5://proxy7.chan.com:1080",
]

QUOTES = [
    "هرگاه گلی دیدی، به یاد آور که زیبایی ماندنی نیست. - حافظ",
    "در راه عشق، عقل را جای ماندن نیست. - مولانا",
    "انسان برای رنج کشیدن زاده شده است، نه برای آسایش. - داستایوفسکی",
    "آزادی یعنی خواستنِ آنچه که مسئولیتش با توست. - سارتر",
    "بزرگترین خوشبختی، دوست داشتن و دوست داشته شدن است. - ویکتور هوگو",
    "زندگی بسیار ساده است، اما ما اصرار بر پیچیده کردن آن داریم. - کنفوسیوس",
    "حقیقت همیشه در سادگی یافت می‌شود، نه در پیچیدگی کلمات. - نیچه",
]

# کیبورد اصلی ربات در پایین صفحه
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["⚡ دریافت پروکسی اختصاصی"],
        ["🔒 دریافت کانفیگ امن"],
    ],
    resize_keyboard=True,
    one_time_keyboard=False,
)


# تابع بررسی عضویت کاربر در کانال
async def is_user_subscribed(bot, user_id):
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ["member", "administrator", "creator"]
    except Exception as e:
        logging.error(f"خطا در بررسی عضویت: {e}")
        return False


# دستور استارت
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot

    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⚠️ برای استفاده از ربات، ابتدا باید در کانال ما عضو شوید.\n"
            "پس از عضویت، مجدداً دستور /start را ارسال کنید.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    await update.message.reply_text(
        "سلام! خوش آمدید.\n"
        "عضویت شما تأیید شد. از دکمه‌های زیر در پایین صفحه برای دریافت امکانات استفاده کنید:",
        reply_markup=MAIN_KEYBOARD,
    )


# هندلر برای پردازش دکمه‌های کیبورد
async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user = update.effective_user
    bot = context.bot

    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⛔ ابتدا باید در کانال عضو شوید.", reply_markup=ReplyKeyboardRemove()
        )
        return

    if text == "⚡ دریافت پروکسی اختصاصی":
        selected_proxies = random.sample(
            BOT_PROXIES, k=min(4, len(BOT_PROXIES))
        )
        quote = random.choice(QUOTES)

        response_text = (
            "⚡️ *پروکسی‌های پرسرعت برای شما*\n\n"
            + "\n".join([f"🔸 `{p}`" for p in selected_proxies])
            + f"\n\n✨ {quote}"
        )
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="Markdown",
        )

    elif text == "🔒 دریافت کانفیگ امن":
        # کانفیگ اختصاصی شما
        sample_config = "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#MyConfig"

        response_text = (
            "🔒 *کانفیگ اختصاصی و امن شما*\n\n"
            f"`{sample_config}`\n\n"
            "💡 برای کپی کردن روی متن ضربه بزنید."
        )
        await update.message.reply_text(
            response_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="Markdown",
        )


# ارسال زمان‌بندی شده به کانال
async def send_to_channel(context: ContextTypes.DEFAULT_TYPE):
    bot = context.bot
    selected_proxies = random.sample(
        CHANNEL_PROXIES, k=min(5, len(CHANNEL_PROXIES))
    )
    quote = random.choice(QUOTES)

    text = (
        "🔥 *پروکسی‌های جدید و تست شده*\n\n"
        + "\n".join([f"🔸 `{p}`" for p in selected_proxies])
        + f"\n\n📖 {quote}"
        + f"\n\n📌 منبع: @{CHANNEL_ID}"
    )

    try:
        await bot.send_message(
            chat_id=CHANNEL_ID, text=text, parse_mode="Markdown"
        )
    except Exception as e:
        logging.error(f"خطا در ارسال پست کانال: {e}")


def main():
    # اجرای وب‌سرور در ترد جداگانه
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()

    # ساخت ربات
    application = ApplicationBuilder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    # هندلر دریافت متن از کیبورد
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_buttons)
    )

    # تنظیم زمان‌بندی ارسال به کانال (هر ۲ ساعت = ۷۲۰۰ ثانیه)
    job_queue = application.job_queue
    job_queue.run_repeating(send_to_channel, interval=7200, first=10)

    application.run_polling()


if __name__ == "__main__":
    main()
