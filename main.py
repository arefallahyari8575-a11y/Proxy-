import re
import socket
import time
import html
import urllib.request
import urllib.parse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
import telebot
from telebot import types

TOKEN = "9176547513:AAF-htdaMGEnBb1MsTsedmcNHNdaK9YNLVY"
CHANNEL = "@ProxyDailyIR"
ADMIN_USERNAME = "@goat_7c"
INTERVAL = 4 * 3600
PER_POST = 5

SOURCES = [
    "https://raw.githubusercontent.com/SoliSpirit/mtproto/master/all_proxies.txt",
]

API = f"https://api.telegram.org/bot{TOKEN}/"

bot = telebot.TeleBot(TOKEN)
lock = threading.Lock()
sent_proxies = set()
user_states = {}
orders = []

ITEMS = {
    "vip_1m": {"title": "اشتراک پروکسی VIP یک‌ماهه", "price": 150000},
    "vip_3m": {"title": "اشتراک پروکسی VIP سه‌ماهه", "price": 400000},
    "custom_slot": {"title": "رزرو جایگاه اختصاصی کانال", "price": 500000},
}


def fetch_lines(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="ignore").splitlines()


def extract_proxies(lines):
    found = []
    pattern = re.compile(r"(https?://t\.me/proxy\?[^\s\"'<>]+|tg://proxy\?[^\s\"'<>]+)")
    for line in lines:
        for match in pattern.findall(line):
            clean = html.unescape(match.strip())
            if clean not in found:
                found.append(clean)
    return found


def parse_proxy(link):
    parsed = urllib.parse.urlparse(link)
    params = urllib.parse.parse_qs(parsed.query)
    server = params.get("server", [None])[0]
    port = params.get("port", [None])[0]
    secret = params.get("secret", [None])[0]
    if not server or not port or not secret:
        return None
    try:
        port_num = int(port)
    except ValueError:
        return None
    if not (1 <= port_num <= 65535):
        return None
    return server, port_num, secret


def check_tcp(proxy_link, timeout=3.0):
    parsed = parse_proxy(proxy_link)
    if not parsed:
        return None
    server, port_num, _ = parsed
    start = time.perf_counter()
    try:
        with socket.create_connection((server, port_num), timeout=timeout):
            latency_ms = int((time.perf_counter() - start) * 1000)
            return proxy_link, latency_ms
    except OSError:
        return None


def collect_working_proxies(max_items=PER_POST, exclude_sent=True):
    all_raw = []
    for src in SOURCES:
        try:
            all_raw.extend(fetch_lines(src))
        except Exception:
            continue

    unique_candidates = []
    for item in extract_proxies(all_raw):
        if exclude_sent and item in sent_proxies:
            continue
        if item not in unique_candidates:
            unique_candidates.append(item)

    working = []
    with ThreadPoolExecutor(max_workers=20) as executor:
        for res in executor.map(check_tcp, unique_candidates):
            if res is not None:
                working.append(res)
                if len(working) >= max_items:
                    break

    working.sort(key=lambda x: x[1])
    return working


def format_post(items):
    channel_tag = html.escape(CHANNEL)
    lines = [
        "⚡️ <b>پروکسی‌های پرسرعت MTProto</b> ⚡️",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    for idx, (link, ping) in enumerate(items, start=1):
        safe_link = html.escape(link)
        lines.append(
            f"🔹 <b>پروکسی #{idx}</b>\n"
            f"🔗 <a href=\"{safe_link}\">اتصال مستقیم به پروکسی</a>\n"
            f"📶 پینگ: <code>{ping} ms</code>"
        )
        lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append(f"📢 کانال ما: {channel_tag}")
    return "\n".join(lines)


def send_to_channel(text):
    data = urllib.parse.urlencode({
        "chat_id": CHANNEL,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(API + "sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def publish_once():
    with lock:
        items = collect_working_proxies(PER_POST, exclude_sent=True)
        if not items:
            return False
        text = format_post(items)
        send_to_channel(text)
        for link, _ in items:
            sent_proxies.add(link)
        return True


def scheduler_loop():
    while True:
        try:
            publish_once()
        except Exception:
            pass
        time.sleep(INTERVAL)


def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🛒 خرید", "💼 فروش")
    kb.row("📞 پشتیبانی", "📡 ارسال فوری پروکسی")
    return kb


@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    user_states.pop(message.chat.id, None)
    bot.send_message(
        message.chat.id,
        "✨ به ربات خوش آمدید! لطفاً یکی از گزینه‌های زیر را انتخاب کنید:",
        reply_markup=main_menu(),
    )


@bot.message_handler(commands=["send"])
@bot.message_handler(func=lambda m: m.text == "📡 ارسال فوری پروکسی")
def handle_send(message):
    bot.reply_to(message, "⏳ در حال دریافت و تست پروکسی‌های سالم...")
    try:
        with lock:
            items = collect_working_proxies(PER_POST, exclude_sent=False)
            if not items:
                bot.reply_to(message, "⚠️ در حال حاضر پروکسی سالمی پیدا نشد.")
                return
            text = format_post(items)
            bot.send_message(
                message.chat.id,
                text,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
    except Exception as e:
        bot.reply_to(message, f"❌ خطا: {e}")


@bot.message_handler(func=lambda m: m.text == "🛒 خرید")
def handle_buy(message):
    kb = types.InlineKeyboardMarkup()
    for code, info in ITEMS.items():
        kb.add(
            types.InlineKeyboardButton(
                f"💎 {info['title']} — {info['price']:,} تومان",
                callback_data=f"buy:{code}",
            )
        )
    bot.send_message(message.chat.id, "🛍 مورد دلخواه برای خرید را انتخاب کنید:", reply_markup=kb)


@bot.callback_query_handler(func=lambda call: call.data.startswith("buy:"))
def handle_buy_callback(call):
    code = call.data.split(":", 1)[1]
    info = ITEMS.get(code)
    if not info:
        bot.answer_callback_query(call.id, "مورد نامعتبر است.")
        return
    order = {
        "type": "buy",
        "user_id": call.from_user.id,
        "username": f"@{call.from_user.username}" if call.from_user.username else "ندارد",
        "item": info["title"],
        "price": info["price"],
    }
    orders.append(order)
    bot.answer_callback_query(call.id, "✅ درخواست ثبت شد.")
    bot.send_message(
        call.message.chat.id,
        f"✅ سفارش <b>«{info['title']}»</b> به مبلغ <b>{info['price']:,} تومان</b> ثبت شد.\n"
        f"💬 برای هماهنگی و پرداخت با پشتیبانی پیام دهید: {ADMIN_USERNAME}",
        parse_mode="HTML",
    )


@bot.message_handler(func=lambda m: m.text == "💼 فروش")
def handle_sell(message):
    user_states[message.chat.id] = "awaiting_sell_offer"
    bot.send_message(
        message.chat.id,
        "📝 توضیحات موردی که قصد فروش آن را دارید (نوع پروکسی/سرویس، تعداد و قیمت پیشنهادی) را بنویسید:",
    )


@bot.message_handler(func=lambda m: m.text == "📞 پشتیبانی")
def handle_support(message):
    user_states[message.chat.id] = "awaiting_support_msg"
    bot.send_message(
        message.chat.id,
        f"📩 پیام خود را بنویسید یا مستقیم به {ADMIN_USERNAME} پیام دهید:",
    )


@bot.message_handler(func=lambda m: user_states.get(m.chat.id) in ("awaiting_sell_offer", "awaiting_support_msg"))
def handle_state_text(message):
    state = user_states.pop(message.chat.id)
    sender = f"@{message.from_user.username}" if message.from_user.username else f"ID:{message.from_user.id}"
    if state == "awaiting_sell_offer":
        orders.append({
            "type": "sell",
            "user_id": message.from_user.id,
            "username": sender,
            "offer": message.text,
        })
        bot.send_message(
            message.chat.id,
            f"✅ پیشنهاد فروش شما ثبت شد. جهت بررسی با {ADMIN_USERNAME} در ارتباط باشید.",
            reply_markup=main_menu(),
        )
    elif state == "awaiting_support_msg":
        bot.send_message(
            message.chat.id,
            f"✅ پیام پشتیبانی شما ثبت شد. برای پاسخ سریع‌تر می‌توانید مستقیم به {ADMIN_USERNAME} پیام دهید.",
            reply_markup=main_menu(),
        )


if __name__ == "__main__":
    t = threading.Thread(target=scheduler_loop, daemon=True)
    t.start()
    bot.infinity_polling(skip_pending=True)
