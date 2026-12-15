
import os
import re
import sqlite3
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

from openai import AsyncOpenAI


# =========================================================
# 1. إعدادات التشغيل
# =========================================================

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", str(ADMIN_CHAT_ID)))

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip()

ai_client = (
    AsyncOpenAI(
        api_key=OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1",
        default_headers={
            "HTTP-Referer": "https://elwgeh.vercel.app/home",
            "X-Title": "El Wageeh Telegram Bot"
        },
        timeout=60.0,
        max_retries=2
    )
    if OPENROUTER_API_KEY else None
)

WEBSITE = "https://elwgeh.vercel.app/home"

DB_PATH = os.getenv("DB_PATH", "elwageeh.db")
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

TZ = ZoneInfo("Africa/Cairo")

WORKING_HOURS = (
    "من السبت إلى الخميس، من 9 صباحًا إلى 8 مساءً. "
    "الجمعة إجازة."
)

OPEN_HOUR = 9
CLOSE_HOUR = 20
SLOT_HOURS = list(range(OPEN_HOUR, CLOSE_HOUR))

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

STATUSES = {
    "pending": "قيد المراجعة",
    "confirmed": "تم تأكيد الحجز",
    "arrived": "وصلت السيارة للفرع",
    "working": "جاري الصيانة",
    "parts": "في انتظار قطع الغيار",
    "done": "تم الانتهاء من الصيانة",
    "delivered": "تم تسليم السيارة",
    "cancelled": "تم إلغاء الحجز",
}

SOCIAL_LINKS = {
    "instagram": "https://www.instagram.com/elwag.eh/",
    "facebook": "https://web.facebook.com/profile.php?id=61596075775440&locale=ar_AR",
    "youtube": "https://www.youtube.com/@elwageh-v1o",
    "tiktok": "https://tiktok.com/@elwageh356",
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

log = logging.getLogger("elwageeh")


# =========================================================
# 2. قاعدة البيانات
# =========================================================

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db():
    folder = os.path.dirname(DB_PATH)

    if folder:
        os.makedirs(folder, exist_ok=True)

    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            customer_id INTEGER NOT NULL,
            username TEXT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            vehicle TEXT NOT NULL,
            problem TEXT NOT NULL,
            branch_key TEXT NOT NULL,
            branch_name TEXT NOT NULL,
            appointment_date TEXT NOT NULL,
            appointment_time TEXT NOT NULL,
            photo_id TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            admin_note TEXT,
            invoice_amount REAL,
            invoice_details TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_bookings_customer
        ON bookings(customer_id);

        CREATE INDEX IF NOT EXISTS idx_bookings_date_branch
        ON bookings(branch_key, appointment_date, appointment_time);

        CREATE TABLE IF NOT EXISTS admin_states (
            admin_id INTEGER PRIMARY KEY,
            action TEXT NOT NULL,
            booking_id INTEGER NOT NULL
        );
        """)


def now_str():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def create_booking(data, user):
    with db() as con:
        occupied = con.execute("""
            SELECT id FROM bookings
            WHERE branch_key=?
            AND appointment_date=?
            AND appointment_time=?
            AND status != 'cancelled'
        """, (
            data["branch_key"],
            data["appointment_date"],
            data["appointment_time"]
        )).fetchone()

        if occupied:
            return None

        cur = con.execute("""
            INSERT INTO bookings (
                created_at, customer_id, username, name, phone,
                vehicle, problem, branch_key, branch_name,
                appointment_date, appointment_time, photo_id,
                status, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (
            now_str(),
            user.id,
            user.username or "",
            data["name"],
            data["phone"],
            data["vehicle"],
            data["problem"],
            data["branch_key"],
            data["branch_name"],
            data["appointment_date"],
            data["appointment_time"],
            data.get("photo_id"),
            now_str()
        ))

        return cur.lastrowid


def get_booking(booking_id):
    with db() as con:
        return con.execute(
            "SELECT * FROM bookings WHERE id=?",
            (booking_id,)
        ).fetchone()


def update_status(booking_id, status):
    with db() as con:
        con.execute("""
            UPDATE bookings
            SET status=?, updated_at=?
            WHERE id=?
        """, (status, now_str(), booking_id))


def set_admin_state(admin_id, action, booking_id):
    with db() as con:
        con.execute("""
            INSERT INTO admin_states(admin_id, action, booking_id)
            VALUES (?, ?, ?)
            ON CONFLICT(admin_id)
            DO UPDATE SET
                action=excluded.action,
                booking_id=excluded.booking_id
        """, (admin_id, action, booking_id))


def get_admin_state(admin_id):
    with db() as con:
        return con.execute(
            "SELECT * FROM admin_states WHERE admin_id=?",
            (admin_id,)
        ).fetchone()


def clear_admin_state(admin_id):
    with db() as con:
        con.execute(
            "DELETE FROM admin_states WHERE admin_id=?",
            (admin_id,)
        )


def get_customer_bookings(customer_id, limit=10):
    with db() as con:
        return con.execute("""
            SELECT * FROM bookings
            WHERE customer_id=?
            ORDER BY id DESC LIMIT ?
        """, (customer_id, limit)).fetchall()


def available_slots(branch_key, day):
    with db() as con:
        taken = {
            row["appointment_time"]
            for row in con.execute("""
                SELECT appointment_time FROM bookings
                WHERE branch_key=?
                AND appointment_date=?
                AND status!='cancelled'
            """, (branch_key, day.isoformat())).fetchall()
        }

    slots = []
    current = datetime.now(TZ)
    today = current.date()

    for hour in SLOT_HOURS:
        label = f"{hour:02d}:00"

        if day == today and hour <= current.hour:
            continue

        if label not in taken:
            slots.append(label)

    return slots


# =========================================================
# 3. أدوات مساعدة
# =========================================================

def is_admin(user_id):
    return user_id == ADMIN_USER_ID


def wa_link(phone):
    return f"https://wa.me/20{phone.lstrip('0')}"


def validate_phone(phone):
    phone = phone.translate(
        str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    )

    phone = re.sub(r"[\s\-()]", "", phone)

    if phone.startswith("+20"):
        phone = phone[3:]
    elif phone.startswith("0020"):
        phone = phone[4:]
    elif phone.startswith("20") and len(phone) > 11:
        phone = phone[2:]

    if not phone.isdigit():
        return False, "❌ رقم الموبايل لازم يحتوي على أرقام فقط."

    if len(phone) != 11:
        return False, "❌ رقم الموبايل لازم يكون 11 رقم."

    if not phone.startswith(("010", "011", "012", "015")):
        return False, "❌ الرقم المصري يجب أن يبدأ بـ 010 أو 011 أو 012 أو 015."

    return True, phone


def validate_name(name):
    name = name.strip()

    if len(name) < 3 or len(name) > 60:
        return False, "❌ الاسم يجب أن يكون من 3 إلى 60 حرفًا."

    if not re.fullmatch(r"[\u0600-\u06FFa-zA-Z\s]+", name):
        return False, "❌ الاسم يجب أن يحتوي على حروف عربية أو إنجليزية فقط."

    return True, name


def parse_date(value):
    try:
        day = datetime.strptime(value.strip(), "%Y-%m-%d").date()
        today = datetime.now(TZ).date()

        if day < today or day > today + timedelta(days=30):
            return None

        if day.weekday() == 4:
            return None

        return day

    except ValueError:
        return None


def booking_text(b):
    return (
        f"🔧 حجز رقم #{b['id']}\n\n"
        f"👤 الاسم: {b['name']}\n"
        f"📞 الموبايل: {b['phone']}\n"
        f"🚛 العربية: {b['vehicle']}\n"
        f"🔧 المشكلة: {b['problem']}\n"
        f"📍 الفرع: {b['branch_name']}\n"
        f"🗓 التاريخ: {b['appointment_date']}\n"
        f"🕘 الوقت: {b['appointment_time']}\n"
        f"📌 الحالة: {STATUSES.get(b['status'], b['status'])}\n"
        f"💬 تليجرام: @{b['username'] or 'غير متاح'}\n"
        f"🆔 Telegram ID: {b['customer_id']}"
    )


def admin_booking_keyboard(booking_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ تأكيد",
                callback_data=f"b:confirm:{booking_id}"
            ),
            InlineKeyboardButton(
                "🔄 حالة الصيانة",
                callback_data=f"b:status:{booking_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "🗓 تعديل الموعد",
                callback_data=f"b:reschedule:{booking_id}"
            ),
            InlineKeyboardButton(
                "❌ إلغاء",
                callback_data=f"b:cancel:{booking_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "🧾 تسجيل فاتورة",
                callback_data=f"b:invoice:{booking_id}"
            )
        ]
    ])


# =========================================================
# 4. القوائم الرئيسية وصفحات السوشيال ميديا
# =========================================================

def main_menu():
    keyboard = [
        [
            KeyboardButton("🔧 حجز موعد إصلاح"),
            KeyboardButton("📋 حجوزاتي ومتابعة الصيانة")
        ],
        [
            KeyboardButton("🤖 تحدث مع المساعد الذكي"),
            KeyboardButton("💬 استفسار عن الخدمات")
        ],
        [
            KeyboardButton("📍 الفروع وأرقام التواصل"),
            KeyboardButton("🕘 مواعيد العمل")
        ],
        [
            KeyboardButton("🌐 صفحاتنا"),
            KeyboardButton("🌍 زور موقعنا")
        ]
    ]

    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
        input_field_placeholder="اختار الخدمة اللي محتاجها..."
    )


def pages_menu():
    keyboard = [
        [
            KeyboardButton("📸 Instagram"),
            KeyboardButton("📘 Facebook")
        ],
        [
            KeyboardButton("▶️ YouTube"),
            KeyboardButton("🎵 TikTok")
        ],
        [
            KeyboardButton("🔙 رجوع")
        ]
    ]

    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
        input_field_placeholder="اختار صفحة من صفحاتنا..."
    )


def admin_menu():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📋 آخر الحجوزات",
                callback_data="admin:list"
            )
        ],
        [
            InlineKeyboardButton(
                "📊 الإحصائيات",
                callback_data="admin:stats"
            )
        ],
        [
            InlineKeyboardButton(
                "📤 تصدير Excel",
                callback_data="admin:export"
            )
        ]
    ])


async def handle_menu_text(update, ctx, msg):
    """
    التعامل مع أزرار Reply Keyboard.
    ترجع True إذا تم التعامل مع الزر.
    """

    # -------------------------
    # قائمة صفحاتنا
    # -------------------------

    if msg == "🌐 صفحاتنا":
        ctx.user_data["menu_page"] = "pages"

        await update.message.reply_text(
            "🌐 صفحات شركة الوجيه الرسمية:\n\n"
            "اختار المنصة اللي تحب تزورنا عليها:",
            reply_markup=pages_menu()
        )
        return True

    # -------------------------
    # الرجوع للقائمة الرئيسية
    # -------------------------

    if msg == "🔙 رجوع":
        ctx.user_data.pop("menu_page", None)

        await update.message.reply_text(
            "🏠 رجعناك للقائمة الرئيسية.\n"
            "اختار الخدمة اللي محتاجها:",
            reply_markup=main_menu()
        )
        return True

    # -------------------------
    # روابط السوشيال ميديا
    # -------------------------

    if ctx.user_data.get("menu_page") == "pages":

        links = {
            "📸 Instagram": SOCIAL_LINKS["instagram"],
            "📘 Facebook": SOCIAL_LINKS["facebook"],
            "▶️ YouTube": SOCIAL_LINKS["youtube"],
            "🎵 TikTok": SOCIAL_LINKS["tiktok"]
        }

        if msg in links:
            await update.message.reply_text(
                f"🌐 رابط الصفحة:\n{links[msg]}",
                reply_markup=pages_menu()
            )
            return True

    # -------------------------
    # القائمة الرئيسية
    # -------------------------

    menu_actions = {
        "🔧 حجز موعد إصلاح": "book",
        "📋 حجوزاتي ومتابعة الصيانة": "mybookings",
        "🤖 تحدث مع المساعد الذكي": "ai_chat",
        "💬 استفسار عن الخدمات": "inquiry",
        "📍 الفروع وأرقام التواصل": "branches",
        "🕘 مواعيد العمل": "hours",
        "🌍 زور موقعنا": "website"
    }

    if msg not in menu_actions:
        return False

    # الضغط على أي زر رئيسي ينهي وضع صفحاتنا
    ctx.user_data.pop("menu_page", None)

    action = menu_actions[msg]

    if action == "book":
        await begin_booking_from_message(update, ctx)
        return True

    if action == "mybookings":
        await my_bookings(update, ctx)
        return True

    if action == "ai_chat":
        await start_ai(update, ctx)
        return True

    if action == "inquiry":
        await show_inquiry(update, ctx)
        return True

    if action == "branches":
        await show_branches(update, ctx)
        return True

    if action == "hours":
        await update.message.reply_text(
            f"🕘 مواعيد العمل:\n{WORKING_HOURS}",
            reply_markup=main_menu()
        )
        return True

    if action == "website":
        await update.message.reply_text(
            f"🌍 الموقع الرسمي لشركة الوجيه:\n{WEBSITE}",
            reply_markup=main_menu()
        )
        return True

    return False


async def begin_booking_from_message(update, ctx):
    class FakeQuery:
        message = update.message

    await begin_booking(FakeQuery(), ctx)


async def show_inquiry(update, ctx):
    keyboard = [
        [
            InlineKeyboardButton(
                f"💬 {name}",
                url=wa_link(phones[0])
            )
        ]
        for name, phones in BRANCHES.values()
    ]

    keyboard.append([
        InlineKeyboardButton(
            "🌐 زور موقعنا",
            url=WEBSITE
        )
    ])

    await update.message.reply_text(
        "للاستفسار عن الخدمات كلم أي فرع على الواتساب 👇",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_branches(update, ctx):
    txt = "📍 فروع الشركة:\n\n"

    for name, phones in BRANCHES.values():
        txt += (
            f"{name}\n"
            + "\n".join(f"📞 {p}" for p in phones)
            + "\n\n"
        )

    await update.message.reply_text(
        txt,
        reply_markup=main_menu()
    )


# =========================================================
# 5. الذكاء الاصطناعي AI - OpenRouter
# =========================================================

AI_SYSTEM_PROMPT = """
أنت المساعد الذكي الرسمي لشركة الوجيه لمنظمات الهواء في النقل الثقيل.

تحدث مع العملاء باللغة العربية المصرية البسيطة والمهذبة.
يمكنك الرد باللغة الإنجليزية إذا بدأ العميل بالإنجليزية.

معلومات الشركة:

- الشركة متخصصة في إصلاح وصيانة منظمات الهواء للعربيات النقل الثقيل.
- أنواع السيارات: تريلا، قلاب، لوري ونقل ثقيل، رأس جرار.
- لا تدّعِ أن الشركة تقدم خدمات غير مذكورة في المعلومات المتاحة.
- لا تؤكد أي موعد حجز بنفسك.
- إذا أراد العميل الحجز، وجّهه إلى زر حجز موعد إصلاح في القائمة.
- إذا أراد متابعة الحجز، وجّهه إلى حجوزاتي ومتابعة الصيانة.
- لا تخترع أسعارًا أو عروضًا أو مواعيد أو معلومات فنية غير مؤكدة.
- عند السؤال عن الأسعار، اطلب منه التواصل مع الفرع.
- عند السؤال عن الفروع، استخدم البيانات التالية:

فرع القاهرة - شبرا:
01140663055
01140663050

فرع كفر الزيات:
01140663045
01270551578

فرع ميت غمر:
01140663048
01210222577

فرع الإسكندرية:
01140663059
01289953990

مواعيد العمل:
من السبت إلى الخميس من 9 صباحًا إلى 8 مساءً.
الجمعة إجازة.

الموقع:
https://elwgeh.vercel.app/home

كن واضحًا ومختصرًا ومفيدًا.
"""


async def ai_reply(update, ctx):
    if not ai_client:
        await update.message.reply_text(
            "⚠️ المساعد الذكي غير مفعل حاليًا.\n"
            "يرجى التواصل مع إدارة الشركة.",
            reply_markup=main_menu()
        )
        return

    user_text = (update.message.text or "").strip()

    if not user_text:
        return

    history = ctx.user_data.setdefault("ai_history", [])

    history.append({
        "role": "user",
        "content": user_text
    })

    history = history[-12:]
    ctx.user_data["ai_history"] = history

    try:
        log.info(
            "Sending AI request through OpenRouter. Model: %s",
            OPENROUTER_MODEL
        )

        response = await ai_client.chat.completions.create(
            model=OPENROUTER_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": AI_SYSTEM_PROMPT
                },
                *history
            ],
            temperature=0.5,
            max_tokens=700
        )

        if not response.choices:
            raise ValueError("OpenRouter returned no choices")

        answer = response.choices[0].message.content

        if not answer:
            answer = "معلش، مقدرتش أجهز رد دلوقتي. حاول مرة تانية."

        history.append({
            "role": "assistant",
            "content": answer
        })

        ctx.user_data["ai_history"] = history[-12:]

        await update.message.reply_text(
            answer,
            reply_markup=main_menu()
        )

    except Exception as exc:
        log.exception("OpenRouter AI request failed: %s", exc)

        await update.message.reply_text(
            "حصلت مشكلة أثناء الاتصال بالمساعد الذكي.\n"
            "حاول مرة تانية بعد قليل.",
            reply_markup=main_menu()
        )


async def start_ai(update, ctx):
    if not ai_client:
        await update.message.reply_text(
            "⚠️ المساعد الذكي غير مفعل.\n"
            "يرجى ضبط OPENROUTER_API_KEY في Railway.",
            reply_markup=main_menu()
        )
        return

    ctx.user_data.clear()
    ctx.user_data["ai_mode"] = True
    ctx.user_data["ai_history"] = []

    await update.message.reply_text(
        "🤖 أهلاً بيك في المساعد الذكي لشركة الوجيه!\n\n"
        "تقدر تسألني عن خدمات الشركة والفروع ومواعيد العمل "
        "وأنواع السيارات.\n\n"
        "اكتب سؤالك وأنا هساعدك.\n\n"
        "للخروج من المحادثة اضغط على أي زر من القائمة الرئيسية.",
        reply_markup=main_menu()
    )


async def stop_ai(update, ctx):
    ctx.user_data.pop("ai_mode", None)
    ctx.user_data.pop("ai_history", None)

    await update.message.reply_text(
        "تم إنهاء المحادثة مع المساعد الذكي.",
        reply_markup=main_menu()
    )


# =========================================================
# 6. الإشعارات
# =========================================================

async def notify_customer(ctx, booking, message):
    try:
        await ctx.bot.send_message(
            chat_id=booking["customer_id"],
            text=message
        )
        return True

    except Exception as exc:
        log.warning(
            "Could not notify customer %s: %s",
            booking["customer_id"],
            exc
        )
        return False


async def send_booking_to_admin(ctx, booking_id):
    b = get_booking(booking_id)

    if not b:
        return

    if b["photo_id"]:
        await ctx.bot.send_photo(
            chat_id=ADMIN_CHAT_ID,
            photo=b["photo_id"],
            caption=f"📸 صورة السيارة للحجز #{booking_id}"
        )

    await ctx.bot.send_message(
        chat_id=ADMIN_CHAT_ID,
        text=booking_text(b),
        reply_markup=admin_booking_keyboard(booking_id)
    )


# =========================================================
# 7. بداية البوت والحجز
# =========================================================

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()

    await update.message.reply_text(
        "أهلاً بيك في شركة الوجيه لمنظمات الهواء في النقل الثقيل 🚛\n\n"
        "بنعمل إصلاح وصيانة للعربيات النقل الثقيل فقط.\n"
        f"🕘 مواعيد العمل: {WORKING_HOURS}\n\n"
        "تحب نساعدك في إيه؟",
        reply_markup=main_menu()
    )


async def begin_booking(q, ctx):
    ctx.user_data.clear()
    ctx.user_data["step"] = "vehicle"

    keyboard = [
        [
            InlineKeyboardButton(
                vehicle,
                callback_data=f"veh:{key}"
            )
        ]
        for key, vehicle in VEHICLES.items()
    ]

    keyboard.append([
        InlineKeyboardButton(
            "ملاكي / ميكروباص / غير ذلك",
            callback_data="veh:other"
        )
    ])

    await q.message.reply_text(
        "🚛 اختار نوع العربية:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_date_options(q, ctx):
    keyboard = []
    today = datetime.now(TZ).date()

    for offset in range(0, 15):
        day = today + timedelta(days=offset)

        if day.weekday() == 4:
            continue

        label = day.strftime("%Y-%m-%d")

        keyboard.append([
            InlineKeyboardButton(
                day.strftime("%A %Y-%m-%d"),
                callback_data=f"date:{label}"
            )
        ])

    await q.message.reply_text(
        "🗓 اختار يوم الحجز.\n"
        "المواعيد متاحة خلال الـ15 يوم القادمة، والجمعة إجازة:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_slots(q, ctx, day_text):
    branch = ctx.user_data.get("branch_key")
    day = parse_date(day_text)

    if not branch or not day:
        await q.message.reply_text(
            "❌ التاريخ غير متاح. ابدأ الحجز من جديد.",
            reply_markup=main_menu()
        )
        ctx.user_data.clear()
        return

    slots = available_slots(branch, day)

    if not slots:
        await q.message.reply_text(
            "للأسف كل مواعيد اليوم محجوزة. اختار يومًا آخر."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                f"🕘 {slot}",
                callback_data=f"time:{slot}"
            )
        ]
        for slot in slots
    ]

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ اختيار يوم آخر",
            callback_data="choose_date"
        )
    ])

    await q.message.reply_text(
        f"المواعيد المتاحة يوم {day_text} في {BRANCHES[branch][0]}:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    ctx.user_data["appointment_date"] = day_text


async def finalize_booking(update, ctx):
    user = update.effective_user
    data = ctx.user_data

    booking_id = create_booking(data, user)

    if booking_id is None:
        await update.effective_message.reply_text(
            "⚠️ الموعد ده اتحجز للتو من عميل آخر. اختار موعدًا مختلفًا."
        )
        ctx.user_data["step"] = "date"
        return

    ctx.user_data.clear()

    await update.effective_message.reply_text(
        f"✅ تم استلام طلبك بنجاح.\n\n"
        f"رقم الحجز: #{booking_id}\n"
        "الحالة: قيد المراجعة.\n"
        "هنراجع طلبك وهنكلمك لتأكيد الحجز.\n\n"
        "تقدر تتابع طلبك من زر حجوزاتي ومتابعة الصيانة.",
        reply_markup=main_menu()
    )

    try:
        await send_booking_to_admin(ctx, booking_id)

    except Exception:
        log.exception("Failed to send booking to admin")

        await update.effective_message.reply_text(
            "⚠️ تم حفظ الحجز، لكن تعذر إرسال إشعار للأدمن. "
            "راجع إعدادات ADMIN_CHAT_ID."
        )


# =========================================================
# 8. استقبال الصور والرسائل
# =========================================================

async def receive_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.user_data.get("step") != "photo":
        return

    ctx.user_data["photo_id"] = update.message.photo[-1].file_id

    await update.message.reply_text(
        "✅ استلمنا صورة العربية."
    )

    await finalize_booking(update, ctx)


async def text_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = (update.message.text or "").strip()
    step = ctx.user_data.get("step")

    # -----------------------------------------------------
    # إجراءات الأدمن النصية لها الأولوية
    # حتى لا تتعارض مع أزرار القائمة
    # -----------------------------------------------------

    if is_admin(update.effective_user.id):
        state = get_admin_state(update.effective_user.id)

        if state:
            b = get_booking(state["booking_id"])

            if not b:
                clear_admin_state(update.effective_user.id)
                await update.message.reply_text("الحجز غير موجود.")
                return

            if state["action"] == "reschedule":

                match = re.fullmatch(
                    r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})",
                    msg
                )

                day = parse_date(match.group(1)) if match else None
                slot = match.group(2) if match else ""

                if not day or slot not in [
                    f"{h:02d}:00" for h in SLOT_HOURS
                ]:
                    await update.message.reply_text(
                        "❌ صيغة غير صحيحة أو الموعد خارج ساعات العمل.\n"
                        "اكتب مثلًا: 2026-12-20 10:00"
                    )
                    return

                with db() as con:
                    occupied = con.execute("""
                        SELECT id FROM bookings
                        WHERE branch_key=?
                        AND appointment_date=?
                        AND appointment_time=?
                        AND status!='cancelled'
                        AND id!=?
                    """, (
                        b["branch_key"],
                        day.isoformat(),
                        slot,
                        b["id"]
                    )).fetchone()

                    if occupied:
                        await update.message.reply_text(
                            "❌ الموعد محجوز بالفعل. ابعت موعدًا آخر."
                        )
                        return

                    con.execute("""
                        UPDATE bookings
                        SET appointment_date=?,
                            appointment_time=?,
                            updated_at=?
                        WHERE id=?
                    """, (
                        day.isoformat(),
                        slot,
                        now_str(),
                        b["id"]
                    ))

                clear_admin_state(update.effective_user.id)

                updated = get_booking(b["id"])

                await notify_customer(
                    ctx,
                    updated,
                    f"🗓 تم تعديل موعد حجزك رقم #{b['id']}.\n"
                    f"الموعد الجديد: {day.isoformat()} الساعة {slot}.\n"
                    f"الفرع: {b['branch_name']}"
                )

                await update.message.reply_text(
                    "✅ تم تعديل الموعد وإبلاغ العميل."
                )
                return

            if state["action"] == "invoice":

                parts = msg.split("|", 1)

                try:
                    amount = float(
                        parts[0].strip().replace(",", "")
                    )

                    if amount < 0:
                        raise ValueError

                except ValueError:
                    await update.message.reply_text(
                        "❌ اكتب المبلغ رقمًا صحيحًا، "
                        "ويمكن إضافة التفاصيل بعد |"
                    )
                    return

                details = (
                    parts[1].strip()
                    if len(parts) > 1
                    else "تكلفة الصيانة"
                )

                with db() as con:
                    con.execute("""
                        UPDATE bookings
                        SET invoice_amount=?,
                            invoice_details=?,
                            updated_at=?
                        WHERE id=?
                    """, (
                        amount,
                        details,
                        now_str(),
                        b["id"]
                    ))

                clear_admin_state(update.effective_user.id)

                await notify_customer(
                    ctx,
                    get_booking(b["id"]),
                    f"🧾 فاتورة صيانة الحجز #{b['id']}\n\n"
                    f"التفاصيل: {details}\n"
                    f"الإجمالي: {amount:,.2f} جنيه\n\n"
                    "للاستفسار تواصل مع الفرع."
                )

                await update.message.reply_text(
                    "✅ تم حفظ الفاتورة وإرسالها للعميل."
                )
                return

    # -----------------------------------------------------
    # التعامل مع أزرار القائمة
    # قبل وضع الذكاء الاصطناعي وخطوات الحجز
    # -----------------------------------------------------

    if await handle_menu_text(update, ctx, msg):
        return

    # -----------------------------------------------------
    # المحادثة الذكية
    # -----------------------------------------------------

    if ctx.user_data.get("ai_mode"):
        await ai_reply(update, ctx)
        return

    # -----------------------------------------------------
    # خطوات الحجز
    # -----------------------------------------------------

    step = ctx.user_data.get("step")

    if not step:
        await update.message.reply_text(
            "اختار من القائمة:",
            reply_markup=main_menu()
        )
        return

    if step == "problem":

        if len(msg) < 5 or len(msg) > 500:
            await update.message.reply_text(
                "❌ اكتب وصفًا للمشكلة من 5 إلى 500 حرف."
            )
            return

        ctx.user_data["problem"] = msg
        ctx.user_data["step"] = "name"

        await update.message.reply_text(
            "👤 اكتب اسمك بالكامل:"
        )

    elif step == "name":

        valid, result = validate_name(msg)

        if not valid:
            await update.message.reply_text(result)
            return

        ctx.user_data["name"] = result
        ctx.user_data["step"] = "phone"

        await update.message.reply_text(
            "📞 اكتب رقم موبايلك، مثال: 01012345678"
        )

    elif step == "phone":

        valid, result = validate_phone(msg)

        if not valid:
            await update.message.reply_text(result)
            return

        ctx.user_data["phone"] = result
        ctx.user_data["step"] = "branch"

        keyboard = [
            [
                InlineKeyboardButton(
                    name,
                    callback_data=f"br:{key}"
                )
            ]
            for key, (name, phones) in BRANCHES.items()
        ]

        await update.message.reply_text(
            "📍 اختار الفرع:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif step == "photo":

        await update.message.reply_text(
            "📸 ابعت صورة للعربية أو اضغط تخطي الصورة لإرسال الحجز.",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⏭ تخطي الصورة",
                        callback_data="skip_photo"
                    )
                ]
            ])
        )


# =========================================================
# 9. حجوزات العملاء
# =========================================================

async def my_bookings(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = get_customer_bookings(update.effective_user.id)

    if not rows:
        await update.message.reply_text(
            "مافيش حجوزات مسجلة لحسابك حاليًا.",
            reply_markup=main_menu()
        )
        return

    for b in rows:
        await update.message.reply_text(
            f"الحجز #{b['id']}\n"
            f"📍 {b['branch_name']}\n"
            f"🗓 {b['appointment_date']} - {b['appointment_time']}\n"
            f"📌 الحالة: {STATUSES.get(b['status'], b['status'])}\n"
            + (
                f"🧾 الفاتورة: {b['invoice_amount']:,.2f} جنيه"
                if b["invoice_amount"] is not None
                else ""
            ),
            reply_markup=main_menu()
        )


async def status_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text(
            "استخدم الأمر بالشكل ده: /status 123"
        )
        return

    b = get_booking(int(ctx.args[0]))

    if not b or (
        b["customer_id"] != update.effective_user.id
        and not is_admin(update.effective_user.id)
    ):
        await update.message.reply_text(
            "الحجز غير موجود أو غير تابع لحسابك."
        )
        return

    await update.message.reply_text(
        f"حالة الحجز #{b['id']}: "
        f"{STATUSES.get(b['status'], b['status'])}\n"
        f"الموعد: {b['appointment_date']} الساعة {b['appointment_time']}\n"
        f"الفرع: {b['branch_name']}",
        reply_markup=main_menu()
    )


# =========================================================
# 10. لوحة الأدمن والتقارير
# =========================================================

async def admin_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text(
            "غير مسموح لك باستخدام لوحة الإدارة."
        )
        return

    await update.message.reply_text(
        "🛠 لوحة إدارة شركة الوجيه",
        reply_markup=admin_menu()
    )


async def send_admin_list(message, limit=10):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM bookings ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()

    if not rows:
        await message.reply_text("لا توجد حجوزات حتى الآن.")
        return

    for b in rows:
        await message.reply_text(
            booking_text(b),
            reply_markup=admin_booking_keyboard(b["id"])
        )


async def stats_message(message):
    with db() as con:
        total = con.execute(
            "SELECT COUNT(*) n FROM bookings"
        ).fetchone()["n"]

        today = datetime.now(TZ).date().isoformat()

        today_count = con.execute(
            "SELECT COUNT(*) n FROM bookings WHERE appointment_date=?",
            (today,)
        ).fetchone()["n"]

        rows = con.execute("""
            SELECT status, COUNT(*) n
            FROM bookings
            GROUP BY status
        """).fetchall()

    lines = [
        f"📊 إجمالي الحجوزات: {total}",
        f"🗓 حجوزات اليوم: {today_count}",
        "",
        "حسب الحالة:"
    ]

    lines += [
        f"• {STATUSES.get(r['status'], r['status'])}: {r['n']}"
        for r in rows
    ]

    await message.reply_text("\n".join(lines))


async def export_excel(message):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        with db() as con:
            rows = con.execute(
                "SELECT * FROM bookings ORDER BY id DESC"
            ).fetchall()

        wb = Workbook()
        ws = wb.active
        ws.title = "Bookings"

        headers = [
            "رقم الحجز",
            "تاريخ التسجيل",
            "اسم العميل",
            "الموبايل",
            "نوع السيارة",
            "المشكلة",
            "الفرع",
            "تاريخ الموعد",
            "وقت الموعد",
            "الحالة",
            "Telegram ID",
            "Username",
            "التكلفة",
            "تفاصيل الفاتورة"
        ]

        ws.append(headers)

        for b in rows:
            ws.append([
                b["id"],
                b["created_at"],
                b["name"],
                b["phone"],
                b["vehicle"],
                b["problem"],
                b["branch_name"],
                b["appointment_date"],
                b["appointment_time"],
                STATUSES.get(b["status"], b["status"]),
                b["customer_id"],
                b["username"],
                b["invoice_amount"],
                b["invoice_details"]
            ])

        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="263B59")
            cell.alignment = Alignment(horizontal="center")

        for col in ws.columns:
            letter = col[0].column_letter
            ws.column_dimensions[letter].width = min(
                max(
                    max(len(str(c.value or "")) for c in col) + 2,
                    14
                ),
                40
            )

        path = "/tmp/elwageeh_bookings.xlsx"
        wb.save(path)

        with open(path, "rb") as f:
            await message.reply_document(
                document=f,
                filename="elwageeh_bookings.xlsx"
            )

    except ImportError:
        await message.reply_text(
            "مكتبة openpyxl غير مثبتة. أضفها إلى requirements.txt."
        )

    except Exception:
        log.exception("Excel export failed")
        await message.reply_text(
            "حدث خطأ أثناء تجهيز ملف Excel."
        )


# =========================================================
# 11. الأزرار والتحكم
# =========================================================

async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data

    admin_action = (
        data.startswith("b:")
        or data.startswith("admin:")
        or data.startswith("setstatus:")
    )

    if admin_action and not is_admin(q.from_user.id):
        await q.answer("غير مسموح لك.", show_alert=True)
        return

    await q.answer()

    if data == "book":
        await begin_booking(q, ctx)

    elif data == "ai_chat":
        if not ai_client:
            await q.message.reply_text(
                "⚠️ المساعد الذكي غير مفعل حاليًا. "
                "يرجى ضبط OPENROUTER_API_KEY في Railway.",
                reply_markup=main_menu()
            )
            return

        ctx.user_data.clear()
        ctx.user_data["ai_mode"] = True
        ctx.user_data["ai_history"] = []

        await q.message.reply_text(
            "🤖 أهلاً بيك في المساعد الذكي لشركة الوجيه!\n\n"
            "اسألني عن خدمات الشركة أو الفروع أو مواعيد العمل.\n\n"
            "اكتب سؤالك وأنا هساعدك.\n"
            "للخروج اضغط على أي زر من القائمة الرئيسية.",
            reply_markup=main_menu()
        )

    elif data == "ai_exit":
        ctx.user_data.clear()

        await q.message.reply_text(
            "تم إنهاء المحادثة مع المساعد الذكي.",
            reply_markup=main_menu()
        )

    elif data == "mybookings":
        rows = get_customer_bookings(q.from_user.id)

        if not rows:
            await q.message.reply_text(
                "مافيش حجوزات مسجلة لحسابك حاليًا.",
                reply_markup=main_menu()
            )
        else:
            for b in rows:
                await q.message.reply_text(
                    f"الحجز #{b['id']}\n"
                    f"📍 {b['branch_name']}\n"
                    f"🗓 {b['appointment_date']} - {b['appointment_time']}\n"
                    f"📌 {STATUSES.get(b['status'], b['status'])}\n"
                    + (
                        f"🧾 الفاتورة: {b['invoice_amount']:,.2f} جنيه"
                        if b["invoice_amount"] is not None
                        else ""
                    ),
                    reply_markup=main_menu()
                )

    elif data == "branches":
        txt = "📍 فروع الشركة:\n\n"

        for name, phones in BRANCHES.values():
            txt += (
                f"{name}\n"
                + "\n".join(f"📞 {p}" for p in phones)
                + "\n\n"
            )

        await q.message.reply_text(
            txt,
            reply_markup=main_menu()
        )

    elif data == "hours":
        await q.message.reply_text(
            f"🕘 مواعيد العمل:\n{WORKING_HOURS}",
            reply_markup=main_menu()
        )

    elif data == "inquiry":
        keyboard = [
            [
                InlineKeyboardButton(
                    f"💬 {name}",
                    url=wa_link(phones[0])
                )
            ]
            for name, phones in BRANCHES.values()
        ]

        keyboard.append([
            InlineKeyboardButton(
                "🌐 زور موقعنا",
                url=WEBSITE
            )
        ])

        await q.message.reply_text(
            "للاستفسار عن الخدمات كلم أي فرع على الواتساب 👇",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("veh:"):
        key = data.split(":", 1)[1]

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
            "🔧 اكتب مشكلة العربية أو الصيانة المطلوبة.\n"
            "مثال: منظم الهواء بيسرب."
        )

    elif data.startswith("br:"):
        key = data.split(":", 1)[1]

        if key not in BRANCHES:
            return

        ctx.user_data["branch_key"] = key
        ctx.user_data["branch_name"] = BRANCHES[key][0]
        ctx.user_data["step"] = "date"

        await show_date_options(q, ctx)

    elif data == "choose_date":
        await show_date_options(q, ctx)

    elif data.startswith("date:"):
        await show_slots(
            q,
            ctx,
            data.split(":", 1)[1]
        )

    elif data.startswith("time:"):
        slot = data.split(":", 1)[1]

        if slot not in [
            f"{h:02d}:00" for h in SLOT_HOURS
        ]:
            return

        ctx.user_data["appointment_time"] = slot
        ctx.user_data["step"] = "photo"

        await q.message.reply_text(
            "📸 ابعت صورة للعربية أو الجزء التالف (اختياري).",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⏭ تخطي الصورة وإرسال الحجز",
                        callback_data="skip_photo"
                    )
                ]
            ])
        )

    elif data == "skip_photo":
        if ctx.user_data.get("step") != "photo":
            return

        await finalize_booking(update, ctx)

    elif data == "admin:list":
        await send_admin_list(q.message)

    elif data == "admin:stats":
        await stats_message(q.message)

    elif data == "admin:export":
        await export_excel(q.message)

    elif data.startswith("b:"):
        _, action, bid_text = data.split(":")
        bid = int(bid_text)

        b = get_booking(bid)

        if not b:
            await q.message.reply_text("الحجز غير موجود.")
            return

        if action == "confirm":
            update_status(bid, "confirmed")

            await notify_customer(
                ctx,
                get_booking(bid),
                f"✅ تم تأكيد حجزك رقم #{bid} في شركة الوجيه.\n"
                f"الموعد: {b['appointment_date']} الساعة {b['appointment_time']}\n"
                f"الفرع: {b['branch_name']}"
            )

            await q.message.reply_text(
                "✅ تم تأكيد الحجز وإبلاغ العميل."
            )

        elif action == "status":
            keyboard = [
                [
                    InlineKeyboardButton(
                        label,
                        callback_data=f"setstatus:{key}:{bid}"
                    )
                ]
                for key, label in STATUSES.items()
                if key != "cancelled"
            ]

            await q.message.reply_text(
                "اختار حالة الصيانة الجديدة:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

        elif action == "cancel":
            update_status(bid, "cancelled")

            await notify_customer(
                ctx,
                get_booking(bid),
                f"❌ تم إلغاء حجزك رقم #{bid}. "
                "للتنسيق على موعد جديد تواصل مع الفرع."
            )

            await q.message.reply_text(
                "تم إلغاء الحجز وإبلاغ العميل."
            )

        elif action == "reschedule":
            set_admin_state(
                q.from_user.id,
                "reschedule",
                bid
            )

            await q.message.reply_text(
                f"ابعت الموعد الجديد للحجز #{bid} بالصيغة:\n"
                "YYYY-MM-DD HH:00\n"
                "مثال: 2026-12-20 10:00\n"
                "المواعيد من 09:00 إلى 19:00، والجمعة إجازة."
            )

        elif action == "invoice":
            set_admin_state(
                q.from_user.id,
                "invoice",
                bid
            )

            await q.message.reply_text(
                f"ابعت مبلغ الفاتورة ثم | ثم التفاصيل للحجز #{bid}.\n"
                "مثال: 1500 | تغيير منظم الهواء وأجرة التركيب"
            )

    elif data.startswith("setstatus:"):
        _, status, bid_text = data.split(":")
        bid = int(bid_text)

        if status not in STATUSES or status == "cancelled":
            return

        update_status(bid, status)
        b = get_booking(bid)

        await notify_customer(
            ctx,
            b,
            f"🔔 تحديث حالة الصيانة للحجز #{bid}\n"
            f"الحالة الجديدة: {STATUSES[status]}\n"
            f"الفرع: {b['branch_name']}"
        )

        await q.message.reply_text(
            f"✅ تم تحديث الحالة إلى: {STATUSES[status]} "
            "وإبلاغ العميل."
        )


# =========================================================
# 12. أوامر الإحصائيات والتصدير
# =========================================================

async def stats_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("غير مسموح لك.")
        return

    await stats_message(update.message)


async def export_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("غير مسموح لك.")
        return

    await export_excel(update.message)


# =========================================================
# 13. تشغيل البوت
# =========================================================

def main():
    init_db()

    if not OPENROUTER_API_KEY:
        log.warning(
            "OPENROUTER_API_KEY is missing. AI assistant is disabled."
        )
    else:
        log.info(
            "OpenRouter configured. Model: %s",
            OPENROUTER_MODEL
        )

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("mybookings", my_bookings))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("export", export_command))
    app.add_handler(CommandHandler("ai", start_ai))
    app.add_handler(CommandHandler("stopai", stop_ai))

    app.add_handler(CallbackQueryHandler(buttons))

    app.add_handler(
        MessageHandler(filters.PHOTO, receive_photo)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_message
        )
    )

    log.info("El Wageeh advanced bot started successfully")

    app.run_polling(drop_pending_updates=False)


if __name__ == "__main__":
    main()
