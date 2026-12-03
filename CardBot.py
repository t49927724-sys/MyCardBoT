import html
import json
import os
import random
import re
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

# Optional Telegram custom emoji IDs (leave blank to use clean default emojis)
CUSTOM_EMOJIS = {
    "drop": "",
    "claim": "",
    "harem": "",
    "fav": "",
    "gift": "",
    "top": "",
    "star": "",
    "vlt": "",
}

DEFAULT_EMOJIS = {
    "drop": "🃏",
    "claim": "🎉",
    "harem": "🎒",
    "fav": "⭐",
    "gift": "🤝",
    "top": "🏆",
    "star": "⭐",
    "vlt": "💠",
}

AUTO_CHARACTER_POOL = [
    ("Hinata x Raiden", "EXCLUSIVE LIMITED", "ETERNAL"),
    ("Aethelred the Valiant", "Kingdom of Valor", "GOLDENMOON"),
    ("Kamen Rider Black", "Kamen Rider", "GOLDENMOON"),
    ("Levi Ackerman", "Attack on Titan", "DIVINE"),
    ("Gojo Satoru", "Jujutsu Kaisen", "CROSSVERSE"),
    ("Makima", "Chainsaw Man", "DIVINE"),
    ("Saber Altria", "Fate Series", "GOLDENMOON"),
    ("Yoruichi Shihoin", "Bleach", "INCREDIBLE"),
    ("Sung Jin-Woo", "Solo Leveling", "ULTRA"),
    ("Rem", "Re:ZERO", "RARE"),
    ("Zero Two", "Darling in the Franxx", "GOLDENMOON"),
    ("Mikasa Ackerman", "Attack on Titan", "RARE"),
    ("Aizen Sosuke", "Bleach", "SUPREME"),
    ("Kagura", "Anime Collection", "INCREDIBLE"),
    ("Ling", "Anime Collection", "RARE"),
    ("Kurumi Tokisaki", "Date A Live", "GOLDENMOON"),
    ("Esdeath", "Akame ga Kill", "DIVINE"),
    ("Albedo", "Overlord", "GOLDENMOON"),
    ("Chrollo Lucilfer", "Hunter x Hunter", "INCREDIBLE"),
    ("Killua Zoldyck", "Hunter x Hunter", "RARE"),
]

RARITY_ORDER = [
    "ETERNAL",
    "ULTRA",
    "SUPREME",
    "CROSSVERSE",
    "DIVINE",
    "INCREDIBLE",
    "GOLDENMOON",
    "RARE",
    "UNCOMMON",
    "COMMON",
]

RARITY_WEIGHTS = {
    "common": 45,
    "uncommon": 25,
    "rare": 15,
    "goldenmoon": 7,
    "incredible": 4,
    "divine": 2,
    "crossverse": 1,
    "supreme": 1,
    "ultra": 1,
    "eternal": 1,
}

RARITY_POINTS = {
    "common": 10,
    "uncommon": 20,
    "rare": 50,
    "goldenmoon": 100,
    "incredible": 200,
    "divine": 400,
    "crossverse": 700,
    "supreme": 1200,
    "ultra": 2000,
    "eternal": 3000,
}

RARITY_SHOP_PRICE = {
    "common": 10,
    "uncommon": 20,
    "rare": 200,
    "goldenmoon": 350,
    "incredible": 700,
    "divine": 2000,
    "crossverse": 3300,
}

CARDS_FILE = "cards_db.json"
INVENTORY_FILE = "inventory_db.json"
GROUP_STATE_FILE = "group_state.json"
ECONOMY_FILE = "economy_db.json"
STATE_LOCK = threading.Lock()

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)


# --- Keep-Alive Web Server ---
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


def icon(key: str) -> str:
    fallback = DEFAULT_EMOJIS.get(key, "✨")
    eid = str(CUSTOM_EMOJIS.get(key, "")).strip()
    if eid.isdigit():
        return f'<tg-emoji emoji-id="{eid}">{esc(fallback)}</tg-emoji>'
    return esc(fallback)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def user_label(user) -> str:
    if not user:
        return "Unknown"
    if user.username:
        return f"@{user.username}"
    name = " ".join(p for p in [user.first_name, user.last_name] if p)
    return name or str(user.id)


# --- Boxed Format for Private Chat ---
def render_box(title: str, rows: list[tuple[str, str]], width: int = 36) -> str:
    line = "-" * width
    safe_title = esc(str(title)[: width - 2])
    body_lines = [f"{esc(str(k)[:13]):<13} : {esc(str(v)[: width - 17])}" for k, v in rows]
    body = "\n".join(body_lines)
    return f"<pre>+{line}+\n| {safe_title:<{width - 2}} |\n+{line}+\n{body}\n+{line}+</pre>"


def render_guide(title: str, lines: list[str], width: int = 42) -> str:
    line = "-" * width
    safe_title = esc(str(title)[: width - 2])
    formatted = "\n".join(f" {esc(str(ln)[: width - 2])}" for ln in lines)
    return f"<pre>+{line}+\n| {safe_title:<{width - 2}} |\n+{line}+\n{formatted}\n+{line}+</pre>"


# --- Clean Unboxed Format for Group Chat ---
def render_group_lines(header: str, rows: list[tuple[str, str]]) -> str:
    formatted_rows = "\n".join(f"<b>{esc(k)}:</b> <code>{esc(v)}</code>" for k, v in rows)
    return f"<b>{esc(header)}</b>\n{formatted_rows}"


def normalize_ascii_text(text: str) -> str:
    out = []
    for ch in (text or ""):
        code = ord(ch)
        # Mathematical bold/italic/sans-serif Latin uppercase A-Z
        if 0x1D400 <= code <= 0x1D419:
            out.append(chr(ord("A") + (code - 0x1D400)))
        elif 0x1D434 <= code <= 0x1D44D:
            out.append(chr(ord("A") + (code - 0x1D434)))
        elif 0x1D468 <= code <= 0x1D481:
            out.append(chr(ord("A") + (code - 0x1D468)))
        elif 0x1D49C <= code <= 0x1D4B5:
            out.append(chr(ord("A") + (code - 0x1D49C)))
        elif 0x1D504 <= code <= 0x1D51D:
            out.append(chr(ord("A") + (code - 0x1D504)))
        elif 0x1D538 <= code <= 0x1D551:
            out.append(chr(ord("A") + (code - 0x1D538)))
        elif 0x1D56C <= code <= 0x1D585:
            out.append(chr(ord("A") + (code - 0x1D56C)))
        elif 0x1D5A0 <= code <= 0x1D5B9:
            out.append(chr(ord("A") + (code - 0x1D5A0)))
        elif 0x1D5D4 <= code <= 0x1D5ED:
            out.append(chr(ord("A") + (code - 0x1D5D4)))
        elif 0x1D608 <= code <= 0x1D621:
            out.append(chr(ord("A") + (code - 0x1D608)))
        elif 0x1D63C <= code <= 0x1D655:
            out.append(chr(ord("A") + (code - 0x1D63C)))
        elif 0x1D670 <= code <= 0x1D689:
            out.append(chr(ord("A") + (code - 0x1D670)))
        # Lowercase styled Latin a-z
        elif 0x1D41A <= code <= 0x1D433:
            out.append(chr(ord("a") + (code - 0x1D41A)))
        elif 0x1D44E <= code <= 0x1D467:
            out.append(chr(ord("a") + (code - 0x1D44E)))
        elif 0x1D482 <= code <= 0x1D49B:
            out.append(chr(ord("a") + (code - 0x1D482)))
        elif 0x1D5BA <= code <= 0x1D5D3:
            out.append(chr(ord("a") + (code - 0x1D5BA)))
        elif 0x1D5EE <= code <= 0x1D607:
            out.append(chr(ord("a") + (code - 0x1D5EE)))
        elif 0x1D622 <= code <= 0x1D63B:
            out.append(chr(ord("a") + (code - 0x1D622)))
        elif 0x1D656 <= code <= 0x1D66F:
            out.append(chr(ord("a") + (code - 0x1D656)))
        elif 0x1D68A <= code <= 0x1D6A3:
            out.append(chr(ord("a") + (code - 0x1D68A)))
        else:
            out.append(ch)
    return "".join(out)


def detect_rarity(text: str, default_rarity: str = "COMMON") -> str:
    up = normalize_ascii_text(text or "").upper()
    for key in RARITY_ORDER:
        if re.search(rf"\b{re.escape(key)}\b", up) or key in up:
            return key
    if "LEGENDARY" in up:
        return "ULTRA"
    if "EPIC" in up:
        return "GOLDENMOON"
    return default_rarity


def clean_field_value(raw: str) -> str:
    val = normalize_ascii_text(raw or "")
    val = re.sub(
        r"^[^\w\s]*\s*(name|character|title|category|series|anime|show|rarity|tier|id|code|vlt|limit|owner|date)\s*[:·\-]\s*",
        "",
        val,
        flags=re.I,
    )
    return val.strip(" \t\r\n|•·-")


def pick_auto_character_meta(existing_cards: list[dict], fallback_id: int):
    used_names = {str(c.get("name", "")).strip().lower() for c in existing_cards}
    for char_name, cat_name, rar_name in AUTO_CHARACTER_POOL:
        if char_name.lower() not in used_names:
            return char_name, cat_name, rar_name
    idx = (fallback_id - 1) % len(AUTO_CHARACTER_POOL)
    base_name, cat_name, rar_name = AUTO_CHARACTER_POOL[idx]
    cycle = (fallback_id - 1) // len(AUTO_CHARACTER_POOL) + 1
    final_name = base_name if cycle == 1 else f"{base_name} #{cycle}"
    return final_name, cat_name, rar_name


def parse_card_caption(caption: str, fallback_id: int = 1, existing_cards: list[dict] | None = None):
    raw_text = (caption or "").strip()
    auto_name, auto_series, auto_rarity = pick_auto_character_meta(existing_cards or [], fallback_id)

    if not raw_text:
        return {
            "name": auto_name,
            "series": auto_series,
            "rarity": auto_rarity,
            "code": f"CD{fallback_id:03d}",
            "vlt_price": "",
            "limit_qty": "",
            "owner": "",
            "raw_caption": f"Auto Name: {auto_name} | {auto_series} | {auto_rarity}",
        }

    rarity = detect_rarity(raw_text, default_rarity=auto_rarity)
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    name = ""
    series = ""
    code = ""
    vlt_price = ""
    limit_qty = ""
    owner = ""

    for ln in lines:
        norm_ln = normalize_ascii_text(ln)
        low = norm_ln.lower()
        if not name and re.search(r"\b(name|character|title)\s*[:·\-]", low):
            name = clean_field_value(norm_ln)
        elif not series and re.search(r"\b(category|series|anime|show)\s*[:·\-]", low):
            series = clean_field_value(norm_ln)
        elif not code and re.search(r"\b(id|code)\s*[:·\-]", low):
            code = clean_field_value(norm_ln)
        elif not vlt_price and re.search(r"\bvlt\s*[:·\-]", low):
            vlt_price = clean_field_value(norm_ln)
        elif not limit_qty and re.search(r"\blimit\s*[:·\-]", low):
            limit_qty = clean_field_value(norm_ln)
        elif not owner and re.search(r"\bowner\s*[:·\-]", low):
            owner = clean_field_value(norm_ln)

    if not name:
        for ln in lines:
            norm_ln = normalize_ascii_text(ln)
            if "new character" in norm_ln.lower():
                continue
            first_part = re.split(r"[|\n]", norm_ln, maxsplit=1)[0]
            candidate = clean_field_value(first_part)
            if candidate and candidate.upper() not in RARITY_ORDER:
                name = candidate
                break
        if not name:
            name = auto_name

    if not series:
        for ln in lines:
            norm_ln = normalize_ascii_text(ln)
            if "new character" in norm_ln.lower():
                continue
            cleaned = clean_field_value(norm_ln)
            if (
                cleaned
                and cleaned.lower() != name.lower()
                and cleaned.lower() != code.lower()
                and cleaned.lower() != vlt_price.lower()
                and cleaned.lower() != limit_qty.lower()
                and not re.search(r"\b(rarity|id|code|vlt|limit|owner|date)\s*[:·\-]", norm_ln.lower())
            ):
                series = cleaned
                break
        if not series and "|" in raw_text:
            parts = [clean_field_value(p) for p in raw_text.split("|") if clean_field_value(p)]
            if len(parts) >= 2:
                series = parts[1]

    return {
        "name": name[:80],
        "series": (series or auto_series)[:80],
        "rarity": rarity,
        "code": (code or f"CD{fallback_id:03d}")[:30],
        "vlt_price": vlt_price[:30],
        "limit_qty": limit_qty[:30],
        "owner": owner[:50],
        "raw_caption": raw_text[:600],
    }


def upsert_card_from_channel_post(post):
    if not post or not post.photo:
        return None
    if CARD_CHANNEL_ID != 0 and post.chat.id != CARD_CHANNEL_ID:
        return None

    photo_file_id = post.photo[-1].file_id
    msg_id = post.message_id
    chat_id = post.chat.id
    caption_text = post.caption or ""

    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        for c in cards:
            if c.get("channel_id") == chat_id and c.get("message_id") == msg_id:
                parsed = parse_card_caption(caption_text, fallback_id=int(c.get("id", 1)), existing_cards=cards)
                c["name"] = parsed["name"]
                c["series"] = parsed["series"]
                c["rarity"] = parsed["rarity"]
                c["code"] = parsed["code"]
                c["vlt_price"] = parsed["vlt_price"]
                c["limit_qty"] = parsed["limit_qty"]
                c["owner"] = parsed["owner"]
                c["raw_caption"] = parsed["raw_caption"]
                c["file_id"] = photo_file_id
                write_json(CARDS_FILE, cards)
                return c

        next_id = max([int(c.get("id", 0)) for c in cards], default=0) + 1
        parsed = parse_card_caption(caption_text, fallback_id=next_id, existing_cards=cards)
        new_card = {
            "id": next_id,
            "channel_id": chat_id,
            "message_id": msg_id,
            "file_id": photo_file_id,
            "name": parsed["name"],
            "series": parsed["series"],
            "rarity": parsed["rarity"],
            "code": parsed["code"],
            "vlt_price": parsed["vlt_price"],
            "limit_qty": parsed["limit_qty"],
            "owner": parsed["owner"],
            "raw_caption": parsed["raw_caption"],
        }
        cards.append(new_card)
        write_json(CARDS_FILE, cards)
        return new_card


def get_or_init_econ(econ_db: dict, uid: str, label: str = "") -> dict:
    entry = econ_db.get(uid)
    if not entry:
        entry = {
            "name": label or uid,
            "stars": 5000,
            "vlt": 0,
            "last_daily": 0,
            "streak": 0,
            "last_hunt": 0,
            "hunt_streak": 0,
            "spouse": None,
            "married_at": 0,
            "ref_by": None,
            "gifted_count": 0,
            "received_count": 0,
        }
        econ_db[uid] = entry
    elif label and not label.isdigit():
        entry["name"] = label
    return entry


def calc_collector_points(user_cards: list[dict]) -> int:
    total = 0
    for c in user_cards:
        r = str(c.get("rarity", "COMMON")).strip().lower()
        total += RARITY_POINTS.get(r, 10)
    return total


def pick_weighted_card(cards: list[dict]):
    if not cards:
        return None
    weights = []
    for c in cards:
        r_key = str(c.get("rarity", "COMMON")).strip().lower()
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
            "code": chosen.get("code", ""),
            "vlt_price": chosen.get("vlt_price", ""),
            "limit_qty": chosen.get("limit_qty", ""),
            "owner": chosen.get("owner", ""),
            "raw_caption": chosen.get("raw_caption", ""),
            "file_id": chosen["file_id"],
            "channel_id": chosen["channel_id"],
            "message_id": chosen["message_id"],
            "claimed": False,
        }
        gstate[gkey] = entry
        write_json(GROUP_STATE_FILE, gstate)

    id_disp = f"#{chosen['id']} · {chosen['code']}" if chosen.get("code") else f"#{chosen['id']}"
    rows = [
        ("ID", id_disp),
        ("Rarity", chosen["rarity"]),
        ("Category", chosen["series"]),
    ]
    if chosen.get("vlt_price"):
        rows.append(("VLT", chosen["vlt_price"]))
    if chosen.get("limit_qty"):
        rows.append(("Limit", chosen["limit_qty"]))
    if chosen.get("owner"):
        rows.append(("Owner", chosen["owner"]))
    rows.append(("Reveal", "/w or /who"))
    rows.append(("Catch", "/coll <character name>"))

    drop_caption = render_group_lines(f"{icon('drop')} {BOT_NAME} · CARD SPAWNED", rows)
    try:
        bot.send_photo(chat_id, chosen["file_id"], caption=drop_caption)
    except Exception:
        try:
            bot.copy_message(chat_id, chosen["channel_id"], chosen["message_id"], caption=drop_caption)
        except Exception as exc:
            print(f"[Drop Error] {exc}")


# --- Guided Tour Pages (1/7 - 7/7 + Terminal) ---
def build_tour_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=3)
    kb.add(
        InlineKeyboardButton("📖 1/7 Welcome", callback_data="tour_1"),
        InlineKeyboardButton("🌱 2/7 Catching", callback_data="tour_2"),
        InlineKeyboardButton("🎒 3/7 Vault", callback_data="tour_3"),
    )
    kb.add(
        InlineKeyboardButton("💰 4/7 Economy", callback_data="tour_4"),
        InlineKeyboardButton("🎰 5/7 Casino", callback_data="tour_5"),
        InlineKeyboardButton("💍 6/7 Social", callback_data="tour_6"),
    )
    kb.add(
        InlineKeyboardButton("🛡 7/7 Tips", callback_data="tour_7"),
        InlineKeyboardButton("⚙️ Terminal", callback_data="tour_term"),
    )
    return kb


def render_tour_page(page_key: str, is_private: bool) -> str:
    if page_key == "tour_2":
        lines = [
            "CATCHING · PAGE 2/7 (ကဒ်ဖမ်းနည်း)",
            "Group စကားပြောနေစဉ် ကဒ်ကျလာမယ်။",
            "/w (သို့ /waifu, /who) နဲ့ ကဒ်ကြည့်ပါ။",
            "/coll <name> (/claim) နဲ့ အရင်ဖမ်းပါ။",
            "Rarity: ETERNAL > ULTRA > SUPREME",
            "> CROSSVERSE > DIVINE > INCREDIBLE",
            "> GOLDENMOON > RARE > UNCOMMON > COMMON",
        ]
        return render_guide("🌱 CATCHING (2/7)", lines) if is_private else render_group_lines(
            "🌱 CATCHING (2/7)",
            [
                ("Reveal", "/w · /waifu · /who"),
                ("Catch", "/coll <name> · /claim <name>"),
                ("Rarity", "ETERNAL -> COMMON"),
            ],
        )

    if page_key == "tour_3":
        lines = [
            "COLLECTION · PAGE 3/7 (ကဒ်စာရင်း)",
            "/harem - ကိုယ်ဖမ်းမိထားတဲ့ ကဒ်များ",
            "/fav <ID> - အကြိုက်ဆုံးကဒ် ထိပ်တင်ရန်",
            "/check <ID> - ကဒ်အသေးစိတ်ကြည့်ရန်",
            "/profile - ကိုယ့် stat နဲ့ point ကြည့်ရန်",
            "/top · /gtop - Group / Global စာရင်း",
            "/show - Rarity အလိုက် ကဒ်စာရင်းကြည့်",
        ]
        return render_guide("🎒 COLLECTION (3/7)", lines) if is_private else render_group_lines(
            "🎒 COLLECTION (3/7)",
            [
                ("Vault", "/harem · /fav <id> · /check <id>"),
                ("Stats", "/profile · /top · /gtop"),
                ("Browse", "/show"),
            ],
        )

    if page_key == "tour_4":
        lines = [
            "ECONOMY · PAGE 4/7 (Star & VLT)",
            "Star (*) - /daily, /hunt, Casino မှရ",
            "VLT (VLT) - Market တွင် သုံးရန်",
            "/balance - ကိုယ့် Star နဲ့ VLT လက်ကျန်",
            "/daily - နေ့စဉ် bonus (streak ပါ)",
            "/hunt · /hunters - 3,000-9,000* စွန့်စား",
            "/gift <uid> <id> (သို့ reply /gift <id>)",
            "/trade <my_id> <their_id> (reply ဖြင့်)",
            "/market · /buy <id> · /sell <id>",
            "/buyvlt · /sellvlt · /referral",
        ]
        return render_guide("💰 ECONOMY (4/7)", lines) if is_private else render_group_lines(
            "💰 ECONOMY (4/7)",
            [
                ("Wallet", "/balance · /daily · /hunt"),
                ("Swap/Gift", "/gift · /trade · /buyvlt · /sellvlt"),
                ("Market", "/market · /buy <id> · /sell <id>"),
            ],
        )

    if page_key == "tour_5":
        lines = [
            "CASINO · PAGE 5/7 (ကာစီနိုဂိမ်းများ)",
            "/slot <amt> · /basketball <amt>",
            "/dice <amt> · /dart <amt> · /rps <amt>",
            "/football <amt> · /bowling <amt>",
            "/mines <amt> · /wheel <amt> · /crash <amt>",
            "/cardgame <amt> - Group PVP (2-10)",
            "/cardbet <myID> <theirID> - Reply PVP",
            "/box - Mystery Box (500*)",
            "10 ကြိမ်ကစားပြီးတိုင်း 10 မိနစ်နားရမည်။",
        ]
        return render_guide("🎰 CASINO (5/7)", lines) if is_private else render_group_lines(
            "🎰 CASINO (5/7)",
            [
                ("Dice/Arcade", "/slot · /dice · /rps · /dart"),
                ("Risk/PVP", "/mines · /wheel · /crash · /cardgame"),
                ("Box", "/box (500 Star)"),
            ],
        )

    if page_key == "tour_6":
        lines = [
            "SOCIAL & FUN · PAGE 6/7 (လူမှုရေး)",
            "/propose - Reply ပေးပြီး လက်ထပ်ခွင့်တောင်း",
            "/divorce · /marriage · /topcouples",
            "/referral - Invite link ဖြင့် Star ရယူ",
            "/topgift · /richest - ချမ်းသာသူစာရင်း",
            "/id - User ID နှင့် Chat ID ကြည့်ရန်",
        ]
        return render_guide("💍 SOCIAL & FUN (6/7)", lines) if is_private else render_group_lines(
            "💍 SOCIAL & FUN (6/7)",
            [
                ("Marriage", "/propose · /marriage · /divorce"),
                ("Ranks", "/topcouples · /topgift · /richest"),
                ("Invite", "/referral · /id"),
            ],
        )

    if page_key == "tour_7":
        lines = [
            "GROUP TIPS · PAGE 7/7 (Group လမ်းညွှန်)",
            "Bot ကို Group နှင့် Channel တွင် Admin ပေးပါ။",
            "စကားပြောသွက်လက်လေ ကဒ်ကျမြန်လေ။",
            "Spam မလုပ်ပါနှင့် (mute ခံရနိုင်သည်)။",
            "ပုံချည်းတင်လည်း နာမည်/အဆင့် အလိုအလျောက်တပ်မယ်။",
        ]
        return render_guide("🛡 GROUP TIPS (7/7)", lines) if is_private else render_group_lines(
            "🛡 GROUP TIPS (7/7)",
            [
                ("Admin", "Give admin in Group & Channel"),
                ("Chat", "Active chat speeds up card drops"),
                ("Channel", "Auto-assigns name & tier if photo-only"),
            ],
        )

    if page_key == "tour_term":
        lines = [
            "COMMAND TERMINAL (Dot . လည်းသုံးနိုင်)",
            "Collect: /w /coll /harem /fav /check /show /top /gtop",
            "Economy: /balance /daily /hunt /gift /trade /market /buy /sell /buyvlt /sellvlt",
            "Casino: /slot /dice /rps /mines /wheel /crash /cardgame /cardbet /box",
            "Social: /referral /propose /divorce /marriage /topcouples /id",
        ]
        return render_guide("⚙️ TERMINAL", lines) if is_private else render_group_lines(
            "⚙️ COMMAND TERMINAL",
            [
                ("Collect", "/w · /coll · /harem · /fav · /check · /top"),
                ("Economy", "/balance · /daily · /hunt · /gift · /trade · /market"),
                ("Casino", "/slot · /dice · /rps · /mines · /wheel · /crash · /box"),
            ],
        )

    welcome_lines = [
        f"{BOT_NAME} - Collect · Trade · Play",
        "Group ထဲ စာရိုက်ရင်း ကဒ်များ ဖမ်းယူပါ။",
        "Star နဲ့ VLT ရှာပြီး Market / Casino သုံးပါ။",
        "1. Group ထဲ စကားပြောပါ (ကဒ်ကျမည်)",
        "2. /w နဲ့ ကဒ်ကြည့်ပြီး /coll <name> ဖမ်းပါ",
        "3. /harem နဲ့ ကိုယ်ရထားကဒ်များ ကြည့်ပါ",
        "အောက်ခလုပ်များ နှိပ်ပြီး 1/7 - 7/7 ကြည့်ပါ။",
    ]
    return render_guide("📖 WELCOME (1/7)", welcome_lines) if is_private else render_group_lines(
        f"👑 {BOT_NAME} · COLLECT · TRADE · PLAY",
        [
            ("1. Reveal", "/w or /who"),
            ("2. Catch", "/coll <character name>"),
            ("3. Vault", "/harem · /fav <id> · /check <id>"),
            ("4. Economy", "/balance · /daily · /hunt · /market"),
            ("5. Casino", "/slot · /dice · /rps · /mines · /box"),
        ],
    )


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


# --- Start & Help ---
@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    is_private = message.chat.type == "private"
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip().startswith("ref_"):
        ref_uid = parts[1].strip()[4:]
        if ref_uid != uid and ref_uid.isdigit():
            with STATE_LOCK:
                econ_db = read_json(ECONOMY_FILE, {})
                u_ec = get_or_init_econ(econ_db, uid, uname)
                if not u_ec.get("ref_by"):
                    u_ec["ref_by"] = ref_uid
                    u_ec["stars"] = int(u_ec.get("stars", 0)) + 2
                    r_ec = get_or_init_econ(econ_db, ref_uid)
                    r_ec["stars"] = int(r_ec.get("stars", 0)) + 4
                    write_json(ECONOMY_FILE, econ_db)

    body = render_tour_page("tour_1", is_private)
    if is_private:
        bot.reply_to(message, f"<b>👑 {esc(BOT_NAME)}</b>\n{body}", reply_markup=build_tour_keyboard())
    else:
        bot.reply_to(message, body, reply_markup=build_tour_keyboard())


@bot.callback_query_handler(func=lambda call: call.data.startswith("tour_"))
def handle_tour_callbacks(call):
    bot.answer_callback_query(call.id)
    is_private = call.message.chat.type == "private"
    msg = render_tour_page(call.data, is_private)
    bot.send_message(call.message.chat.id, msg, reply_markup=build_tour_keyboard())


# --- Reveal / Who ---
@bot.message_handler(commands=["w", "waifu", "who", "morgan"])
def handle_who(message):
    if message.chat.type == "private":
        bot.reply_to(message, render_box("🔍 SPAWN INFO", [("Note", "Use inside a group chat.")]))
        return

    gkey = str(message.chat.id)
    with STATE_LOCK:
        gstate = read_json(GROUP_STATE_FILE, {})
        active = gstate.get(gkey, {}).get("active_drop")

    if not active or active.get("claimed"):
        bot.reply_to(message, "<code>🔍 No active character spawned right now.</code>")
        return

    id_disp = f"#{active['card_id']} · {active['code']}" if active.get("code") else f"#{active['card_id']}"
    rows = [
        ("ID", id_disp),
        ("Rarity", active["rarity"]),
        ("Category", active["series"]),
    ]
    if active.get("vlt_price"):
        rows.append(("VLT", active["vlt_price"]))
    if active.get("limit_qty"):
        rows.append(("Limit", active["limit_qty"]))
    if active.get("owner"):
        rows.append(("Owner", active["owner"]))
    rows.append(("Catch", "/coll <character name>"))

    bot.reply_to(message, render_group_lines("🔍 ACTIVE CHARACTER", rows))


# --- Catch / Claim ---
@bot.message_handler(commands=["coll", "claim", "obtain"])
def handle_claim(message):
    if message.chat.type == "private":
        bot.reply_to(message, render_box("🎯 CLAIM INFO", [("Note", "Catch works in groups.")]))
        return

    parts = (message.text or "").split(maxsplit=1)
    guess = parts[1].strip().lower() if len(parts) >= 2 else ""
    if not guess:
        bot.reply_to(message, "<code>🎯 Usage: /coll &lt;character name&gt;</code>")
        return

    uid = message.from_user.id
    uname = user_label(message.from_user)
    gkey = str(message.chat.id)

    with STATE_LOCK:
        gstate = read_json(GROUP_STATE_FILE, {})
        entry = gstate.get(gkey, {"msg_count": 0, "active_drop": None})
        active = entry.get("active_drop")

        if not active or active.get("claimed"):
            bot.reply_to(message, "<code>🃏 No active card to catch right now.</code>")
            return

        card_name = str(active.get("name", "")).strip()
        card_name_low = card_name.lower()
        raw_cap_low = normalize_ascii_text(active.get("raw_caption", "")).lower()

        is_match = (
            guess == card_name_low
            or (len(guess) >= 2 and guess in card_name_low)
            or (len(guess) >= 3 and guess in raw_cap_low)
        )
        if not is_match:
            bot.reply_to(message, "<code>❌ Wrong character name. Try again.</code>")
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
                "code": active.get("code", ""),
                "vlt_price": active.get("vlt_price", ""),
                "limit_qty": active.get("limit_qty", ""),
                "owner": active.get("owner", ""),
                "raw_caption": active.get("raw_caption", ""),
                "file_id": active["file_id"],
            }
        )
        if not u_data.get("fav_id"):
            u_data["fav_id"] = active["card_id"]
        inv[ukey] = u_data
        write_json(INVENTORY_FILE, inv)

        total_caught = len(u_data["cards"])

    id_disp = f"#{active['card_id']} · {active['code']}" if active.get("code") else f"#{active['card_id']}"
    rows = [
        ("Collector", uname),
        ("Character", active["name"]),
        ("Rarity", active["rarity"]),
        ("Category", active["series"]),
        ("ID", id_disp),
        ("Vault Total", f"{total_caught} cards"),
    ]
    if active.get("vlt_price"):
        rows.append(("VLT", active["vlt_price"]))
    if active.get("limit_qty"):
        rows.append(("Limit", active["limit_qty"]))
    if active.get("owner"):
        rows.append(("Owner", active["owner"]))

    bot.reply_to(message, render_group_lines(f"{icon('claim')} CHARACTER CAUGHT", rows))


# --- Card Inspect ---
@bot.message_handler(commands=["check", "cinfo", "sm"])
def handle_card_info(message):
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<code>🔎 Usage: /check &lt;card_id&gt;</code>")
        return

    target_id = int(parts[1].strip())
    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        inv = read_json(INVENTORY_FILE, {})

    card = next((c for c in cards if int(c.get("id", 0)) == target_id), None)
    if not card:
        bot.reply_to(message, f"<code>🔎 Card #{target_id} not found.</code>")
        return

    owned_count = 0
    for udata in inv.values():
        owned_count += sum(1 for c in udata.get("cards", []) if int(c.get("card_id", 0)) == target_id)

    id_disp = f"#{card['id']} · {card['code']}" if card.get("code") else f"#{card['id']}"
    rows = [
        ("ID", id_disp),
        ("Character", card.get("name", "Unknown")),
        ("Rarity", card.get("rarity", "COMMON")),
        ("Category", card.get("series", "Unknown")),
        ("Collectors", str(owned_count)),
    ]
    if card.get("vlt_price"):
        rows.append(("VLT", card["vlt_price"]))
    if card.get("limit_qty"):
        rows.append(("Limit", card["limit_qty"]))
    if card.get("owner"):
        rows.append(("Owner", card["owner"]))

    msg = render_box("🔎 CARD DETAIL", rows) if message.chat.type == "private" else render_group_lines("🔎 CARD DETAIL", rows)

    if card.get("file_id"):
        try:
            bot.send_photo(message.chat.id, card["file_id"], caption=msg, reply_to_message_id=message.message_id)
            return
        except Exception:
            pass
    bot.reply_to(message, msg)


# --- Harem / Fav / Profile ---
@bot.message_handler(commands=["harem", "collection", "mycards", "dupes"])
def handle_harem(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
    u_data = inv.get(uid, {"name": uname, "fav_id": None, "cards": []})
    cards = u_data.get("cards", [])

    if not cards:
        bot.reply_to(message, f"<code>{icon('harem')} Your vault is empty. Catch cards in groups!</code>")
        return

    grouped = {}
    for c in cards:
        cid = c.get("card_id")
        if cid not in grouped:
            grouped[cid] = {
                "card_id": cid,
                "name": c.get("name", "Card"),
                "rarity": c.get("rarity", "COMMON"),
                "count": 0,
            }
        grouped[cid]["count"] += 1

    fav_id = u_data.get("fav_id")
    rows = []
    for cid, item in list(grouped.items())[:25]:
        tag = f" {icon('fav')}" if cid == fav_id else ""
        rows.append((f"#{cid}{tag}", f"{item['name']} ({item['rarity']}) x{item['count']}"))

    header = f"<b>{icon('harem')} {esc(uname)}</b> // VAULT: <code>{len(cards)}</code>\n"
    if message.chat.type == "private":
        bot.reply_to(message, header + render_box("HAREM VAULT", rows))
    else:
        bot.reply_to(message, header + render_group_lines("HAREM VAULT", rows))


@bot.message_handler(commands=["fav"])
def handle_fav(message):
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, f"<code>{icon('fav')} Usage: /fav &lt;card_id&gt;</code>")
        return

    target_cid = int(parts[1].strip())
    uid = str(message.from_user.id)

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        u_data = inv.get(uid)
        if not u_data:
            bot.reply_to(message, f"<code>{icon('fav')} You have no cards yet.</code>")
            return
        owned_ids = [c.get("card_id") for c in u_data.get("cards", [])]
        if target_cid not in owned_ids:
            bot.reply_to(message, f"<code>{icon('fav')} Card #{target_cid} not in your vault.</code>")
            return
        u_data["fav_id"] = target_cid
        inv[uid] = u_data
        write_json(INVENTORY_FILE, inv)

    bot.reply_to(message, f"<code>{icon('fav')} Favorite card pinned: #{target_cid}</code>")


@bot.message_handler(commands=["profile", "points"])
def handle_profile(message):
    target_user = message.reply_to_message.from_user if (message.reply_to_message and message.reply_to_message.from_user) else message.from_user
    uid = str(target_user.id)
    uname = user_label(target_user)

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        econ_db = read_json(ECONOMY_FILE, {})
        u_cards = inv.get(uid, {}).get("cards", [])
        ec = get_or_init_econ(econ_db, uid, uname)
        write_json(ECONOMY_FILE, econ_db)

    pts = calc_collector_points(u_cards)
    rows = [
        ("Player", uname),
        ("Cards", str(len(u_cards))),
        ("Points", str(pts)),
        ("Star", f"{icon('star')} {ec.get('stars', 0)}"),
        ("VLT", f"{icon('vlt')} {ec.get('vlt', 0)}"),
    ]
    if message.chat.type == "private":
        bot.reply_to(message, render_box("📊 PROFILE", rows))
    else:
        bot.reply_to(message, render_group_lines("📊 PLAYER PROFILE", rows))


# --- Economy Commands ---
@bot.message_handler(commands=["balance", "stars"])
def handle_balance(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        write_json(ECONOMY_FILE, econ_db)

    rows = [
        ("Player", uname),
        ("Star", f"{ec.get('stars', 0)} {icon('star')}"),
        ("VLT", f"{ec.get('vlt', 0)} {icon('vlt')}"),
    ]
    if message.chat.type == "private":
        bot.reply_to(message, render_box("💳 WALLET", rows))
    else:
        bot.reply_to(message, render_group_lines("💳 WALLET BALANCE", rows))


@bot.message_handler(commands=["daily"])
def handle_daily(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    now = int(time.time())
    cooldown = 86400

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        last = int(ec.get("last_daily", 0))
        if now - last < cooldown:
            rem = cooldown - (now - last)
            hrs = rem // 3600
            mins = (rem % 3600) // 60
            bot.reply_to(message, f"<code>🎁 Daily claimed already. Try again in {hrs}h {mins}m.</code>")
            return

        streak = int(ec.get("streak", 0)) + 1
        star_reward = 2500 + min(streak * 250, 5000)
        vlt_reward = 10 + min(streak * 2, 30)
        ec["streak"] = streak
        ec["last_daily"] = now
        ec["stars"] = int(ec.get("stars", 0)) + star_reward
        ec["vlt"] = int(ec.get("vlt", 0)) + vlt_reward
        write_json(ECONOMY_FILE, econ_db)

    rows = [
        ("Streak", f"Day {streak}"),
        ("Star Bonus", f"+{star_reward} {icon('star')}"),
        ("VLT Bonus", f"+{vlt_reward} {icon('vlt')}"),
    ]
    if message.chat.type == "private":
        bot.reply_to(message, render_box("🎁 DAILY REWARD", rows))
    else:
        bot.reply_to(message, render_group_lines("🎁 DAILY CLAIMED", rows))


@bot.message_handler(commands=["hunt"])
def handle_hunt(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    cost = 3000

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        cur_stars = int(ec.get("stars", 0))
        if cur_stars < cost:
            bot.reply_to(message, f"<code>🏹 Need at least {cost} Star to hunt.</code>")
            return

        win = random.random() < 0.55
        if win:
            payout = random.randint(3000, 9000)
            ec["stars"] = cur_stars + payout
            ec["hunt_streak"] = int(ec.get("hunt_streak", 0)) + 1
            write_json(ECONOMY_FILE, econ_db)
            rows = [("Result", "SUCCESS"), ("Earned", f"+{payout} {icon('star')}"), ("Balance", f"{ec['stars']} {icon('star')}")]
        else:
            loss = random.randint(1000, 3000)
            ec["stars"] = max(0, cur_stars - loss)
            ec["hunt_streak"] = 0
            write_json(ECONOMY_FILE, econ_db)
            rows = [("Result", "MISSED"), ("Lost", f"-{loss} {icon('star')}"), ("Balance", f"{ec['stars']} {icon('star')}")]

    if message.chat.type == "private":
        bot.reply_to(message, render_box("🏹 HUNT RESULT", rows))
    else:
        bot.reply_to(message, render_group_lines("🏹 HUNT RESULT", rows))


@bot.message_handler(commands=["buyvlt", "sellvlt"])
def handle_vlt_exchange(message):
    cmd = (message.text or "").split()[0].lower().lstrip("/")
    parts = (message.text or "").split()
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    rate = 55

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        stars = int(ec.get("stars", 0))
        vlt = int(ec.get("vlt", 0))

        if len(parts) < 2:
            max_buy = stars // rate
            bot.reply_to(
                message,
                render_group_lines(
                    f"{icon('vlt')} VLT EXCHANGE",
                    [
                        ("Rate", f"1 VLT = {rate} Star"),
                        ("Max Buy", f"{max_buy} VLT"),
                        ("Your VLT", f"{vlt} VLT"),
                        ("Usage", f"/{cmd} <amount|max>"),
                    ],
                ),
            )
            return

        arg = parts[1].strip().lower()
        if cmd == "buyvlt":
            amt = (stars // rate) if arg == "max" else (int(arg) if arg.isdigit() else 0)
            need_star = amt * rate
            if amt <= 0 or stars < need_star:
                bot.reply_to(message, "<code>💠 Insufficient Star for VLT exchange.</code>")
                return
            ec["stars"] = stars - need_star
            ec["vlt"] = vlt + amt
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, render_group_lines("💠 VLT BOUGHT", [("Bought", f"+{amt} VLT"), ("Spent", f"-{need_star} Star")]))

        elif cmd == "sellvlt":
            amt = vlt if arg == "max" else (int(arg) if arg.isdigit() else 0)
            if amt <= 0 or vlt < amt:
                bot.reply_to(message, "<code>💠 Insufficient VLT to sell.</code>")
                return
            got_star = amt * rate
            ec["vlt"] = vlt - amt
            ec["stars"] = stars + got_star
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, render_group_lines("💠 VLT SOLD", [("Sold", f"-{amt} VLT"), ("Earned", f"+{got_star} Star")]))


@bot.message_handler(commands=["gift"])
def handle_gift(message):
    parts = (message.text or "").split()
    sender_id = str(message.from_user.id)
    receiver_id = None
    receiver_label = None
    card_id = None

    if message.reply_to_message and message.reply_to_message.from_user and not message.reply_to_message.from_user.is_bot:
        if len(parts) >= 2 and parts[1].strip().isdigit():
            receiver_id = str(message.reply_to_message.from_user.id)
            receiver_label = user_label(message.reply_to_message.from_user)
            card_id = int(parts[1].strip())
    elif len(parts) >= 3 and parts[1].strip().isdigit() and parts[2].strip().isdigit():
        receiver_id = parts[1].strip()
        receiver_label = receiver_id
        card_id = int(parts[2].strip())

    if not receiver_id or card_id is None:
        bot.reply_to(message, f"<code>{icon('gift')} Usage: /gift &lt;user_id&gt; &lt;card_id&gt; or reply /gift &lt;card_id&gt;</code>")
        return

    if sender_id == receiver_id:
        bot.reply_to(message, f"<code>{icon('gift')} Cannot gift a card to yourself.</code>")
        return

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        s_data = inv.get(sender_id)
        if not s_data:
            bot.reply_to(message, f"<code>{icon('gift')} You have no cards to gift.</code>")
            return

        s_cards = s_data.get("cards", [])
        idx = next((i for i, c in enumerate(s_cards) if c.get("card_id") == card_id), None)
        if idx is None:
            bot.reply_to(message, f"<code>{icon('gift')} Card #{card_id} not found in your vault.</code>")
            return

        gifted_card = s_cards.pop(idx)
        if s_data.get("fav_id") == card_id:
            s_data["fav_id"] = s_cards[0]["card_id"] if s_cards else None
        s_data["cards"] = s_cards
        inv[sender_id] = s_data

        r_data = inv.get(receiver_id, {"name": receiver_label, "fav_id": None, "cards": []})
        if receiver_label and not str(receiver_label).isdigit():
            r_data["name"] = receiver_label
        r_data.setdefault("cards", []).append(gifted_card)
        if not r_data.get("fav_id"):
            r_data["fav_id"] = gifted_card["card_id"]
        inv[receiver_id] = r_data
        write_json(INVENTORY_FILE, inv)

    rows = [
        ("From", user_label(message.from_user)),
        ("To", receiver_label),
        ("Card", f"#{card_id} {gifted_card.get('name', '')}"),
    ]
    if message.chat.type == "private":
        bot.reply_to(message, render_box(f"{icon('gift')} CARD GIFTED", rows))
    else:
        bot.reply_to(message, render_group_lines(f"{icon('gift')} CARD GIFTED", rows))


@bot.message_handler(commands=["trade"])
def handle_trade(message):
    parts = (message.text or "").split()
    if not (message.reply_to_message and message.reply_to_message.from_user and not message.reply_to_message.from_user.is_bot):
        bot.reply_to(message, "<code>🔄 Reply to a user: /trade &lt;your_card_id&gt; &lt;their_card_id&gt;</code>")
        return
    if len(parts) < 3 or not parts[1].strip().isdigit() or not parts[2].strip().isdigit():
        bot.reply_to(message, "<code>🔄 Usage: /trade &lt;your_card_id&gt; &lt;their_card_id&gt;</code>")
        return

    u1 = str(message.from_user.id)
    u2 = str(message.reply_to_message.from_user.id)
    c1_id = int(parts[1].strip())
    c2_id = int(parts[2].strip())

    if u1 == u2:
        bot.reply_to(message, "<code>🔄 Cannot trade with yourself.</code>")
        return

    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})
        d1 = inv.get(u1, {"name": user_label(message.from_user), "cards": []})
        d2 = inv.get(u2, {"name": user_label(message.reply_to_message.from_user), "cards": []})

        idx1 = next((i for i, c in enumerate(d1.get("cards", [])) if c.get("card_id") == c1_id), None)
        idx2 = next((i for i, c in enumerate(d2.get("cards", [])) if c.get("card_id") == c2_id), None)
        if idx1 is None or idx2 is None:
            bot.reply_to(message, "<code>🔄 One of the selected cards is missing.</code>")
            return

        card1 = d1["cards"].pop(idx1)
        card2 = d2["cards"].pop(idx2)
        d1["cards"].append(card2)
        d2["cards"].append(card1)
        inv[u1] = d1
        inv[u2] = d2
        write_json(INVENTORY_FILE, inv)

    bot.reply_to(
        message,
        render_group_lines(
            "🔄 TRADE COMPLETED",
            [
                (user_label(message.from_user), f"#{c2_id} {card2.get('name', '')}"),
                (user_label(message.reply_to_message.from_user), f"#{c1_id} {card1.get('name', '')}"),
            ],
        ),
    )


@bot.message_handler(commands=["market", "buy", "sell"])
def handle_market(message):
    parts = (message.text or "").split()
    cmd = parts[0].lower().lstrip("/")
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        cards = read_json(CARDS_FILE, [])
        inv = read_json(INVENTORY_FILE, {})
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)

        if cmd == "market":
            write_json(ECONOMY_FILE, econ_db)
            rows = [
                ("Star", f"{ec.get('stars', 0)} {icon('star')}"),
                ("VLT", f"{ec.get('vlt', 0)} {icon('vlt')}"),
                ("Buy Card", "/buy <card_id>"),
                ("Sell Card", "/sell <card_id>"),
            ]
            bot.reply_to(message, render_group_lines("🏪 OWNER MARKET", rows))
            return

        if len(parts) < 2 or not parts[1].strip().isdigit():
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, f"<code>🛍️ Usage: /{cmd} &lt;card_id&gt;</code>")
            return

        cid = int(parts[1].strip())
        if cmd == "buy":
            card = next((c for c in cards if int(c.get("id", 0)) == cid), None)
            if not card:
                write_json(ECONOMY_FILE, econ_db)
                bot.reply_to(message, f"<code>🛍️ Card #{cid} not found.</code>")
                return
            r_low = str(card.get("rarity", "COMMON")).lower()
            if r_low not in RARITY_SHOP_PRICE:
                write_json(ECONOMY_FILE, econ_db)
                bot.reply_to(message, f"<code>🛍️ {card.get('rarity')} cards are not sold in VLT shop.</code>")
                return
            price = RARITY_SHOP_PRICE[r_low]
            if int(ec.get("vlt", 0)) < price:
                write_json(ECONOMY_FILE, econ_db)
                bot.reply_to(message, f"<code>🛍️ Need {price} VLT to buy #{cid}.</code>")
                return

            ec["vlt"] = int(ec.get("vlt", 0)) - price
            u_inv = inv.get(uid, {"name": uname, "fav_id": None, "cards": []})
            u_inv["name"] = uname
            u_inv.setdefault("cards", []).append(
                {
                    "card_id": card["id"],
                    "name": card["name"],
                    "series": card["series"],
                    "rarity": card["rarity"],
                    "code": card.get("code", ""),
                    "vlt_price": card.get("vlt_price", ""),
                    "limit_qty": card.get("limit_qty", ""),
                    "owner": card.get("owner", ""),
                    "raw_caption": card.get("raw_caption", ""),
                    "file_id": card["file_id"],
                }
            )
            if not u_inv.get("fav_id"):
                u_inv["fav_id"] = card["id"]
            inv[uid] = u_inv
            write_json(INVENTORY_FILE, inv)
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, render_group_lines("🛍️ CARD PURCHASED", [("Card", f"#{cid} {card['name']}"), ("Cost", f"{price} VLT")]))

        elif cmd == "sell":
            u_inv = inv.get(uid)
            if not u_inv:
                write_json(ECONOMY_FILE, econ_db)
                bot.reply_to(message, "<code>🔥 You have no cards to sell.</code>")
                return
            idx = next((i for i, c in enumerate(u_inv.get("cards", [])) if int(c.get("card_id", 0)) == cid), None)
            if idx is None:
                write_json(ECONOMY_FILE, econ_db)
                bot.reply_to(message, f"<code>🔥 Card #{cid} not in your vault.</code>")
                return
            sold = u_inv["cards"].pop(idx)
            r_low = str(sold.get("rarity", "COMMON")).lower()
            refund = max(1, RARITY_SHOP_PRICE.get(r_low, 20) // 10)
            ec["vlt"] = int(ec.get("vlt", 0)) + refund
            inv[uid] = u_inv
            write_json(INVENTORY_FILE, inv)
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, render_group_lines("🔥 CARD SCRAPPED", [("Card", f"#{cid} {sold.get('name', '')}"), ("Earned", f"+{refund} VLT")]))


# --- Casino & Box ---
@bot.message_handler(commands=["box", "mysterybox"])
def handle_box(message):
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    cost = 500

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        if int(ec.get("stars", 0)) < cost:
            bot.reply_to(message, f"<code>📦 Mystery Box costs {cost} Star.</code>")
            return
        ec["stars"] = int(ec.get("stars", 0)) - cost
        roll = random.randint(1, 100)
        if roll >= 90:
            prize_star = 3500
            prize_vlt = 25
            prize_label = "JACKPOT"
        elif roll >= 50:
            prize_star = 1200
            prize_vlt = 5
            prize_label = "RARE BOX"
        else:
            prize_star = 650
            prize_vlt = 0
            prize_label = "STAR BOX"

        ec["stars"] = int(ec.get("stars", 0)) + prize_star
        ec["vlt"] = int(ec.get("vlt", 0)) + prize_vlt
        write_json(ECONOMY_FILE, econ_db)

    bot.reply_to(
        message,
        render_group_lines(
            "📦 MYSTERY BOX",
            [
                ("Tier", prize_label),
                ("Star", f"+{prize_star} {icon('star')}"),
                ("VLT", f"+{prize_vlt} {icon('vlt')}"),
            ],
        ),
    )


@bot.message_handler(commands=["slot", "dice", "basketball", "dart", "darts", "football", "fb", "soccer", "bowling", "bowl"])
def handle_native_dice_games(message):
    parts = (message.text or "").split()
    cmd = parts[0].lower().lstrip("/")
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, f"<code>🎲 Usage: /{cmd} &lt;amount&gt;</code>")
        return

    bet = int(parts[1].strip())
    if bet <= 0 or bet > 100000:
        bot.reply_to(message, "<code>🎲 Bet amount must be between 1 and 100,000 Star.</code>")
        return

    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        if int(ec.get("stars", 0)) < bet:
            bot.reply_to(message, "<code>🎲 Insufficient Star balance.</code>")
            return
        ec["stars"] = int(ec.get("stars", 0)) - bet

        emoji_map = {
            "slot": "🎰",
            "dice": "🎲",
            "basketball": "🏀",
            "dart": "🎯",
            "darts": "🎯",
            "football": "⚽",
            "fb": "⚽",
            "soccer": "⚽",
            "bowling": "🎳",
            "bowl": "🎳",
        }
        d_emoji = emoji_map.get(cmd, "🎲")
        sent_dice = bot.send_dice(message.chat.id, emoji=d_emoji)
        val = sent_dice.dice.value if sent_dice and sent_dice.dice else 0

        mult = 0.0
        if cmd == "slot":
            if val == 64:
                mult = 13.0
            elif val in (1, 22, 43):
                mult = 3.0
        elif cmd == "dice":
            if val in (5, 6):
                mult = 2.2
        elif cmd in ("basketball", "football", "fb", "soccer"):
            if val in (4, 5):
                mult = 2.0
        elif cmd in ("dart", "darts"):
            if val == 6:
                mult = 4.0
        elif cmd in ("bowling", "bowl"):
            if val == 6:
                mult = 4.5

        payout = int(bet * mult)
        ec["stars"] = int(ec.get("stars", 0)) + payout
        bal_now = ec["stars"]
        write_json(ECONOMY_FILE, econ_db)

    if payout > 0:
        bot.reply_to(message, render_group_lines(f"{d_emoji} YOU WON", [("Game", cmd.upper()), ("Payout", f"+{payout} Star"), ("Balance", f"{bal_now} Star")]))
    else:
        bot.reply_to(message, render_group_lines(f"{d_emoji} YOU LOST", [("Game", cmd.upper()), ("Lost", f"-{bet} Star"), ("Balance", f"{bal_now} Star")]))


@bot.message_handler(commands=["rps"])
def handle_rps(message):
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<code>✂️ Usage: /rps &lt;amount&gt;</code>")
        return
    bet = int(parts[1].strip())
    if bet <= 0 or bet > 100000:
        bot.reply_to(message, "<code>✂️ Bet amount must be 1 - 100,000 Star.</code>")
        return

    uid = str(message.from_user.id)
    uname = user_label(message.from_user)
    choices = ["Rock", "Paper", "Scissors"]
    p_pick = random.choice(choices)
    b_pick = random.choice(choices)
    beats = {"Rock": "Scissors", "Paper": "Rock", "Scissors": "Paper"}

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        if int(ec.get("stars", 0)) < bet:
            bot.reply_to(message, "<code>✂️ Insufficient Star balance.</code>")
            return
        if beats[p_pick] == b_pick:
            win_amt = bet * 2
            ec["stars"] = int(ec.get("stars", 0)) + win_amt
            status = f"WIN (+{win_amt} Star)"
        elif p_pick == b_pick:
            status = "DRAW (Refunded)"
        else:
            ec["stars"] = max(0, int(ec.get("stars", 0)) - bet)
            status = f"LOSE (-{bet} Star)"
        write_json(ECONOMY_FILE, econ_db)

    bot.reply_to(message, render_group_lines("✂️ RPS RESULT", [("You", p_pick), ("Bot", b_pick), ("Outcome", status)]))


@bot.message_handler(commands=["mines", "wheel", "crash", "cardgame", "cardbet"])
def handle_extra_games(message):
    parts = (message.text or "").split()
    cmd = parts[0].lower().lstrip("/")
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, f"<code>🎮 Usage: /{cmd} &lt;amount&gt;</code>")
        return

    bet = int(parts[1].strip())
    if bet <= 0 or bet > 100000:
        bot.reply_to(message, "<code>🎮 Bet amount must be 1 - 100,000 Star.</code>")
        return

    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)
        if int(ec.get("stars", 0)) < bet:
            bot.reply_to(message, "<code>🎮 Insufficient Star balance.</code>")
            return

        if cmd == "wheel":
            mult = random.choice([0, 0, 0.5, 1, 1.5, 2, 5])
            g_icon = "🎡"
        elif cmd == "crash":
            mult = random.choice([0, 0, 1.2, 1.8, 2.5, 4.0])
            g_icon = "🚀"
        elif cmd == "mines":
            mult = random.choice([0, 1.4, 2.2, 3.5])
            g_icon = "💣"
        else:
            mult = random.choice([0, 2.0])
            g_icon = "🃏"

        net_diff = int(bet * mult) - bet
        ec["stars"] = max(0, int(ec.get("stars", 0)) + net_diff)
        bal = ec["stars"]
        write_json(ECONOMY_FILE, econ_db)

    bot.reply_to(
        message,
        render_group_lines(
            f"{g_icon} {cmd.upper()} RESULT",
            [
                ("Multiplier", f"{mult}x"),
                ("Change", f"{net_diff:+d} Star"),
                ("Balance", f"{bal} Star"),
            ],
        ),
    )


# --- Social & Leaderboards ---
@bot.message_handler(commands=["referral"])
def handle_referral(message):
    me = bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
    rows = [
        ("You Get", "+4 Star"),
        ("Friend Gets", "+2 Star"),
        ("Link", link),
    ]
    if message.chat.type == "private":
        bot.reply_to(message, render_box("🔗 REFERRAL", rows))
    else:
        bot.reply_to(message, render_group_lines("🔗 REFERRAL LINK", rows))


@bot.message_handler(commands=["propose", "divorce", "marriage"])
def handle_marriage(message):
    cmd = (message.text or "").split()[0].lower().lstrip("/")
    uid = str(message.from_user.id)
    uname = user_label(message.from_user)

    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})
        ec = get_or_init_econ(econ_db, uid, uname)

        if cmd == "marriage":
            spouse = ec.get("spouse")
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, render_group_lines("💞 MARRIAGE STATUS", [("Player", uname), ("Spouse", spouse or "Single")]))
            return

        if cmd == "divorce":
            old_sp = ec.get("spouse")
            ec["spouse"] = None
            ec["married_at"] = 0
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, f"<code>💔 Marriage ended ({old_sp or 'None'}).</code>")
            return

        if not (message.reply_to_message and message.reply_to_message.from_user and not message.reply_to_message.from_user.is_bot):
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, "<code>💍 Reply to someone with /propose to marry.</code>")
            return

        t_user = message.reply_to_message.from_user
        t_uid = str(t_user.id)
        t_name = user_label(t_user)
        if t_uid == uid:
            write_json(ECONOMY_FILE, econ_db)
            bot.reply_to(message, "<code>💍 Cannot marry yourself.</code>")
            return

        t_ec = get_or_init_econ(econ_db, t_uid, t_name)
        ec["spouse"] = t_name
        ec["married_at"] = int(time.time())
        t_ec["spouse"] = uname
        t_ec["married_at"] = int(time.time())
        write_json(ECONOMY_FILE, econ_db)

    bot.reply_to(message, render_group_lines("💍 MARRIED", [("Partner 1", uname), ("Partner 2", t_name)]))


@bot.message_handler(commands=["top", "gtop"])
def handle_top(message):
    with STATE_LOCK:
        inv = read_json(INVENTORY_FILE, {})

    ranking = []
    for uid, data in inv.items():
        ucards = data.get("cards", [])
        if ucards:
            ranking.append((data.get("name", uid), len(ucards), calc_collector_points(ucards)))

    ranking.sort(key=lambda x: x[2], reverse=True)
    if not ranking:
        bot.reply_to(message, f"<code>{icon('top')} No collectors ranked yet.</code>")
        return

    rows = [(f"#{i + 1}", f"{name} ({pts} pts / {cnt} cards)") for i, (name, cnt, pts) in enumerate(ranking[:10])]
    if message.chat.type == "private":
        bot.reply_to(message, render_box(f"{icon('top')} TOP COLLECTORS", rows))
    else:
        bot.reply_to(message, render_group_lines(f"{icon('top')} TOP COLLECTORS", rows))


@bot.message_handler(commands=["richest", "topgift", "topcouples"])
def handle_econ_leaderboards(message):
    cmd = (message.text or "").split()[0].lower().lstrip("/")
    with STATE_LOCK:
        econ_db = read_json(ECONOMY_FILE, {})

    rows = []
    if cmd == "richest":
        items = sorted(econ_db.items(), key=lambda kv: int(kv[1].get("stars", 0)) + int(kv[1].get("vlt", 0)) * 55, reverse=True)
        rows = [(f"#{i + 1}", f"{d.get('name', u)} ({d.get('stars', 0)}* / {d.get('vlt', 0)} VLT)") for i, (u, d) in enumerate(items[:10])]
        title = "💰 RICHEST PLAYERS"
    elif cmd == "topgift":
        items = sorted(econ_db.items(), key=lambda kv: int(kv[1].get("gifted_count", 0)), reverse=True)
        rows = [(f"#{i + 1}", f"{d.get('name', u)} ({d.get('gifted_count', 0)} gifts)") for i, (u, d) in enumerate(items[:10])]
        title = "🎁 TOP GIFTERS"
    else:
        married = [(d.get("name", u), d.get("spouse")) for u, d in econ_db.items() if d.get("spouse")]
        rows = [(f"#{i + 1}", f"{a} & {b}") for i, (a, b) in enumerate(married[:10])]
        title = "👫 TOP COUPLES"

    if not rows:
        bot.reply_to(message, "<code>🏆 No leaderboard records yet.</code>")
        return

    if message.chat.type == "private":
        bot.reply_to(message, render_box(title, rows))
    else:
        bot.reply_to(message, render_group_lines(title, rows))


@bot.message_handler(commands=["id", "cards", "synccards", "drop"])
def handle_utility_commands(message):
    cmd = (message.text or "").split()[0].lower().lstrip("/")
    if cmd == "id":
        rows = [("User ID", str(message.from_user.id)), ("Chat ID", str(message.chat.id))]
        bot.reply_to(message, render_box("🆔 ID INFO", rows) if message.chat.type == "private" else render_group_lines("🆔 ID INFO", rows))
        return

    if cmd == "cards":
        with STATE_LOCK:
            cards = read_json(CARDS_FILE, [])
        by_r = {}
        for c in cards:
            r = c.get("rarity", "COMMON")
            by_r[r] = by_r.get(r, 0) + 1
        rows = [("Total Cards", str(len(cards)))] + [(k, str(v)) for k, v in sorted(by_r.items())]
        bot.reply_to(message, render_box("🃏 CARD POOL", rows) if message.chat.type == "private" else render_group_lines("🃏 CARD POOL", rows))
        return

    if not is_admin(message.from_user.id):
        return

    if cmd == "synccards":
        with STATE_LOCK:
            cards = read_json(CARDS_FILE, [])
        rows = [("Channel", str(CARD_CHANNEL_ID)), ("Synced", str(len(cards))), ("Mode", "Auto on post")]
        bot.reply_to(message, render_box("🔄 CHANNEL SYNC", rows) if message.chat.type == "private" else render_group_lines("🔄 CHANNEL SYNC", rows))
    elif cmd == "drop":
        if message.chat.type == "private":
            bot.reply_to(message, "<code>🃏 Use /drop inside a group.</code>")
            return
        with STATE_LOCK:
            cards = read_json(CARDS_FILE, [])
        if not cards:
            bot.reply_to(message, "<code>🃏 No cards synced yet. Post a card photo in CARD CHANNEL first.</code>")
            return
        send_card_drop(message.chat.id)


# --- Dot Prefix Support (e.g., .harem) ---
@bot.message_handler(func=lambda m: bool(m.text and m.text.startswith(".") and len(m.text) > 1))
def handle_dot_commands(message):
    raw = message.text[1:].strip()
    if not raw:
        return
    message.text = "/" + raw
    bot.process_new_messages([message])


# --- Group Message Counter for Auto Drop ---
@bot.message_handler(
    func=lambda m: bool(
        m.chat
        and m.chat.type in ("group", "supergroup")
        and m.from_user
        and not m.from_user.is_bot
        and not (m.text or "").startswith(("/", "."))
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
