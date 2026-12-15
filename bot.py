
import os
import csv
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])

WEBSITE = "https://elwgeh.vercel.app/home"

WORKING_HOURS = "اكتب مواعيد العمل هنا (مثلاً: يوميًا من 9 ص إلى 6 م، الجمعة إجازة)"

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


def wa_link(phone):
    return f"https://wa.me/20{phone.lstrip('0')}"


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔧 حجز موعد إصلاح", callback_data="book")],
        [InlineKeyboardButton("💬 استفسار عن الخدمات (واتساب)", callback_data="inquiry")],
        [InlineKeyboardButton("📍 الفروع وأرقام التواصل", callback_data="branches")],
        [InlineKeyboardButton("🕘 مواعيد العمل", callback_data="hours")],
        [InlineKeyboardButton("🌐 زور موقعنا", url=WEBSITE)],
    ])


def save_booking(row):
    new = not os.path.exists("bookings.csv")

    with open("bookings.csv", "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)

        if new:
            w.writerow([
                "التاريخ",
                "الاسم",
                "الموبايل",
                "العربية",
                "المشكلة",
                "الفرع",
                "الميعاد",
                "تليجرام"
            ])

        w.writerow(row)


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()

    await update.message.reply_text(
        "أهلاً بيك في شركة الوجيه لمنظمات الهواء في النقل الثقيل 🚛\n"
        "بنعمل إصلاح وصيانة للعربيات النقل الثقيل فقط.\n"
        "تحب نساعدك في إيه؟",
        reply_markup=main_menu()
    )


async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    d = q.data

    if d == "branches":
        text = "فروع الشركة:\n\n" + "\n\n".join(
            f"*{name}*\n" + "\n".join(f"📞 {p}" for p in phones)
            for name, phones in BRANCHES.values()
        )

        await q.message.reply_text(text, parse_mode="Markdown")

    elif d == "hours":
        await q.message.reply_text(
            f"🕘 مواعيد العمل:\n{WORKING_HOURS}"
        )

    elif d == "inquiry":
        kb = []

        for name, phones in BRANCHES.values():
            kb.append([
                InlineKeyboardButton(
                    f"💬 {name}",
                    url=wa_link(phones[0])
                )
            ])

        kb.append([
            InlineKeyboardButton("🌐 زور موقعنا", url=WEBSITE)
        ])

        await q.message.reply_text(
            "للاستفسار عن الخدمات كلم أي فرع على الواتساب 👇",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    elif d == "book":
        ctx.user_data.clear()
        ctx.user_data["step"] = "vehicle"

        kb = [
            [InlineKeyboardButton(v, callback_data=f"veh:{k}")]
            for k, v in VEHICLES.items()
        ]

        kb.append([
            InlineKeyboardButton(
                "عربية ملاكي / ميكروباص / غير كده",
                callback_data="veh:other"
            )
        ])

        await q.message.reply_text(
            "نوع العربية إيه؟",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    elif d.startswith("veh:"):
        key = d.split(":")[1]

        if key == "other":
            ctx.user_data.clear()

            await q.message.reply_text(
                "للأسف إحنا بنشتغل على العربيات النقل الثقيل فقط 🙏",
                reply_markup=main_menu()
            )
            return

        if key not in VEHICLES:
            return

        ctx.user_data["vehicle"] = VEHICLES[key]
        ctx.user_data["step"] = "problem"

        await q.message.reply_text(
            "اكتب مشكلة العربية أو الصيانة المطلوبة "
            "(مثلاً: منظم الهواء بيسرب)."
        )

    elif d.startswith("br:"):
        key = d.split(":")[1]

        if key not in BRANCHES:
            return

        ctx.user_data["branch"] = BRANCHES[key][0]
        ctx.user_data["step"] = "when"

        await q.message.reply_text(
            "تحب الميعاد إمتى؟ (اليوم والوقت المناسب لك)"
        )

    elif d == "skip_photo":
        if ctx.user_data.get("step") != "photo":
            return

        await send_booking(q.message, ctx)

    elif d.startswith("ok:"):
        if q.from_user.id != ADMIN_CHAT_ID:
            return

        customer_id = int(d.split(":")[1])

        try:
            await ctx.bot.send_message(
                customer_id,
                "✅ تم تأكيد موعدك في شركة الوجيه.\n"
                "هنكون في انتظارك، ولو احتجت تغيّر الميعاد "
                "كلم أقرب فرع."
            )

            await q.edit_message_caption(
                caption=q.message.caption + "\n\n✅ تم تأكيد الحجز وإبلاغ العميل"
            ) if q.message.photo else await q.edit_message_text(
                q.message.text + "\n\n✅ تم تأكيد الحجز وإبلاغ العميل"
            )

        except Exception:
            await q.message.reply_text(
                "تعذر إبلاغ العميل، كلمه على رقمه."
            )


async def text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    step = ctx.user_data.get("step")
    msg = update.message.text
    u = update.effective_user

    if not step:
        await update.message.reply_text(
            "اختار من القايمة:",
            reply_markup=main_menu()
        )

    elif step == "problem":
        ctx.user_data["problem"] = msg
        ctx.user_data["step"] = "name"

        await update.message.reply_text("اسمك إيه؟")

    elif step == "name":
        ctx.user_data["name"] = msg
        ctx.user_data["step"] = "phone"

        await update.message.reply_text(
            "رقم موبايلك للتواصل؟"
        )

    elif step == "phone":
        ctx.user_data["phone"] = msg
        ctx.user_data["step"] = "branch"

        kb = [
            [InlineKeyboardButton(name, callback_data=f"br:{k}")]
            for k, (name, _) in BRANCHES.items()
        ]

        await update.message.reply_text(
            "تحب تحجز في أنهي فرع؟",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    elif step == "when":
        ctx.user_data["appointment"] = msg
        ctx.user_data["step"] = "photo"

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "تخطي وإرسال الحجز",
                    callback_data="skip_photo"
                )
            ]
        ])

        await update.message.reply_text(
            "📸 من فضلك ابعت صورة للعربية أو الجزء التالف "
            "علشان نقدر نفهم المشكلة بشكل أفضل.\n\n"
            "الصورة اختيارية، وتقدر تتخطى الخطوة.",
            reply_markup=keyboard
        )

    elif step == "photo":
        await update.message.reply_text(
            "من فضلك ابعت صورة للعربية، أو اضغط على زر التخطي."
        )


async def receive_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.user_data.get("step") != "photo":
        return

    photo = update.message.photo[-1]
    ctx.user_data["photo_id"] = photo.file_id

    await update.message.reply_text(
        "✅ تم استلام صورة العربية بنجاح."
    )

    await send_booking(update.message, ctx)


async def send_booking(message, ctx):
    d = ctx.user_data
    u = message.from_user

    save_booking([
        datetime.now().strftime("%Y-%m-%d %H:%M"),
        d["name"],
        d["phone"],
        d["vehicle"],
        d["problem"],
        d["branch"],
        d["appointment"],
        u.username or ""
    ])

    booking = (
        "🔧 حجز موعد إصلاح جديد\n\n"
        f"الاسم: {d['name']}\n"
        f"الموبايل: {d['phone']}\n"
        f"العربية: {d['vehicle']}\n"
        f"المشكلة: {d['problem']}\n"
        f"الفرع: {d['branch']}\n"
        f"الميعاد المطلوب: {d['appointment']}\n"
        f"تليجرام: @{u.username or 'غير متاح'}"
    )

    confirm_kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ تأكيد الحجز",
                callback_data=f"ok:{u.id}"
            )
        ]
    ])

    if d.get("photo_id"):
        await ctx.bot.send_photo(
            chat_id=ADMIN_CHAT_ID,
            photo=d["photo_id"],
            caption=booking,
            reply_markup=confirm_kb
        )
    else:
        await ctx.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=booking,
            reply_markup=confirm_kb
        )

    ctx.user_data.clear()

    await ctx.bot.send_message(
        chat_id=u.id,
        text="✅ تم استلام طلب الحجز بنجاح.\n"
             "هنكلمك لتأكيد الميعاد.",
        reply_markup=main_menu()
    )


def main():
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(CallbackQueryHandler(buttons))

    app.add_handler(
        MessageHandler(filters.PHOTO, receive_photo)
    )

    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text)
    )

    app.run_polling()


if __name__ == "__main__":
    main()
