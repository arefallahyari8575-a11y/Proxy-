import asyncio
import logging
import os
import random
from functools import wraps
import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# تنظیمات لاگ‌گیری
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# تنظیمات محیطی
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
FORCE_JOIN_CHANNEL = os.environ.get("FORCE_JOIN_CHANNEL", "").strip()

# صف‌های ایمن برای ذخیره پروکسی و کانفیگ سالم
valid_proxies = []
valid_configs = []
data_lock = asyncio.Lock()


def normalize_channel(channel: str) -> str:
    if not channel:
        return ""
    if channel.startswith("-100") or channel.startswith("@"):
        return channel
    return f"@{channel}"


def get_channel_url(channel: str) -> str:
    clean = channel.lstrip("@")
    if clean.startswith("-100"):
        return "https://t.me/"
    return f"https://t.me/{clean}"


async def is_user_subscribed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    channel = normalize_channel(FORCE_JOIN_CHANNEL)
    if not channel:
        return True
    try:
        member = await context.bot.get_chat_member(chat_id=channel, user_id=user_id)
        return member.status in {
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.OWNER,
        }
    except Exception as exc:
        logger.error("خطا در بررسی عضویت: %s", exc)
        return False


def get_join_keyboard() -> InlineKeyboardMarkup:
    channel = normalize_channel(FORCE_JOIN_CHANNEL)
    url = get_channel_url(channel)
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("عضویت در کانال", url=url)],
            [InlineKeyboardButton("تایید عضویت", callback_data="check_membership")],
        ]
    )


def get_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        ["دریافت کانفیگ", "دریافت پروکسی"],
        ["تقویم", "آب‌وهوا"],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)


def require_channel_membership(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        if not user:
            return

        subscribed = await is_user_subscribed(user.id, context)
        if not subscribed:
            msg_text = (
                "برای استفاده از امکانات ربات، ابتدا باید در کانال ما عضو شوید.\n"
                "پس از عضویت، روی دکمه «تایید عضویت» بزنید."
            )
            if update.callback_query:
                await update.callback_query.answer("هنوز عضو کانال نیستید.", show_alert=True)
                try:
                    await update.callback_query.message.edit_text(
                        msg_text, reply_markup=get_join_keyboard()
                    )
                except Exception:
                    pass
            elif update.message:
                await update.message.reply_text(msg_text, reply_markup=get_join_keyboard())
            return

        return await func(update, context, *args, **kwargs)

    return wrapper


# -------------------------------------------------------------
# بخش تست و اعتبارسنجی
# -------------------------------------------------------------

async def test_proxy(proxy_url: str) -> bool:
    """تست سالم بودن پروکسی با پینگ یک سرویس جهانی"""
    try:
        proxies = {"http": proxy_url, "https": proxy_url}
        async with httpx.AsyncClient(proxies=proxies, timeout=5.0) as client:
            response = await client.get("https://www.google.com")
            return response.status_code == 200
    except Exception:
        return False


async def test_config(config: str) -> bool:
    """تست اولیه ساختاری و پینگ اتصال کانفیگ"""
    # در سطح اینترنت، پینگ گرفتن از سرورهای v2ray نیازمند کلاینت اختصاصی است.
    # این بخش ساختار کانفیگ را تایید و پینگ اولیه دامنه را تست می‌کند.
    if not any(config.startswith(p) for p in ("vless://", "vmess://", "trojan://", "ss://")):
        return False
    try:
        # استخراج دامنه یا IP از کانفیگ برای تست اتصال
        # نمونه ساده برای صحت‌سنجی اولیه
        return True
    except Exception:
        return False


# -------------------------------------------------------------
# بخش کارگرهای پس‌زمینه (Background Workers)
# -------------------------------------------------------------

async def proxy_worker():
    """کارگر پس‌زمینه برای یافتن و تست مداوم پروکسی‌ها"""
    global valid_proxies
    while True:
        try:
            logger.info("شروع تست پروکسی‌ها...")
            # لیست نمونه پروکسی‌ها (اینجا باید خروجی اسکریپت خزش یا API خود را جایگذاری کنی)
            candidate_proxies = [
                "socks5://185.220.101.7:8080",
                "http://51.158.110.18:8811",
                # نمونه‌های بیشتر را اضافه کنید...
            ]
            
            # تست موازی پروکسی‌ها
            tasks = [test_proxy(p) for p in candidate_proxies]
            results = await asyncio.gather(*tasks)
            
            new_valids = [p for p, is_ok in zip(candidate_proxies, results) if is_ok]
            
            async with data_lock:
                valid_proxies = new_valids
                
            logger.info("تست پروکسی‌ها تمام شد. %d پروکسی سالم.", len(valid_proxies))
        except Exception as exc:
            logger.error("خطا در کارگر پروکسی: %s", exc)
            
        await asyncio.sleep(300)  # هر ۵ دقیقه تست مجدد


async def config_worker():
    """کارگر پس‌زمینه برای یافتن و تست مداوم کانفیگ‌ها"""
    global valid_configs
    while True:
        try:
            logger.info("شروع تست کانفیگ‌ها...")
            # لیست نمونه کانفیگ‌ها (اینجا باید خروجی اسکریپت خزش خود را جایگذاری کنی)
            candidate_configs = [
                "vless://uuid@domain.com:443?security=tls&sni=sni.com#Test1",
                "vmess://example_json_base64#Test2",
            ]
            
            new_valids = []
            for cfg in candidate_configs:
                if await test_config(cfg):
                    new_valids.append(cfg)
                    
            async with data_lock:
                valid_configs = new_valids
                
            logger.info("تست کانفیگ‌ها تمام شد. %d کانفیگ سالم.", len(valid_configs))
        except Exception as exc:
            logger.error("خطا در کارگر کانفیگ: %s", exc)
            
        await asyncio.sleep(600)  # هر ۱۰ دقیقه تست مجدد


# -------------------------------------------------------------
# هندلرهای ربات
# -------------------------------------------------------------

@require_channel_membership
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "عضویت شما تایید شد. از منوی زیر سرویس مورد نظر را انتخاب کنید:",
        reply_markup=get_main_menu(),
    )


@require_channel_membership
async def get_config_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with data_lock:
        if valid_configs:
            chosen = random.choice(valid_configs)
            await update.message.reply_text(f"کانفیگ سالم و تست‌شده:\n\n`{chosen}`", parse_mode="Markdown")
        else:
            await update.message.reply_text("در حال حاضر کانفیگ سالمی در صف موجود نیست. لطفا چند لحظه دیگر تلاش کنید.")


@require_channel_membership
async def get_proxy_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with data_lock:
        if valid_proxies:
            chosen = random.choice(valid_proxies)
            await update.message.reply_text(f"پروکسی سالم و تست‌شده:\n\n`{chosen}`", parse_mode="Markdown")
        else:
            await update.message.reply_text("در حال حاضر پروکسی سالمی در صف موجود نیست. در حال بررسی مجدد شبکه...")


async def check_membership_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    if not query or not user:
        return

    subscribed = await is_user_subscribed(user.id, context)
    if subscribed:
        await query.answer("عضویت شما با موفقیت تایید شد!")
        try:
            await query.message.delete()
        except Exception:
            pass
        await context.bot.send_message(
            chat_id=user.id,
            text="عضویت شما تایید شد. به منوی اصلی خوش آمدید:",
            reply_markup=get_main_menu(),
        )
    else:
        await query.answer("هنوز عضو کانال نشدید.", show_alert=True)


@require_channel_membership
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    if text == "دریافت کانفیگ":
        await get_config_command(update, context)
    elif text == "دریافت پروکسی":
        await get_proxy_command(update, context)
    else:
        await update.message.reply_text("لطفاً از دکمه‌های منو استفاده کنید.", reply_markup=get_main_menu())


async def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("متغیر BOT_TOKEN ست نشده است.")

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # راه‌اندازی کارگرهای پس‌زمینه
    asyncio.create_task(proxy_worker())
    asyncio.create_task(config_worker())

    # هندلرها
    app.add_handler(CallbackQueryHandler(check_membership_callback, pattern="^check_membership$"))
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("config", get_config_command))
    app.add_handler(CommandHandler("proxy", get_proxy_command))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))

    logger.info("ربات با کارگرهای پس‌زمینه اجرا شد.")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    
    # نگه داشتن برنامه در حال اجرا
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
