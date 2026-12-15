
import os
import csv
import re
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

# ==============================
# إعدادات البوت
# ==============================

TOKEN = os.environ["BOT_TOKEN"]

ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])

# لو الأدمن بيستخدم جروب، ضيف ADMIN_USER_ID
# لو المحادثة خاصة مع الأدمن، يمكن تركه بنفس ADMIN_CHAT_ID
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", str(ADMIN_CHAT_ID)))

WEBSITE = "https://elwgeh.vercel.app/home"

WORKING_HOURS = "يوميًا من 9 صباحًا إلى 6 مساءً، الجمعة إجازة"

# ==============================
# الفروع
# ==============================

BRANCHES = {
    "cairo": ("فرع القاهرة – شبرا", ["01140663055", "01140663050"]),
    "kafr": ("فرع كفر الزيات", ["01140663045", "01270551578"]),
    "mit": ("فرع ميت غمر", ["01140663048", "01210222577"]),
    "alex": ("فرع الإسكندرية", ["01140663059", "01289953990"]),
}

# ==============================
# أنواع السيارات
# ==============================

VEHICLES = {
    "trailer": "تريلا",
    "tipper": "قلاب",
    "truck": "لوري / نقل ثقيل",
    "tractor": "رأس جرار",
}


# ==============================
# روابط واتساب
# ==============================

def wa_link(phone):
    return f"https://wa.me/20{phone.lstrip('0')}"


# ==============================
# القائمة الرئيسية
# ==============================

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔧 حجز موعد إصلاح", callback_data="book")],
        [InlineKeyboardButton("💬 استفسار عن الخدمات (واتساب)", callback_data="inquiry")],
        [InlineKeyboardButton("📍 الفروع وأرقام التواصل", callback_data="branches")],
        [InlineKeyboardButton("🕘 مواعيد العمل", callback_data="hours")],
        [InlineKeyboardButton("🌐 زور موقعنا", url=WEBSITE)],
    ])


# ==============================
# التحقق من رقم الهاتف
# ==============================

def validate_phone(phone):

    arabic_digits = "٠١٢٣٤٥٦٧٨٩"
    english_digits = "0123456789"

    phone = phone.translate(
        str.maketrans(arabic_digits, english_digits)
    )

    # إزالة المسافات والشرطات
    phone = re.sub(r"[\s\-]", "", phone)

    # إزالة كود مصر
    if phone.startswith("+20"):
        phone = phone[3:]

    elif phone.startswith("0020"):
        phone = phone[4:]

    elif phone.startswith("20") and len(phone) > 11:
        phone = phone[2:]

    if not phone.isdigit():

        return False, "❌ رقم الموبايل لازم يحتوي على أرقام فقط."

    if len(phone) < 11:

        missing = 11 - len(phone)

        return False, (
            f"❌ رقم الموبايل ناقص {missing} رقم.\n"
            "من فضلك اكتب رقم الموبايل كامل."
        )

    if len(phone) > 11:

        extra = len(phone) - 11

        return False, (
            f"❌ رقم الموبايل زائد {extra} رقم.\n"
            "من فضلك راجع الرقم واكتبه بشكل صحيح."
        )

    if not phone.startswith(("010", "011", "012", "015")):

        return False, (
            "❌ رقم الموبايل غير صحيح.\n"
            "رقم الموبايل المصري يجب أن يبدأ بـ:\n"
            "010 أو 011 أو 012 أو 015"
        )

    return True, phone


# ==============================
# التحقق من الاسم
# ==============================

def validate_name(name):

    name = name.strip()

    if len(name) < 3:
        return False, "❌ الاسم قصير جدًا، اكتب اسمك بشكل صحيح."

    if len(name) > 60:
        return False, "❌ الاسم طويل جدًا."

    if not re.fullmatch(r"[\u0600-\u06FFa-zA-Z\s]+", name):
        return False, (
            "❌ الاسم يجب أن يحتوي على حروف عربية أو إنجليزية فقط."
        )

    return True, name


# ==============================
# حفظ الحجوزات
# ==============================

def save_booking(row):

    new = not os.path.exists("bookings.csv")

    with open(
        "bookings.csv",
        "a",
        newline="",
        encoding="utf-8-sig"
    ) as f:

        writer = csv.writer(f)

        if new:
            writer.writerow([
                "التاريخ",
                "الاسم",
                "الموبايل",
                "العربية",
                "المشكلة",
                "الفرع",
                "الميعاد",
                "تليجرام",
                "معرف الصورة"
            ])

        writer.writerow(row)


# ==============================
# بدء البوت
# ==============================

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):

    ctx.user_data.clear()

    await update.message.reply_text(
        "أهلاً بيك في شركة الوجيه لمنظمات الهواء في النقل الثقيل 🚛\n\n"
        "بنعمل إصلاح وصيانة للعربيات النقل الثقيل فقط.\n\n"
        "تحب نساعدك في إيه؟",
        reply_markup=main_menu()
    )


# ==============================
# إرسال الحجز للأدمن
# ==============================

async def send_booking(ctx, user):

    d = ctx.user_data

    booking = (
        "🔧 حجز موعد إصلاح جديد\n\n"
        f"👤 الاسم: {d['name']}\n"
        f"📞 الموبايل: {d['phone']}\n"
        f"🚛 العربية: {d['vehicle']}\n"
        f"🔧 المشكلة: {d['problem']}\n"
        f"📍 الفرع: {d['branch']}\n"
        f"🕘 الميعاد المطلوب: {d['appointment']}\n"
        f"💬 تليجرام: @{user.username or 'غير متاح'}\n"
        f"🆔 Telegram ID: {user.id}"
    )

    confirm_kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ تأكيد الحجز",
                callback_data=f"ok:{user.id}"
            )
        ]
    ])

    # إرسال صورة العربية للأدمن
    if d.get("photo_id"):

        await ctx.bot.send_photo(
            chat_id=ADMIN_CHAT_ID,
            photo=d["photo_id"]
        )

    # إرسال تفاصيل الحجز
    await ctx.bot.send_message(
        chat_id=ADMIN_CHAT_ID,
        text=booking,
        reply_markup=confirm_kb
    )

    # حفظ البيانات
    save_booking([
        datetime.now().strftime("%Y-%m-%d %H:%M"),
        d["name"],
        d["phone"],
        d["vehicle"],
        d["problem"],
        d["branch"],
        d["appointment"],
        user.username or "",
        d.get("photo_id", "")
    ])

    # مسح بيانات الحجز
    ctx.user_data.clear()

    # إبلاغ العميل
    await ctx.bot.send_message(
        chat_id=user.id,
        text=(
            "✅ تم استلام طلب الحجز بنجاح.\n\n"
            "هنراجع طلبك وهنكلمك لتأكيد الميعاد.\n"
            "شكرًا لثقتك في شركة الوجيه 🚛"
        ),
        reply_markup=main_menu()
    )


# ==============================
# استقبال الصور
# ==============================

async def receive_photo(
    update: Update,
    ctx: ContextTypes.DEFAULT_TYPE
):

    if ctx.user_data.get("step") != "photo":
        return

    photo = update.message.photo[-1]

    ctx.user_data["photo_id"] = photo.file_id

    await update.message.reply_text(
        "✅ تم استلام صورة العربية بنجاح.\n"
        "جاري إرسال طلب الحجز..."
    )

    try:

        await send_booking(
            ctx,
            update.effective_user
        )

    except Exception as e:

        print(f"Booking Error: {e}")

        await update.message.reply_text(
            "⚠️ حصل خطأ أثناء إرسال الحجز.\n"
            "من فضلك حاول مرة أخرى أو تواصل مع أقرب فرع."
        )


# ==============================
# التعامل مع الأزرار
# ==============================

async def buttons(
    update: Update,
    ctx: ContextTypes.DEFAULT_TYPE
):

    q = update.callback_query
    d = q.data

    # تأكيد الحجز للأدمن
    if d.startswith("ok:"):

        if q.from_user.id != ADMIN_USER_ID:

            await q.answer(
                "غير مسموح لك بتأكيد الحجز.",
                show_alert=True
            )
            return

        await q.answer()

        customer_id = int(d.split(":")[1])

        try:

            await ctx.bot.send_message(
                chat_id=customer_id,
                text=(
                    "✅ تم تأكيد موعدك في شركة الوجيه.\n\n"
                    "هنكون في انتظارك.\n"
                    "ولو احتجت تغيّر الميعاد كلم أقرب فرع."
                )
            )

        except Exception as e:

            print(f"Customer Notification Error: {e}")

            await q.message.reply_text(
                "⚠️ تعذر إبلاغ العميل.\n"
                "تأكد أنه بدأ محادثة مع البوت ولم يحظره.\n"
                f"رقم العميل: {customer_id}"
            )
            return

        try:

            await q.edit_message_text(
                (q.message.text or "") +
                "\n\n✅ تم تأكيد الحجز وإبلاغ العميل.",
                reply_markup=None
            )

        except Exception as e:

            print(f"Admin Message Edit Error: {e}")

            await q.message.reply_text(
                "تم إبلاغ العميل بنجاح، لكن تعذر تعديل رسالة الحجز."
            )

        return

    await q.answer()

    # عرض الفروع
    if d == "branches":

        text = "📍 فروع الشركة:\n\n" + "\n\n".join(
            f"*{name}*\n" +
            "\n".join(f"📞 {p}" for p in phones)
            for name, phones in BRANCHES.values()
        )

        await q.message.reply_text(
            text,
            parse_mode="Markdown"
        )

    # مواعيد العمل
    elif d == "hours":

        await q.message.reply_text(
            f"🕘 مواعيد العمل:\n{WORKING_HOURS}"
        )

    # الاستفسار عن الخدمات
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
            InlineKeyboardButton(
                "🌐 زور موقعنا",
                url=WEBSITE
            )
        ])

        await q.message.reply_text(
            "للاستفسار عن الخدمات كلم أي فرع على الواتساب 👇",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    # بدء الحجز
    elif d == "book":

        ctx.user_data.clear()
        ctx.user_data["step"] = "vehicle"

        kb = [
            [
                InlineKeyboardButton(
                    vehicle,
                    callback_data=f"veh:{key}"
                )
            ]
            for key, vehicle in VEHICLES.items()
        ]

        kb.append([
            InlineKeyboardButton(
                "عربية ملاكي / ميكروباص / غير كده",
                callback_data="veh:other"
            )
        ])

        await q.message.reply_text(
            "🚛 نوع العربية إيه؟",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    # اختيار نوع السيارة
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
            "🔧 اكتب مشكلة العربية أو الصيانة المطلوبة.\n\n"
            "مثال: منظم الهواء بيسرب."
        )

    # اختيار الفرع
    elif d.startswith("br:"):

        key = d.split(":")[1]

        if key not in BRANCHES:
            return

        ctx.user_data["branch"] = BRANCHES[key][0]
        ctx.user_data["step"] = "when"

        await q.message.reply_text(
            "🕘 تحب الميعاد إمتى؟\n"
            "اكتب اليوم والوقت المناسب لك.\n\n"
            "مثال: بكرة الساعة 10 صباحًا."
        )

    # تخطي الصورة
    elif d == "skip_photo":

        if ctx.user_data.get("step") != "photo":
            return

        try:

            await send_booking(
                ctx,
                q.from_user
            )

        except Exception as e:

            print(f"Booking Error: {e}")

            await q.message.reply_text(
                "⚠️ حصل خطأ أثناء إرسال الحجز.\n"
                "حاول مرة أخرى أو تواصل مع الفرع."
            )


# ==============================
# استقبال الرسائل النصية
# ==============================

async def text(
    update: Update,
    ctx: ContextTypes.DEFAULT_TYPE
):

    step = ctx.user_data.get("step")
    msg = update.message.text.strip()
    u = update.effective_user

    if not step:

        await update.message.reply_text(
            "اختار من القايمة:",
            reply_markup=main_menu()
        )

    # وصف المشكلة
    elif step == "problem":

        if len(msg) < 5:

            await update.message.reply_text(
                "❌ وصف المشكلة قصير جدًا.\n"
                "من فضلك وضح المشكلة بشكل أكبر."
            )
            return

        if len(msg) > 500:

            await update.message.reply_text(
                "❌ وصف المشكلة طويل جدًا.\n"
                "اختصر المشكلة في 500 حرف."
            )
            return

        ctx.user_data["problem"] = msg
        ctx.user_data["step"] = "name"

        await update.message.reply_text(
            "👤 اسمك إيه؟"
        )

    # الاسم
    elif step == "name":

        valid, result = validate_name(msg)

        if not valid:

            await update.message.reply_text(result)
            return

        ctx.user_data["name"] = result
        ctx.user_data["step"] = "phone"

        await update.message.reply_text(
            "📞 رقم موبايلك للتواصل؟\n\n"
            "مثال: 01012345678"
        )

    # رقم الهاتف
    elif step == "phone":

        valid, result = validate_phone(msg)

        if not valid:

            await update.message.reply_text(
                result + "\n\nحاول تكتب الرقم مرة تانية."
            )
            return

        ctx.user_data["phone"] = result
        ctx.user_data["step"] = "branch"

        kb = [
            [
                InlineKeyboardButton(
                    name,
                    callback_data=f"br:{key}"
                )
            ]
            for key, (name, phones) in BRANCHES.items()
        ]

        await update.message.reply_text(
            "📍 تحب تحجز في أنهي فرع؟",
            reply_markup=InlineKeyboardMarkup(kb)
        )

    # الموعد
    elif step == "when":

        if len(msg) < 3:

            await update.message.reply_text(
                "❌ الموعد غير واضح.\n"
                "اكتب اليوم والوقت المناسب لك."
            )
            return

        if len(msg) > 100:

            await update.message.reply_text(
                "❌ الموعد طويل جدًا، اختصره من فضلك."
            )
            return

        ctx.user_data["appointment"] = msg
        ctx.user_data["step"] = "photo"

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "⏭ تخطي وإرسال الحجز",
                    callback_data="skip_photo"
                )
            ]
        ])

        await update.message.reply_text(
            "📸 من فضلك ابعت صورة للعربية أو الجزء التالف.\n\n"
            "الصورة اختيارية، وتقدر تتخطى الخطوة.",
            reply_markup=keyboard
        )

    # لو العميل كتب نص بدل الصورة
    elif step == "photo":

        await update.message.reply_text(
            "📸 من فضلك ابعت صورة للعربية.\n\n"
            "أو اضغط على زر تخطي وإرسال الحجز."
        )


# ==============================
# تشغيل البوت
# ==============================

def main():

    app = Application.builder().token(TOKEN).build()

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    app.add_handler(
        MessageHandler(
            filters.PHOTO,
            receive_photo
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text
        )
    )

    print("El Wageeh Bot Started Successfully!")

    app.run_polling()


if __name__ == "__main__":
    main()
