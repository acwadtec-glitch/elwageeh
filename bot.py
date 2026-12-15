import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "0"))

BRANCHES = {
    "cairo": ("فرع القاهرة – شبرا", ["01140663055", "01140663050"]),
    "kafr": ("فرع كفر الزيات", ["01140663045", "01270551578"]),
    "mit": ("فرع ميت غمر", ["01140663048", "01210222577"]),
    "alex": ("فرع الإسكندرية", ["01140663059", "01289953990"]),
}

VEHICLES = {
    "trailer": "تريلا",
    "tipper": "قلاب",
    "truck": "لوري / نقل ثقيل",
    "tractor": "رأس جرار",
}


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔧 حجز موعد إصلاح", callback_data="book")],
        [InlineKeyboardButton("📍 الفروع وأرقام التواصل", callback_data="branches")],
        [InlineKeyboardButton("❓ استفسار", callback_data="inquiry")],
    ])


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text(
        "أهلاً بيك في شركة الوجيه لمنظمات الهواء في النقل الثقيل 🚛\n"
        "بنعمل إصلاح وصيانة للعربيات النقل الثقيل فقط.\nتحب نساعدك في إيه؟",
        reply_markup=main_menu())


async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    d = q.data

    if d == "branches":
        text = "فروع الشركة:\n\n" + "\n\n".join(
            f"*{name}*\n" + "\n".join(f"📞 {p}" for p in phones)
            for name, phones in BRANCHES.values())
        await q.message.reply_text(text, parse_mode="Markdown")

    elif d == "inquiry":
        ctx.user_data.clear()
        ctx.user_data["step"] = "inquiry"
        await q.message.reply_text("اكتب استفسارك وهنرد عليك في أقرب وقت.")

    elif d == "book":
        ctx.user_data.clear()
        ctx.user_data["step"] = "vehicle"
        kb = [[InlineKeyboardButton(v, callback_data=f"veh:{k}")] for k, v in VEHICLES.items()]
        kb.append([InlineKeyboardButton("عربية ملاكي / ميكروباص / غير كده", callback_data="veh:other")])
        await q.message.reply_text("نوع العربية إيه؟", reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("veh:"):
        key = d.split(":")[1]
        if key == "other":
            ctx.user_data.clear()
            await q.message.reply_text(
                "للأسف إحنا بنشتغل على العربيات النقل الثقيل فقط 🙏",
                reply_markup=main_menu())
            return
        ctx.user_data["vehicle"] = VEHICLES[key]
        ctx.user_data["step"] = "problem"
        await q.message.reply_text("اكتب مشكلة العربية أو الصيانة المطلوبة (مثلاً: منظم الهواء بيسرب).")

    elif d.startswith("br:"):
        ctx.user_data["branch"] = BRANCHES[d.split(":")[1]][0]
        ctx.user_data["step"] = "when"
        await q.message.reply_text("تحب الميعاد إمتى؟ (اليوم والوقت المناسب لك)")


async def text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    step = ctx.user_data.get("step")
    msg = update.message.text
    u = update.effective_user

    if not step:
        await update.message.reply_text("اختار من القايمة:", reply_markup=main_menu())

    elif step == "inquiry":
        if ADMIN_CHAT_ID:
            await ctx.bot.send_message(
                ADMIN_CHAT_ID, f"❓ استفسار من {u.full_name} (@{u.username})\n\n{msg}")
        ctx.user_data.clear()
        await update.message.reply_text("وصلتنا رسالتك ✅ هنتواصل معاك قريب.", reply_markup=main_menu())

    elif step == "problem":
        ctx.user_data["problem"] = msg
        ctx.user_data["step"] = "name"
        await update.message.reply_text("اسمك إيه؟")

    elif step == "name":
        ctx.user_data["name"] = msg
        ctx.user_data["step"] = "phone"
        await update.message.reply_text("رقم موبايلك للتواصل؟")

    elif step == "phone":
        ctx.user_data["phone"] = msg
        ctx.user_data["step"] = "branch"
        kb = [[InlineKeyboardButton(name, callback_data=f"br:{k}")] for k, (name, _) in BRANCHES.items()]
        await update.message.reply_text("تحب تحجز في أنهي فرع؟", reply_markup=InlineKeyboardMarkup(kb))

    elif step == "when":
        d = ctx.user_data
        booking = (
            "🔧 حجز موعد إصلاح جديد\n\n"
            f"الاسم: {d['name']}\n"
            f"الموبايل: {d['phone']}\n"
            f"العربية: {d['vehicle']}\n"
            f"المشكلة: {d['problem']}\n"
            f"الفرع: {d['branch']}\n"
            f"الميعاد المطلوب: {msg}\n"
            f"تليجرام: @{u.username}"
        )
        if ADMIN_CHAT_ID:
            await ctx.bot.send_message(ADMIN_CHAT_ID, booking)
        ctx.user_data.clear()
        await update.message.reply_text(
            "تم استلام طلب الحجز ✅ هنكلمك لتأكيد الميعاد.", reply_markup=main_menu())


def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text))
    app.run_polling()


if __name__ == "__main__":
    main()
