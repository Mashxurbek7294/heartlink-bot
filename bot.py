
import os
import sqlite3
import secrets
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

TOKEN = os.getenv("BOT_TOKEN")
DB = "heartlink.db"


def connect():
    return sqlite3.connect(DB)


def setup_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS invites (
                token TEXT PRIMARY KEY,
                inviter INTEGER,
                created TEXT,
                used INTEGER DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS pairs (
                user_a INTEGER,
                user_b INTEGER,
                created TEXT,
                PRIMARY KEY(user_a, user_b)
            )
        """)


def paired(user_id):
    with connect() as db:
        return db.execute(
            "SELECT 1 FROM pairs WHERE user_a=? OR user_b=?",
            (user_id, user_id)
        ).fetchone() is not None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if context.args:
        token = context.args[0]
        with connect() as db:
            invite = db.execute(
                "SELECT inviter, created, used FROM invites WHERE token=?",
                (token,)
            ).fetchone()

        if not invite:
            await update.message.reply_text("Taklif topilmadi.")
            return

        inviter, created, used = invite
        if used or inviter == user.id:
            await update.message.reply_text("Bu taklifdan foydalanib bo‘lmaydi.")
            return

        created_at = datetime.fromisoformat(created)
        if datetime.now(timezone.utc) - created_at > timedelta(hours=24):
            await update.message.reply_text("Taklif muddati tugagan.")
            return

        if paired(user.id) or paired(inviter):
            await update.message.reply_text(
                "Sizlardan biri allaqachon boshqa foydalanuvchi bilan ulangan."
            )
            return

        keyboard = [[
            InlineKeyboardButton("Roziman", callback_data=f"accept:{token}"),
            InlineKeyboardButton("Rad etish", callback_data=f"decline:{token}")
        ]]

        await update.message.reply_text(
            "❤️ Sizga HeartLink orqali ulanish taklifi keldi.\n\n"
            "Rozilik bersangiz, boshqa foydalanuvchi bilan ulanishingiz mumkin.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    await update.message.reply_text(
        f"❤️ Salom, {user.first_name}!\n\n"
        "HeartLink'ga xush kelibsiz!\n\n"
        "/profile — profilingiz\n"
        "/invite — do‘stga taklif yuborish\n"
        "/unlink — aloqani uzish"
    )


async def invite(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if paired(user.id):
        await update.message.reply_text("Siz allaqachon ulangan ekansiz.")
        return

    token = secrets.token_urlsafe(16)
    now = datetime.now(timezone.utc).isoformat()

    with connect() as db:
        db.execute(
            "INSERT INTO invites(token, inviter, created) VALUES (?, ?, ?)",
            (token, user.id, now)
        )

    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start={token}"

    await update.message.reply_text(
        "Do‘stingizga ushbu taklif havolasini yuboring:\n\n"
        f"{link}\n\n"
        "Taklif 24 soat amal qiladi."
    )


async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    status = "Ulangan ❤️" if paired(user.id) else "Hozircha ulanmagan"

    await update.message.reply_text(
        f"👤 Profil\n"
        f"Ism: {user.first_name}\n"
        f"Holat: {status}"
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    action, token = query.data.split(":", 1)
    user = query.from_user

    with connect() as db:
        invite = db.execute(
            "SELECT inviter, created, used FROM invites WHERE token=?",
            (token,)
        ).fetchone()

        if not invite:
            await query.edit_message_text("Taklif topilmadi.")
            return

        inviter, created, used = invite

        if used:
            await query.edit_message_text("Bu taklif allaqachon ishlatilgan.")
            return

        if action == "decline":
            db.execute("UPDATE invites SET used=1 WHERE token=?", (token,))
            await query.edit_message_text("Taklif rad etildi.")
            await context.bot.send_message(
                inviter, "Do‘stingiz ulanish taklifini rad etdi."
            )
            return

        if action == "accept":
            if user.id == inviter or paired(user.id) or paired(inviter):
                await query.edit_message_text(
                    "Ulanish amalga oshmadi. Qayta tekshirib ko‘ring."
                )
                return

            a, b = sorted([user.id, inviter])
            now = datetime.now(timezone.utc).isoformat()

            db.execute(
                "INSERT INTO pairs(user_a, user_b, created) VALUES (?, ?, ?)",
                (a, b, now)
            )
            db.execute("UPDATE invites SET used=1 WHERE token=?", (token,))

    await query.edit_message_text("❤️ Siz muvaffaqiyatli ulandingiz!")
    await context.bot.send_message(
        inviter, "❤️ Do‘stingiz taklifingizni qabul qildi!"
    )


async def unlink(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    with connect() as db:
        result = db.execute(
            "SELECT user_a, user_b FROM pairs WHERE user_a=? OR user_b=?",
            (user_id, user_id)
        ).fetchone()

        if not result:
            await update.message.reply_text("Siz hozir hech kimga ulanmagansiz.")
            return

        a, b = result
        other = b if a == user_id else a
        db.execute(
            "DELETE FROM pairs WHERE user_a=? AND user_b=?",
            (a, b)
        )

    await update.message.reply_text("Aloqa uzildi.")
    await context.bot.send_message(other, "Siz bilan bo‘lgan aloqa uzildi.")


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN sozlanmagan!")

    setup_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("invite", invite))
    app.add_handler(CommandHandler("profile", profile))
    app.add_handler(CommandHandler("unlink", unlink))
    app.add_handler(CallbackQueryHandler(buttons))

    print("HeartLink ishga tushdi!")
    app.run_polling()


if __name__ == "__main__":
    main()
