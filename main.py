import os
import logging
import threading
import time
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, CallbackQueryHandler
import requests

# تنظیمات لاگین
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# دریافت متغیرهای محیطی
TOKEN = os.environ.get("TOKEN")
CHANNEL_ID = os.environ.get("CHANNEL_ID")
PORT = int(os.environ.get("PORT", 10000))

# راه‌اندازی وب‌سرور برای جلوگیری از خطای پورت رندر
app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is running perfectly!"

def start_server():
    app.run(host='0.0.0.0', port=PORT)

# تابع بررسی عضویت کاربر در کانال
async def is_user_subscribed(bot, user_id):
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        logging.error(f"خطا در بررسی عضویت: {e}")
        return False

# تابع تست سالم بودن پروکسی (این بخش را می‌توانید با API خود جایگزین کنید)
def test_proxy(proxy_str):
    try:
        # فرض بر فرمت socks5://user:pass@ip:port یا http
        proxies = {
            'http': proxy_str,
            'https': proxy_str
        }
        response = requests.get('https://www.google.com', proxies=proxies, timeout=5)
        return response.status_code == 200
    except:
        return False

# دستور شروع
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot
    
    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text(
            "⚠️ برای استفاده از ربات، ابتدا باید در کانال ما عضو شوید.\n"
            f"پس از عضویت مجدداً دستور /start را ارسال کنید."
        )
        return

    await update.message.reply_text(
        "سلام! خوش آمدید.\n"
        "شما عضو کانال هستید و دسترسی شما تأیید شد.\n\n"
        "دستورات موجود:\n"
        "/get_proxy - دریافت پروکسی سالم\n"
        "/get_config - دریافت کانفیگ اختصاصی"
    )

# دستور دریافت پروکسی
async def get_proxy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot
    
    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text("⛔ ابتدا باید در کانال عضو شوید.")
        return

    # در اینجا لیست پروکسی‌های خود را قرار دهید یا از دیتابیس بخوانید
    # این یک نمونه است
    sample_proxies = [
        "socks5://127.0.0.1:1080", 
        "http://127.0.0.1:8080"
    ]
    
    found_proxy = None
    for p in sample_proxies:
        if test_proxy(p):
            found_proxy = p
            break
            
    if found_proxy:
        await update.message.reply_text(f"✅ پروکسی سالم:\n`{found_proxy}`", parse_mode='Markdown')
    else:
        await update.message.reply_text("❌ در حال حاضر پروکسی سالمی یافت نشد. لطفاً بعداً تلاش کنید.")

# دستور دریافت کانفیک (فقط در چت شخصی تحویل داده می‌شود)
async def get_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    bot = context.bot
    
    if not await is_user_subscribed(bot, user.id):
        await update.message.reply_text("⛔ ابتدا باید در کانال عضو شوید.")
        return

    # تولید یا فراخوانی کانفیگ
    # این یک نمونه است
    sample_config = "vless://uuid@ip:port?security=reality&sni=google.com&fp=chrome&type=grpc&serviceName=grpc#MyConfig"
    
    await update.message.reply_text(
        "⚡ کانفیگ اختصاصی شما آماده است:\n\n"
        f"`{sample_config}`\n\n"
        "⚠️ برای کپی کردن روی متن ضربه بزنید.",
        parse_mode='Markdown'
    )

# تابع زمان‌بندی برای ارسال پروکسی به کانال
async def scheduled_proxy_sender(context: ContextTypes.DEFAULT_TYPE):
    bot = context.bot
    # در اینجا منطق پیدا کردن و تست پروکسی را پیاده کنید
    proxy_text = "🟢 *پروکسی پرسرعت جدید*\n\nسالم تست شده ✅\n\n`socks5://example.com:1080`\n\n💡 _« زندگی زیباتر می‌شود، وقتی باور کنی هر روز شانس شروعی دوباره است.»_\n\n@YourChannel"
    
    keyboard = [
        [
            InlineKeyboardButton("👍 کار کرد", callback_data="working"),
            InlineKeyboardButton("👎 کار نکرد", callback_data="not_working")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await bot.send_message(chat_id=CHANNEL_ID, text=proxy_text, reply_markup=reply_markup, parse_mode='Markdown')
    except Exception as e:
        logging.error(f"خطا در ارسال پست زمان‌بندی شده: {e}")

# مدیریت نظرسنجی‌ها
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer() # حذف حالت لودینگ دکمه
    
    if query.data == "working":
        await query.edit_message_text(text=query.message.text + "\n\n✔️ فیدبک شما ثبت شد: پروکسی سالم است.", parse_mode='Markdown')
    elif query.data == "not_working":
        await query.edit_message_text(text=query.message.text + "\n\n❌ فیدبک شما ثبت شد: پروکسی خراب است.", parse_mode='Markdown')

if __name__ == '__main__':
    # اجرای وب‌سرور در ترد جداگانه
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()

    # ساخت و راه‌اندازی ربات
    try:
        application = ApplicationBuilder().token(TOKEN).build()
        
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("get_proxy", get_proxy))
        application.add_handler(CommandHandler("get_config", get_config))
        application.add_handler(CallbackQueryHandler(button_handler))

        # تنظیم زمان‌بندی ارسال پروکسی به کانال (مثلاً هر 3 ساعت = 10800 ثانیه)
        job_queue = application.job_queue
        job_queue.run_repeating(scheduled_proxy_sender, interval=1080800, first=10)

        logging.info("ربات با موفقیت راه‌اندازی شد.")
        application.run_polling()
    except Exception as e:
        logging.critical(f"خطای بحرانی در اجرای ربات: {e}")
