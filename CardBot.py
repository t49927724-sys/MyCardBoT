import json
import os
import random
import re
import threading
from flask import Flask
import telebot
from telebot import types

# ==========================================
# CONFIGURATION
# ==========================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9133302589:AAE4zFFMwYqlW6_aWuuFT03J4J364WgpPzw")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8635066797"))
CARD_CHANNEL_ID = int(os.getenv("CARD_CHANNEL_ID", "-1004325257930"))
DATA_FILE = "card_bot_data.json"

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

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
# DATABASE (JSON STORAGE)
# ==========================================
def load_data():
    default_data = {
        "cards": {},          # item_id (str) -> card dict
        "users": {},          # user_id (str) -> {"username": "", "name": "", "coins": 0, "cards": []}
        "active_drops": {},   # chat_id (str) -> drop dict
        "usernames": {}       # username_lower -> user_id (str)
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
        types.InlineKeyboardButton("📋 Available Cards", callback_data="menu_cards")
    )
    return kb


@bot.message_handler(commands=["start", "help", "menu"])
def cmd_start(message):
    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    if message.chat.type == "private":
        text = (
            f"👋 Welcome, <b>{user['name']}</b>!\n\n"
            "This is the <b>Card Collector &amp; Drop Bot</b>.\n"
            "You can drop and claim cards in groups, earn coins, buy cards, and gift cards to other users.\n\n"
            "Tap the menu buttons below to explore 👇"
        )
        bot.send_message(message.chat.id, text, reply_markup=main_menu_keyboard())
    else:
        bot.reply_to(
            message,
            "👋 Send <code>/start</code> in private chat to view the interactive menu and instructions!"
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith("menu_"))
def handle_menu_callbacks(call):
    data = load_data()
    action = call.data

    if action == "menu_features":
        text = (
            "🃏 <b>Bot Features</b>\n\n"
            "• <b>Channel Sync &amp; Drop:</b> Fetches card images and details from the Card Channel and drops them in groups.\n"
            "• <b>Name Reveal (.w / /w):</b> Reveals the current dropped card's name if you don't know it yet.\n"
            "• <b>Claim &amp; Coins:</b> Rewards coins when claiming a dropped card.\n"
            "• <b>Buy Card (/buy):</b> Purchase cards by Item ID using your coins.\n"
            "• <b>Gift Card (/gift):</b> Send owned cards to other users.\n"
            "• <b>Balance (/balance):</b> Check your current coins and card count."
        )
    elif action == "menu_guide":
        # Kept in Burmese as requested
        text = (
            "📖 <b>အသုံးပြုနည်းများ (How to Use)</b>\n\n"
            "1️⃣ <b>ကဒ်နာမည်ကြည့်ရန်:</b> Group ထဲ ကဒ်ကျလာရင် <code>/w</code> သို့မဟုတ် <code>.w</code> ရိုက်ပါ။\n"
            "2️⃣ <b>ကဒ်ကောက်ရန်:</b> <code>/claim [Card Name]</code> သို့မဟုတ် <code>/legend [Card Name]</code> ရိုက်ပြီး ကောက်ယူပါ။\n"
            "3️⃣ <b>Balance ကြည့်ရန်:</b> <code>/balance</code> ရိုက်ပါ။\n"
            "4️⃣ <b>ကဒ်ဝယ်ရန်:</b> <code>/buy [Item ID]</code> (ဥပမာ - <code>/buy 1</code>) ရိုက်ပါ။\n"
            "5️⃣ <b>Gift ပေးရန်:</b> <code>/gift @username [Card Name]</code> (သို့မဟုတ် User ကို Reply ပြီး <code>/gift [Card Name]</code>) ရိုက်ပါ။"
        )
    elif action == "menu_economy":
        uid = str(call.from_user.id)
        u = data["users"].get(uid, {"coins": 0, "cards": []})
        text = (
            "💰 <b>Balance &amp; Shop</b>\n\n"
            f"• Current Coins: <b>{u['coins']}</b>\n"
            f"• Total Cards Owned: <b>{len(u['cards'])}</b>\n\n"
            "🛒 <b>Buy Command:</b> <code>/buy [Item ID]</code> (e.g. <code>/buy 1</code>)\n"
            "💳 <b>Check Balance:</b> <code>/balance</code>"
        )
    elif action == "menu_collection":
        uid = str(call.from_user.id)
        u = data["users"].get(uid, {"coins": 0, "cards": []})
        owned = u.get("cards", [])
        if owned:
            cards_preview = "\n".join([f"• {c['name']} (ID: {c['item_id']} | {c['rarity']})" for c in owned[-15:]])
        else:
            cards_preview = "No cards in your collection yet."
        text = (
            "🎁 <b>Gift &amp; Your Cards</b>\n\n"
            f"{cards_preview}\n\n"
            "🎁 <b>Gift Command:</b> <code>/gift @username [Card Name]</code>"
        )
    else:  # menu_cards
        if not data["cards"]:
            text = "📋 No cards have been registered from the Card Channel yet."
        else:
            lines = ["📋 <b>Available Cards</b>\n"]
            for iid, c in list(data["cards"].items())[:15]:
                rem = max(0, c["limited"] - c.get("claimed_count", 0))
                lines.append(
                    f"• <b>ID {iid}:</b> {c['name']} | 🪙 {c['coins']} | 📦 Left: {rem}/{c['limited']}"
                )
            text = "\n".join(lines)

    back_kb = types.InlineKeyboardMarkup()
    back_kb.add(types.InlineKeyboardButton("⬅️ Back to Menu", callback_data="menu_back"))

    if action == "menu_back":
        user = ensure_user(data, call.from_user)
        save_data(data)
        text = (
            f"👋 Welcome, <b>{user['name']}</b>!\n\n"
            "Tap the menu buttons below to explore features and usage instructions 👇"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=main_menu_keyboard())
    else:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=back_kb)

    bot.answer_callback_query(call.id)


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
            f"✅ Registered card from channel:\n"
            f"ID: <code>{card['item_id']}</code> | Name: <b>{card['name']}</b> | Coins: <b>{card['coins']}</b>"
        )


@bot.message_handler(content_types=["photo"], func=lambda m: m.chat.type == "private" and m.from_user.id == ADMIN_ID and m.forward_from_chat and m.forward_from_chat.id == CARD_CHANNEL_ID)
def handle_forwarded_channel_card(message):
    data = load_data()
    card = register_card_from_message(message, data)
    if card:
        bot.reply_to(
            message,
            f"✅ Registered forwarded card!\n"
            f"• Item ID: <code>{card['item_id']}</code>\n"
            f"• Name: <b>{card['name']}</b>\n"
            f"• Rarity: <b>{card['rarity']}</b>\n"
            f"• Category: <b>{card['category']}</b>\n"
            f"• Coins: <b>{card['coins']}</b>\n"
            f"• Limited: <b>{card['limited']}</b>"
        )


def spawn_card_in_chat(chat_id: int, card: dict, data: dict):
    caption = (
        "🔀<b>A new card has dropped!</b>\n\n"
        "✨<b>Card name format /w</b>\n\n"
        "claim Legend card <code>/legend [name]</code>"
    )
    sent = bot.send_photo(chat_id, card["photo_id"], caption=caption)
    data["active_drops"][str(chat_id)] = {
        "item_id": card["item_id"],
        "message_id": sent.message_id,
        "revealed": False,
        "claimed_by": []
    }
    save_data(data)


@bot.message_handler(commands=["drop"])
def cmd_drop(message):
    if message.chat.type == "private":
        bot.reply_to(message, "Please use this command in a group.")
        return

    data = load_data()
    ensure_user(data, message.from_user)

    args = message.text.split(maxsplit=1)
    chosen_card = None

    if len(args) > 1 and args[1].strip() in data["cards"]:
        chosen_card = data["cards"][args[1].strip()]
    else:
        available = [
            c for c in data["cards"].values()
            if c.get("claimed_count", 0) < c.get("limited", 50)
        ]
        if available:
            chosen_card = random.choice(available)

    if not chosen_card:
        bot.reply_to(message, "❌ No available cards to drop. Please post cards in the Card Channel first.")
        return

    spawn_card_in_chat(message.chat.id, chosen_card, data)


# ==========================================
# REVEAL CARD NAME (.w / /w)
# ==========================================
@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() in ["/w", ".w"])
def cmd_reveal_card_name(message):
    data = load_data()
    ensure_user(data, message.from_user)
    cid = str(message.chat.id)
    drop = data["active_drops"].get(cid)

    if not drop:
        bot.reply_to(message, "ℹ️ There is no active card drop in this chat.")
        return

    card = data["cards"].get(drop["item_id"])
    if not card:
        bot.reply_to(message, "❌ Card details not found.")
        return

    drop["revealed"] = True
    save_data(data)

    bot.reply_to(
        message,
        f"🔍 <b>Card Name:</b> <code>{card['name']}</code>\n"
        f"✨ <b>Rarity:</b> {card['rarity']} | 🪙 <b>Reward:</b> {card['coins']} Coins\n"
        f"Claim with: <code>/claim {card['name']}</code>"
    )


# ==========================================
# CLAIM / REDEEM CARD
# ==========================================
@bot.message_handler(commands=["claim", "legend", "redeem"])
def cmd_claim_card(message):
    data = load_data()
    user = ensure_user(data, message.from_user)
    cid = str(message.chat.id)
    drop = data["active_drops"].get(cid)

    if not drop:
        bot.reply_to(message, "ℹ️ There is no active card drop to claim.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "⚠️ Please provide a card name. Example: <code>/claim Monkey D Luffy</code>")
        return

    guess_name = parts[1].strip().lower()
    card = data["cards"].get(drop["item_id"])
    if not card:
        bot.reply_to(message, "❌ Card not found.")
        return

    if guess_name != card["name"].lower():
        bot.reply_to(message, "❌ Incorrect card name. Use <code>/w</code> or <code>.w</code> to check the card name.")
        return

    uid = str(message.from_user.id)
    if uid in drop.get("claimed_by", []):
        bot.reply_to(message, "⚠️ You have already claimed this card drop.")
        return

    claimed_count = card.get("claimed_count", 0)
    limited = card.get("limited", 50)
    if claimed_count >= limited:
        bot.reply_to(message, "❌ The limited supply for this card has been reached.")
        return

    card["claimed_count"] = claimed_count + 1
    drop.setdefault("claimed_by", []).append(uid)
    reward_coins = int(card.get("coins", 100))
    user["coins"] = int(user.get("coins", 0)) + reward_coins
    user["cards"].append({
        "item_id": card["item_id"],
        "name": card["name"],
        "rarity": card["rarity"],
        "category": card["category"]
    })

    save_data(data)

    bot.reply_to(
        message,
        f"🎉 Congratulations, <b>{user['name']}</b>!\n"
        f"🃏 Claimed Card: <b>{card['name']}</b> (ID: <code>{card['item_id']}</code>)\n"
        f"🪙 Coins Earned: <b>+{reward_coins}</b> (Balance: <b>{user['coins']}</b>)\n"
        f"📦 Claimed: <b>{card['claimed_count']}/{limited}</b>"
    )


# ==========================================
# /BALANCE COMMAND
# ==========================================
@bot.message_handler(commands=["balance", "bal"])
def cmd_balance(message):
    data = load_data()
    user = ensure_user(data, message.from_user)
    save_data(data)

    bot.reply_to(
        message,
        f"💰 <b>{user['name']}</b>'s Balance\n\n"
        f"🪙 <b>Coins:</b> {user.get('coins', 0)}\n"
        f"🃏 <b>Total Cards:</b> {len(user.get('cards', []))}"
    )


# ==========================================
# /BUY COMMAND
# ==========================================
@bot.message_handler(commands=["buy"])
def cmd_buy_card(message):
    data = load_data()
    user = ensure_user(data, message.from_user)

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "⚠️ Please enter a Card ID. Example: <code>/buy 1</code>")
        return

    item_id = parts[1].strip()
    card = data["cards"].get(item_id)
    if not card:
        bot.reply_to(message, f"❌ No card found with Item ID <code>{item_id}</code>.")
        return

    claimed_count = card.get("claimed_count", 0)
    limited = card.get("limited", 50)
    if claimed_count >= limited:
        bot.reply_to(message, "❌ This card is sold out (limited limit reached).")
        return

    price = int(card.get("coins", 100))
    if user.get("coins", 0) < price:
        bot.reply_to(
            message,
            f"❌ Insufficient coins.\n"
            f"• Card Price: <b>{price}</b> Coins\n"
            f"• Your Balance: <b>{user.get('coins', 0)}</b> Coins"
        )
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

    bot.reply_to(
        message,
        f"✅ Purchased <b>{card['name']}</b> (ID: <code>{card['item_id']}</code>)!\n"
        f"🪙 Coins Spent: <b>-{price}</b>\n"
        f"💰 Remaining Balance: <b>{user['coins']}</b>"
    )


# ==========================================
# /GIFT COMMAND
# ==========================================
@bot.message_handler(commands=["gift"])
def cmd_gift_card(message):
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
            "⚠️ Please specify a valid recipient.\n"
            "Example: <code>/gift @username Monkey D Luffy</code> or reply to a user with <code>/gift Monkey D Luffy</code>"
        )
        return

    if target_uid == sender_id:
        bot.reply_to(message, "⚠️ You cannot gift a card to yourself.")
        return

    if not card_query:
        bot.reply_to(message, "⚠️ Please specify the card name to gift.")
        return

    found_idx = None
    for idx, c in enumerate(sender.get("cards", [])):
        if c["name"].lower() == card_query.lower():
            found_idx = idx
            break

    if found_idx is None:
        bot.reply_to(message, f"❌ You do not have <b>{card_query}</b> in your collection.")
        return

    gifted_card = sender["cards"].pop(found_idx)
    data["users"][target_uid].setdefault("cards", []).append(gifted_card)
    save_data(data)

    bot.reply_to(
        message,
        f"🎁 <b>Gift Successful!</b>\n"
        f"• Sender: <b>{sender['name']}</b>\n"
        f"• Recipient: <b>{target_name}</b>\n"
        f"• Card: <b>{gifted_card['name']}</b> (ID: <code>{gifted_card['item_id']}</code>)"
    )


# ==========================================
# RUN BOT + KEEP-ALIVE SERVER
# ==========================================
if __name__ == "__main__":
    print("Starting Keep-Alive Server and Card Bot...")
    start_keep_alive()
    bot.infinity_polling(skip_pending=True)
