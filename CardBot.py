import json
import math
import random
import re
import threading
import time
import os
import requests
import base64
from flask import Flask
import telebot
from telebot import types

# ==========================================
# CONFIGURATION (Render Environment Variables မှ ဖတ်မည်)
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CARD_CHANNEL_ID = int(os.getenv("CARD_CHANNEL_ID", "0"))

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_REPO = os.getenv("GITHUB_REPO", "username/repo-name")
GITHUB_FILE_PATH = os.getenv("GITHUB_FILE_PATH", "card_bot_data.json")
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")

AUTO_DROP_MSG_THRESHOLD = 20
CARDS_PER_PAGE = 10
DATA_FILE = "card_bot_data.json"

# 🚀 Premium Emoji IDs
CUSTOM_EMOJIS = {
    "drop": ("5947553854030614234", "🔀"), "sparkle": ("5980930633298350051", "✨"),
    "zap": ("5980930633298350051", "⚡"), "search": ("5818687127000452892", "🔍"),
    "cards": ("5298499667569425533", "🃏"), "warn": ("5420323339723881652", "⚠️"),
    "block": ("5240241223632954241", "🚫"), "error": ("5980953710157632545", "❌"),
    "gift_menu": ("5981137088081301019", "🎁"), "guide": ("5222444124698853913", "📖"),
    "list": ("5310241962127820707", "📋"), "gift": ("5981137088081301019", "🌟"),
    "comment": ("4956475826762679249", "💬"), "buy_ok": ("5980930633298350051", "✅"),
    "balance": ("5375312095346704820", "💰"), "claim_intro": ("5947553854030614234", "🟡"),
    "claim_ok": ("5461151367559141950", "🎉"), "trophy": ("5469967260380612012", "🏆"),
    "wave": ("6318733766793629478", "👋"), "gold": ("5440539497383087970", "🥇"),
    "silver": ("5447203607294265305", "🥈"), "bronze": ("5453902265922376865", "🥉"),
}

def ce(key: str) -> str:
    emoji_id, fallback = CUSTOM_EMOJIS.get(key, ("", "❓"))
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ==========================================
# FLASK KEEP-ALIVE (UptimeRobot အတွက်)
# ==========================================
app = Flask(__name__)

@app.route("/")
def home():
    return "Card Bot is alive!", 200

def run_web_server():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

def start_keep_alive():
    threading.Thread(target=run_web_server, daemon=True).start()

# ==========================================
# GITHUB DATA SYNC
# ==========================================
def get_github_file_sha():
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_FILE_PATH}"
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("sha")
    except Exception as e:
        print(f"⚠️ SHA error: {e}")
    return None

def backup_to_github():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        encoded_content = base64.b64encode(content.encode('utf-8')).decode('utf-8')
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_FILE_PATH}"
        headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
        
        sha = get_github_file_sha()
        payload = {"message": f"🤖 Auto-backup: {time.strftime('%Y-%m-%d %H:%M:%S')}", "content": encoded_content, "branch": GITHUB_BRANCH}
        if sha: payload["sha"] = sha

        res = requests.put(url, headers=headers, json=payload, timeout=15)
        if res.status_code in [200, 201]: print(f"✅ Backup OK. ({time.strftime('%H:%M:%S')})")
    except Exception as e:
        print(f"❌ Backup Error: {e}")

def download_from_github():
    try:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_FILE_PATH}"
        headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            encoded_content = res.json().get("content")
            decoded_content = base64.b64decode(encoded_content).decode('utf-8')
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                f.write(decoded_content)
            print("✅ Data downloaded.")
            return True
    except Exception as e:
        print(f"❌ Download Error: {e}")
    return False

def auto_backup_worker():
    while True:
        time.sleep(600) # 10 mins
        if _data_cache is not None:
            save_data()
            backup_to_github()

# ==========================================
# DATA MANAGEMENT
# ==========================================
_data_cache = None
_data_lock = threading.Lock()

def load_data():
    global _data_cache
    with _data_lock:
        if _data_cache is not None: return _data_cache
        default_data = {"cards": {}, "users": {}, "active_drops": {}, "msg_counts": {}, "usernames": {}}
        if not os.path.exists(DATA_FILE):
            _data_cache = default_data
            return _data_cache
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k, v in default_data.items():
                if k not in data: data[k] = v
            _data_cache = data
        except: _data_cache = default_data
        return _data_cache

def save_data(force_backup=False):
    global _data_cache
    with _data_lock:
        if _data_cache:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(_data_cache, f, ensure_ascii=False, indent=2)
    if force_backup:
        threading.Thread(target=backup_to_github, daemon=True).start()

def ensure_user(data, tg_user):
    uid = str(tg_user.id)
    if uid not in data["users"]:
        data["users"][uid] = {"username": tg_user.username or "", "name": tg_user.first_name or "Player", "coins": 0, "cards": []}
    else:
        if tg_user.username: data["users"][uid]["username"] = tg_user.username
        if tg_user.first_name: data["users"][uid]["name"] = tg_user.first_name
    if tg_user.username: data["usernames"][tg_user.username.lower()] = uid
    return data["users"][uid]

# ==========================================
# SPAM SYSTEM
# ==========================================
spam_tracker = {}
spam_lock = threading.Lock()

def process_spam_check(message):
    if not message.chat or message.chat.type not in ["group", "supergroup"] or not message.from_user or message.from_user.is_bot or message.from_user.id == ADMIN_ID:
        return False
    key = (str(message.chat.id), str(message.from_user.id))
    now = time.time()
    with spam_lock:
        rec = spam_tracker.setdefault(key, {"timestamps": [], "warnings": 0, "blocked_until": 0.0})
        if rec["blocked_until"] > now:
            if (message.text or "").startswith("/"):
                try: bot.reply_to(message, f"{ce('block')} <b>Bot restricted!</b>\nWait <code>{int(rec['blocked_until']-now)}s</code>")
                except: pass
            return True
        rec["timestamps"] = [ts for ts in rec["timestamps"] if now - ts <= 5]
        rec["timestamps"].append(now)
        if len(rec["timestamps"]) >= 5:
            rec["timestamps"] = []
            rec["warnings"] += 1
            if rec["warnings"] >= 3:
                rec["blocked_until"] = now + 60
                rec["warnings"] = 0
                try: bot.reply_to(message, f"{ce('block')} <b>Spam Penalty!</b>\nBlocked for 60s.")
                except: pass
                return True
            else:
                try: bot.reply_to(message, f"{ce('warn')} <b>Warning {rec['warnings']}/3</b>\nStop spamming!")
                except: pass
    return False

# ==========================================
# CHANNEL PARSING & CARD REGISTRATION
# ==========================================
def parse_card_caption(caption, data):
    if not caption: return None
    def extract(pats):
        for p in pats:
            m = re.search(p, caption, re.I | re.M)
            if m: return m.group(1).strip()
        return None
    iid = extract([r"Item\s*ID\s*[-:]\s*([A-Za-z0-9_-]+)", r"ID\s*[-:]\s*([A-Za-z0-9_-]+)"])
    if not iid: iid = str(max([int(x) for x in data["cards"] if x.isdigit()], default=0) + 1)
    name = extract([r"Name\s*[-:]\s*(.+)"])
    if not name: return None
    return {
        "item_id": str(iid), "name": name,
        "rarity": extract([r"Rarity\s*[-:]\s*(.+)"]) or "Common",
        "category": extract([r"Category\s*[-:]\s*(.+)", r"Series\s*[-:]\s*(.+)"]) or "General",
        "coins": int(extract([r"Coin(?:s)?\s*[-:]\s*(\d+)"])) if extract([r"Coin(?:s)?\s*[-:]\s*(\d+)"]) else 100,
        "limited": int(extract([r"Limited\s*[-:]\s*(\d+)"])) if extract([r"Limited\s*[-:]\s*(\d+)"]) else 50,
        "claimed_count": 0, "added_by": "Admin", "photo_id": None
    }

def register_card_from_message(message, data):
    if not message.photo: return None
    card = parse_card_caption(message.caption or "", data)
    if not card: return None
    card["photo_id"] = message.photo[-1].file_id
    if card["item_id"] in data["cards"]: card["claimed_count"] = data["cards"][card["item_id"]].get("claimed_count", 0)
    data["cards"][card["item_id"]] = card
    save_data(force_backup=True)
    return card

@bot.channel_post_handler(content_types=["photo"])
def handle_channel_post(message):
    if message.chat.id == CARD_CHANNEL_ID:
        card = register_card_from_message(message, load_data())
        if card: 
            try: bot.send_message(ADMIN_ID, f"📥 Synced: {card['name']}")
            except: pass

@bot.message_handler(content_types=["photo"], func=lambda m: m.chat.type=="private" and m.from_user.id==ADMIN_ID and m.forward_from_chat and m.forward_from_chat.id==CARD_CHANNEL_ID)
def handle_forwarded_channel_card(message):
    card = register_card_from_message(message, load_data())
    if card: 
        try: bot.reply_to(message, f"📥 Synced: {card['name']}")
        except: pass

# ==========================================
# START / HELP COMMAND (သုံးနည်းပြခြင်း)
# ==========================================
@bot.message_handler(commands=["start", "help"])
def cmd_start(message):
    if process_spam_check(message): return
    
    if message.chat.type != "private":
        bot.reply_to(message, f"{ce('wave')} <code>Menu ကြည့်ရန် Bot ကို Private မှာ /start နှိပ်ပါ။</code>")
        return

    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data()

    text = (
        f"{ce('wave')} <b>မင်္ဂလာပါ {user['name']} ခင်ဗျာ!</b>\n"
        "<code>────────────────────</code>\n"
        f"{ce('cards')} <b>Card Bot အသုံးပြုနည်း</b>\n\n"
        
        f"{ce('guide')} <b>[ အခြေခံ Commands ]</b>\n"
        f"├ {ce('drop')} <code>/harem</code> : ကိုယ့်ကဒ် (သို့) သူများကဒ်ကြည့်ရန်\n"
        f"├ {ce('trophy')} <code>/top</code> : ကဒ်အများဆုံးသူ စာရင်း\n"
        f"├ {ce('balance')} <code>/balance</code> : လက်ကျန်ငွေ ကြည့်ရန်\n"
        f"├ {ce('gift_menu')} <code>/buy [ID]</code> : ကဒ်ဝယ်ရန် (ဥပမာ - /buy 1)\n"
        f"└ {ce('gift')} <code>/gift @user [Name]</code> : ကဒ်လက်ဆောင်ပေးရန်\n\n"
        
        f"{ce('sparkle')} <b>[ ကဒ်ကောက်ယူခြင်း ]</b>\n"
        f"├ {ce('search')} <code>/w</code> သို့မဟုတ် <code>.w</code> : ကဒ်နာမည်ကြည့်ရန်\n"
        f"└ {ce('zap')} <code>/claim [Name]</code> : ကဒ်ကောက်ရန်\n\n"

        f"{ce('comment')} <b>[ အခြား ]</b>\n"
        f"├ <code>/trade @user [Name]</code> : ကဒ်အလဲအလှယ်လုပ်ရန်\n"
        f"└ <code>/comment [စာသား]</code> : မှတ်ချက်ရေးရန်\n"
        "<code>────────────────────</code>\n"
        f"<i>💡 ကဒ်တွေမပေါ်ရင် Channel မှာ ကဒ်အရင်တင်ပါ။</i>"
    )
    bot.send_message(message.chat.id, text)

# ==========================================
# 👑 ADMIN BROADCAST SYSTEM
# ==========================================
@bot.message_handler(commands=["broadcast", "sendall"])
def cmd_broadcast(message):
    if message.from_user.id != ADMIN_ID: return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, f"{ce('error')} <b>အသုံးပြုနည်း:</b> <code>/broadcast ပို့ချင်တဲ့စာသား</code>")
        return

    broadcast_msg = parts[1].strip()
    data = load_data()
    users = list(data["users"].keys())
    
    bot.reply_to(message, f"⏳ <b>Broadcasting to {len(users)} users...</b>")
    
    success, failed = 0, 0
    for uid in users:
        try:
            bot.send_message(uid, broadcast_msg)
            success += 1
            time.sleep(0.05) # Telegram Rate Limit မတက်အောင် နည်းနည်းစောင့်မယ်
        except Exception:
            failed += 1
            
    bot.send_message(message.chat.id, f"{ce('buy_ok')} <b>Broadcast Finished!</b>\n<code>Success: {success}</code>\n<code>Failed: {failed}</code>")

# ==========================================
# HAREM COLLECTION VIEWER
# ==========================================
def build_harem_page(target_user, viewer_id, page=1):
    owned = target_user.get("cards", [])
    user_name = target_user.get("name") or "Player"
    
    if not owned:
        return f"{ce('cards')} <b>{user_name}'s Collection</b>\n<code>────────────────────</code>\n<code>No cards yet.</code>", None

    grouped = {}
    for c in owned:
        key = f"{c.get('item_id')}::{c.get('name')}::{c.get('rarity')}"
        if key not in grouped: grouped[key] = {"item_id": c.get("item_id"), "name": c.get("name"), "rarity": c.get("rarity"), "count": 0}
        grouped[key]["count"] += 1

    total_pages = max(1, math.ceil(len(grouped) / CARDS_PER_PAGE))
    page = max(1, min(page, total_pages))
    
    lines = [f"{ce('sparkle')} <b>{user_name}'s Collection</b>", "<code>────────────────────</code>"]
    owner_str = f"<a href='tg://user?id={viewer_id}'>{user_name}</a>"
    lines.append(f"👤 <b>Owner:</b> {owner_str} | Total: {len(owned)}\n")

    start_idx = (page - 1) * CARDS_PER_PAGE
    page_keys = list(grouped.keys())[start_idx:start_idx + CARDS_PER_PAGE]
    
    kb = types.InlineKeyboardMarkup(row_width=1)
    nav_btns = []

    for key in page_keys:
        item = grouped[key]
        cnt_str = f" (x{item['count']})" if item['count'] > 1 else ""
        btn = types.InlineKeyboardButton(text=f"{item['name']} ({item['rarity']}){cnt_str}", callback_data=f"view_card_{item['item_id']}_{viewer_id}")
        kb.add(btn)

    if page > 1: nav_btns.append(types.InlineKeyboardButton("⬅️ Prev", callback_data=f"harem_p_{page-1}"))
    if page < total_pages: nav_btns.append(types.InlineKeyboardButton("Next ➡️", callback_data=f"harem_p_{page+1}"))
    if nav_btns: kb.add(*nav_btns)
    
    lines.append("<i>👇 ကဒ်အသေးစိတ်ကြည့်ရန် အောက်က Button ကို နှိပ်ပါ</i>")
    return "\n".join(lines), kb

@bot.message_handler(commands=["harem", "collection"])
def cmd_harem(message):
    if process_spam_check(message): return
    data = load_data()
    target = ensure_user(data, message.reply_to_message.from_user) if message.reply_to_message else ensure_user(data, message.from_user)
    text, kb = build_harem_page(target, message.from_user.id, page=1)
    bot.reply_to(message, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda call: call.data.startswith("harem_p_"))
def handle_harem_pagination(call):
    page = int(call.data.split("_")[2])
    data = load_data()
    target = ensure_user(data, call.from_user)
    text, kb = build_harem_page(target, call.from_user.id, page=page)
    try: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except: pass
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("view_card_"))
def handle_view_card(call):
    parts = call.data.split("_")
    item_id, viewer_id = parts[2], parts[3]
    
    data = load_data()
    card = data["cards"].get(item_id)
    if not card:
        bot.answer_callback_query(call.id, "Card details not found.", show_alert=True); return
    
    owner = data["users"].get(viewer_id, {"name": "Unknown"})
    count = len([c for c in owner.get("cards", []) if c["item_id"] == item_id])

    caption = (
        f"{ce('sparkle')} <b>{card['name']}</b>\n\n"
        f"🆔 <b>ID:</b> <code>{card['item_id']}</code>\n"
        f"✨ <b>Category:</b> {card['category']}\n"
        f"🦋 <b>Rarity:</b> {card['rarity'].upper()}\n"
        f"👤 <b>Owner:</b> <a href='tg://user?id={viewer_id}'>{owner['name']}</a> (x{count})"
    )
    
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🔙 Back to Collection", callback_data="harem_p_1"))

    try:
        bot.edit_message_media(media=types.InputMediaPhoto(media=card["photo_id"], caption=caption), chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=kb)
    except: bot.answer_callback_query(call.id, "Cannot load image.", show_alert=True)
    bot.answer_callback_query(call.id)

# ==========================================
# AUTO DROP & CLAIM
# ==========================================
def pick_available_card(data):
    available = [c for c in data["cards"].values() if c.get("photo_id") and c.get("claimed_count", 0) < c.get("limited", 50)]
    return random.choice(available) if available else None

def spawn_card_in_chat(chat_id, card, data):
    caption = f"{ce('drop')} <b>A new card has dropped!</b>\n{ce('sparkle')} <b>Format:</b> <code>/w</code>\n{ce('zap')} <b>Claim:</b> <code>/legend [name]</code>"
    sent = bot.send_photo(chat_id, card["photo_id"], caption=caption)
    data["active_drops"][str(chat_id)] = {"active": True, "item_id": card["item_id"], "message_id": sent.message_id, "revealed": False, "claimed_by": []}
    save_data()

@bot.message_handler(commands=["claim", "legend"])
def cmd_claim_card(message):
    if process_spam_check(message): return
    data = load_data()
    user = ensure_user(data, message.from_user)
    drop = data["active_drops"].get(str(message.chat.id))
    
    if not drop or not drop.get("active"): 
        bot.reply_to(message, f"{ce('error')} <code>No active drop.</code>"); return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2: 
        bot.reply_to(message, f"{ce('error')} <code>Usage: /claim [Name]</code>"); return
    
    card = data["cards"][drop["item_id"]]
    if parts[1].strip().lower() != card["name"].lower(): 
        bot.reply_to(message, f"{ce('error')} <code>Wrong name! Use /w</code>"); return

    card["claimed_count"] += 1
    user["coins"] += int(card.get("coins", 100))
    user["cards"].append({"item_id": card["item_id"], "name": card["name"], "rarity": card["rarity"], "category": card["category"]})
    data["active_drops"][str(message.chat.id)] = {"active": False}
    save_data(force_backup=True)
    bot.reply_to(message, f"{ce('claim_ok')} <b>Claimed by {user['name']}!</b>")

@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() in ["/w", ".w"])
def cmd_reveal(message):
    data = load_data()
    drop = data["active_drops"].get(str(message.chat.id))
    if drop and drop.get("active"):
        card = data["cards"][drop["item_id"]]
        bot.reply_to(message, f"{ce('search')} <b>Name: {card['name']}</b>\n{ce('sparkle')} <b>Rarity:</b> {card['rarity']}\n{ce('zap')} <code>/claim {card['name']}</code>")

@bot.message_handler(func=lambda m: m.chat and m.chat.type in ["group", "supergroup"])
def track_messages(message):
    if not message.from_user or message.from_user.is_bot: return
    data = load_data()
    cid = str(message.chat.id)
    data["msg_counts"][cid] = data["msg_counts"].get(cid, 0) + 1
    
    if data["msg_counts"][cid] >= AUTO_DROP_MSG_THRESHOLD:
        data["msg_counts"][cid] = 0
        card = pick_available_card(data)
        if card: spawn_card_in_chat(message.chat.id, card, data)
    elif data["msg_counts"][cid] % 10 == 0:
        save_data()

# ==========================================
# GIFT & TRADE SYSTEM
# ==========================================
@bot.message_handler(commands=["gift"])
def cmd_gift_card(message):
    if process_spam_check(message): return
    data = load_data()
    sender = ensure_user(data, message.from_user)
    sender_id = str(message.from_user.id)
    target_uid, target_name, card_query = None, None, None

    if message.reply_to_message and message.reply_to_message.from_user:
        target_user = ensure_user(data, message.reply_to_message.from_user)
        target_uid, target_name = str(message.reply_to_message.from_user.id), target_user["name"]
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1: card_query = parts[1].strip()
    else:
        parts = message.text.split(maxsplit=2)
        if len(parts) >= 3:
            raw_user = parts[1].lstrip("@").lower()
            card_query = parts[2].strip()
            target_uid = data["usernames"].get(raw_user)
            if target_uid: target_name = data["users"][target_uid]["name"]

    if not target_uid or target_uid not in data["users"]:
        bot.reply_to(message, f"{ce('error')} <code>Usage: /gift @user [Name]</code>"); return
    if target_uid == sender_id:
        bot.reply_to(message, f"{ce('error')} <code>Cannot gift yourself.</code>"); return
    if not card_query:
        bot.reply_to(message, f"{ce('error')} <code>Specify a card name.</code>"); return

    found_idx = next((i for i, c in enumerate(sender.get("cards", [])) if c["name"].lower() == card_query.lower()), None)
    if found_idx is None:
        bot.reply_to(message, f"{ce('error')} <code>Card not found in your collection.</code>"); return

    gifted_card = sender["cards"].pop(found_idx)
    data["users"][target_uid].setdefault("cards", []).append(gifted_card)
    save_data(force_backup=True)
    bot.reply_to(message, f"{ce('gift')} <b>Gift Sent!</b>\n<code>To: {target_name}</code>\n<code>Card: {gifted_card['name']}</code>")

@bot.message_handler(commands=["trade"])
def cmd_trade(message):
    if process_spam_check(message): return
    data = load_data()
    sender = ensure_user(data, message.from_user)
    sender_id = str(message.from_user.id)
    target_uid, card_query = None, None

    if message.reply_to_message and message.reply_to_message.from_user:
        target_uid = str(message.reply_to_message.from_user.id)
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1: card_query = parts[1].strip()
    else:
        parts = message.text.split(maxsplit=2)
        if len(parts) >= 3:
            target_uid = data["usernames"].get(parts[1].lstrip("@").lower())
            card_query = parts[2].strip()

    if not target_uid or target_uid not in data["users"]:
        bot.reply_to(message, f"{ce('error')} <code>Usage: /trade @user [Card Name]</code>"); return
    if target_uid == sender_id:
        bot.reply_to(message, f"{ce('error')} <code>Cannot trade with yourself.</code>"); return

    found_idx = next((i for i, c in enumerate(sender["cards"]) if c["name"].lower() == card_query.lower()), None)
    if found_idx is None:
        bot.reply_to(message, f"{ce('error')} <code>Card not found.</code>"); return

    pending_card = sender["cards"].pop(found_idx)
    save_data()

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ Accept", callback_data=f"trade_acc_{sender_id}_{target_uid}_{pending_card['item_id']}_{pending_card['name']}"))
    kb.add(types.InlineKeyboardButton("❌ Decline", callback_data=f"trade_dec_{sender_id}_{target_uid}"))
    bot.reply_to(message, f"{ce('gift_menu')} <b>Trade Offer</b>\n<b>From:</b> {sender['name']}\n<b>Offering:</b> {pending_card['name']}", reply_markup=kb)

@bot.callback_query_handler(func=lambda call: call.data.startswith("trade_acc_") or call.data.startswith("trade_dec_"))
def handle_trade_response(call):
    parts = call.data.split("_")
    action, sender_id, target_id = parts[1], parts[2], parts[3]
    if str(call.from_user.id) != target_id:
        bot.answer_callback_query(call.id, "Not for you.", show_alert=True); return

    data = load_data()
    if action == "dec":
        bot.edit_message_text("❌ <b>Trade Declined</b>", call.message.chat.id, call.message.message_id)
    elif action == "acc":
        target = data["users"].get(target_id)
        target["cards"].append({"item_id": parts[4], "name": parts[5], "rarity": "Unknown", "category": "General"})
        save_data(force_backup=True)
        bot.edit_message_text("✅ <b>Trade Accepted!</b>", call.message.chat.id, call.message.message_id)
    bot.answer_callback_query(call.id)

# ==========================================
# OTHER COMMANDS
# ==========================================
@bot.message_handler(commands=["top"])
def cmd_top(message):
    data = load_data()
    ranked = sorted([{"name": u["name"], "cards": len(u["cards"])} for u in data["users"].values() if len(u["cards"])>0], key=lambda x: -x["cards"])
    text = f"{ce('trophy')} <b>Top Collectors</b>\n<code>────────────────────</code>\n"
    for i, u in enumerate(ranked[:10], 1):
        badge = ce("gold") if i == 1 else ce("silver") if i == 2 else ce("bronze") if i == 3 else f"{i}."
        text += f"{badge} {u['name']} - {u['cards']} cards\n"
    bot.reply_to(message, text)

@bot.message_handler(commands=["balance", "bal"])
def cmd_balance(message):
    data = load_data()
    user = ensure_user(data, message.from_user)
    bot.reply_to(message, f"{ce('balance')} <b>{user['name']}'s Balance</b>\n<code>Coins : {user.get('coins', 0)}</code>\n<code>Cards : {len(user.get('cards', []))}</code>")

@bot.message_handler(commands=["buy"])
def cmd_buy_card(message):
    data = load_data()
    user = ensure_user(data, message.from_user)
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2: return

    card = data["cards"].get(parts[1].strip())
    if not card or card.get("claimed_count", 0) >= card.get("limited", 50): return
    price = int(card.get("coins", 100))
    if user.get("coins", 0) < price: return

    user["coins"] -= price
    card["claimed_count"] = card.get("claimed_count", 0) + 1
    user["cards"].append({"item_id": card["item_id"], "name": card["name"], "rarity": card["rarity"], "category": card["category"]})
    save_data(force_backup=True)
    bot.reply_to(message, f"{ce('buy_ok')} <b>Purchased {card['name']}!</b>")

@bot.message_handler(commands=["comment"])
def cmd_comment(message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2: return
    bot.reply_to(message, f"{ce('comment')} <b>Comment:</b> {parts[1].strip()}")

# ==========================================
# MAIN RUN
# ==========================================
if __name__ == "__main__":
    print("🚀 Bot စတင်နေပါပြီ...")
    if not BOT_TOKEN:
        print("❌ BOT_TOKEN မရှိပါ။")
        exit(1)
    
    download_from_github()
    threading.Thread(target=auto_backup_worker, daemon=True).start()
    start_keep_alive()
    bot.infinity_polling(skip_pending=True)
