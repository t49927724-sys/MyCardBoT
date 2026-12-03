import html
import json
import os
import random
import threading
import time
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_NAME = "TomCardBoT"
BOT_TOKEN = os.environ.get("CARD_BOT_TOKEN", os.environ.get("BOT_TOKEN", "9133302589:AAE4zFFMwYqlW6_aWuuFT03J4J364WgpPzw"))

ADMIN_IDS_STR = os.environ.get("ADMIN_IDS", "8635066797")
ADMIN_IDS = set(int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip().isdigit())

CARD_CHANNEL_ID_STR = os.environ.get("CARD_CHANNEL_ID", "-1004325257930").strip()
try:
    CARD_CHANNEL_ID = int(CARD_CHANNEL_ID_STR)
except ValueError:
    CARD_CHANNEL_ID = -1004325257930

DROP_EVERY_MESSAGES = int(os.environ.get("DROP_EVERY_MESSAGES", "30"))

RARITY_WEIGHTS = {
    "common": 50,
    "rare": 30,
    "epic": 15,
    "legendary": 5,
}

CARDS_FILE = "cards_db.json"
INVENTORY_FILE = "inventory_db.json"
GROUP_STATE_FILE = "group_state.json"
STATE_LOCK = threading.Lock()

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)


# --- Keep-Alive Web Server (Render + UptimeRobot) ---
@app.route("/")
def home():
    return f"{BOT_NAME} is online."


def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


# --- Atomic JSON Storage ---
def read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def esc(val) -> str:
    return html.escape(str(val))


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def user_label(user) -> str:
    if not user:
        return "Unknown"
    if user.username:
        return f"@{user.username}"
    name = " ".join(p for p in [user.first_name, user.last_name] if p)
    return name or str(user.id)


def render_box(title: str, rows: list[tuple[str, str]], width: int = 38) -> str:
    line = "-" * width
    safe_title = esc(title)
    body_lines = [f"{esc(k):<14} : {esc(v)}" for k, v in rows]
    body = "\n".join(body_lines)
    return f"<pre>+{line}+\n| {safe_title:<{width - 2}} |\n+{line}+\n{body}\n+{line}+</pre>"


def render_guide(title: str, lines: list[str], width: int = 40) -> str:
    line = "-" * width
    safe_title = esc(title)
    formatted = "\n".join(f"  {esc(ln)}" for ln in lines)
    return f"<pre>+{line}+\n| {safe_title:<{width - 2}} |\n+{line}+\n{formatted}\n+{line}+</pre>"


def build_help_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("Claim Guide", callback_data="help_claim"),
        InlineKeyboardButton("Harem & Fav", callback_data="help_harem"),
    )
    kb.add(
        InlineKeyboardButton("Gift & Top", callback_data="help_social"),
        InlineKeyboardButton("Channel & Admin", callback_data="help_admin"),
    )
    return kb


def normalize_rarity(raw_rarity: str) -> str:
    r = (raw_rarity or "").strip().lower()
    for key in RARITY_WEIGHTS:
        if key in r:
            return key.capitalize()
    return raw_rarity.strip().capitalize() if raw_rarity and raw_rarity.strip() else "Common"


def parse_card_caption(caption: str):
    text = (caption or "").strip()
    if not text:
        return None

    name = ""
    series = "Unknown Series"
    rarity = "Common"

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    matched_kv = False
    for ln in lines:
        low = ln.lower()
        if low.startswith("name:"):
            name = ln.split(":", 1)[1].strip()
            matched_kv = True
        elif low.startswith("series:") or low.startswith("anime/series:") or low.startswith("anime:"):
            series = ln.split(":", 1)[1].strip()
            matched_kv = True
        elif low.startswith("rarity:"):
            rarity = normalize_rarity(ln.split(":", 1)[1].strip())
            matched_kv = True

    if not matched_kv and "|" in text:
        parts = [p.strip() for p in text.split("|")]
        if len(parts) >= 1:
            name = parts[0]
        if len(parts) >= 2 and parts[1]:
            series = parts[1]
        if len(parts) >= 3 and parts[2]:
            rarity = normalize_rarity(parts[2])

    if not name:
        name = lines[0] if lines else "Unnamed Card"

    return {
        "name": name,
        "series": series or "Unknown Series",
        "rarity": normalize_rarity(rarity),
    }


def upsert_card_from_channel_post(post):
    if not post or not post.photo:
        return None
    if CARD_CHANNEL_ID != 0 and post.chat.id != CARD_CHANNEL_ID:
        return None

    parsed = parse_card_caption(post.caption or "")
    if not parsed:
        return None

    photo_file_id = post.photo[-1].file_id
    msg_id = post.message_id
    chat_id = post.chat.id

    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        for c in cards:
            if c.get("channel_id") == chat_id and c.get("message_id") == msg_id:
                c["name"] = parsed["name"]
                c["series"] = parsed["series"]
                c["rarity"] = parsed["rarity"]
                c["file_id"] = photo_file_id
                write_json(CARDS_FILE, cards)
                return c

        next_id = max([int(c.get("id", 0)) for c in cards], default=0) + 1
        new_card = {
            "id": next_id,
            "channel_id": chat_id,
            "message_id": msg_id,
            "file_id": photo_file_id,
            "name": parsed["name"],
            "series": parsed["series"],
            "rarity": parsed["rarity"],
        }
        cards.append(new_card)
        write_json(CARDS_FILE, cards)
        return new_card


def pick_weighted_card(cards: list[dict]):
    if not cards:
        return None
    weights = []
    for c in cards:
        r_key = str(c.get("rarity", "Common")).strip().lower()
        weights.append(RARITY_WEIGHTS.get(r_key, 20))
    return random.choices(cards, weights=weights, k=1)[0]


def send_card_drop(chat_id: int):
    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        if not cards:
            return
        chosen = pick_weighted_card(cards)
        if not chosen:
            return

        gstate = read_json(GROUP_STATE_FILE, {})
        gkey = str(chat_id)
        entry = gstate.get(gkey, {"msg_count": 0, "active_drop": None})
        entry["msg_count"] = 0
        entry["active_drop"] = {
            "card_id": chosen["id"],
            "name": chosen["name"],
            "series": chosen["series"],
            "rarity": chosen["rarity"],
            "file_id": chosen["file_id"],
            "channel_id": chosen["channel_id"],
            "message_id": chosen["message_id"],
            "claimed": False,
        }
        gstate[gkey] = entry
        write_json(GROUP_STATE_FILE, gstate)

    drop_box = render_box(
        "CARD SPAWNED",
        [
            ("Rarity", chosen["rarity"]),
            ("Series", chosen["series"][:20]),
            ("Action", "/claim <name>"),
        ],
    )
    try:
        bot.send_photo(
            chat_id,
            chosen["file_id"],
            caption=f"<b>ကဒ်တစ်ကဒ် ကျလာပါပြီ</b>\n{drop_box}",
        )
    except Exception:
        try:
            bot.copy_message(
                chat_id,
                chosen["channel_id"],
                chosen["message_id"],
                caption=f"<b>ကဒ်တစ်ကဒ် ကျလာပါပြီ</b>\n{drop_box}",
            )
        except Exception as exc:
            print(f"[Drop Error] {exc}")


# --- Channel Auto-Sync ---
@bot.channel_post_handler(content_types=["photo"])
def handle_channel_photo(message):
    card = upsert_card_from_channel_post(message)
    if card:
        print(f"[Card Synced] #{card['id']} {card['name']} ({card['rarity']})")


@bot.edited_channel_post_handler(content_types=["photo"])
def handle_edited_channel_photo(message):
    card = upsert_card_from_channel_post(message)
    if card:
        print(f"[Card Updated] #{card['id']} {card['name']} ({card['rarity']})")


# --- Start & Help Buttons ---
@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    menu_box = render_box(
        f"{BOT_NAME} COMMANDS",
        [
            ("/claim <name>", "Claim dropped card"),
            ("/harem", "View your cards"),
            ("/fav <id>", "Set favorite card"),
            ("/gift <uid> <id>", "Gift card to user"),
            ("/top", "Top collectors"),
            ("/cards", "Synced card pool"),
            ("/help", "Open help buttons"),
        ],
    )
    guide_note = render_guide(
        "QUICK USAGE",
        [
            "1. Group chat active drops cards.",
            "2. Type /claim <character name>.",
            "3. Tap buttons below for details.",
        ],
    )
    bot.reply_to(
        message,
        f"<b>{esc(BOT_NAME)}</b>\n{menu_box}\n{guide_note}",
        reply_markup=build_help_keyboard(),
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("help_"))
def handle_help_callbacks(call):
    bot.answer_callback_query(call.id)

    if call.data == "help_claim":
        box = render_guide(
            "CLAIM GUIDE",
            [
                "Group chat messages trigger drops.",
                "Command: /claim <character name>",
                "Example: /claim Aethelred",
                "First valid match gets the card.",
                "Rarity weight: C(50) R(30) E(15) L(5)",
            ],
        )
        bot.send_message(call.message.chat.id, box, reply_markup=build_help_keyboard())

    elif call.data == "help_harem":
        box = render_guide(
            "HAREM & FAV GUIDE",
            [
                "Command: /harem",
                "Shows owned cards & duplicate count.",
                "Command: /fav <card_id>",
                "Example: /fav 1",
                "Marks favorite card with [FAV].",
            ],
        )
        bot.send_message(call.message.chat.id, box, reply_markup=build_help_keyboard())

    elif call.data == "help_social":
        box = render_guide(
            "GIFT & TOP GUIDE",
            [
                "Command: /gift <user_id> <card_id>",
                "Example: /gift 8635066797 1",
                "Transfers one card to target user.",
                "Command: /top",
                "Shows top 10 card collectors.",
                "Command: /cards",
                "Shows card count by rarity.",
            ],
        )
        bot.send_message(call.message.chat.id, box, reply_markup=build_help_keyboard())

    elif call.data == "help_admin":
        box = render_guide(
            "CHANNEL & ADMIN GUIDE",
            [
                "Post photo in CARD CHANNEL with:",
                "Name: Character Name",
                "Series: Anime or Series",
                "Rarity: Common/Rare/Epic/Legendary",
                "Admin /drop : Force card in group",
                "Admin /synccards : Check pool status",
                "Admin /id : Show User & Chat ID",
            ],
        )
        bot.send_message(call.message.chat.id, box, reply_markup=build_help_keyboard())


@bot.message_handler(commands=["id"])
def handle_id(message):
    bot.reply_to(
        message,
        render_box(
            "ID INFO",
            [
                ("User ID", str(message.from_user.id)),
                ("Chat ID", str(message.chat.id)),
            ],
        ),
    )


@bot.message_handler(commands=["cards"])
def handle_cards_count(message):
    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
    by_rarity = {}
    for c in cards:
        r = c.get("rarity", "Common")
        by_rarity[r] = by_rarity.get(r, 0) + 1
    rows = [("Total Cards", str(len(cards)))] + [(k, str(v)) for k, v in sorted(by_rarity.items())]
    bot.reply_to(message, render_box("CARD POOL", rows))


@bot.message_handler(commands=["synccards"])
def handle_synccards(message):
    if not is_admin(message.from_user.id):
        return
    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
    bot.reply_to(
        message,
        render_box(
            "CHANNEL SYNC",
            [
                ("Channel ID", str(CARD_CHANNEL_ID)),
                ("Synced Cards", str(len(cards))),
                ("Mode", "Auto on post"),
            ],
        ),
    )


@bot.message_handler(commands=["drop"])
def handle_force_drop(message):
    if not is_admin(message.from_user.id):
        return
    if message.chat.type == "private":
        bot.reply_to(message, "<pre>Use /drop inside a group.</pre>")
        return
    send_card_drop(message.chat.id)


# --- Claim Command ---
@bot.message_handler(commands=["claim"])
def handle_claim(message):
    if message.chat.type == "private":
        bot.reply_to(message, "<pre>Claim works only in groups.</pre>")
        return

    parts = (message.text or "").split(maxsplit=1)
    guess = parts[1].strip().lower() if len(parts) >= 2 else ""
    if not guess:
        bot.reply_to(message, "<pre>Usage: /claim &lt;character name&gt;</pre>")
        return

    uid = message.from_user.id
    uname = user_label(message.from_user)
    gkey = str(message.chat.id)

    with STATE_LOCK:
        gstate = read_json(GROUP_STATE_FILE, {})
        entry = gstate.get(gkey, {"msg_count": 0, "active_drop": None})
        active = entry.get("active_drop")

        if not active or active.get("claimed"):
            bot.reply_to(message, "<pre>No active card to claim right now.</pre>")
            return

        card_name = str(active.get("name", "")).strip()
        card_name_low = card_name.lower()

        is_match = (guess == card_name_low) or (len(guess) >= 3 and guess in card_name_low)
        if not is_match:
            bot.reply_to(message, "<pre>Wrong name. Try again.</pre>")
            return

        active["claimed"] = True
        entry["active_drop"] = None
        gstate[gkey] = entry
        write_json(GROUP_STATE_FILE, gstate)

        inv = read_json(INVENTORY_FILE, {})
        ukey = str(uid)
        u_data = inv.get(ukey, {"name": uname, "fav_id": None, "cards": []})
        u_data["name"] = uname
        u_data.setdefault("cards", []).append(
            {
                "card_id": active["card_id"],
                "name": active["name"],
                "series": active["series"],
                "rarity": active["rarity"],
                "file_id": active["file_id"],
            }
        )
        if not u_data.get("fav_id"):
            u_data["fav_id"] = active["card_id"]
        inv[ukey] = u_data
        write_json(INVENTORY_FILE, inv)

    claimed_box = render_box(
        "CLAIMED",
        [
            ("Player", uname[:20]),
            ("Card", active["name"][:20]),
            ("Rarity", active["rarity"]),
        ],
    )
    bot.reply_to(
        message,
        f"<b>{esc(uname)}</b> က <b>{esc(active['name'])}</b> ကဒ်ကို ကောက်ယူသွားပါပြီ\n{claimed_box}",
    )


# --- Harem / Collection ---
@bot.message_handler(commands=["harem", "collection", "mycards"])
def handle_harem(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
    u_data = inv.get(uid, {"name": uname, "fav_id": None, "cards": []})
    cards = u_data.get("cards", [])

    if not cards:
        bot.reply_to(message, "<pre>Your card collection is empty.</pre>")
        return

    grouped = {}
    for c in cards:
        cid = c.get("card_id")
        if cid not in grouped:
            grouped[cid] = {
                "card_id": cid,
                "name": c.get("name", "Card"),
                "rarity": c.get("rarity", "Common"),
                "count": 0,
            }
        grouped[cid]["count"] += 1

    fav_id = u_data.get("fav_id")
    rows = []
    for cid, item in list(grouped.items())[:25]:
        tag = " [FAV]" if cid == fav_id else ""
        rows.append((f"#{cid}{tag}", f"{item['name'][:14]} x{item['count']}"))

    header = f"<b>{esc(uname)}</b> // TOTAL: <b>{len(cards)}</b>\n"
    bot.reply_to(message, header + render_box("HAREM", rows))


@bot.message_handler(commands=["fav"])
def handle_fav(message):
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<pre>Usage: /fav &lt;card_id&gt;</pre>")
        return

    target_cid = int(parts[1].strip())
    uid = str(message.from_user.id)

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        u_data = inv.get(uid)
        if not u_data:
            bot.reply_to(message, "<pre>You have no cards yet.</pre>")
            return
        owned_ids = [c.get("card_id") for c in u_data.get("cards", [])]
        if target_cid not in owned_ids:
            bot.reply_to(message, f"<pre>Card #{target_cid} not in your harem.</pre>")
            return
        u_data["fav_id"] = target_cid
        inv[uid] = u_data
        write_json(INVENTORY_FILE, inv)

    bot.reply_to(message, f"<pre>Favorite set to Card #{target_cid}</pre>")


@bot.message_handler(commands=["gift"])
def handle_gift(message):
    parts = (message.text or "").split()
    if len(parts) < 3 or not parts[1].strip().isdigit() or not parts[2].strip().isdigit():
        bot.reply_to(message, "<pre>Usage: /gift &lt;user_id&gt; &lt;card_id&gt;</pre>")
        return

    sender_id = str(message.from_user.id)
    receiver_id = parts[1].strip()
    card_id = int(parts[2].strip())

    if sender_id == receiver_id:
        bot.reply_to(message, "<pre>Cannot gift to yourself.</pre>")
        return

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        s_data = inv.get(sender_id)
        if not s_data:
            bot.reply_to(message, "<pre>You have no cards to gift.</pre>")
            return

        s_cards = s_data.get("cards", [])
        idx = next((i for i, c in enumerate(s_cards) if c.get("card_id") == card_id), None)
        if idx is None:
            bot.reply_to(message, f"<pre>Card #{card_id} not found in your harem.</pre>")
            return

        gifted_card = s_cards.pop(idx)
        if s_data.get("fav_id") == card_id:
            s_data["fav_id"] = s_cards[0]["card_id"] if s_cards else None
        s_data["cards"] = s_cards
        inv[sender_id] = s_data

        r_data = inv.get(receiver_id, {"name": receiver_id, "fav_id": None, "cards": []})
        r_data.setdefault("cards", []).append(gifted_card)
        if not r_data.get("fav_id"):
            r_data["fav_id"] = gifted_card["card_id"]
        inv[receiver_id] = r_data
        write_json(INVENTORY_FILE, inv)

    bot.reply_to(
        message,
        render_box(
            "CARD GIFTED",
            [
                ("To ID", receiver_id),
                ("Card", f"#{card_id} {gifted_card.get('name', '')[:14]}"),
            ],
        ),
    )


@bot.message_handler(commands=["top"])
def handle_top(message):
    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})

    ranking = []
    for uid, data in inv.items():
        cnt = len(data.get("cards", []))
        if cnt > 0:
            ranking.append((data.get("name", uid), cnt))

    ranking.sort(key=lambda x: x[1], reverse=True)
    if not ranking:
        bot.reply_to(message, "<pre>No card collectors yet.</pre>")
        return

    rows = [(f"#{i + 1}", f"{name[:14]} ({cnt})") for i, (name, cnt) in enumerate(ranking[:10])]
    bot.reply_to(message, render_box("TOP COLLECTORS", rows))


# --- Group Message Counter for Auto Drop ---
@bot.message_handler(
    func=lambda m: bool(
        m.chat
        and m.chat.type in ("group", "supergroup")
        and m.from_user
        and not m.from_user.is_bot
        and not (m.text or "").startswith("/")
    ),
    content_types=["text", "photo", "sticker", "animation", "voice", "video"],
)
def handle_group_activity(message):
    should_drop = False
    gkey = str(message.chat.id)

    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        if not cards:
            return
        gstate = read_json(GROUP_STATE_FILE, {})
        entry = gstate.get(gkey, {"msg_count": 0, "active_drop": None})
        active = entry.get("active_drop")

        if not active or active.get("claimed"):
            entry["msg_count"] = int(entry.get("msg_count", 0)) + 1
            if entry["msg_count"] >= DROP_EVERY_MESSAGES:
                should_drop = True
        gstate[gkey] = entry
        write_json(GROUP_STATE_FILE, gstate)

    if should_drop:
        send_card_drop(message.chat.id)


# --- Resilient Polling Loop ---
def start_polling_resilient():
    while True:
        try:
            bot.infinity_polling(
                skip_pending=True,
                timeout=30,
                long_polling_timeout=25,
                allowed_updates=["message", "callback_query", "channel_post", "edited_channel_post"],
            )
        except Exception as exc:
            print(f"[Polling Error] {exc} - retrying in 5s...")
            time.sleep(5)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print(f"Starting {BOT_NAME}...")
    start_polling_resilient()
