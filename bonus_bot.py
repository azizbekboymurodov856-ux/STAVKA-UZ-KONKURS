# BONUS BOT — Telegram referral bot (Aiogram 3 + SQLite)
# 1) Fill in the SETTINGS below.
# 2) Install: pip install aiogram aiosqlite
# 3) Run: python bonus_bot.py
#
# Keep BOT_TOKEN private. Never post it in chats or screenshots.
# The bot must be an administrator in BOTH the channel and the group
# so getChatMember can reliably check membership.

import asyncio
import logging
from datetime import datetime, timezone

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.exceptions import TelegramBadRequest

# -------------------- SETTINGS: EDIT THESE --------------------
BOT_TOKEN = "PASTE_YOUR_BOT_TOKEN_HERE"
ADMIN_ID = 8802053298

# Use the REAL Telegram chat IDs. Private channels/supergroups are
# usually negative IDs beginning with -100. Verify these with the bot.
CHANNEL_ID = 4293710191
GROUP_ID = 3971344652

# Paste invite links for users. These are NOT chat IDs.
CHANNEL_URL = "PASTE_PRIVATE_CHANNEL_INVITE_LINK_HERE"
GROUP_URL = "PASTE_GROUP_INVITE_LINK_HERE"

REFERRAL_BONUS = 1000
MIN_WITHDRAWAL = 15000
DB_PATH = "bonus_bot.sqlite3"
# --------------------------------------------------------------

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()
db: aiosqlite.Connection | None = None

def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💰 Pul ishlash"), KeyboardButton(text="👤 Hisobim")],
            [KeyboardButton(text="🏆 TOP"), KeyboardButton(text="💸 Pul yechish")],
            [KeyboardButton(text="📜 To‘lovlar tarixi"), KeyboardButton(text="☎️ Murojaat")],
        ],
        resize_keyboard=True
    )

def join_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Kanalga a’zo bo‘lish", url=CHANNEL_URL)],
        [InlineKeyboardButton(text="👥 Guruhga a’zo bo‘lish", url=GROUP_URL)],
        [InlineKeyboardButton(text="✅ A’zolikni tekshirish", callback_data="check_join")]
    ])

async def init_db():
    global db
    db = await aiosqlite.connect(DB_PATH)
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("""CREATE TABLE IF NOT EXISTS users(
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        referrer_id INTEGER,
        balance INTEGER NOT NULL DEFAULT 0,
        joined_at TEXT NOT NULL,
        referral_paid INTEGER NOT NULL DEFAULT 0
    )""")
    await db.execute("""CREATE TABLE IF NOT EXISTS withdrawals(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        payment_details TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL
    )""")
    await db.execute("""CREATE TABLE IF NOT EXISTS transactions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        note TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    await db.commit()

async def is_member(bot: Bot, user_id: int) -> bool:
    for chat_id in (CHANNEL_ID, GROUP_ID):
        try:
            member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            if member.status in ("left", "kicked"):
                return False
        except TelegramBadRequest:
            logging.exception("Membership check failed. Check chat ID and bot admin rights.")
            return False
    return True

async def get_user(user_id):
    cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    return await cur.fetchone()

async def show_join(message_or_call, text="Botdan foydalanish uchun kanal va guruhga a’zo bo‘ling."):
    if isinstance(message_or_call, Message):
        await message_or_call.answer(text, reply_markup=join_keyboard())
    else:
        await message_or_call.message.answer(text, reply_markup=join_keyboard())

async def award_referral(new_user_id: int, bot: Bot):
    """Credit the inviter once, after the new user passes both membership checks."""
    row = await get_user(new_user_id)
    if not row or not row[3] or row[6] == 1:
        return
    referrer_id = row[3]
    ref = await get_user(referrer_id)
    if not ref or referrer_id == new_user_id:
        return
    await db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                     (REFERRAL_BONUS, referrer_id))
    await db.execute("UPDATE users SET referral_paid=1 WHERE user_id=?", (new_user_id,))
    await db.execute(
        "INSERT INTO transactions(user_id,amount,note,created_at) VALUES(?,?,?,?)",
        (referrer_id, REFERRAL_BONUS, f"Referal: {new_user_id}",
         datetime.now(timezone.utc).isoformat())
    )
    await db.commit()
    try:
        await bot.send_message(referrer_id, f"🎉 Yangi referalingiz tasdiqlandi! +{REFERRAL_BONUS:,} so‘m")
    except Exception:
        pass

@dp.message(CommandStart())
async def start(message: Message, bot: Bot):
    user_id = message.from_user.id
    args = (message.text or "").split(maxsplit=1)
    referrer_id = None
    if len(args) > 1 and args[1].isdigit():
        candidate = int(args[1])
        if candidate != user_id:
            referrer_id = candidate

    existing = await get_user(user_id)
    if not existing:
        await db.execute(
            """INSERT INTO users(user_id, username, first_name, referrer_id, joined_at)
               VALUES(?,?,?,?,?)""",
            (user_id, message.from_user.username, message.from_user.first_name,
             referrer_id, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()
    else:
        await db.execute("UPDATE users SET username=?, first_name=? WHERE user_id=?",
                         (message.from_user.username, message.from_user.first_name, user_id))
        await db.commit()

    if not await is_member(bot, user_id):
        await show_join(message)
        return
    await award_referral(user_id, bot)
    await message.answer(
        "Assalomu alaykum! Bonus Botga xush kelibsiz.\n"
        "Har bir tasdiqlangan referal uchun 1 000 so‘m. "
        "Minimal yechish: 15 000 so‘m.",
        reply_markup=main_menu()
    )

@dp.callback_query(F.data == "check_join")
async def check_join(call: CallbackQuery, bot: Bot):
    if not await is_member(bot, call.from_user.id):
        await call.answer("Ikkala joyga ham a’zo bo‘ling, so‘ng qayta tekshiring.", show_alert=True)
        return

    await award_referral(call.from_user.id, bot)

    await call.message.answer("✅ A’zolik tasdiqlandi. Xush kelibsiz!", reply_markup=main_menu())
    await call.answer()

async def require_membership(message: Message, bot: Bot) -> bool:
    if not await is_member(bot, message.from_user.id):
        await show_join(message)
        return False
    return True

@dp.message(F.text == "💰 Pul ishlash")
async def earn(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={message.from_user.id}"
    row = await get_user(message.from_user.id)
    cur = await db.execute("SELECT COUNT(*) FROM users WHERE referrer_id=? AND referral_paid=1",
                           (message.from_user.id,))
    count = (await cur.fetchone())[0]
    await message.answer(
        f"🔗 Sizning referal havolangiz:\n{link}\n\n"
        f"👥 Tasdiqlangan referallar: {count}\n"
        f"💰 Har biri uchun: {REFERRAL_BONUS:,} so‘m\n"
        "Bonus yangi foydalanuvchi ikkala joyga a’zo bo‘lib tekshiruvdan o‘tgach beriladi."
    )

@dp.message(F.text == "👤 Hisobim")
async def account(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    row = await get_user(message.from_user.id)
    cur = await db.execute("SELECT COUNT(*) FROM users WHERE referrer_id=? AND referral_paid=1",
                           (message.from_user.id,))
    count = (await cur.fetchone())[0]
    await message.answer(f"👤 Hisobingiz\n🆔 ID: {message.from_user.id}\n"
                         f"💰 Balans: {row[4]:,} so‘m\n👥 Referallar: {count} ta")

@dp.message(F.text == "🏆 TOP")
async def top(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    cur = await db.execute("""SELECT u.first_name, COUNT(r.user_id) AS n
        FROM users u LEFT JOIN users r ON r.referrer_id=u.user_id AND r.referral_paid=1
        GROUP BY u.user_id ORDER BY n DESC LIMIT 10""")
    rows = await cur.fetchall()
    text = "🏆 TOP referallar\n\n"
    for i, row in enumerate(rows, 1):
        text += f"{i}. {row[0] or 'Foydalanuvchi'} — {row[1]} ta\n"
    await message.answer(text)

@dp.message(F.text == "💸 Pul yechish")
async def withdraw_info(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    row = await get_user(message.from_user.id)
    if row[4] < MIN_WITHDRAWAL:
        await message.answer(f"Pul yechish uchun kamida {MIN_WITHDRAWAL:,} so‘m kerak.\n"
                             f"Balansingiz: {row[4]:,} so‘m")
        return
    await message.answer(
        f"Balansingiz: {row[4]:,} so‘m.\n"
        "Ariza yuborish uchun quyidagi ko‘rinishda yozing:\n"
        "/withdraw 15000 karta yoki hamyon ma’lumoti\n\n"
        "To‘lov admin tekshiruvidan keyin qo‘lda amalga oshiriladi."
    )

@dp.message(Command("withdraw"))
async def withdraw(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        await message.answer("Format: /withdraw 15000 karta/hamyon ma’lumoti")
        return
    amount = int(parts[1])
    details = parts[2].strip()
    row = await get_user(message.from_user.id)
    if amount < MIN_WITHDRAWAL:
        await message.answer(f"Minimal yechish: {MIN_WITHDRAWAL:,} so‘m.")
        return
    if amount > row[4]:
        await message.answer("Balansingizda buncha mablag‘ yo‘q.")
        return
    cur = await db.execute("SELECT COUNT(*) FROM withdrawals WHERE user_id=? AND status='pending'",
                           (message.from_user.id,))
    if (await cur.fetchone())[0]:
        await message.answer("Sizda ko‘rib chiqilayotgan ariza bor. Avval javobni kuting.")
        return
    cur = await db.execute(
        "INSERT INTO withdrawals(user_id,amount,payment_details,created_at) VALUES(?,?,?,?)",
        (message.from_user.id, amount, details, datetime.now(timezone.utc).isoformat())
    )
    await db.commit()
    request_id = cur.lastrowid
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ To‘landi", callback_data=f"paid:{request_id}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{request_id}")
    ]])
    await bot.send_message(ADMIN_ID,
        f"💸 Yangi pul yechish arizasi #{request_id}\n"
        f"Foydalanuvchi: {message.from_user.id}\nMiqdor: {amount:,} so‘m\n"
        f"To‘lov ma’lumoti: {details}", reply_markup=kb)
    await message.answer(f"✅ Arizangiz #{request_id} adminga yuborildi. To‘lov hali amalga oshirilmagan.")

@dp.callback_query(F.data.startswith("paid:"))
async def admin_paid(call: CallbackQuery, bot: Bot):
    if call.from_user.id != ADMIN_ID:
        await call.answer("Bu tugma faqat admin uchun.", show_alert=True)
        return
    request_id = int(call.data.split(":")[1])
    cur = await db.execute("SELECT user_id,amount,status FROM withdrawals WHERE id=?", (request_id,))
    row = await cur.fetchone()
    if not row or row[2] != "pending":
        await call.answer("Ariza topilmadi yoki avval ko‘rib chiqilgan.", show_alert=True)
        return
    user_id, amount, _ = row
    cur = await db.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    balance = (await cur.fetchone())[0]
    if balance < amount:
        await call.answer("Balans yetarli emas; admin tekshirsin.", show_alert=True)
        return
    await db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amount, user_id))
    await db.execute("UPDATE withdrawals SET status='paid' WHERE id=?", (request_id,))
    await db.execute("INSERT INTO transactions(user_id,amount,note,created_at) VALUES(?,?,?,?)",
                     (user_id, -amount, f"Yechim #{request_id}", datetime.now(timezone.utc).isoformat()))
    await db.commit()
    await bot.send_message(user_id, f"✅ #{request_id} arizangiz admin tomonidan to‘landi: {amount:,} so‘m.")
    await call.message.edit_reply_markup(reply_markup=None)
    await call.answer("To‘lov qayd etildi.")

@dp.callback_query(F.data.startswith("reject:"))
async def admin_reject(call: CallbackQuery, bot: Bot):
    if call.from_user.id != ADMIN_ID:
        await call.answer("Bu tugma faqat admin uchun.", show_alert=True)
        return
    request_id = int(call.data.split(":")[1])
    cur = await db.execute("SELECT user_id,status FROM withdrawals WHERE id=?", (request_id,))
    row = await cur.fetchone()
    if not row or row[1] != "pending":
        await call.answer("Ariza topilmadi yoki avval ko‘rib chiqilgan.", show_alert=True)
        return
    await db.execute("UPDATE withdrawals SET status='rejected' WHERE id=?", (request_id,))
    await db.commit()
    await bot.send_message(row[0], f"❌ #{request_id} pul yechish arizangiz rad etildi. Balansingiz saqlanib qoldi.")
    await call.message.edit_reply_markup(reply_markup=None)
    await call.answer("Ariza rad etildi.")

@dp.message(F.text == "📜 To‘lovlar tarixi")
async def history(message: Message, bot: Bot):
    if not await require_membership(message, bot):
        return
    cur = await db.execute("SELECT amount,note,created_at FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 15",
                           (message.from_user.id,))
    rows = await cur.fetchall()
    if not rows:
        await message.answer("Hozircha tranzaksiyalar yo‘q.")
        return
    text = "📜 Oxirgi tranzaksiyalar:\n\n"
    for amount, note, created in rows:
        sign = "+" if amount > 0 else ""
        text += f"{sign}{amount:,} so‘m — {note}\n"
    await message.answer(text)

@dp.message(F.text == "☎️ Murojaat")
async def support(message: Message):
    await message.answer("Yordam uchun bot administratoriga murojaat qiling: @ADMIN_USERNAME")

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    cur = await db.execute("SELECT COUNT(*), COALESCE(SUM(balance),0) FROM users")
    users, balance = await cur.fetchone()
    cur = await db.execute("SELECT COUNT(*) FROM withdrawals WHERE status='pending'")
    pending = (await cur.fetchone())[0]
    await message.answer(f"👑 Admin panel\nFoydalanuvchilar: {users}\n"
                         f"Jami balans: {balance:,} so‘m\nKutilayotgan arizalar: {pending}")

async def main():
    if BOT_TOKEN == "PASTE_YOUR_BOT_TOKEN_HERE" or not BOT_TOKEN.strip():
        raise SystemExit("Avval fayldagi BOT_TOKEN qiymatiga BotFather tokenini kiriting.")
    if CHANNEL_URL.startswith("PASTE_") or GROUP_URL.startswith("PASTE_"):
        raise SystemExit("Avval CHANNEL_URL va GROUP_URL qiymatlariga taklif havolalarini kiriting.")
    await init_db()
    bot = Bot(BOT_TOKEN)
    me = await bot.get_me()
    logging.info("Bot ishga tushdi: @%s", me.username)
    try:
        await dp.start_polling(bot)
    finally:
        await db.close()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
