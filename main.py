import logging
import os
import random
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
)
from telegram.error import TelegramError

# خواندن توکن از متغیر محیطی (Environment Variables) در رندر یا سیستم
TOKEN = os.environ.get("TOKEN")

# آیدی کانال عمومی (با @ یا آیدی عددی کانال خصوصی)
CHANNEL_ID = "@proxydaily_ir"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# لیست سخنان بزرگان، شعرا و فلاسفه برای پایان بنر کانال
QUOTES = [
    "هرگاه گلی دیدی، به یاد آور که زیبایی ماندنی نیست. - حافظ",
    "در راه عشق، عقل را جای ماندن نیست. - مولانا",
    "انسان برای رنج کشیدن زاده شده است، نه برای آسایش. - داستایوفسکی",
    "آزادی یعنی خواستنِ آنچه که مسئولیتش با توست. - سارتر",
    "بزرگترین خوشبختی، دوست داشتن و دوست داشته شدن است. - ویکتور هوگو",
    "زندگی بسیار ساده است، اما ما اصرار بر پیچیده کردن آن داریم. - کنفوسیوس",
    "ما رنج می‌کشیم، زیرا رنج کشیدن بخشی از حقیقتِ بودن است. - تولستوی",
    "حقیقت همیشه در سادگی یافت می‌شود، نه در پیچیدگی کلمات. - نیچه",
]


# تابع بررسی عضویت کاربر در کانال
async def is_user_subscribed(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ["member", "administrator", "creator"]
    except TelegramError as e:
        logging.error(f"خطا در بررسی عضویت: {e}")
        return False


# پیام خوش‌آمدگویی و بررسی شرط عضویت
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    first_name = update.effective_user.first_name

    channel_username = CHANNEL_ID.replace("@", "")
    keyboard = [[InlineKeyboardButton("عضویت در کانال", url=f"https://t.me/{channel_username}")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    if await is_user_subscribed(context, user_id):
        await update.message.reply_text(
            f"سلام {first_name} عزیز.\n"
            f"عضویت شما تایید شد.\n\n"
            f"برای دریافت کانفیگ‌های V2Ray و MTProto، از دستور /config استفاده کنید."
        )
    else:
        await update.message.reply_text(
            f"سلام {first_name} عزیز.\n"
            f"برای استفاده از ربات و دریافت کانفیگ‌ها، ابتدا باید در کانال ما عضو باشید.\n\n"
            f"پس از عضویت، دوباره همین‌جا دستور /start یا /config را بزنید.",
            reply_markup=reply_markup,
        )


# ارسال کانفیگ‌های شخصی در پی‌وی (فقط برای اعضای کانال)
async def send_configs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if not await is_user_subscribed(context, user_id):
        await update.message.reply_text(
            "⛔️ ابتدا باید در کانال عضو شوید تا بتوانید کانفیگ‌ها را دریافت کنید."
        )
        return

    # کانفیگ‌های نمونه؛ موارد تست‌شده و نهایی خودت را جایگزین کن
    v2ray_config = "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#ProxyDaily"
    mtproto_config = "tg://proxy?server=server_ip&port=443&secret=dd00000000000000000000000000000000"

    await update.message.reply_text(
        f"✅ عضویت شما تایید شد. این کانفیگ‌ها مخصوص شماست:\n\n"
        f"📱 **کانفیگ V2Ray:**\n`{v2ray_config}`\n\n"
        f"🚀 **کانفیگ MTProto:**\n`{mtproto_config}`",
        parse_mode="Markdown",
    )


# تابع دریافت پروکسی‌های سالم (منطق جستجو و تست شما اینجا قرار می‌گیرد)
def get_working_proxies():
    return [
        "mtproto://proxy1_ip:port?secret=your_secret_1",
        "mtproto://proxy2_ip:port?secret=your_secret_2",
        "mtproto://proxy3_ip:port?secret=your_secret_3",
    ]


# تابع زمان‌بندی شده برای ارسال پروکسی به کانال
async def post_proxies_to_channel(context: ContextTypes.DEFAULT_TYPE):
    working_proxies = get_working_proxies()

    if working_proxies:
        quote = random.choice(QUOTES)

        text_to_send = (
            f"⚡️ پروکسی‌های سالم و تست شده\n"
            f"🔹 بدون قطعی و با سرعت بالا\n\n"
            + "\n".join([f"🔸 `{p}`" for p in working_proxies])
            + f"\n\n✨ {quote}"
        )

        try:
            await context.bot.send_message(
                chat_id=CHANNEL_ID,
                text=text_to_send,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        except Exception as e:
            logging.error(f"خطا در ارسال به کانال: {e}")


def main():
    if not TOKEN:
        raise ValueError("متغیر محیطی TOKEN تنظیم نشده است! آن را در Environment رندر وارد کنید.")

    application = ApplicationBuilder().token(TOKEN).build()

    # هندلرها
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("config", send_configs))

    # زمان‌بندی ارسال پروکسی به کانال (هر ۲ ساعت یک‌بار - ۷۲۰۰ ثانیه)
    job_queue = application.job_queue
    job_queue.run_repeating(post_proxies_to_channel, interval=7200, first=30)

    application.run_polling()


if __name__ == "__main__":
    main()
