import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)

TOKEN = os.environ["BOT_TOKEN"]  # التوكن من متغير بيئة، مش جوه الكود
ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "0"))  # اختياري

BRANCHES = {
    "cairo": ("فرع القاهرة – شبرا", ["01140663055", "01140663050"]),
    "kafr": ("فرع كفر الزيات", ["01140663045", "01270551578"]),
    "mit": ("فرع ميت غمر", ["01140663048", "01210222577"]),
    "alex": ("فرع الإسكندرية", ["01140663059", "01289953990"]),
}


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📍 الفروع وأرقام التواصل", callback_data="branches")],
        [InlineKeyboardButton("💰 اطلب سعر", callback_data="price")],
        [InlineKeyboardButton("❓ استفسار", callback_data="inquiry")],
    ])


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أهلاً بيك في شركة الوجيه لمنظمات الهواء في النقل الثقيل 🚛\nتحب نساعدك في إيه؟",
        reply_markup=main_menu())


async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "branches":
        text = "فروع الشركة:\n\n" + "\n\n".join(
            f"*{name}*\n" + "\n".join(f"📞 {p}" for p in phones)
            for name, phones in BRANCHES.values())
        await q.message.reply_text(text, parse_mode="Markdown")
    elif q.data in ("price", "inquiry"):
        ctx.user_data["mode"] = q.data
        prompt = ("اكتب اسم المنظم أو نوع العربية اللي عايز سعره، وهنرد عليك."
                  if q.data == "price" else "اكتب استفسارك وهنرد عليك في أقرب وقت.")
        await q.message.reply_text(prompt)


async def text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    mode = ctx.user_data.get("mode")
    if not mode:
        await update.message.reply_text("اختار من القايمة:", reply_markup=main_menu())
        return
    u = update.effective_user
    label = "طلب سعر" if mode == "price" else "استفسار"
    if ADMIN_CHAT_ID:
        await ctx.bot.send_message(
            ADMIN_CHAT_ID,
            f"{label} جديد من {u.full_name} (@{u.username})\n\n{update.message.text}")
    ctx.user_data.pop("mode")
    await update.message.reply_text(
        "وصلتنا رسالتك ✅ هنتواصل معاك قريب، أو كلم أقرب فرع.",
        reply_markup=main_menu())


def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text))
    app.run_polling()


if __name__ == "__main__":
    main()
