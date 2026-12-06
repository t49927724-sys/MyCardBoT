import json
import math
import os
import random
import re
import threading
import time
from flask import Flask
import telebot
from telebot import types

# ==========================================
# CONFIGURATION
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9133302589:AAE4zFFMwYqlW6_aWuuFT03J4J364WgpPzw")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8635066797"))
CARD_CHANNEL_ID = int(os.getenv("CARD_CHANNEL_ID", "-1004325257930"))
AUTO_DROP_MSG_THRESHOLD = 20
CARDS_PER_PAGE = 10
DATA_FILE = "card_bot_data.json"

# Custom Emoji IDs & Fallbacks
CUSTOM_EMOJIS = {
    "drop": ("5947553854030614234", "🔀"),
    "sparkle": ("5980930633298350051", "✨"),
    "zap": ("5980930633298350051", "⚡"),
    "search": ("5818687127000452892", "🔍"),
    "cards": ("5298499667569425533", "🃏"),
    "warn": ("5420323339723881652", "⚠️"),
    "block": ("5240241223632954241", "🚫"),
    "error": ("5980953710157632545", "❌"),
    "gift_menu": ("5981137088081301019", "🎁"),
    "guide": ("5222444124698853913", "📖"),
    "list": ("5310241962127820707", "📋"),
    "gift": ("5981137088081301019", "🌟"),
    "comment": ("4956475826762679249", "💬"),
    "buy_ok": ("5980930633298350051", "✅"),
    "balance": ("5375312095346704820", "💰"),
    "claim_intro": ("5947553854030614234", "🟡"),
    "claim_ok": ("5461151367559141950", "🎉"),
    "trophy": ("5469967260380612012", "🏆"),
    "wave": ("6318733766793629478", "👋"),
    "gold": ("5440539497383087970", "🥇"),
    "silver": ("5447203607294265305", "🥈"),
    "bronze": ("5453902265922376865", "🥉"),
}


def ce(key: str) -> str:
    emoji_id, fallback = CUSTOM_EMOJIS[key]
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'


# Spam & Cooldown Settings
SPAM_WINDOW_SECONDS = 5
SPAM_MSG_LIMIT = 4
MAX_SPAM_WARNINGS = 3
BOT_BLOCK_SECONDS = 60

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# Runtime spam tracker: (chat_id_str, user_id_str) -> {"timestamps": [], "warnings": 0, "blocked_until": 0.0, "last_warn_ts": 0.0}
spam_tracker = {}
spam_lock = threading.Lock()

# ==========================================
# RENDER FREE PLAN + UPTIMEROBOT WEB SERVER
# ==========================================
app = Flask(__name__)


@app.route("/")
def home():
    return "Card Bot is alive!", 200


@app.route("/health")
def health():
    return "OK", 200


def run_web_server():
    port = int(os.getenv("PORT", 10000))
    app.run(host="0.0.0.0", port=port)


def start_keep_alive():
    t = threading.Thread(target=run_web_server, daemon=True)
    t.start()


# ==========================================
# SPAM & COOLDOWN SYSTEM
# ==========================================
def get_remaining_block_seconds(chat_id: int, user_id: int) -> int:
    key = (str(chat_id), str(user_id))
    now = time.time()
    with spam_lock:
        rec = spam_tracker.get(key)
        if not rec:
            return 0
        rem = rec.get("blocked_until", 0.0) - now
        if rem > 0:
            return int(math.ceil(rem))
        if rec.get("blocked_until", 0.0) > 0 and rem <= 0:
            rec["blocked_until"] = 0.0
            rec["warnings"] = 0
            rec["timestamps"] = []
        return 0


def is_bot_command_message(message) -> bool:
    text = (message.text or message.caption or "").strip()
    if not text:
        return False
    return text.startswith("/") or text.lower() in [".w", "/w"]


def process_spam_check(message) -> bool:
    if not message.chat or message.chat.type not in ["group", "supergroup"]:
        return False
    if not message.from_user or message.from_user.is_bot:
        return False

    uid = message.from_user.id
    if uid == ADMIN_ID:
        return False

    cid = message.chat.id
    key = (str(cid), str(uid))
    now = time.time()

    with spam_lock:
        rec = spam_tracker.setdefault(key, {
            "timestamps": [],
            "warnings": 0,
            "blocked_until": 0.0,
            "last_warn_ts": 0.0
        })

        if rec["blocked_until"] > now:
            rem = int(math.ceil(rec["blocked_until"] - now))
            if is_bot_command_message(message):
                try:
                    bot.reply_to(
                        message,
                        f"{ce('block')} <b>Bot Restricted (1m)</b>\n"
                        "<code>────────────────────</code>\n"
                        "<code>Spam limit exceeded.</code>\n"
                        f"<code>Wait: {rem}s</code>"
                    )
                except Exception:
                    pass
            return True

        if rec["blocked_until"] > 0 and rec["blocked_until"] <= now:
            rec["blocked_until"] = 0.0
            rec["warnings"] = 0
            rec["timestamps"] = []

        rec["timestamps"] = [ts for ts in rec["timestamps"] if now - ts <= SPAM_WINDOW_SECONDS]
        rec["timestamps"].append(now)

        if len(rec["timestamps"]) >= SPAM_MSG_LIMIT:
            rec["timestamps"] = []
            rec["warnings"] += 1

            if rec["warnings"] < MAX_SPAM_WARNINGS:
                warn_no = rec["warnings"]
                if now - rec["last_warn_ts"] >= 2.0:
                    rec["last_warn_ts"] = now
                    try:
                        bot.reply_to(
                            message,
                            f"{ce('warn')} <b>Spam Warning</b>\n"
                            "<code>────────────────────</code>\n"
                            f"<code>User   : {message.from_user.first_name}</code>\n"
                            f"<code>Warning: {warn_no}/{MAX_SPAM_WARNINGS}</code>\n"
                            "<code>Stop spamming!</code>"
                        )
                    except Exception:
                        pass
                return False
            else:
                rec["blocked_until"] = now + BOT_BLOCK_SECONDS
                rec["warnings"] = 0
                try:
                    bot.reply_to(
                        message,
                        f"{ce('block')} <b>Spam Penalty (1 Min)</b>\n"
                        "<code>────────────────────</code>\n"
                        f"<code>User    : {message.from_user.first_name}</code>\n"
                        "<code>Warnings: 3/3 reached</code>\n"
                        "<code>Bot/Cmd : Blocked 60s</code>"
                    )
                except Exception:
                    pass
                return True

    return False


# ==========================================
# DATABASE (JSON STORAGE)
# ==========================================
def load_data():
    default_data = {
        "cards": {},
        "users": {},
        "active_drops": {},
        "msg_counts": {},
        "usernames": {}
    }
    if not os.path.exists(DATA_FILE):
        save_data(default_data)
        return default_data
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    for k, v in default_data.items():
        if k not in data:
            data[k] = v
    return data


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ensure_user(data, tg_user):
    uid = str(tg_user.id)
    if uid not in data["users"]:
        data["users"][uid] = {
            "username": tg_user.username or "",
            "name": tg_user.first_name or "Player",
            "coins": 0,
            "cards": []
        }
    else:
        if tg_user.username:
            data["users"][uid]["username"] = tg_user.username
        if tg_user.first_name:
            data["users"][uid]["name"] = tg_user.first_name

    if tg_user.username:
        data["usernames"][tg_user.username.lower()] = uid
    return data["users"][uid]


# ==========================================
# CHANNEL CAPTION PARSER
# ==========================================
def parse_card_caption(caption: str, data: dict):
    if not caption:
        return None

    def extract(patterns):
        for pat in patterns:
            m = re.search(pat, caption, re.IGNORECASE | re.MULTILINE)
            if m:
                return m.group(1).strip()
        return None

    item_id = extract([
        r"Item\s*ID\s*[-:]\s*([A-Za-z0-9_-]+)",
        r"ID\s*[-:]\s*([A-Za-z0-9_-]+)"
    ])
    if not item_id:
        existing_ids = [int(x) for x in data["cards"].keys() if x.isdigit()]
        item_id = str(max(existing_ids, default=0) + 1)

    name = extract([
        r"Name\s*[-:]\s*(.+)"
    ])
    if not name:
        return None

    rarity = extract([
        r"Rarity\s*[-:]\s*(.+)"
    ]) or "Common"

    category = extract([
        r"Category\s*[-:]\s*(.+)",
        r"Series\s*[-:]\s*(.+)"
    ]) or "General"

    coin_raw = extract([
        r"Coin(?:s)?\s*[-:]\s*(\d+)"
    ])
    coins = int(coin_raw) if coin_raw else 100

    limited_raw = extract([
        r"Limited\s*[-:]\s*(\d+)"
    ])
    limited = int(limited_raw) if limited_raw else 50

    added_by = extract([
        r"Added\s*By\s*[:\-]\s*(.+)"
    ]) or "Admin"

    return {
        "item_id": str(item_id),
        "name": name,
        "rarity": rarity,
        "category": category,
        "coins": coins,
        "limited": limited,
        "claimed_count": 0,
        "added_by": added_by,
        "photo_id": None
    }


def register_card_from_message(message, data):
    if not message.photo:
        return None
    card = parse_card_caption(message.caption or "", data)
    if not card:
        return None

    card["photo_id"] = message.photo[-1].file_id
    iid = card["item_id"]

    if iid in data["cards"]:
        card["claimed_count"] = data["cards"][iid].get("claimed_count", 0)

    data["cards"][iid] = card
    save_data(data)
    return card


# ==========================================
# USER COLLECTION VIEWER (/mycards)
# ==========================================
def build_user_cards_page(user_obj: dict, page: int = 1):
    owned = user_obj.get("cards", [])
    user_name = user_obj.get("name") or "Player"

    if not owned:
        return (
            f"{ce('cards')} <b>{user_name}'s Collection</b>\n"
            "<code>────────────────────</code>\n"
            "<code>No cards yet.</code>",
            None
        )

    grouped = {}
    order = []
    for c in owned:
        key = f"{c.get('item_id', '?')}::{c.get('name', 'Unknown')}::{c.get('rarity', 'Common')}"
        if key not in grouped:
            grouped[key] = {
                "item_id": c.get("item_id", "?"),
                "name": c.get("name", "Unknown"),
                "rarity": c.get("rarity", "Common"),
                "count": 0
            }
            order.append(key)
        grouped[key]["count"] += 1

    total_pages = max(1, math.ceil(len(order) / CARDS_PER_PAGE))
    page = max(1, min(page, total_pages))
    start_idx = (page - 1) * CARDS_PER_PAGE
    end_idx = start_idx + CARDS_PER_PAGE
    page_keys = order[start_idx:end_idx]

    lines = [
        f"{ce('cards')} <b>{user_name}'s Cards</b> (<code>{len(owned)}</code> | <code>{page}/{total_pages}</code>)",
        "<code>────────────────────</code>"
    ]
    for i, key in enumerate(page_keys, start=start_idx + 1):
        item = grouped[key]
        cnt_str = f" x{item['count']}" if item["count"] > 1 else ""
        lines.append(
            f"<code>{i}.</code> <b>{item['name']}</b><code>{cnt_str}</code>\n"
            f"<code>   ID: {item['item_id']} | {item['rarity']}</code>"
        )

    kb = None
    if total_pages > 1:
        kb = types.InlineKeyboardMarkup()
        nav_buttons = []
        if page > 1:
            nav_buttons.append(types.InlineKeyboardButton("⬅️ Prev", callback_data=f"mycards_p_{page - 1}"))
        if page < total_pages:
            nav_buttons.append(types.InlineKeyboardButton("Next ➡️", callback_data=f"mycards_p_{page + 1}"))
        kb.add(*nav_buttons)

    return "\n".join(lines), kb


@bot.message_handler(commands=["mycards", "collection", "cards"])
def cmd_my_cards(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    text, kb = build_user_cards_page(user, page=1)
    bot.reply_to(message, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda call: call.data.startswith("mycards_p_"))
def handle_mycards_pagination(call):
    if call.message and call.message.chat and call.message.chat.type in ["group", "supergroup"]:
        rem = get_remaining_block_seconds(call.message.chat.id, call.from_user.id)
        if rem > 0:
            bot.answer_callback_query(call.id, f"Blocked for {rem}s due to spam.", show_alert=True)
            return

    data = load_data()
    uid = str(call.from_user.id)
    user = data["users"].get(uid)
    if not user:
        bot.answer_callback_query(call.id, "User data not found.", show_alert=True)
        return

    try:
        page = int(call.data.split("_")[-1])
    except ValueError:
        page = 1

    text, kb = build_user_cards_page(user, page=page)
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception:
        pass
    bot.answer_callback_query(call.id)


# ==========================================
# PRIVATE MENU & HELP
# ==========================================
def main_menu_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🃏 Features", callback_data="menu_features"),
        types.InlineKeyboardButton("📖 အသုံးပြုနည်းများ", callback_data="menu_guide")
    )
    kb.add(
        types.InlineKeyboardButton("💰 Balance & Shop", callback_data="menu_economy"),
        types.InlineKeyboardButton("🎁 Gift & Collection", callback_data="menu_collection")
    )
    kb.add(
        types.InlineKeyboardButton("🏆 Top Collectors", callback_data="menu_top"),
        types.InlineKeyboardButton("📋 Available Cards", callback_data="menu_cards")
    )
    return kb


def build_top_collectors_text(data: dict, limit: int = 10) -> str:
    ranked = []
    for uid, u in data.get("users", {}).items():
        card_count = len(u.get("cards", []))
        if card_count > 0:
            ranked.append({
                "uid": uid,
                "name": u.get("name") or "Player",
                "username": u.get("username") or "",
                "cards": card_count,
                "coins": int(u.get("coins", 0))
            })

    ranked.sort(key=lambda x: (-x["cards"], -x["coins"]))

    if not ranked:
        return (
            f"{ce('trophy')} <b>Top Collectors</b>\n"
            "<code>────────────────────</code>\n"
            "<code>No collectors yet.</code>"
        )

    medals = [ce("gold"), ce("silver"), ce("bronze")]
    lines = [
        f"{ce('trophy')} <b>Top Collectors</b>",
        "<code>────────────────────</code>"
    ]
    for idx, entry in enumerate(ranked[:limit], start=1):
        badge = medals[idx - 1] if idx <= 3 else f"<code>#{idx}</code>"
        safe_name = (
            entry["name"]
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        mention_link = f'<a href="tg://user?id={entry["uid"]}">{safe_name}</a>'
        uname_str = f" <code>@{entry['username']}</code>" if entry["username"] else ""
        lines.append(
            f"{badge} {mention_link}{uname_str}\n"
            f"<code>   Cards: {entry['cards']} | Coins: {entry['coins']}</code>"
        )
    return "\n".join(lines)


@bot.message_handler(commands=["start", "help", "menu"])
def cmd_start(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    if message.chat.type == "private":
        text = (
            f"{ce('wave')} <b>Welcome, {user['name']}</b>\n"
            "<code>────────────────────</code>\n"
            "<code>Card Collector &amp; Drop Bot</code>\n"
            "<code>Tap a button below:</code>"
        )
        bot.send_message(message.chat.id, text, reply_markup=main_menu_keyboard())
    else:
        bot.reply_to(
            message,
            f"{ce('wave')} <code>Use /start in private chat for menu.</code>"
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith("menu_"))
def handle_menu_callbacks(call):
    if call.message and call.message.chat and call.message.chat.type in ["group", "supergroup"]:
        rem = get_remaining_block_seconds(call.message.chat.id, call.from_user.id)
        if rem > 0:
            bot.answer_callback_query(call.id, f"Blocked for {rem}s due to spam.", show_alert=True)
            return

    data = load_data()
    action = call.data

    if action == "menu_features":
        text = (
            f"{ce('cards')} <b>Features</b>\n"
            "<code>────────────────────</code>\n"
            "<code>• Auto Drop  : Every 20 msgs</code>\n"
            "<code>• Reveal Name: /w or .w</code>\n"
            "<code>• Claim Card : /claim [name]</code>\n"
            "<code>• My Cards   : /mycards</code>\n"
            "<code>• Balance    : /balance</code>\n"
            "<code>• Buy Card   : /buy [id]</code>\n"
            "<code>• Gift Card  : /gift @user [name]</code>\n"
            "<code>• Top List   : /top</code>"
        )
    elif action == "menu_guide":
        text = (
            f"{ce('guide')} <b>အသုံးပြုနည်းများ (How to Use)</b>\n"
            "<code>────────────────────</code>\n"
            "1️⃣ <b>ကဒ်နာမည်ကြည့်ရန်:</b> Group ထဲ ကဒ်ကျလာရင် (Message 20 ခုတိုင်း အော်တိုကျမည်) <code>/w</code> သို့မဟုတ် <code>.w</code> ရိုက်ပါ။\n"
            "2️⃣ <b>ကဒ်ကောက်ရန်:</b> <code>/claim [Card Name]</code> သို့မဟုတ် <code>/legend [Card Name]</code> ရိုက်ပြီး ကောက်ယူပါ။\n"
            "3️⃣ <b>ကိုယ်ရထားတဲ့ ကဒ်နာမည်များကြည့်ရန်:</b> <code>/mycards</code> ရိုက်ပါ။\n"
            "4️⃣ <b>Balance ကြည့်ရန်:</b> <code>/balance</code> ရိုက်ပါ။\n"
            "5️⃣ <b>ကဒ်ဝယ်ရန်:</b> <code>/buy [Item ID]</code> (ဥပမာ - <code>/buy 1</code>) ရိုက်ပါ။\n"
            "6️⃣ <b>Gift ပေးရန်:</b> <code>/gift @username [Card Name]</code> (သို့မဟုတ် User ကို Reply ပြီး <code>/gift [Card Name]</code>) ရိုက်ပါ။\n"
            "7️⃣ <b>Top စာရင်းကြည့်ရန်:</b> ကဒ်အများဆုံး ကောက်ထားသူများကို ကြည့်ရန် <code>/top</code> ရိုက်ပါ။"
        )
    elif action == "menu_economy":
        uid = str(call.from_user.id)
        u = data["users"].get(uid, {"coins": 0, "cards": []})
        text = (
            f"{ce('balance')} <b>Balance &amp; Shop</b>\n"
            "<code>────────────────────</code>\n"
            f"<code>Coins : {u['coins']}</code>\n"
            f"<code>Cards : {len(u['cards'])}</code>\n"
            "<code>────────────────────</code>\n"
            "<code>Buy   : /buy [id] (ex: /buy 1)</code>\n"
            "<code>Check : /balance</code>"
        )
    elif action == "menu_collection":
        uid = str(call.from_user.id)
        u = data["users"].get(uid, {"coins": 0, "cards": []})
        owned = u.get("cards", [])
        if owned:
            cards_preview = "\n".join([f"<code>• {c['name']} (#{c['item_id']})</code>" for c in owned[-10:]])
        else:
            cards_preview = "<code>No cards yet.</code>"
        text = (
            f"{ce('gift_menu')} <b>Gift &amp; Cards</b>\n"
            "<code>────────────────────</code>\n"
            f"{cards_preview}\n"
            "<code>────────────────────</code>\n"
            "<code>All : /mycards</code>\n"
            "<code>Gift: /gift @user [name]</code>"
        )
    elif action == "menu_top":
        text = build_top_collectors_text(data)
    else:  # menu_cards
        if not data["cards"]:
            text = (
                f"{ce('list')} <b>Available Cards</b>\n"
                "<code>────────────────────</code>\n"
                "<code>No cards registered.</code>"
            )
        else:
            lines = [
                f"{ce('list')} <b>Available Cards</b>",
                "<code>────────────────────</code>"
            ]
            for iid, c in list(data["cards"].items())[:15]:
                rem = max(0, c["limited"] - c.get("claimed_count", 0))
                lines.append(
                    f"<code>#{iid}</code> <b>{c['name']}</b>\n"
                    f"<code>    Coin: {c['coins']} | Left: {rem}/{c['limited']}</code>"
                )
            text = "\n".join(lines)

    back_kb = types.InlineKeyboardMarkup()
    back_kb.add(types.InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu_back"))

    if action == "menu_back":
        user = ensure_user(data, call.from_user)
        save_data(data)
        text = (
            f"{ce('wave')} <b>Welcome, {user['name']}</b>\n"
            "<code>────────────────────</code>\n"
            "<code>Tap a button below:</code>"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=main_menu_keyboard())
    else:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=back_kb)

    bot.answer_callback_query(call.id)


# ==========================================
# /TOP COMMAND (LEADERBOARD)
# ==========================================
@bot.message_handler(commands=["top", "leaderboard"])
def cmd_top_collectors(message):
    if process_spam_check(message):
        return

    data = load_data()
    ensure_user(data, message.from_user)
    save_data(data)

    text = build_top_collectors_text(data, limit=10)
    bot.reply_to(message, text)


# ==========================================
# CHANNEL LISTENER & DROP SYSTEM
# ==========================================
@bot.channel_post_handler(content_types=["photo"])
def handle_channel_post(message):
    if message.chat.id != CARD_CHANNEL_ID:
        return
    data = load_data()
    card = register_card_from_message(message, data)
    if card:
        bot.send_message(
            ADMIN_ID,
            "📥 <b>Card Synced</b>\n"
            "<code>────────────────────</code>\n"
            f"<code>ID   : {card['item_id']}</code>\n"
            f"<code>Name : {card['name']}</code>\n"
            f"<code>Coins: {card['coins']}</code>"
        )


@bot.message_handler(content_types=["photo"], func=lambda m: m.chat.type == "private" and m.from_user.id == ADMIN_ID and m.forward_from_chat and m.forward_from_chat.id == CARD_CHANNEL_ID)
def handle_forwarded_channel_card(message):
    data = load_data()
    card = register_card_from_message(message, data)
    if card:
        bot.reply_to(
            message,
            "📥 <b>Card Synced</b>\n"
            "<code>────────────────────</code>\n"
            f"<code>ID      : {card['item_id']}</code>\n"
            f"<code>Name    : {card['name']}</code>\n"
            f"<code>Rarity  : {card['rarity']}</code>\n"
            f"<code>Category: {card['category']}</code>\n"
            f"<code>Coins   : {card['coins']}</code>\n"
            f"<code>Limited : {card['limited']}</code>"
        )


def pick_available_card(data: dict):
    available = [
        c for c in data.get("cards", {}).values()
        if c.get("photo_id")
        and c.get("name")
        and c.get("claimed_count", 0) < c.get("limited", 50)
    ]
    if not available:
        return None
    return random.choice(available)


def spawn_card_in_chat(chat_id: int, card: dict, data: dict):
    caption = (
        f"{ce('drop')} <b>A new card has dropped!</b>\n"
        "<code>────────────────────</code>\n"
        f"{ce('sparkle')} <b>Card name format:</b> <code>/w</code>\n"
        f"{ce('zap')} <b>Claim card:</b> <code>/legend [name]</code>"
    )
    sent = bot.send_photo(chat_id, card["photo_id"], caption=caption)
    data["active_drops"][str(chat_id)] = {
        "active": True,
        "item_id": card["item_id"],
        "message_id": sent.message_id,
        "revealed": False,
        "claimed_by": []
    }
    save_data(data)


# ==========================================
# REVEAL CARD NAME (.w / /w)
# ==========================================
@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() in ["/w", ".w"])
def cmd_reveal_card_name(message):
    if process_spam_check(message):
        return

    data = load_data()
    ensure_user(data, message.from_user)
    cid = str(message.chat.id)
    drop = data["active_drops"].get(cid)

    if not drop or not drop.get("active") or not drop.get("item_id"):
        bot.reply_to(message, "<code>No active card drop.</code>")
        return

    card = data["cards"].get(drop["item_id"])
    if not card:
        bot.reply_to(message, "<code>No active card drop.</code>")
        return

    drop["revealed"] = True
    save_data(data)

    text = (
        f"{ce('search')} <b>Card Info</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>Name  : {card['name']}</code>\n"
        f"<code>Rarity: {card['rarity']}</code>\n"
        f"<code>Reward: {card['coins']} Coins</code>\n"
        "<code>────────────────────</code>\n"
        f"<code>/claim {card['name']}</code>"
    )
    bot.reply_to(message, text)


# ==========================================
# CLAIM / REDEEM CARD (CUSTOM EMOJI -> TEXT TRANSITION)
# ==========================================
def animate_claim_result(chat_id: int, message_id: int, final_text: str):
    time.sleep(1.2)
    try:
        bot.edit_message_text(final_text, chat_id, message_id)
    except Exception:
        pass


@bot.message_handler(commands=["claim", "legend", "redeem"])
def cmd_claim_card(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    cid = str(message.chat.id)
    drop = data["active_drops"].get(cid)

    if not drop or not drop.get("active") or not drop.get("item_id"):
        bot.reply_to(message, "<code>No active card drop to claim.</code>")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "<code>Usage: /claim [Card Name]</code>")
        return

    guess_name = parts[1].strip().lower()
    card = data["cards"].get(drop["item_id"])
    if not card:
        bot.reply_to(message, "<code>Card not found.</code>")
        return

    if guess_name != card["name"].lower():
        bot.reply_to(message, "<code>Wrong name. Use /w or .w</code>")
        return

    uid = str(message.from_user.id)
    if uid in drop.get("claimed_by", []):
        bot.reply_to(message, "<code>Already claimed this drop.</code>")
        return

    claimed_count = card.get("claimed_count", 0)
    limited = card.get("limited", 50)
    if claimed_count >= limited:
        data["active_drops"][cid] = None
        save_data(data)
        bot.reply_to(message, "<code>Limited supply reached.</code>")
        return

    card["claimed_count"] = claimed_count + 1
    reward_coins = int(card.get("coins", 100))
    user["coins"] = int(user.get("coins", 0)) + reward_coins
    user["cards"].append({
        "item_id": card["item_id"],
        "name": card["name"],
        "rarity": card["rarity"],
        "category": card["category"]
    })

    data["active_drops"][cid] = None
    save_data(data)

    intro_text = ce("claim_intro")
    final_text = (
        f"{ce('claim_ok')} <b>Claimed by {user['name']}</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>Card   : {card['name']} (#{card['item_id']})</code>\n"
        f"<code>Earned : +{reward_coins} Coins</code>\n"
        f"<code>Balance: {user['coins']} Coins</code>\n"
        f"<code>Claimed: {card['claimed_count']}/{limited}</code>"
    )

    sent = bot.reply_to(message, intro_text)
    threading.Thread(
        target=animate_claim_result,
        args=(sent.chat.id, sent.message_id, final_text),
        daemon=True
    ).start()


# ==========================================
# /BALANCE COMMAND
# ==========================================
@bot.message_handler(commands=["balance", "bal"])
def cmd_balance(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    text = (
        f"{ce('balance')} <b>{user['name']}'s Balance</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>Coins : {user.get('coins', 0)}</code>\n"
        f"<code>Cards : {len(user.get('cards', []))}</code>"
    )
    bot.reply_to(message, text)


# ==========================================
# /BUY COMMAND
# ==========================================
@bot.message_handler(commands=["buy"])
def cmd_buy_card(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "<code>Usage: /buy [ID] (ex: /buy 1)</code>")
        return

    item_id = parts[1].strip()
    card = data["cards"].get(item_id)
    if not card:
        bot.reply_to(message, f"<code>Card ID {item_id} not found.</code>")
        return

    claimed_count = card.get("claimed_count", 0)
    limited = card.get("limited", 50)
    if claimed_count >= limited:
        bot.reply_to(message, "<code>Card is sold out.</code>")
        return

    price = int(card.get("coins", 100))
    if user.get("coins", 0) < price:
        text = (
            f"{ce('error')} <b>Insufficient Coins</b>\n"
            "<code>────────────────────</code>\n"
            f"<code>Price  : {price} Coins</code>\n"
            f"<code>Balance: {user.get('coins', 0)} Coins</code>"
        )
        bot.reply_to(message, text)
        return

    user["coins"] -= price
    card["claimed_count"] = claimed_count + 1
    user["cards"].append({
        "item_id": card["item_id"],
        "name": card["name"],
        "rarity": card["rarity"],
        "category": card["category"]
    })
    save_data(data)

    text = (
        f"{ce('buy_ok')} <b>Card Purchased</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>Card   : {card['name']} (#{card['item_id']})</code>\n"
        f"<code>Spent  : -{price} Coins</code>\n"
        f"<code>Balance: {user['coins']} Coins</code>"
    )
    bot.reply_to(message, text)


# ==========================================
# /GIFT COMMAND
# ==========================================
@bot.message_handler(commands=["gift"])
def cmd_gift_card(message):
    if process_spam_check(message):
        return

    data = load_data()
    sender = ensure_user(data, message.from_user)
    sender_id = str(message.from_user.id)

    target_uid = None
    target_name = None
    card_query = None

    if message.reply_to_message and message.reply_to_message.from_user:
        target_user = ensure_user(data, message.reply_to_message.from_user)
        target_uid = str(message.reply_to_message.from_user.id)
        target_name = target_user["name"]
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1:
            card_query = parts[1].strip()
    else:
        parts = message.text.split(maxsplit=2)
        if len(parts) >= 3:
            raw_user = parts[1].lstrip("@").lower()
            card_query = parts[2].strip()
            target_uid = data["usernames"].get(raw_user)
            if target_uid and target_uid in data["users"]:
                target_name = data["users"][target_uid]["name"]

    if not target_uid or target_uid not in data["users"]:
        bot.reply_to(
            message,
            "<code>Usage: /gift @user [Card Name]</code>\n"
            "<code>Or reply: /gift [Card Name]</code>"
        )
        return

    if target_uid == sender_id:
        bot.reply_to(message, "<code>Cannot gift to yourself.</code>")
        return

    if not card_query:
        bot.reply_to(message, "<code>Specify a card name.</code>")
        return

    found_idx = None
    for idx, c in enumerate(sender.get("cards", [])):
        if c["name"].lower() == card_query.lower():
            found_idx = idx
            break

    if found_idx is None:
        bot.reply_to(message, f"<code>Card '{card_query}' not in collection.</code>")
        return

    gifted_card = sender["cards"].pop(found_idx)
    data["users"][target_uid].setdefault("cards", []).append(gifted_card)
    save_data(data)

    text = (
        f"{ce('gift')} <b>Gift Sent</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>From: {sender['name']}</code>\n"
        f"<code>To  : {target_name}</code>\n"
        f"<code>Card: {gifted_card['name']} (#{gifted_card['item_id']})</code>"
    )
    bot.reply_to(message, text)


# ==========================================
# /COMMENT COMMAND (BOT COMMAND WITH SPAM BLOCK)
# ==========================================
@bot.message_handler(commands=["comment"])
def cmd_comment(message):
    if process_spam_check(message):
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    parts = message.text.split(maxsplit=1)
    comment_text = parts[1].strip() if len(parts) > 1 and parts[1].strip() else ""

    if not comment_text:
        bot.reply_to(message, "<code>Usage: /comment [your text]</code>")
        return

    text = (
        f"{ce('comment')} <b>Comment</b>\n"
        "<code>────────────────────</code>\n"
        f"<code>By  : {user['name']}</code>\n"
        f"<code>Note: {comment_text}</code>"
    )
    bot.reply_to(message, text)


# ==========================================
# GROUP MESSAGE COUNTER & SPAM MONITOR
# ==========================================
@bot.message_handler(func=lambda m: m.chat and m.chat.type in ["group", "supergroup"])
def track_group_messages_for_auto_drop(message):
    if process_spam_check(message):
        return

    data = load_data()
    if message.from_user and not message.from_user.is_bot:
        ensure_user(data, message.from_user)

    cid = str(message.chat.id)
    count = data.get("msg_counts", {}).get(cid, 0) + 1

    if count >= AUTO_DROP_MSG_THRESHOLD:
        data["msg_counts"][cid] = 0
        chosen_card = pick_available_card(data)
        save_data(data)
        if chosen_card:
            spawn_card_in_chat(message.chat.id, chosen_card, data)
    else:
        data["msg_counts"][cid] = count
        save_data(data)


# ==========================================
# RUN BOT + KEEP-ALIVE SERVER
# ==========================================
if __name__ == "__main__":
    print("Starting Keep-Alive Server and Card Bot...")
    start_keep_alive()
    bot.infinity_polling(skip_pending=True)
