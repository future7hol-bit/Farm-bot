# -*- coding: utf-8 -*-
"""
بوت مزرعة الوحوش - النسخة v12

متغيرات البيئة المطلوبة على السيرفر:
  TOKEN     = توكن البوت من BotFather
  ADMIN_ID  = رقم حسابك في تيليجرام (اعرفو من بوت @userinfobot)
اختيارية:
  DB_PATH   = مسار قاعدة البيانات (الافتراضي farm.db)

الجديد في v12:
  📢 لوحة المدير: «رسالة لكل اللاعبين» — بتكتب الرسالة، بتشوف معاينة، وبعد التأكيد بتوصل
     لكل اللاعبين (متصلين وغير متصلين). الإرسال بيمشي في الخلفية وبيجيك تقرير في الآخر.
  💬 لوحة المدير: «مراسلة لاعب» — قائمة اللاعبين (🟢/🔴/⛔) أو بحث برقم اللاعب، وبتكتب ليهو
     رسائل واحدة بعد التانية. فيها أزرار:
       ⏹️ إيقاف المراسلة      ⛔ إيقاف اللاعب      ✅ إعادة تشغيل اللاعب
     اللاعب الموقوف ما بيقدر يستخدم البوت (غير مراسلة المدير) ووحوشو بتختفي من السوق لحدي ما ترجّعو.
  🧾 «وحوشي» ← «تفاصيل الشراء»: بيظهر ليك اسم التاجر اللي اشتريت منو وبنكو ورقم حسابو ورقمو الخاص
     في البوت. التفاصيل دي بتختفي بمجرد ما الوحش يتسلّم ليك.

الجديد في v11:
  👥 زر «التجار» في السوق، ✏️ تعديل الاسم/البنك/الرقم من «معلوماتي»، 🗑️ حذف وحوش السوق والمخزن،
  💲 سعر خاص للبائع وتغيير السعر من «معروضاتي»، 🔒 تأكيد الشراء بيتأكد إن السعر ما اتغيّر.
الجديد في v10: 🔪 الذبح (م5 ➜ 3 وحوش م2).
الجديد في v9: ⏳ عمر الوحوش + تقسيم التجار في السوق + تحذير العمر.
الجديد في v8: ⏰ تغذية كل 24 ساعة. الجديد في v7: 📦 «معروضاتي» + تحكم المدير + تحذير المستخدم الجديد.

حساب مالك المزرعة (الاسم | البنك | الرقم) بتغيرو من لوحة المدير، وبيستلم:
  1) تحويلات شراء وحوش المزرعة  2) عمولة البيع والشراء  3) قروش التغذية
"""
import os, io, time, random, string, shutil, sqlite3, logging, tempfile, asyncio
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
from telegram.error import TelegramError
from telegram.ext import (ApplicationBuilder, CommandHandler, CallbackQueryHandler,
                          MessageHandler, TypeHandler, ContextTypes, filters)

# قراءة نص الصور (اختياري): لو ما متوفرة البوت بيشتغل عادي بدون الفحص دا
try:
    from PIL import Image
    import pytesseract
    OCR_OK = True
except Exception:
    OCR_OK = False

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("farm")

# ───────────── الإعدادات ─────────────
TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
DB_PATH = os.environ.get("DB_PATH", "farm.db")

BANKS = ["بنكك", "ماي كاشي", "فوري"]
PRICES = {1: 1000, 2: 2000, 3: 3000, 4: 4000, 5: 5000}
TRADES_LIMIT = 10        # كل كم عملية بيع/شراء تتحسب عمولة
COMMISSION = 200
ONLINE_WINDOW = 300
RESERVE_SECONDS = 1800
PAGE_SIZE = 5
WAIT_REMIND = 3600

MAX_LEVEL = 5
FEED_PRICE_DEFAULT = 100  # سعر التغذية الواحدة (المدير يغيرو)
TZ_OFFSET = 2 * 3600      # توقيت السودان (لحساب "اليوم")
FEED_COOLDOWN = 24 * 3600  # مدة الانتظار بين تغذيتين لنفس الوحش
LIFE_HOURS = {1: 72, 2: 72, 3: 72, 4: 72, 5: 72}  # عمر الوحش عند اللاعب لكل مستوى (بالساعات) — المدير يغيرو
SLAUGHTER_LEVEL = 5       # المستوى اللي بيظهر ليهو زر الذبح
SLAUGHTER_YIELD_LEVEL = 2  # مستوى الوحوش الطالعة من الذبح
SLAUGHTER_COUNT = 3        # عدد الوحوش الطالعة من الذبح
LIFE_WARN_HOURS = 12      # تنبيه اللاعب قبل موت الوحش بكم ساعة
FAKE_ALERT_AT = 2         # بعد كم إشعار مكرر نبلّغ المدير بتكرار الشخص
MIN_PRICE = 100           # أقل سعر بيقدر البائع يحدّدو لوحشو
MAX_PRICE = 10000000      # أعلى سعر
DM_PAGE_SIZE = 8          # عدد اللاعبين في كل صفحة في «مراسلة لاعب»

WARNING_TEXT = ("📢 ⚠️ تحذير\n\n"
                "لا تقم بإرسال وحشك للمشتري لمجرد أنه حوّل لك الإشعار، ربما يكون مزيفاً.\n"
                "تأكد من حسابك أن القروش وصلتك فعلاً، وتأكد من رقم العملية الموجود في الإشعار.\n"
                "لقد حذّرناكم، ولسنا مسؤولين عن أي عمليات نصب.")

LIFE_WARNING_TEXT = ("📢 ⚠️ تحذير\n\n"
                     "بعد انتهاء عمر الوحش فإنه يموت، لذا عليك بيعه قبل انتهاء المدة المحددة المكتوبة على وحشك.")

SUSPENDED_TEXT = "⛔ حسابك موقوف حالياً من الإدارة.\nتقدر بس تراسل المدير."

RARITIES = [("عادي ⚪", 60, 1.0), ("نادر 🔵", 25, 1.2), ("ملحمي 🟣", 12, 1.5), ("أسطوري 🟡", 3, 2.0)]
RARITY_MULT = {r[0]: r[2] for r in RARITIES}

# ───────────── سيرفر وهمي (عشان Render) ─────────────
web = Flask(__name__)


@web.route("/")
def home():
    return "Bot is Running ✅"


def run_web():
    web.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))


# ───────────── قاعدة البيانات ─────────────
con = None


def connect():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def fetch(sql, args=()):
    return con.execute(sql, args).fetchall()


def fetch1(sql, args=()):
    return con.execute(sql, args).fetchone()


def run(sql, args=()):
    cur = con.execute(sql, args)
    con.commit()
    return cur.rowcount


def add_col(table, col, decl):
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    if col in cols:
        return False
    con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    return True


def init_db():
    con.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, bank_type TEXT, bank_acc TEXT, "
                "trades INTEGER DEFAULT 0, commission_due INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0, last_seen INTEGER DEFAULT 0)")
    # status: owned | listed | pending | paid | disputed | feedwait
    con.execute("CREATE TABLE IF NOT EXISTS monsters (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, species TEXT, level INTEGER, "
                "code TEXT, in_market INTEGER DEFAULT 0, in_breed INTEGER DEFAULT 0, price INTEGER, photo TEXT, "
                "status TEXT DEFAULT 'owned', seller INTEGER, buyer INTEGER, receipt TEXT, reserved_at INTEGER)")
    # مخزن المزرعة: وحوش المستويات العليا اللي البوت بيدّيها للاعب بعد التغذية
    con.execute("CREATE TABLE IF NOT EXISTS vault (species TEXT, level INTEGER, count INTEGER DEFAULT 0, PRIMARY KEY(species, level))")
    con.execute("CREATE TABLE IF NOT EXISTS complaints (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, status TEXT DEFAULT 'new')")
    con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS photos (name TEXT PRIMARY KEY, file_id TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS breeding (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, m1 INTEGER, m2 INTEGER, "
                "species TEXT, level INTEGER, ready_at INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS feeds (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, ts INTEGER, "
                "species TEXT, from_level INTEGER, price INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS receipts (key TEXT PRIMARY KEY, user_id INTEGER, mid INTEGER, ts INTEGER)")
    # طلبات الدفع لمالك المزرعة: kind = comm (عمولة) | feed (تغذية)
    # status: wait (منتظر إشعار اللاعب) | paid (منتظر تأكيد المدير) | done | rej | exp | cancel
    con.execute("CREATE TABLE IF NOT EXISTS payreqs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, user_id INTEGER, "
                "amount INTEGER, mid INTEGER, species TEXT, level INTEGER, status TEXT, receipt TEXT, ts INTEGER, flags TEXT)")
    # ترقية قاعدة بيانات قديمة
    for col, decl in [("last_seen", "INTEGER DEFAULT 0"), ("username", "TEXT"), ("sold_total", "INTEGER DEFAULT 0"),
                      ("sold_n", "INTEGER DEFAULT 0"), ("bought_total", "INTEGER DEFAULT 0"), ("bought_n", "INTEGER DEFAULT 0"),
                      ("num", "INTEGER"), ("feed_n", "INTEGER DEFAULT 0"), ("feed_due", "INTEGER DEFAULT 0"),
                      ("fakes", "INTEGER DEFAULT 0"), ("suspended", "INTEGER DEFAULT 0")]:
        add_col("users", col, decl)
    for col, decl in [("reminded", "INTEGER DEFAULT 0"), ("hp", "INTEGER"), ("atk", "INTEGER"), ("rarity", "TEXT"),
                      ("seller", "INTEGER"), ("buyer", "INTEGER"), ("receipt", "TEXT"), ("reserved_at", "INTEGER"),
                      ("flags", "TEXT"), ("fed_at", "INTEGER"), ("born_at", "INTEGER"), ("life_warned", "INTEGER DEFAULT 0")]:
        add_col("monsters", col, decl)
    if add_col("monsters", "status", "TEXT DEFAULT 'owned'"):
        con.execute("UPDATE monsters SET status='listed', seller=0 WHERE in_market=1")
    # القسم القديم (التربية / الخزنة الشخصية) اتشال: نرجّع الوحوش لأصحابها
    con.execute("UPDATE monsters SET status='owned' WHERE status IN ('breeding','stored')")
    con.execute("DELETE FROM breeding")
    con.commit()
    # وحوش اللاعبين القدام بدون عمر: يبدأ عمرها من هسه (وحوش المزرعة owner=0 بدون عمر)
    con.execute("UPDATE monsters SET born_at=? WHERE born_at IS NULL AND owner IS NOT NULL AND owner!=0", (int(time.time()),))
    con.commit()
    # وحوش قديمة بدون إحصائيات
    for mid, sp, lv, code in fetch("SELECT id, species, level, code FROM monsters WHERE hp IS NULL OR rarity IS NULL"):
        rar = pick_rarity()
        hp, atk = gen_stats(lv, rar)
        con.execute("UPDATE monsters SET hp=?, atk=?, rarity=?, code=? WHERE id=?", (hp, atk, rar, code or new_code(sp), mid))
    # رقم خاص للاعبين القدام
    for (uid,) in fetch("SELECT id FROM users WHERE num IS NULL ORDER BY id"):
        con.execute("UPDATE users SET num=? WHERE id=?", (next_user_num(), uid))
    con.commit()


def next_user_num():
    r = fetch1("SELECT MAX(num) FROM users")
    return (r[0] + 1) if r and r[0] else 100001


def get_setting(k, d=""):
    r = fetch1("SELECT val FROM settings WHERE key=?", (k,))
    return r[0] if r else d


def set_setting(k, v):
    run("INSERT OR REPLACE INTO settings (key,val) VALUES (?,?)", (k, str(v)))


def load_settings():
    for lvl in PRICES:
        v = get_setting(f"price_{lvl}")
        if v.isdigit():
            PRICES[lvl] = int(v)
    for lvl in LIFE_HOURS:
        v = get_setting(f"life_{lvl}")
        if v.isdigit() and int(v) > 0:
            LIFE_HOURS[lvl] = int(v)


def is_bot_on():
    return get_setting("bot_on", "1") == "1"


def is_suspended(uid):
    """اللاعب موقوف من المدير؟"""
    r = fetch1("SELECT COALESCE(suspended,0) FROM users WHERE id=?", (uid,))
    return bool(r and r[0])


def feed_price():
    v = get_setting("feed_price")
    return int(v) if v.isdigit() and int(v) > 0 else FEED_PRICE_DEFAULT


def feed_left(fed_at):
    """الثواني المتبقية قبل ما الوحش يقدر يتغذى تاني (0 = جاهز)"""
    if not fed_at:
        return 0
    return max(int(fed_at) + FEED_COOLDOWN - int(time.time()), 0)


def left_text(sec):
    h, m = sec // 3600, (sec % 3600) // 60
    return f"{h} ساعة و{m} دقيقة" if h else f"{max(m, 1)} دقيقة"


def dur_text(sec):
    d, rem = divmod(int(sec), 86400)
    h, m = rem // 3600, (rem % 3600) // 60
    parts = []
    if d:
        parts.append(f"{d} يوم")
    if h:
        parts.append(f"{h} ساعة")
    if m and not d:
        parts.append(f"{m} دقيقة")
    return " و".join(parts) or "أقل من دقيقة"


def life_left(born_at, level):
    """الثواني المتبقية من عمر الوحش، أو None لو الوحش بدون عمر (وحوش المزرعة)"""
    if not born_at:
        return None
    return max(int(born_at) + LIFE_HOURS.get(level, 72) * 3600 - int(time.time()), 0)


def life_line(born_at, level):
    left = life_left(born_at, level)
    if left is None:
        return ""
    return f"⏳ العمر المتبقي: {dur_text(left)}"


def life_table():
    return "\n".join(f"م{l}: {h} ساعة ({dur_text(h * 3600)})" for l, h in sorted(LIFE_HOURS.items()))


def get_user(uid):
    # 0 id | 1 name | 2 bank | 3 acc | 4 trades | 5 due | 6 blocked | 7 num | 8 feed_n | 9 feed_due
    return fetch1("SELECT id, name, bank_type, bank_acc, trades, commission_due, blocked, num, "
                  "COALESCE(feed_n,0), COALESCE(feed_due,0) FROM users WHERE id=?", (uid,))


# ───────────── الوحوش: إحصائيات وأكواد وصور ─────────────
def pick_rarity():
    return random.choices([r[0] for r in RARITIES], weights=[r[1] for r in RARITIES])[0]


def gen_stats(level, rarity):
    mult = RARITY_MULT.get(rarity, 1.0)
    hp = int((100 * level + random.randint(0, 20 * level)) * mult)
    atk = int((10 * level + random.randint(0, 5 * level)) * mult)
    return hp, atk


def new_code(species):
    while True:
        code = (f"{species[:3].upper()}-{time.strftime('%Y')}-{random.randint(1000, 9999)}-"
                f"{''.join(random.choices(string.ascii_uppercase, k=2))}")
        if not fetch1("SELECT 1 FROM monsters WHERE code=?", (code,)):
            return code


def make_monster(owner, species, level, status="owned", price=None, seller=None, rarity=None):
    rar = rarity or pick_rarity()
    hp, atk = gen_stats(level, rar)
    cur = con.execute("INSERT INTO monsters (owner, species, level, code, price, status, seller, hp, atk, rarity) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (owner, species, level, new_code(species), price, status, seller, hp, atk, rar))
    con.commit()
    return cur.lastrowid


def card_text(sp, lv, hp, atk, rar, code):
    return f"🐉 {sp} م{lv}\n✨ الندرة: {rar}\n❤️ الصحة: {hp}\n⚔️ الهجوم: {atk}\n🔖 الكود: {code}"


def stats_line(hp, atk, rar):
    return f"{rar} | ❤️{hp} ⚔️{atk}"


def get_photo(sp, lv):
    """صورة النوع+المستوى، وإلا صورة النوع العامة"""
    r = fetch1("SELECT file_id FROM photos WHERE name=?", (f"{sp}|{lv}",)) or fetch1("SELECT file_id FROM photos WHERE name=?", (sp,))
    return r[0] if r else None


# ───────────── أدوات مساعدة ─────────────
def short_name(n):
    return " ".join((n or "").split()[:2]) or "لاعب"


def seen_text(ts):
    now = int(time.time())
    if ts and now - ts < ONLINE_WINDOW:
        return "🟢 متصل الآن"
    if not ts:
        return "🔴 غير متصل"
    d = now - ts
    if d < 3600:
        return f"🔴 غير متصل (آخر ظهور قبل {max(d // 60, 1)} دقيقة)"
    if d < 86400:
        return f"🔴 غير متصل (آخر ظهور قبل {d // 3600} ساعة)"
    return f"🔴 غير متصل (آخر ظهور قبل {d // 86400} يوم)"


def norm_digits(s):
    return s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace(" ", "")


def parse_price(txt):
    """يحوّل نص لسعر صالح (MIN_PRICE..MAX_PRICE) أو None"""
    v = norm_digits(txt or "").replace(",", "").replace("٬", "")
    if not v.isdigit():
        return None
    p = int(v)
    return p if MIN_PRICE <= p <= MAX_PRICE else None


def seller_busy(uid):
    """عند البائع عملية بيع جارية (محجوز / ينتظر تأكيد / نزاع)؟ وقتها ما نسمح بتغيير بيانات البنك"""
    return bool(fetch1("SELECT 1 FROM monsters WHERE seller=? AND status IN ('pending','paid','disputed')", (uid,)))


def day_start():
    return (int(time.time()) + TZ_OFFSET) // 86400 * 86400 - TZ_OFFSET


def owner_info():
    """(الاسم، البنك، الرقم) لمالك المزرعة — فاضي لحدي ما المدير يضيفو"""
    return get_setting("owner_name"), get_setting("owner_bank"), get_setting("owner_acc")


def owner_block():
    """نص بيانات حساب مالك المزرعة للعرض على اللاعب"""
    name, bank, acc = owner_info()
    if not acc:
        return "⚠️ بيانات حساب المالك لسه ما اتضافت، تواصل مع المدير."
    return f"👤 {name}\n🏦 {bank}\n🔢 {acc}"


def pay_info(seller):
    if seller:
        r = fetch1("SELECT name, bank_type, bank_acc FROM users WHERE id=?", (seller,))
        return r or ("", "", "")
    return owner_info()


async def notify(context, chat_id, text, **kw):
    try:
        await context.bot.send_message(chat_id, text, **kw)
        return True
    except TelegramError as e:
        log.warning("notify failed %s: %s", chat_id, e)
        return False


async def notify_card(context, chat_id, text, photo_id=None, kb=None):
    """رسالة بصورة لو متوفرة، وإلا نصية"""
    if photo_id:
        try:
            await context.bot.send_photo(chat_id, photo_id, caption=text[:1000], reply_markup=kb)
            return True
        except TelegramError as e:
            log.warning("notify_card photo failed %s: %s", chat_id, e)
    return await notify(context, chat_id, text, reply_markup=kb)


async def edit_any(q, text, kb=None):
    try:
        if q.message.photo:
            await q.edit_message_caption(caption=text[:1000], reply_markup=kb)
        else:
            await q.edit_message_text(text, reply_markup=kb)
    except TelegramError as e:
        if "not modified" not in str(e).lower():
            log.warning("edit failed: %s", e)


async def go(q, context, text, kb=None):
    """شاشة نصية؛ لو الرسالة الحالية صورة بيمسحها ويرسل رسالة جديدة"""
    if q.message.photo:
        chat_id = q.message.chat_id
        try:
            await q.message.delete()
        except TelegramError:
            pass
        await context.bot.send_message(chat_id, text, reply_markup=kb)
    else:
        await edit_any(q, text, kb)


async def send_screen(q, context, text, kb, photo_id=None):
    """شاشة بصورة لو متوفرة، وإلا نصية"""
    if not photo_id:
        await go(q, context, text, kb)
        return
    chat_id = q.message.chat_id
    try:
        await q.message.delete()
    except TelegramError:
        pass
    try:
        await context.bot.send_photo(chat_id, photo_id, caption=text[:1000], reply_markup=kb)
    except TelegramError as e:
        log.warning("send photo failed: %s", e)
        await context.bot.send_message(chat_id, text, reply_markup=kb)


def bump_trades(uid):
    run("UPDATE users SET trades=trades+1 WHERE id=?", (uid,))
    t = fetch1("SELECT trades FROM users WHERE id=?", (uid,))
    if t and t[0] % TRADES_LIMIT == 0:
        run("UPDATE users SET commission_due=commission_due+?, blocked=1 WHERE id=?", (COMMISSION, uid))
        return True
    return False


def market_blocked(u):
    return bool(u and u[6])


def display_who(uid):
    if uid == ADMIN_ID:
        return "المدير 🛠️"
    r = get_user(uid)
    return f"{short_name(r[1])} (#{r[7]})" if r else "لاعب"


def parse_spec(text, default_level):
    """النوع | المستوى | العدد  → (النوع، المستوى، العدد) أو None"""
    parts = [p.strip() for p in (text or "").split("|")]
    if not parts or not parts[0]:
        return None
    try:
        lv = int(norm_digits(parts[1])) if len(parts) > 1 and parts[1] else default_level
        cnt = int(norm_digits(parts[2])) if len(parts) > 2 and parts[2] else 1
    except ValueError:
        return None
    if not (1 <= lv <= MAX_LEVEL and 1 <= cnt <= 50):
        return None
    return parts[0][:30], lv, cnt


# ───────────── القوائم ─────────────
def main_menu():
    return Kb([
        [Btn("🏪 1- السوق", callback_data="market"), Btn("🍖 2- التغذية", callback_data="feed")],
        [Btn("🐉 3- وحوشي", callback_data="my"), Btn("👤 4- معلوماتي", callback_data="info")],
        [Btn("💰 5- رصيدي", callback_data="balance"), Btn("📩 6- الشكوى", callback_data="complaint")],
        [Btn("📦 7- معروضاتي (وحوش معروضة للبيع)", callback_data="mylist")],
    ])


def admin_menu():
    return Kb([
        [Btn("📢 رسالة لكل اللاعبين", callback_data="adm_bcast"), Btn("💬 مراسلة لاعب", callback_data="adm_dm")],
        [Btn("💲 تغيير أسعار الوحوش", callback_data="adm_price"), Btn("🍖 سعر التغذية", callback_data="adm_feed")],
        [Btn("👤 بيانات مالك المزرعة (اسم + حساب)", callback_data="adm_owner")],
        [Btn("⏳ أعمار الوحوش (المستويات الخمسة)", callback_data="adm_life")],
        [Btn("➕ إضافة وحوش للسوق (بصور)", callback_data="adm_mkt")],
        [Btn("🏭 المخزن (مستويات عليا)", callback_data="adm_vault")],
        [Btn("🗑️ حذف وحوش السوق", callback_data="adm_delmkt"), Btn("🗑️ حذف وحوش المخزن", callback_data="adm_delvault")],
        [Btn("📦 الوحوش المعروضة للبيع (تحكم)", callback_data="adm_listed")],
        [Btn("💾 نسخة احتياطية", callback_data="adm_backup")],
        [Btn("👥 عدد اللاعبين", callback_data="adm_players"), Btn("🏆 ترتيب اللاعبين", callback_data="adm_rank")],
        [Btn("📊 إحصائيات", callback_data="adm_stats")],
        [Btn("⚠️ النزاعات", callback_data="adm_disputes"), Btn("📩 الشكاوى", callback_data="adm_complaints")],
        [Btn("⏳ بيوعات منتظرة التأكيد", callback_data="adm_waiting")],
        [Btn("🧾 عمولات وتغذية منتظرة التأكيد", callback_data="adm_payreqs")],
        [Btn("💰 العمولات المستحقة", callback_data="adm_debt")],
        [Btn("⏸️ إيقاف / تشغيل البوت", callback_data="adm_toggle")],
        [Btn("🔙 رجوع", callback_data="back")],
    ])


def back_kb(to="back", label="🔙 رجوع"):
    return Kb([[Btn(label, callback_data=to)]])


def info_text(uid):
    u = get_user(uid)
    n_mon = fetch1("SELECT COUNT(*) FROM monsters WHERE owner=?", (uid,))[0]
    return (f"👤 {u[1]}\n{u[2]} - {u[3]}\n🆔 رقمك الخاص: #{u[7]}\n"
            f"🐉 عدد وحوشك: {n_mon}\n\n(رقمك الخاص بيستخدمو التجار والمدير للتعرف عليك)")


def info_kb():
    return Kb([[Btn("✏️ تعديل الاسم", callback_data="ed_name")],
               [Btn("🏦 تعديل البنك", callback_data="ed_bank"), Btn("🔢 تعديل رقم الحساب", callback_data="ed_acc")],
               [Btn("🔙 رجوع", callback_data="back")]])


# ───────────── أدوات المدير: مراسلة اللاعبين والإرسال الجماعي ─────────────
def dm_kb(peer=None):
    """أزرار شاشة مراسلة المدير للاعب: إيقاف/تشغيل اللاعب + إيقاف المراسلة"""
    rows = []
    if peer and peer != ADMIN_ID:
        if is_suspended(peer):
            rows.append([Btn("✅ إعادة تشغيل اللاعب", callback_data=f"adm_resume_{peer}")])
        else:
            rows.append([Btn("⛔ إيقاف اللاعب", callback_data=f"adm_susp_{peer}")])
    rows.append([Btn("⏹️ إيقاف المراسلة", callback_data="adm_dmstop")])
    return Kb(rows)


def dm_text(pid):
    r = fetch1("SELECT name, num, last_seen FROM users WHERE id=?", (pid,))
    if not r:
        return "اللاعب دا ما موجود."
    st = "⛔ موقوف" if is_suspended(pid) else "✅ شغال"
    return (f"💬 مراسلة {short_name(r[0])} (#{r[1]})\n{seen_text(r[2])}\n📌 حالة الحساب: {st}\n\n"
            "اكتب رسائلك هنا وكل رسالة بتوصلو فوراً.\nللإيقاف اضغط الأزرار تحت 👇")


async def broadcast_job(context, text):
    """إرسال جماعي لكل اللاعبين في الخلفية عشان البوت ما يتعطّل"""
    ids = [r[0] for r in fetch("SELECT id FROM users WHERE id!=?", (ADMIN_ID,))]
    ok = fail = 0
    for pid in ids:
        if await notify(context, pid, f"📢 رسالة من إدارة المزرعة:\n\n{text}"):
            ok += 1
        else:
            fail += 1
        await asyncio.sleep(0.06)  # تحت حد تيليجرام
    await notify(context, ADMIN_ID, f"✅ انتهى الإرسال الجماعي\n📨 وصل: {ok}\n⚠️ ما وصل: {fail} (غالباً حاجبين البوت)")


async def show_dm_list(q, context, page):
    now = int(time.time())
    total = fetch1("SELECT COUNT(*) FROM users WHERE id!=?", (ADMIN_ID,))[0]
    if not total:
        await edit_any(q, "ما في لاعبين لسه.", admin_menu())
        return
    pages = (total + DM_PAGE_SIZE - 1) // DM_PAGE_SIZE
    page = max(0, min(page, pages - 1))
    rows = fetch("SELECT id, name, num, last_seen, COALESCE(suspended,0) FROM users WHERE id!=? "
                 "ORDER BY last_seen DESC LIMIT ? OFFSET ?", (ADMIN_ID, DM_PAGE_SIZE, page * DM_PAGE_SIZE))
    kb = []
    for pid, name, num, seen, susp in rows:
        dot = "⛔" if susp else ("🟢" if seen and now - seen < ONLINE_WINDOW else "🔴")
        kb.append([Btn(f"{dot} {short_name(name)} (#{num})", callback_data=f"adm_dmto_{pid}")])
    nav = []
    if page > 0:
        nav.append(Btn("◀️ السابق", callback_data=f"adm_dmp_{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("التالي ▶️", callback_data=f"adm_dmp_{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([Btn("🔎 بحث برقم اللاعب", callback_data="adm_dmfind")])
    kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
    await edit_any(q, f"💬 مراسلة لاعب — صفحة {page + 1}/{pages}\n(🟢 متصل | 🔴 غير متصل | ⛔ موقوف)\nاختر اللاعب:", Kb(kb))


# ───────────── تتبع النشاط ─────────────
async def track(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if u:
        run("UPDATE users SET last_seen=?, username=? WHERE id=?", (int(time.time()), u.username, u.id))


# ───────────── الأوامر ─────────────
async def start(update, context):
    uid = update.effective_user.id
    if not is_bot_on() and uid != ADMIN_ID:
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return
    if uid != ADMIN_ID and is_suspended(uid):
        await update.message.reply_text(SUSPENDED_TEXT, reply_markup=Kb([[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")]]))
        return
    context.user_data["step"] = None
    if get_user(uid):
        await update.message.reply_text("أهلاً بيك 🐉 اختر قسم:", reply_markup=main_menu())
    else:
        context.user_data["step"] = "name"
        await update.message.reply_text(WARNING_TEXT)
        await update.message.reply_text(LIFE_WARNING_TEXT)
        await update.message.reply_text("أهلاً بيك في مزرعة الوحوش 🐉\nاكتب اسمك الرباعي:")


async def cancel_cmd(update, context):
    context.user_data["step"] = None
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("تم الإلغاء.", reply_markup=admin_menu())
    else:
        await update.message.reply_text("تم الإلغاء.", reply_markup=main_menu())


async def admin_cmd(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    context.user_data["step"] = None
    await update.message.reply_text("لوحة المدير 🛠️", reply_markup=admin_menu())


async def paid_cmd(update, context):
    """/paid رقم_تيليجرام  ← تصفير عمولة البيع وفك الإيقاف يدوياً (بدون إشعار)"""
    if update.effective_user.id != ADMIN_ID:
        return
    try:
        target = int(context.args[0])
    except (IndexError, ValueError):
        await update.message.reply_text("اكتب: /paid رقم_تيليجرام_اللاعب")
        return
    if run("UPDATE users SET commission_due=0, blocked=0 WHERE id=?", (target,)):
        await update.message.reply_text("تم ✅ اتصفرت العمولة واتفتح السوق للاعب.")
        await notify(context, target, "✅ تم استلام العمولة، السوق مفتوح ليك من جديد.")
    else:
        await update.message.reply_text("ما لقيت لاعب بالرقم دا.")


async def send_backup(context):
    tmp = os.path.join(tempfile.gettempdir(), "farm_backup.db")
    dst = sqlite3.connect(tmp)
    con.backup(dst)
    dst.close()
    try:
        with open(tmp, "rb") as f:
            await context.bot.send_document(
                ADMIN_ID, f, filename=f"farm_{time.strftime('%Y%m%d_%H%M')}.db",
                caption="🗄️ نسخة احتياطية.\nلو البيانات اتمسحت من السيرفر، أرسل الملف دا للبوت وبرجّع كل حاجة.")
    except TelegramError as e:
        log.warning("backup failed: %s", e)


async def backup_cmd(update, context):
    if update.effective_user.id == ADMIN_ID:
        await send_backup(context)


async def on_document(update, context):
    global con
    if update.effective_user.id != ADMIN_ID:
        return
    doc = update.message.document
    if not (doc.file_name or "").endswith(".db"):
        return
    tmp = os.path.join(tempfile.gettempdir(), "restore.db")
    f = await doc.get_file()
    await f.download_to_drive(tmp)
    try:
        t = sqlite3.connect(tmp)
        names = {r[0] for r in t.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        t.close()
        assert {"users", "monsters", "settings"} <= names
    except Exception:
        await update.message.reply_text("❌ الملف دا مو نسخة صالحة.")
        return
    con.close()
    shutil.copy(tmp, DB_PATH)
    con = connect()
    init_db()
    load_settings()
    await update.message.reply_text("✅ تم استرجاع البيانات.", reply_markup=admin_menu())


# ───────────── الشات الصغير ─────────────
async def relay_chat(update, context, peer, txt):
    uid = update.effective_user.id
    if time.time() - context.user_data.get("_ch", 0) < 1.5:
        await update.message.reply_text("⏳ على مهلك شوية")
        return
    if len(txt) > 500:
        await update.message.reply_text("الرسالة طويلة، اختصرها (500 حرف كحد أقصى).")
        return
    if peer != ADMIN_ID and not get_user(peer):
        await update.message.reply_text("الزول دا ما موجود.", reply_markup=main_menu())
        context.user_data["step"] = None
        return
    context.user_data["_ch"] = time.time()
    ok = await notify(context, peer, f"💬 رسالة من {display_who(uid)}:\n\n{txt}",
                      reply_markup=Kb([[Btn("↩️ رد", callback_data=f"chat_{uid}")]]))
    await update.message.reply_text(
        "✅ وصلت الرسالة. تقدر تكتب رسالة تانية، أو اضغط إيقاف/رجوع." if ok else "⚠️ ما قدرنا نوصّل الرسالة (ممكن حاجب البوت).",
        reply_markup=dm_kb(peer) if uid == ADMIN_ID else back_kb())


# ───────────── استقبال النصوص ─────────────
async def on_text(update, context):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step") or ""

    if not is_bot_on() and uid != ADMIN_ID:
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return

    # اللاعب الموقوف: بس يقدر يراسل المدير
    if uid != ADMIN_ID and is_suspended(uid) and step != f"chat_{ADMIN_ID}":
        await update.message.reply_text(SUSPENDED_TEXT, reply_markup=Kb([[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")]]))
        return

    if step.startswith("adm_"):
        context.user_data["step"] = None
        if uid == ADMIN_ID:
            await admin_step(update, context, step, txt)
        return

    if step.startswith("chat_"):
        try:
            peer = int(step.split("_")[1])
        except ValueError:
            context.user_data["step"] = None
            return
        await relay_chat(update, context, peer, txt)
        return

    if step.startswith("rc_"):  # إشعار عمولة أو تغذية
        if len(txt) > 300:
            await update.message.reply_text("النص طويل، اكتب رقم العملية بس أو ارسل صورة الإشعار.")
            return
        try:
            rid = int(step[3:])
        except ValueError:
            context.user_data["step"] = None
            return
        await submit_payreq_receipt(update, context, rid, "text", txt)
        return

    if step == "receipt":
        if len(txt) > 300:
            await update.message.reply_text("النص طويل، اكتب رقم العملية بس أو ارسل صورة الإشعار.")
            return
        await submit_receipt(update, context, "text", txt)
        return

    if step == "complaint":
        if time.time() - context.user_data.get("_c", 0) < 60:
            await update.message.reply_text("⏳ انتظر دقيقة قبل شكوى جديدة.")
            return
        context.user_data["_c"] = time.time()
        run("INSERT INTO complaints (user_id, text) VALUES (?,?)", (uid, txt[:1000]))
        context.user_data["step"] = None
        u = get_user(uid)
        sent = await notify(context, ADMIN_ID,
                            f"📩 شكوى جديدة\n👤 {u[1]}\n🆔 رقم اللاعب: #{u[7]} | تيليجرام: {uid}\n\n{txt[:1000]}",
                            reply_markup=Kb([[Btn("💬 رد على اللاعب", callback_data=f"chat_{uid}")]]))
        if sent:
            run("UPDATE complaints SET status='read' WHERE user_id=? AND status='new'", (uid,))
        await update.message.reply_text("تم إرسال شكواك للمدير ✅", reply_markup=main_menu())
        return

    # ── عرض وحش للبيع بسعر خاص ──
    if step.startswith("sp_"):
        try:
            mid = int(step[3:])
        except ValueError:
            context.user_data["step"] = None
            return
        m = fetch1("SELECT species, level FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m:
            context.user_data["step"] = None
            await update.message.reply_text("الوحش دا ما متاح للعرض.", reply_markup=main_menu())
            return
        if market_blocked(get_user(uid)):
            context.user_data["step"] = None
            await update.message.reply_text("⛔ السوق مقفول ليك لحدي سداد العمولة.", reply_markup=main_menu())
            return
        price = parse_price(txt)
        if price is None:
            await update.message.reply_text(f"❌ اكتب السعر أرقام بس، بين {MIN_PRICE} و{MAX_PRICE}.")
            return
        context.user_data["step"] = None
        await update.message.reply_text(
            f"⚠️ تأكيد العرض للبيع\n\n🐉 {m[0]} م{m[1]}\n💰 السعر اللي حددتو: {price} جنيه\n\n"
            "بعد التأكيد بيتعرض الوحش في السوق وبينتقل لقسم «معروضاتي». تقدر تغيّر سعرو أي وقت من هناك طالما ما اتحجز لمشتري.",
            reply_markup=Kb([[Btn("✅ أؤكد العرض بالسعر دا", callback_data=f"sellp_{mid}_{price}")],
                             [Btn("🔙 إلغاء", callback_data=f"view_{mid}")]]))
        return

    # ── تغيير سعر وحش معروض ──
    if step.startswith("cp_"):
        try:
            mid = int(step[3:])
        except ValueError:
            context.user_data["step"] = None
            return
        m = fetch1("SELECT species, level, seller FROM monsters WHERE id=? AND status='listed'", (mid,))
        if not m or not (m[2] == uid or (m[2] == 0 and uid == ADMIN_ID)):
            context.user_data["step"] = None
            await update.message.reply_text("ما نقدر نغيّر السعر هسه (الوحش ممكن اتحجز لمشتري أو اتباع).",
                                            reply_markup=back_kb("mylist", "📦 معروضاتي"))
            return
        price = parse_price(txt)
        if price is None:
            await update.message.reply_text(f"❌ اكتب السعر أرقام بس، بين {MIN_PRICE} و{MAX_PRICE}.")
            return
        context.user_data["step"] = None
        if run("UPDATE monsters SET price=? WHERE id=? AND status='listed'", (price, mid)):
            await update.message.reply_text(f"✅ اتغيّر سعر {m[0]} م{m[1]} لـ {price} جنيه.",
                                            reply_markup=back_kb("mylist", "📦 معروضاتي"))
        else:
            await update.message.reply_text("ما نقدر نغيّر السعر هسه (الوحش ممكن اتحجز لمشتري).",
                                            reply_markup=back_kb("mylist", "📦 معروضاتي"))
        return

    # ── تعديل بيانات اللاعب ──
    if step == "ed_name":
        if len(txt.split()) < 4:
            await update.message.reply_text("اكتب اسمك الرباعي كامل")
            return
        run("UPDATE users SET name=? WHERE id=?", (txt[:100], uid))
        context.user_data["step"] = None
        await update.message.reply_text("✅ اتغيّر اسمك.\n\n" + info_text(uid), reply_markup=info_kb())
        return

    if step == "ed_acc":
        if seller_busy(uid):
            context.user_data["step"] = None
            await update.message.reply_text("⛔ عندك عملية بيع جارية، ما بتقدر تغيّر رقم الحساب لحدي ما تكتمل.",
                                            reply_markup=info_kb())
            return
        acc = norm_digits(txt)
        if not (acc.isdigit() and 6 <= len(acc) <= 20):
            await update.message.reply_text("رقم الحساب لازم يكون أرقام بس (6 إلى 20 رقم)")
            return
        if fetch1("SELECT id FROM users WHERE bank_acc=? AND id!=?", (acc, uid)):
            await update.message.reply_text("الرقم دا مسجل لزول تاني ❌")
            return
        run("UPDATE users SET bank_acc=? WHERE id=?", (acc, uid))
        context.user_data["step"] = None
        await update.message.reply_text("✅ اتغيّر رقم حسابك.\n\n" + info_text(uid), reply_markup=info_kb())
        return

    if step == "name":
        if len(txt.split()) < 4:
            await update.message.reply_text("اكتب اسمك الرباعي كامل")
            return
        context.user_data["name"] = txt
        context.user_data["step"] = "bank_type"
        await update.message.reply_text("اختر البنك: بنكك / ماي كاشي / فوري")
        return

    if step == "bank_type":
        if txt not in BANKS:
            await update.message.reply_text("مسموح بس: بنكك / ماي كاشي / فوري")
            return
        context.user_data["bank_type"] = txt
        context.user_data["step"] = "bank_acc"
        await update.message.reply_text("اكتب رقم حسابك في " + txt)
        return

    if step == "bank_acc":
        acc = norm_digits(txt)
        if not (acc.isdigit() and 6 <= len(acc) <= 20):
            await update.message.reply_text("رقم الحساب لازم يكون أرقام بس (6 إلى 20 رقم)")
            return
        if fetch1("SELECT id FROM users WHERE bank_acc=?", (acc,)):
            await update.message.reply_text("الرقم دا مسجل قبل كدا ❌")
            return
        num = next_user_num()
        run("INSERT INTO users (id, name, bank_type, bank_acc, last_seen, num) VALUES (?,?,?,?,?,?)",
            (uid, context.user_data["name"], context.user_data["bank_type"], acc, int(time.time()), num))
        context.user_data["step"] = None
        await update.message.reply_text(
            f"تم تسجيلك ✅\n{context.user_data['name']} | {context.user_data['bank_type']} {acc}\n"
            f"🆔 رقمك الخاص: #{num}", reply_markup=main_menu())
        return

    await update.message.reply_text("اكتب /start عشان تبدأ.")


# ───────────── الصور ─────────────
def add_stock(kind, sp, lv, cnt, file_id=None):
    """kind: adm_mkt (للسوق) | adm_vaultadd (للمخزن)"""
    if file_id:
        run("INSERT OR REPLACE INTO photos (name, file_id) VALUES (?,?)", (f"{sp}|{lv}", file_id))
    if kind == "adm_mkt":
        for _ in range(cnt):
            make_monster(0, sp, lv, status="listed", price=PRICES[lv], seller=0)
        return f"✅ نزل السوق: {cnt} × {sp} م{lv} بسعر {PRICES[lv]}"
    run("INSERT INTO vault (species, level, count) VALUES (?,?,?) "
        "ON CONFLICT(species,level) DO UPDATE SET count=count+?", (sp, lv, cnt, cnt))
    left = fetch1("SELECT count FROM vault WHERE species=? AND level=?", (sp, lv))[0]
    return f"✅ اتضاف للمخزن: {cnt} × {sp} م{lv} (المتوفر هسه {left})"


ADD_HELP = ("ارسل صورة الوحش من معرض الموبايل وفي التعليق (caption) اكتب:\n"
            "النوع | المستوى | العدد\nمثال: تنين | {ex} | 3\n\n"
            "تقدر ترسل صور واحدة بعد التانية. للخروج: /admin")


async def get_receipt_flags(context, file_id, price, acc):
    """فحص محتوى صورة الإشعار (لو الأداة متوفرة). يرجع قائمة تحذيرات"""
    if not OCR_OK:
        return ["ℹ️ محتوى الصورة ما اتفحص آلياً — اتأكد من وصول المبلغ في حسابك."]
    try:
        f = await context.bot.get_file(file_id)
        data = bytes(await f.download_as_bytearray())

        def work():
            img = Image.open(io.BytesIO(data)).convert("L")
            return norm_digits(pytesseract.image_to_string(img, config="--psm 6")).replace(",", "").replace("٬", "")

        text = await asyncio.to_thread(work)
    except Exception as e:
        log.warning("ocr failed: %s", e)
        return ["ℹ️ ما قدرنا نقرأ الصورة آلياً — اتأكد من وصول المبلغ في حسابك."]
    flags = []
    if len(text.strip()) < 10:
        return ["⚠️ الصورة ما فيها نص واضح (ممكن مو إشعار تحويل)."]
    if str(price) not in text:
        flags.append(f"⚠️ مبلغ {price} ما ظاهر في الصورة.")
    if acc and acc not in text and acc[-4:] not in text:
        flags.append("⚠️ رقم حساب المستلم ما ظاهر في الصورة.")
    return flags


async def on_photo(update, context):
    uid = update.effective_user.id
    step = context.user_data.get("step") or ""
    # المدير يضيف وحوش بصور (للسوق أو للمخزن)
    if uid == ADMIN_ID and step in ("adm_mkt", "adm_vaultadd"):
        vault = step == "adm_vaultadd"
        spec = parse_spec(update.message.caption, 2 if vault else 1)
        if not spec or (vault and spec[1] < 2):
            await update.message.reply_text("❌ التعليق غلط.\n" + ADD_HELP.format(ex=2 if vault else 1)
                                            + ("\n(المخزن للمستوى 2 فما فوق)" if vault else ""))
            return
        sp, lv, cnt = spec
        await update.message.reply_text(add_stock(step, sp, lv, cnt, update.message.photo[-1].file_id)
                                        + "\n🖼️ اتحفظت الصورة. ارسل التالي أو /admin للخروج.")
        return
    if not is_bot_on() and uid != ADMIN_ID:
        return
    if uid != ADMIN_ID and is_suspended(uid):
        return
    # إشعار سداد عمولة أو تغذية
    if step.startswith("rc_"):
        try:
            rid = int(step[3:])
        except ValueError:
            context.user_data["step"] = None
            return
        ph = update.message.photo[-1]
        await submit_payreq_receipt(update, context, rid, "photo", ph.file_id, ph.file_unique_id)
        return
    # إشعار شراء وحش
    if fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
        ph = update.message.photo[-1]
        await submit_receipt(update, context, "photo", ph.file_id, ph.file_unique_id)


async def admin_step(update, context, step, txt):
    msg = update.message
    if step == "adm_owner":
        parts = [p.strip() for p in txt.split("|")]
        if len(parts) != 3 or parts[1] not in BANKS or not parts[2]:
            await msg.reply_text("❌ اكتب: الاسم | البنك | الرقم\nالبنك: بنكك / ماي كاشي / فوري", reply_markup=admin_menu())
            return
        set_setting("owner_name", parts[0])
        set_setting("owner_bank", parts[1])
        set_setting("owner_acc", norm_digits(parts[2]))
        await msg.reply_text("تم ✅ اتحفظت بيانات مالك المزرعة:\n" + owner_block(), reply_markup=admin_menu())

    elif step == "adm_price":
        try:
            lvl, price = [int(v) for v in txt.split("=")]
            assert lvl in PRICES and price > 0
        except (ValueError, AssertionError):
            await msg.reply_text("❌ اكتب بالشكل: 1=1200 (المستوى من 1 إلى 5)", reply_markup=admin_menu())
            return
        PRICES[lvl] = price
        set_setting(f"price_{lvl}", price)
        await msg.reply_text(f"تم ✅ سعر المستوى {lvl} بقى {price}", reply_markup=admin_menu())

    elif step == "adm_life":
        try:
            pairs = []
            for ln in txt.splitlines():
                if ln.strip():
                    lvl, hrs = [int(norm_digits(v)) for v in ln.split("=")]
                    assert lvl in LIFE_HOURS and 1 <= hrs <= 24 * 365
                    pairs.append((lvl, hrs))
            assert pairs
        except (ValueError, AssertionError):
            await msg.reply_text("❌ اكتب بالشكل: 1=72 (المستوى من 1 إلى 5، والعمر بالساعات). تقدر تكتب أكتر من سطر.",
                                 reply_markup=admin_menu())
            return
        for lvl, hrs in pairs:
            LIFE_HOURS[lvl] = hrs
            set_setting(f"life_{lvl}", hrs)
        await msg.reply_text("تم ✅ الأعمار الحالية:\n" + life_table(), reply_markup=admin_menu())

    elif step == "adm_feed":
        v = norm_digits(txt)
        if not v.isdigit() or int(v) <= 0:
            await msg.reply_text("❌ اكتب رقم بس. مثال: 100", reply_markup=admin_menu())
            return
        set_setting("feed_price", int(v))
        await msg.reply_text(f"تم ✅ سعر التغذية بقى {int(v)} جنيه.", reply_markup=admin_menu())

    elif step == "adm_bcast":  # معاينة الرسالة الجماعية قبل الإرسال
        n = fetch1("SELECT COUNT(*) FROM users WHERE id!=?", (ADMIN_ID,))[0]
        context.user_data["bc_text"] = txt[:3500]
        await msg.reply_text(f"📢 معاينة الرسالة (بتوصل لـ {n} لاعب):\n\n{txt[:3500]}",
                             reply_markup=Kb([[Btn("✅ أرسل للجميع", callback_data="adm_bcgo")],
                                              [Btn("🔙 إلغاء", callback_data="adm_menu")]]))

    elif step == "adm_dmfind":  # بحث عن لاعب برقمو الخاص أو رقم تيليجرام
        v = norm_digits(txt).lstrip("#")
        r = fetch1("SELECT id FROM users WHERE (num=? OR id=?) AND id!=?", (int(v), int(v), ADMIN_ID)) if v.isdigit() else None
        if not r:
            context.user_data["step"] = "adm_dmfind"
            await msg.reply_text("❌ ما لقيت لاعب بالرقم دا. اكتب الرقم الخاص (مثال 100001) أو رقم تيليجرام:",
                                 reply_markup=dm_kb())
            return
        context.user_data["step"] = f"chat_{r[0]}"
        await msg.reply_text(dm_text(r[0]), reply_markup=dm_kb(r[0]))

    elif step in ("adm_mkt", "adm_vaultadd"):  # إضافة بدون صورة (نص بس)
        vault = step == "adm_vaultadd"
        spec = parse_spec(txt, 2 if vault else 1)
        context.user_data["step"] = step
        if not spec or (vault and spec[1] < 2):
            await msg.reply_text("❌ الصيغة غلط.\n" + ADD_HELP.format(ex=2 if vault else 1))
            return
        await msg.reply_text(add_stock(step, *spec) + "\n(بدون صورة — لو في صورة ارسلها مع التعليق)")


# ───────────── فحص الإشعارات (مشترك) ─────────────
async def prepare_receipt(update, context, kind, content, uniq, price, acc, what):
    """تحقق من الإشعار + منع التكرار + علامات الاشتباه. يرجع (المفتاح، قائمة التحذيرات) أو None لو مرفوض"""
    uid = update.effective_user.id
    msg = update.message
    if kind == "text":
        digits = "".join(ch for ch in norm_digits(content) if ch.isdigit())
        if len(digits) < 6:
            await msg.reply_text("❌ رقم العملية لازم يحتوي على 6 أرقام على الأقل. ارسل رقم العملية الصحيح أو صورة الإشعار.")
            return None
        key = "t:" + digits
    else:
        key = "p:" + (uniq or content)
    if fetch1("SELECT 1 FROM receipts WHERE key=?", (key,)):
        run("UPDATE users SET fakes=COALESCE(fakes,0)+1 WHERE id=?", (uid,))
        n = fetch1("SELECT fakes FROM users WHERE id=?", (uid,))[0]
        await msg.reply_text("🚫 الإشعار دا اتستخدم قبل كدا في عملية تانية، ما بنقبلو. ارسل إشعار التحويل الحقيقي لعمليتك دي.")
        if n >= FAKE_ALERT_AT:
            await notify(context, ADMIN_ID, f"🚨 {display_who(uid)} (تيليجرام {uid}) حاول يستخدم إشعار مكرر "
                                            f"({n} مرات) — {what}.")
        return None
    flags = []
    if kind == "photo":
        if getattr(msg, "forward_origin", None) or getattr(msg, "forward_date", None):
            flags.append("⚠️ الصورة محوّلة (Forward) من محادثة تانية مو مرسلة مباشرة من اللاعب.")
        ph = msg.photo[-1]
        if ph.width < 300 or ph.height < 300:
            flags.append("⚠️ الصورة صغيرة جداً ومش واضحة.")
        flags += await get_receipt_flags(context, content, price, acc)
    else:
        flags.append("ℹ️ الإشعار رقم عملية نصي بدون صورة — اتأكد من حسابك.")
    return key, flags


# ───────────── البيع والشراء ─────────────
def payment_text(mid):
    sp, lv, price, seller = fetch1("SELECT species, level, price, seller FROM monsters WHERE id=?", (mid,))
    name, bank, acc = pay_info(seller)
    head = "حوّل المبلغ إلى:" if seller else "حوّل المبلغ إلى مالك المزرعة:"
    return (f"🐉 {sp} م{lv}\n💰 المبلغ: {price} جنيه\n\n"
            f"{head}\n👤 {name}\n🏦 {bank}\n🔢 {acc}\n\n"
            "📤 بعد التحويل ارسل هنا صورة إشعار التحويل (أو رقم العملية كنص). "
            + ("البوت بيرسل الإشعار للبائع، والبائع بيأكد ويسلّمك الوحش.\n" if seller
               else "البوت بيرسل الإشعار للمدير، وبعد ما يأكد استلام المبلغ بيجيك الوحش.\n")
            + "🛡️ الإشعارات بتتفحص؛ المكرر أو المشبوه بيتبلّغ بيهو المدير.")


def payment_kb(mid):
    seller = fetch1("SELECT seller FROM monsters WHERE id=?", (mid,))[0]
    peer = seller or ADMIN_ID
    return Kb([[Btn("💬 راسل البائع" if seller else "💬 راسل المدير", callback_data=f"chat_{peer}")],
               [Btn("🔙 رجوع", callback_data="back")]])


async def deliver_notice(context, mid, title):
    m = fetch1("SELECT species, level, price, seller, buyer, receipt, flags FROM monsters WHERE id=?", (mid,))
    sp, lv, price, seller, buyer, receipt, flags = m
    b = fetch1("SELECT name, num FROM users WHERE id=?", (buyer,)) or ("", 0)
    kind, _, content = (receipt or ":").partition(":")
    caption = (f"{title}\n🐉 {sp} م{lv}\n💰 {price} جنيه\n👤 المشتري: {b[0]}\n"
               f"🆔 رقم المستخدم الخاص: #{b[1]}\n📱 تيليجرام: {buyer}\n\n"
               "تأكد إن المبلغ وصل حسابك، وبعدين اضغط تأكيد.\n⚠️ بعد التأكيد الوحش بيروح للمشتري ولا رجعة فيه.")
    if flags:
        caption += f"\n\n🛡️ نتيجة فحص الإشعار:\n{flags}"
    kb = Kb([[Btn("✅ تأكيد استلام المبلغ وإرسال الوحش", callback_data=f"sconf_{mid}")],
             [Btn("❌ المبلغ ما وصل", callback_data=f"snot_{mid}")],
             [Btn("💬 راسل المشتري", callback_data=f"chat_{buyer}")]])
    target = seller or ADMIN_ID
    try:
        if kind == "photo":
            await context.bot.send_photo(target, content, caption=caption[:1000], reply_markup=kb)
        else:
            await context.bot.send_message(target, caption + f"\n🧾 رقم العملية: {content}", reply_markup=kb)
        return True
    except TelegramError as e:
        log.warning("deliver_notice failed: %s", e)
        return False


async def submit_receipt(update, context, kind, content, uniq=None):
    uid = update.effective_user.id
    msg = update.message
    m = fetch1("SELECT id, species, level, price, seller FROM monsters WHERE buyer=? AND status='pending'", (uid,))
    if not m:
        await msg.reply_text("ما عندك طلب شراء نشط. اختار وحش من السوق أول.", reply_markup=main_menu())
        return
    mid, sp, lv, price, seller = m

    res = await prepare_receipt(update, context, kind, content, uniq, price, pay_info(seller)[2], f"شراء {sp} م{lv}")
    if not res:
        return
    key, flags = res
    flags_txt = "\n".join(flags)

    if not run("UPDATE monsters SET status='paid', receipt=?, reserved_at=?, reminded=0, flags=? WHERE id=? AND status='pending'",
               (f"{kind}:{content}", int(time.time()), flags_txt, mid)):
        return
    run("INSERT OR IGNORE INTO receipts (key, user_id, mid, ts) VALUES (?,?,?,?)", (key, uid, mid, int(time.time())))
    context.user_data["step"] = None
    title = "🛒 شراء وحش من المزرعة" if not seller else "💸 إشعار تحويل جديد (شراء وحش)"
    if not await deliver_notice(context, mid, title):
        run("UPDATE monsters SET status='pending', receipt=NULL, flags=NULL WHERE id=?", (mid,))
        run("DELETE FROM receipts WHERE key=?", (key,))
        await msg.reply_text("⚠️ ما قدرنا نوصّل الإشعار هسه. حاول تاني بعد شوية أو راسلو من الشات.")
        return
    if seller and any(f.startswith("⚠️") for f in flags):
        await notify(context, ADMIN_ID, f"🛡️ إشعار فيه علامات اشتباه على {sp} م{lv} من {display_who(uid)}:\n{flags_txt}")
    await msg.reply_text("✅ وصل إشعارك. الوحش محجوز ليك وبيجيك فور ما يتأكد استلام المبلغ.",
                         reply_markup=main_menu())


async def finalize_sale(context, mid):
    m = fetch1("SELECT seller, buyer, species, level, price FROM monsters WHERE id=? AND status IN ('paid','disputed')", (mid,))
    if not m:
        return False
    seller, buyer, sp, lv, price = m
    if not run("UPDATE monsters SET owner=buyer, status='owned', seller=NULL, buyer=NULL, price=NULL, "
               "receipt=NULL, reserved_at=NULL, flags=NULL, fed_at=NULL, born_at=?, life_warned=0 "
               "WHERE id=? AND status IN ('paid','disputed')", (int(time.time()), mid)):
        return False
    run("UPDATE users SET bought_total=bought_total+?, bought_n=bought_n+1 WHERE id=?", (price or 0, buyer))
    if seller:
        run("UPDATE users SET sold_total=sold_total+?, sold_n=sold_n+1 WHERE id=?", (price or 0, seller))
    frm = f" من التاجر #{(fetch1('SELECT num FROM users WHERE id=?', (seller,)) or ('',))[0]}" if seller else " من المزرعة"
    await notify(context, buyer, f"🎉 تمت العملية! وصلك الوحش {sp} م{lv}{frm} — شوفو في «وحوشي».")
    for x in {seller, buyer}:
        if x and bump_trades(x):
            await notify(context, x,
                         f"💰 اكتملت {TRADES_LIMIT} عمليات بيع وشراء.\n"
                         f"أرسل {COMMISSION} جنيه لمالك المزرعة:\n{owner_block()}\n\n"
                         "⛔ السوق مقفول ليك لحدي السداد.\n"
                         "بعد التحويل اضغط الزر وارسل إشعار التحويل، والمدير بيأكد ويفتح ليك السوق.",
                         reply_markup=Kb([[Btn("📤 ارسل إشعار سداد العمولة", callback_data="cpay_start")]]))
    return True


async def show_market(q, context, page):
    total = fetch1("SELECT COUNT(*) FROM monsters m LEFT JOIN users u ON u.id=m.seller "
                   "WHERE m.status='listed' AND COALESCE(u.suspended,0)=0")[0]
    if not total:
        await go(q, context, "السوق فاضي حالياً", back_kb())
        return
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1))
    rows = fetch("SELECT m.id, m.species, m.level, m.price, m.seller, u.name, u.last_seen, m.hp, m.atk, m.rarity "
                 "FROM monsters m LEFT JOIN users u ON u.id = m.seller WHERE m.status='listed' AND COALESCE(u.suspended,0)=0 "
                 "ORDER BY CASE WHEN m.seller=0 THEN 1 WHEN COALESCE(u.last_seen,0) > ? THEN 0 ELSE 2 END, m.id DESC LIMIT ? OFFSET ?",
                 (int(time.time()) - ONLINE_WINDOW, PAGE_SIZE, page * PAGE_SIZE))
    uid = q.from_user.id
    lines, kb = [f"🏪 السوق — صفحة {page + 1}/{pages}\n(🟢 المتصلين أول وبتقدر تراسلهم وترسل ليهم إشعار التحويل — اضغط على وحش لتفاصيلو، أو 💬 لمراسلة البائع)\n"], []
    last_g = None
    heads = {0: "🟢 التجار المتصلين", 1: "🏛️ وحوش المزرعة", 2: "🔴 التجار غير المتصلين"}
    for mid, sp, lv, price, seller, sname, seen, hp, atk, rar in rows:
        g = 1 if not seller else (0 if seen and time.time() - seen < ONLINE_WINDOW else 2)
        if g != last_g:
            lines.append(f"\n— {heads[g]} —")
            last_g = g
        who = f"{short_name(sname)}\n   {seen_text(seen)}" if seller else "المزرعة 🏛️"
        mine = " (معروض منك)" if seller == uid else ""
        lines.append(f"🐉 {sp} م{lv} — {price} جنيه{mine}\n   {stats_line(hp, atk, rar)}\n   👤 {who}")
        if seller != uid:
            kb.append([Btn(f"🔍 {sp} م{lv} — {price}", callback_data=f"mv_{mid}"),
                       Btn("💬", callback_data=f"chat_{seller or ADMIN_ID}")])
    nav = []
    if page > 0:
        nav.append(Btn("◀️ السابق", callback_data=f"market_{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("التالي ▶️", callback_data=f"market_{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([Btn("👥 التجار (متصلين / غير متصلين)", callback_data="traders")])
    kb.append([Btn("🔙 رجوع", callback_data="back")])
    await go(q, context, "\n".join(lines)[:4000], Kb(kb))


async def show_traders(q, context, uid):
    """كل التجار اللي عندهم وحوش معروضة: 🟢 متصلين و 🔴 غير متصلين، وزر مراسلة لكل واحد"""
    now = int(time.time())
    rows = fetch("SELECT u.id, u.name, u.num, u.last_seen, COUNT(m.id) FROM monsters m JOIN users u ON u.id=m.seller "
                 "WHERE m.status='listed' AND m.seller!=0 AND m.seller!=? AND COALESCE(u.suspended,0)=0 "
                 "GROUP BY u.id ORDER BY u.last_seen DESC LIMIT 40",
                 (uid,))
    if not rows:
        await go(q, context, "ما في تجار معروضين هسه.", Kb([[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")],
                                                              [Btn("🏪 رجوع للسوق", callback_data="market")]]))
        return
    online = [r for r in rows if r[3] and now - r[3] < ONLINE_WINDOW]
    offline = [r for r in rows if not (r[3] and now - r[3] < ONLINE_WINDOW)]
    lines, kb = ["👥 التجار (اضغط على اسم عشان تراسلو)\n"], []
    for title, grp in (("🟢 متصلين", online), ("🔴 غير متصلين", offline)):
        lines.append(f"\n— {title} ({len(grp)}) —")
        for tid, name, num, seen, cnt in grp:
            lines.append(f"• {short_name(name)} (#{num}) — {cnt} وحش معروض\n   {seen_text(seen)}")
            kb.append([Btn(f"💬 {short_name(name)} (#{num})", callback_data=f"chat_{tid}")])
    kb.append([Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")])
    kb.append([Btn("🏪 رجوع للسوق", callback_data="market")])
    await go(q, context, "\n".join(lines)[:4000], Kb(kb))


async def show_my(q, context, uid):
    """وحوشي: الوحوش الحرة فقط. المعروضة للبيع بتظهر في قسم «معروضاتي»"""
    mine = fetch("SELECT id, species, level, status, hp, atk, rarity, born_at FROM monsters "
                 "WHERE owner=? AND status IN ('owned','feedwait') ORDER BY id", (uid,))
    n_listed = fetch1("SELECT COUNT(*) FROM monsters WHERE seller=? AND status IN ('listed','pending','paid','disputed')", (uid,))[0]
    buying = fetch("SELECT id, species, level, status FROM monsters WHERE buyer=? AND status IN ('pending','paid','disputed')", (uid,))
    lines, kb = ["🐉 وحوشي (اضغط على وحش لتفاصيلو وخياراتو)\n"], []
    for mid, sp, lv, st, hp, atk, rar, born in mine:
        extra = "" if st == "owned" else " — 🔒 تغذية جارية"
        lf = life_line(born, lv)
        lines.append(f"• {sp} م{lv} ({stats_line(hp, atk, rar)}){extra}" + (f"\n   {lf}" if lf else ""))
        if st == "owned":
            kb.append([Btn(f"🔍 {sp} م{lv}", callback_data=f"view_{mid}")])
    if not mine:
        lines.append("ما عندك وحوش جاهزة. اشتري من السوق 🏪")
    if n_listed:
        lines.append(f"\n📦 عندك {n_listed} وحش معروض للبيع — شوفهم وتحكّم فيهم من «معروضاتي».")
    if buying:
        lines.append("\n🛒 طلبات الشراء:")
        bl = {"pending": "في انتظار إشعارك", "paid": "ينتظر التأكيد", "disputed": "نزاع عند المدير"}
        for mid, sp, lv, st in buying:
            lines.append(f"• {sp} م{lv} — {bl[st]}")
            if st == "pending":
                kb.append([Btn(f"📤 ارسل إشعار {sp} م{lv}", callback_data=f"rcpt_{mid}")])
            kb.append([Btn(f"🧾 تفاصيل الشراء {sp} م{lv}", callback_data=f"bdet_{mid}")])
    kb.append([Btn(f"📦 معروضاتي ({n_listed})", callback_data="mylist")])
    kb.append([Btn("🔙 رجوع", callback_data="back")])
    await go(q, context, "\n".join(lines)[:4000], Kb(kb))


async def show_listed(q, context, uid):
    """قسم الوحوش المعروضة للبيع: التاجر (أو المدير لوحوش المزرعة) هنا بيأكد استلام القروش ويسلّم الوحش"""
    is_adm = 1 if uid == ADMIN_ID else 0
    rows = fetch("SELECT m.id, m.species, m.level, m.price, m.status, m.hp, m.atk, m.rarity, b.name, b.num, m.born_at "
                 "FROM monsters m LEFT JOIN users b ON b.id=m.buyer "
                 "WHERE (m.seller=? OR (?=1 AND m.seller=0)) AND m.status IN ('listed','pending','paid','disputed') "
                 "ORDER BY m.id", (uid, is_adm))
    labels = {"listed": "🏪 معروض في السوق", "pending": "⏳ محجوز لمشتري (ينتظر تحويلو)",
              "paid": "💸 المشتري حوّل — ينتظر تأكيدك", "disputed": "⚠️ نزاع عند المدير"}
    lines = ["📦 وحوشي المعروضة للبيع\n"
             "🔐 تسليم الوحش للمشتري بيتم بس بواسطتك أنت (صاحب الوحش) أو مدير المزرعة.\n"
             "💲 تقدر تغيّر سعر أي وحش معروض (ما محجوز) في أي وقت.\n"
             "⚠️ ما تأكد إلا بعد ما تتأكد إن القروش وصلت حسابك فعلاً.\n"]
    kb = []
    for mid, sp, lv, price, st, hp, atk, rar, bname, bnum, born in rows:
        buyer = f"\n   👤 المشتري: {short_name(bname)} (#{bnum})" if bname else ""
        lf = life_line(born, lv) if st == "listed" else ""
        lines.append(f"🐉 {sp} م{lv} — {price} جنيه\n   {stats_line(hp, atk, rar)}\n   {labels[st]}{buyer}"
                     + (f"\n   {lf}" if lf else ""))
        if st == "listed":
            kb.append([Btn(f"💲 غيّر سعر {sp} م{lv} ({price})", callback_data=f"chp_{mid}")])
        if st == "paid":
            kb.append([Btn(f"✅ أكد استلام وسلّم {sp} م{lv}", callback_data=f"sconf_{mid}"),
                       Btn("❌ ما وصل", callback_data=f"snot_{mid}")])
    if not rows:
        lines.append("ما عندك وحوش معروضة للبيع.")
    kb.append([Btn("🐉 وحوشي", callback_data="my"), Btn("🔙 رجوع", callback_data="back")])
    await go(q, context, "\n".join(lines)[:4000], Kb(kb))


# ───────────── طلبات الدفع لمالك المزرعة (عمولة + تغذية) ─────────────
def vault_stock(sp, lv):
    r = fetch1("SELECT count FROM vault WHERE species=? AND level=?", (sp, lv))
    return r[0] if r else 0


def feeds_today(uid):
    return fetch1("SELECT COUNT(*) FROM feeds WHERE user_id=? AND ts>=?", (uid, day_start()))[0]


def payreq_text(rid):
    kind, amount, sp, lv = fetch1("SELECT kind, amount, species, level FROM payreqs WHERE id=?", (rid,))
    if kind == "feed":
        head = f"🍖 تغذية {sp} م{lv} ➜ م{lv + 1}\n💰 سعر التغذية: {amount} جنيه"
        tail = ("⏳ الوحش الأعلى محجوز ليك " f"{RESERVE_SECONDS // 60} دقيقة. بعد ما المدير يأكد استلام المبلغ بيصلك الوحش فوراً.")
    else:
        head = f"💰 سداد عمولة البيع والشراء\n💰 المبلغ: {amount} جنيه"
        tail = "بعد ما المدير يأكد استلام المبلغ بيتفتح ليك السوق."
    return (f"{head}\n\nحوّل المبلغ إلى مالك المزرعة:\n{owner_block()}\n\n"
            f"📤 بعد التحويل ارسل هنا صورة إشعار التحويل (أو رقم العملية كنص).\n{tail}\n"
            "🛡️ الإشعارات بتتفحص؛ المكرر أو المشبوه بيتبلّغ بيهو المدير.")


def payreq_kb(rid):
    kind = fetch1("SELECT kind FROM payreqs WHERE id=?", (rid,))[0]
    rows = [[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")]]
    if kind == "feed":
        rows.append([Btn("❌ إلغاء الطلب", callback_data=f"fcan_{rid}")])
        rows.append([Btn("🔙 التغذية", callback_data="feed")])
    else:
        rows.append([Btn("🔙 رجوع", callback_data="back")])
    return Kb(rows)


def release_feed(rid, new_status):
    """فك حجز الوحش والمخزن لطلب تغذية لسه ما اتأكد"""
    r = fetch1("SELECT mid, species, level, user_id FROM payreqs WHERE id=? AND kind='feed' AND status IN ('wait','paid')", (rid,))
    if not r:
        return None
    mid, sp, lv, uid = r
    run("UPDATE payreqs SET status=? WHERE id=?", (new_status, rid))
    run("UPDATE monsters SET status='owned' WHERE id=? AND status='feedwait'", (mid,))
    run("UPDATE vault SET count=count+1 WHERE species=? AND level=?", (sp, lv + 1))
    return r


async def send_payreq_admin(context, rid):
    """رسالة المدير: عمولة وحدها، أو تغذية وحدها، وفيها الرقم الخاص للاعب"""
    r = fetch1("SELECT p.kind, p.user_id, p.amount, p.species, p.level, p.receipt, p.flags, u.name, u.num "
               "FROM payreqs p LEFT JOIN users u ON u.id=p.user_id WHERE p.id=?", (rid,))
    if not r:
        return False
    pk, puid, amount, sp, lv, receipt, flags, name, num = r
    if pk == "comm":
        head = f"💰 سداد عمولة بيع وشراء\n💵 المبلغ: {amount} جنيه"
        ok_txt = "✅ تأكيد استلام العمولة وفتح السوق"
    else:
        head = f"🍖 طلب جواهر لتغذية وحش\n🐉 {sp} م{lv} ➜ م{lv + 1}\n💵 المبلغ: {amount} جنيه"
        ok_txt = "✅ تأكيد استلام المبلغ وإرسال الجواهر"
    cap = (f"{head}\n👤 {name}\n🆔 رقم المستخدم الخاص: #{num}\n📱 تيليجرام: {puid}\n\n"
           "تأكد إن المبلغ وصل حسابك، وبعدين اضغط تأكيد.")
    if flags:
        cap += f"\n\n🛡️ نتيجة فحص الإشعار:\n{flags}"
    kb = Kb([[Btn(ok_txt, callback_data=f"adq_conf_{rid}")],
             [Btn("❌ المبلغ ما وصل", callback_data=f"adq_no_{rid}")],
             [Btn("💬 راسل اللاعب", callback_data=f"chat_{puid}")]])
    kind, _, content = (receipt or ":").partition(":")
    try:
        if kind == "photo":
            await context.bot.send_photo(ADMIN_ID, content, caption=cap[:1000], reply_markup=kb)
        else:
            await context.bot.send_message(ADMIN_ID, cap + f"\n🧾 رقم العملية: {content}", reply_markup=kb)
        return True
    except TelegramError as e:
        log.warning("send_payreq_admin failed: %s", e)
        return False


async def submit_payreq_receipt(update, context, rid, kind, content, uniq=None):
    uid = update.effective_user.id
    msg = update.message
    r = fetch1("SELECT kind, amount, species, level, status FROM payreqs WHERE id=? AND user_id=?", (rid, uid))
    if not r or r[4] != "wait":
        context.user_data["step"] = None
        await msg.reply_text("الطلب دا انتهى أو اتنفذ.", reply_markup=main_menu())
        return
    pk, amount, sp, lv, _ = r
    what = "سداد عمولة" if pk == "comm" else f"تغذية {sp} م{lv}"
    res = await prepare_receipt(update, context, kind, content, uniq, amount, owner_info()[2], what)
    if not res:
        return
    key, flags = res
    if not run("UPDATE payreqs SET status='paid', receipt=?, flags=?, ts=? WHERE id=? AND status='wait'",
               (f"{kind}:{content}", "\n".join(flags), int(time.time()), rid)):
        return
    run("INSERT OR IGNORE INTO receipts (key, user_id, mid, ts) VALUES (?,?,?,?)", (key, uid, -rid, int(time.time())))
    if not await send_payreq_admin(context, rid):
        run("UPDATE payreqs SET status='wait', receipt=NULL, flags=NULL WHERE id=?", (rid,))
        run("DELETE FROM receipts WHERE key=?", (key,))
        await msg.reply_text("⚠️ ما قدرنا نوصّل الإشعار للمدير هسه. حاول تاني بعد شوية.")
        return
    context.user_data["step"] = None
    await msg.reply_text("✅ وصل إشعارك للمدير. بيجيك إشعار فور ما يأكد استلام المبلغ.", reply_markup=main_menu())


# ───────────── التغذية ─────────────
async def show_feed(q, context, uid, u):
    price = feed_price()
    lines = ["🍖 التغذية\n",
             f"الوحش بياكل جواهر بـ {price} جنيه وبيكبر للمستوى الأعلى.\n"
             "💳 بتحوّل المبلغ لمالك المزرعة، وبعد ما المدير يأكد استلامو بيجيك الوحش الأعلى.\n"
             f"📊 تغذياتك اليوم: {feeds_today(uid)}\n"
             "⏰ كل وحش بيتغذى مرة واحدة كل 24 ساعة.\n"]
    kb = []
    open_reqs = fetch("SELECT id, species, level, status FROM payreqs WHERE kind='feed' AND user_id=? AND status IN ('wait','paid')", (uid,))
    if open_reqs:
        lines.append("📋 طلباتك الجارية:")
        for rid, sp, lv, st in open_reqs:
            if st == "wait":
                lines.append(f"• {sp} م{lv} ➜ م{lv + 1} — في انتظار إشعار التحويل")
                kb.append([Btn(f"📤 ارسل إشعار {sp} م{lv}", callback_data=f"rcr_{rid}"),
                           Btn("❌ إلغاء", callback_data=f"fcan_{rid}")])
            else:
                lines.append(f"• {sp} م{lv} ➜ م{lv + 1} — ينتظر تأكيد المدير")
        lines.append("")
    mons = fetch("SELECT id, species, level, fed_at FROM monsters WHERE owner=? AND status='owned' AND level<? ORDER BY species, level, id",
                 (uid, MAX_LEVEL))
    if not mons:
        lines.append("ما عندك وحوش قابلة للتغذية (المستوى الأقصى م5 ما بيتغذى، وتقدر تذبحو من «وحوشي»). اشتري من السوق 🏪")
    for mid, sp, lv, fed_at in mons[:25]:
        left = feed_left(fed_at)
        if left > 0:
            lines.append(f"• {sp} م{lv} — 🕒 اتغذى قريب، بيتغذى تاني بعد {left_text(left)}")
        elif vault_stock(sp, lv + 1) > 0:
            lines.append(f"• {sp} م{lv} ➜ م{lv + 1} ✅")
            kb.append([Btn(f"🍖 غذّي {sp} م{lv} ➜ م{lv + 1}", callback_data=f"feed_{mid}")])
        else:
            lines.append(f"• {sp} م{lv} — ما في م{lv + 1} في المخزن هسه ⏳")
    kb.append([Btn("🔙 رجوع", callback_data="back")])
    await go(q, context, "\n".join(lines)[:4000], Kb(kb))


# ───────────── الأزرار ─────────────
async def on_button(update, context):
    q = update.callback_query
    uid = q.from_user.id
    data = q.data

    now = time.time()
    if now - context.user_data.get("_t", 0) < 0.7:
        await q.answer("⏳ على مهلك شوية")
        return
    context.user_data["_t"] = now
    await q.answer()

    if not is_bot_on() and uid != ADMIN_ID:
        await edit_any(q, "⏸️ البوت متوقف حالياً للصيانة.")
        return
    # اللاعب الموقوف: بس يقدر يراسل المدير
    if uid != ADMIN_ID and is_suspended(uid) and data != f"chat_{ADMIN_ID}":
        await go(q, context, SUSPENDED_TEXT, Kb([[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")]]))
        return
    is_adm_data = data.startswith(("adm_", "adr_", "adp_", "adq_"))
    if is_adm_data and uid != ADMIN_ID:
        return
    u = get_user(uid)
    if not u and not is_adm_data and not (uid == ADMIN_ID and data.startswith("chat_")):
        await edit_any(q, "اكتب /start للتسجيل أول.")
        return

    if data == "back":
        context.user_data["step"] = None
        await go(q, context, "اختر قسم:", main_menu())

    # ── السوق ──
    elif data == "market" or data.startswith("market_"):
        await show_market(q, context, int(data.split("_")[1]) if "_" in data else 0)

    elif data == "traders":
        await show_traders(q, context, uid)

    elif data.startswith("mv_"):  # تفاصيل وحش في السوق
        mid = int(data.split("_")[1])
        m = fetch1("SELECT m.species, m.level, m.price, m.seller, m.status, u.name, u.last_seen, m.hp, m.atk, m.rarity, m.code, u.num "
                   "FROM monsters m LEFT JOIN users u ON u.id=m.seller WHERE m.id=?", (mid,))
        if not m or m[4] != "listed":
            await go(q, context, "الوحش دا ما متاح هسه (ممكن زول تاني حجزو).", back_kb("market", "🏪 رجوع للسوق"))
            return
        sp, lv, price, seller, _, sname, seen, hp, atk, rar, code, snum = m
        if seller:
            who = f"{short_name(sname)} (رقم #{snum})\n{seen_text(seen)}"
        else:
            who = "المزرعة 🏛️"
        text = f"{card_text(sp, lv, hp, atk, rar, code)}\n💰 السعر: {price} جنيه\n👤 البائع: {who}"
        kb = []
        if seller != uid:
            kb.append([Btn("🛒 اشتري الوحش", callback_data=f"buy_{mid}")])
            kb.append([Btn("💬 راسل البائع" if seller else "💬 راسل المدير", callback_data=f"chat_{seller or ADMIN_ID}")])
        kb.append([Btn("🏪 رجوع للسوق", callback_data="market")])
        await send_screen(q, context, text, Kb(kb), get_photo(sp, lv))

    elif data.startswith("buy_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT m.species, m.level, m.price, m.seller, m.status, u.name, u.last_seen, m.hp, m.atk, m.rarity "
                   "FROM monsters m LEFT JOIN users u ON u.id=m.seller WHERE m.id=?", (mid,))
        if not m or m[4] != "listed":
            await go(q, context, "الوحش دا ما متاح هسه (ممكن زول تاني حجزو).", back_kb("market", "🏪 رجوع للسوق"))
        elif m[3] == uid:
            await go(q, context, "دا وحشك أنت 😄", back_kb("market", "🏪 رجوع للسوق"))
        elif m[3] and is_suspended(m[3]):
            await go(q, context, "⛔ البائع دا موقوف حالياً، اختار وحش تاني.", back_kb("market", "🏪 رجوع للسوق"))
        elif market_blocked(u):
            await go(q, context, "⛔ السوق مقفول ليك لحدي سداد العمولة. شوف «رصيدي».", back_kb())
        elif fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
            await go(q, context, "عندك طلب شراء مفتوح. أكملو من «وحوشي» أو انتظر انتهاء مهلتو.", back_kb())
        else:
            sp, lv, price, seller, _, sname, seen, hp, atk, rar = m
            who = f"{short_name(sname)}\n{seen_text(seen)}" if seller else "المزرعة 🏛️"
            await go(q, context, f"🛒 تأكيد الشراء\n\n🐉 {sp} م{lv}\n{stats_line(hp, atk, rar)}\n💰 {price} جنيه\n👤 البائع: {who}\n"
                                 f"⏳ عمر الوحش بيبدأ من الصفر لحظة استلامك ليهو ({dur_text(LIFE_HOURS.get(lv, 72) * 3600)}).\n\n"
                                 f"بعد التأكيد بيتحجز الوحش ليك {RESERVE_SECONDS // 60} دقيقة عشان تحوّل وترسل إشعار التحويل.",
                     Kb([[Btn("✅ تأكيد الشراء", callback_data=f"buyc_{mid}_{price}")],
                         [Btn("🔙 إلغاء", callback_data="market")]]))

    elif data.startswith("buyc_"):
        parts = data.split("_")
        mid = int(parts[1])
        exp_price = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else -1
        if market_blocked(u):
            await go(q, context, "⛔ السوق مقفول ليك لحدي سداد العمولة.", back_kb())
            return
        if fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
            await go(q, context, "عندك طلب شراء مفتوح بالفعل.", back_kb())
            return
        if not run("UPDATE monsters SET status='pending', buyer=?, reserved_at=? WHERE id=? AND status='listed' AND seller!=? AND price=? "
                   "AND COALESCE((SELECT suspended FROM users WHERE id=monsters.seller),0)=0",
                   (uid, int(now), mid, uid, exp_price)):
            await go(q, context, "الوحش دا ما متاح هسه (زول تاني حجزو أو البائع غيّر السعر). شوفو تاني من السوق.",
                     back_kb("market", "🏪 رجوع للسوق"))
            return
        seller = fetch1("SELECT seller FROM monsters WHERE id=?", (mid,))[0]
        if not pay_info(seller)[2]:
            run("UPDATE monsters SET status='listed', buyer=NULL, reserved_at=NULL WHERE id=?", (mid,))
            await go(q, context, "⚠️ بيانات الدفع لهذا الوحش غير متوفرة حالياً. تواصل مع المدير.", back_kb())
            return
        context.user_data["step"] = "receipt"
        await go(q, context, f"✅ تم حجز الوحش لك لمدة {RESERVE_SECONDS // 60} دقيقة ⏳\n\n" + payment_text(mid), payment_kb(mid))

    elif data.startswith("rcpt_"):
        mid = int(data.split("_")[1])
        if fetch1("SELECT 1 FROM monsters WHERE id=? AND buyer=? AND status='pending'", (mid, uid)):
            context.user_data["step"] = "receipt"
            await go(q, context, payment_text(mid), payment_kb(mid))
        else:
            await go(q, context, "الطلب دا انتهى أو اتنفذ.", back_kb())

    # ── تفاصيل الشراء (للمشتري): بتختفي بمجرد تسليم الوحش ──
    elif data.startswith("bdet_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level, price, seller, status FROM monsters "
                   "WHERE id=? AND buyer=? AND status IN ('pending','paid','disputed')", (mid, uid))
        if not m:  # بعد التسليم (buyer=NULL) الشرط دا ما بيتحقق، فالتفاصيل بتختفي
            await go(q, context, "تفاصيل الشراء دي اتشالت (العملية اكتملت أو انتهت).", back_kb("my", "🐉 وحوشي"))
            return
        sp, lv, price, seller, st = m
        name, bank, acc = pay_info(seller)
        stl = {"pending": "⏳ في انتظار إشعار التحويل", "paid": "💸 اتبعت الإشعار — ينتظر تأكيد البائع",
               "disputed": "⚠️ نزاع عند المدير"}
        if seller:
            num = (fetch1("SELECT num FROM users WHERE id=?", (seller,)) or ("-",))[0]
            who = f"👤 التاجر: {name}\n🆔 رقمو الخاص في البوت: #{num}\n"
        else:
            who = f"🏛️ المزرعة — المالك: {name}\n"
        text = (f"🧾 تفاصيل الشراء\n\n🐉 {sp} م{lv}\n💰 المبلغ: {price} جنيه\n📌 الحالة: {stl[st]}\n\n"
                f"{who}🏦 البنك: {bank}\n🔢 رقم الحساب: {acc}\n\n"
                "ℹ️ التفاصيل دي بتختفي بمجرد ما الوحش يوصلك.")
        kb = []
        if st == "pending":
            kb.append([Btn("📤 ارسل إشعار التحويل", callback_data=f"rcpt_{mid}")])
        kb.append([Btn("💬 راسل التاجر" if seller else "💬 راسل المدير", callback_data=f"chat_{seller or ADMIN_ID}")])
        kb.append([Btn("🔙 وحوشي", callback_data="my")])
        await go(q, context, text, Kb(kb))

    # ── الشات الصغير ──
    elif data.startswith("chat_"):
        peer = int(data.split("_")[1])
        if peer == uid:
            await go(q, context, "دا أنت 😄", back_kb())
            return
        if peer != ADMIN_ID and not get_user(peer):
            await go(q, context, "الزول دا ما موجود.", back_kb())
            return
        context.user_data["step"] = f"chat_{peer}"
        if uid == ADMIN_ID:
            await go(q, context, dm_text(peer), dm_kb(peer))
        else:
            info = ""
            if peer != ADMIN_ID:
                p = fetch1("SELECT last_seen FROM users WHERE id=?", (peer,))
                info = f"\n{seen_text(p[0])}"
            await go(q, context, f"💬 شات مع {display_who(peer)}{info}\n\nاكتب رسالتك هنا وبتوصلو فوراً (اللاعب ما بيشوف غير اسمك الأول ورقمك).",
                     back_kb("back", "🔙 خروج"))

    # ── سداد العمولة ──
    elif data == "cpay_start":
        due = u[5]
        if not due:
            await go(q, context, "ما عليك عمولة مستحقة ✅", back_kb())
        elif not owner_info()[2]:
            await go(q, context, "⚠️ بيانات حساب مالك المزرعة لسه ما اتضافت. تواصل مع المدير.",
                     back_kb("chat_" + str(ADMIN_ID), "💬 راسل المدير"))
        elif fetch1("SELECT 1 FROM payreqs WHERE kind='comm' AND user_id=? AND status='paid'", (uid,)):
            await go(q, context, "⏳ إشعار سداد العمولة عند المدير وينتظر التأكيد.", back_kb())
        else:
            r = fetch1("SELECT id FROM payreqs WHERE kind='comm' AND user_id=? AND status='wait'", (uid,))
            if r:
                rid = r[0]
                run("UPDATE payreqs SET amount=? WHERE id=?", (due, rid))
            else:
                cur = con.execute("INSERT INTO payreqs (kind, user_id, amount, status, ts) VALUES ('comm',?,?,'wait',?)",
                                  (uid, due, int(now)))
                con.commit()
                rid = cur.lastrowid
            context.user_data["step"] = f"rc_{rid}"
            await go(q, context, payreq_text(rid), payreq_kb(rid))

    # ── التغذية ──
    elif data == "feed":
        await show_feed(q, context, uid, u)

    elif data.startswith("feed_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level, hp, atk, rarity, code FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m or m[1] >= MAX_LEVEL:
            await go(q, context, "الوحش دا ما متاح للتغذية.", back_kb("feed", "🍖 التغذية"))
            return
        sp, lv = m[0], m[1]
        price = feed_price()
        left = feed_left((fetch1("SELECT fed_at FROM monsters WHERE id=?", (mid,)) or (0,))[0])
        if left > 0:
            await go(q, context, f"⏳ الوحش دا اتغذى قريب. بيقدر يتغذى تاني بعد {left_text(left)}.", back_kb("feed", "🍖 التغذية"))
        elif vault_stock(sp, lv + 1) <= 0:
            await go(q, context, f"ما في {sp} م{lv + 1} في المخزن هسه، جرّب بعدين.", back_kb("feed", "🍖 التغذية"))
        else:
            await send_screen(q, context,
                              f"🍖 تأكيد طلب التغذية\n\n{card_text(*m)}\n\nبياكل جواهر بـ {price} جنيه ➜ بيصير {sp} م{lv + 1} "
                              "(بإحصائيات وكود جديد، والوحش الحالي بيتبدّل).\n"
                              f"⏳ الوحش الجديد بيبدأ عمرو من الصفر ({dur_text(LIFE_HOURS.get(lv + 1, 72) * 3600)}).\n"
                              "بعد التأكيد بنوريك حساب مالك المزرعة عشان تحوّل المبلغ.",
                              Kb([[Btn("✅ اطلب الجواهر", callback_data=f"feedc_{mid}")],
                                  [Btn("🔙 إلغاء", callback_data="feed")]]),
                              get_photo(sp, lv))

    elif data.startswith("feedc_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m or m[1] >= MAX_LEVEL:
            await go(q, context, "ما قدرنا نغذي الوحش دا.", back_kb("feed", "🍖 التغذية"))
            return
        sp, lv = m
        left = feed_left((fetch1("SELECT fed_at FROM monsters WHERE id=?", (mid,)) or (0,))[0])
        if left > 0:
            await go(q, context, f"⏳ الوحش دا اتغذى قريب. بيقدر يتغذى تاني بعد {left_text(left)}.", back_kb("feed", "🍖 التغذية"))
            return
        if fetch1("SELECT 1 FROM payreqs WHERE kind='feed' AND user_id=? AND status='wait'", (uid,)):
            await go(q, context, "عندك طلب تغذية مفتوح. أكملو (أو الغيهو) من «التغذية» أول.", back_kb("feed", "🍖 التغذية"))
            return
        if not owner_info()[2]:
            await go(q, context, "⚠️ بيانات حساب مالك المزرعة لسه ما اتضافت. تواصل مع المدير.",
                     back_kb("chat_" + str(ADMIN_ID), "💬 راسل المدير"))
            return
        # نحجز وحش من المخزن (عملية ذرية) ونقفل وحش اللاعب لحدي ما المدير يأكد
        if not run("UPDATE vault SET count=count-1 WHERE species=? AND level=? AND count>0", (sp, lv + 1)):
            await go(q, context, f"ما في {sp} م{lv + 1} في المخزن هسه.", back_kb("feed", "🍖 التغذية"))
            return
        if not run("UPDATE monsters SET status='feedwait' WHERE id=? AND owner=? AND status='owned'", (mid, uid)):
            run("UPDATE vault SET count=count+1 WHERE species=? AND level=?", (sp, lv + 1))
            await go(q, context, "ما قدرنا نغذي الوحش دا.", back_kb("feed", "🍖 التغذية"))
            return
        cur = con.execute("INSERT INTO payreqs (kind, user_id, amount, mid, species, level, status, ts) "
                          "VALUES ('feed',?,?,?,?,?,'wait',?)", (uid, feed_price(), mid, sp, lv, int(now)))
        con.commit()
        rid = cur.lastrowid
        context.user_data["step"] = f"rc_{rid}"
        await go(q, context, payreq_text(rid), payreq_kb(rid))

    elif data.startswith("rcr_"):  # إكمال إرسال إشعار طلب تغذية
        rid = int(data.split("_")[1])
        if fetch1("SELECT 1 FROM payreqs WHERE id=? AND user_id=? AND status='wait'", (rid, uid)):
            context.user_data["step"] = f"rc_{rid}"
            await go(q, context, payreq_text(rid), payreq_kb(rid))
        else:
            await go(q, context, "الطلب دا انتهى أو اتنفذ.", back_kb("feed", "🍖 التغذية"))

    elif data.startswith("fcan_"):  # إلغاء طلب تغذية لسه ما اتحوّل
        rid = int(data.split("_")[1])
        if fetch1("SELECT 1 FROM payreqs WHERE id=? AND user_id=? AND status='wait'", (rid, uid)) and release_feed(rid, "cancel"):
            context.user_data["step"] = None
            await go(q, context, "تم إلغاء طلب التغذية ✅", back_kb("feed", "🍖 التغذية"))
        else:
            await go(q, context, "الطلب دا انتهى أو اتنفذ.", back_kb("feed", "🍖 التغذية"))

    # ── وحوشي ومعروضاتي ──
    elif data == "my":
        await show_my(q, context, uid)

    elif data == "mylist":
        await show_listed(q, context, uid)

    elif data.startswith("view_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level, hp, atk, rarity, code FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m:
            await go(q, context, "الوحش دا ما متاح.", back_kb("my", "🐉 وحوشي"))
            return
        kb = [[Btn("💲 اعرضو للبيع", callback_data=f"sell_{mid}")]]
        if m[1] < MAX_LEVEL:
            kb.append([Btn("🍖 غذّيه", callback_data=f"feed_{mid}")])
        if m[1] == SLAUGHTER_LEVEL:
            kb.append([Btn(f"🔪 اذبح (م{SLAUGHTER_LEVEL} ➜ {SLAUGHTER_COUNT} وحوش م{SLAUGHTER_YIELD_LEVEL})",
                           callback_data=f"slaughter_{mid}")])
        kb.append([Btn("🔙 وحوشي", callback_data="my")])
        lf = life_line((fetch1("SELECT born_at FROM monsters WHERE id=?", (mid,)) or (0,))[0], m[1])
        await send_screen(q, context, card_text(*m) + (f"\n{lf}" if lf else ""), Kb(kb), get_photo(m[0], m[1]))

    # ── الذبح: وحش م5 ➜ 3 وحوش م2 ──
    elif data.startswith("slaughter_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level, hp, atk, rarity, code FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m or m[1] != SLAUGHTER_LEVEL:
            await go(q, context, f"الوحش دا ما متاح للذبح (لازم يكون م{SLAUGHTER_LEVEL} وحر).", back_kb("my", "🐉 وحوشي"))
        else:
            await send_screen(q, context,
                              f"🔪 تأكيد الذبح\n\n{card_text(*m)}\n\n"
                              f"⚠️ الوحش دا بيتذبح وبيتحوّل لـ {SLAUGHTER_COUNT} وحوش {m[0]} من المستوى {SLAUGHTER_YIELD_LEVEL} "
                              "(بإحصائيات وأكواد جديدة).\n"
                              f"⏳ كل وحش جديد بيبدأ عمرو من الصفر ({dur_text(LIFE_HOURS.get(SLAUGHTER_YIELD_LEVEL, 72) * 3600)}).\n"
                              "⛔ العملية ما بتتراجع.",
                              Kb([[Btn("✅ أؤكد الذبح", callback_data=f"slaughterc_{mid}")],
                                  [Btn("🔙 إلغاء", callback_data=f"view_{mid}")]]),
                              get_photo(m[0], m[1]))

    elif data.startswith("slaughterc_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species FROM monsters WHERE id=? AND owner=? AND status='owned' AND level=?", (mid, uid, SLAUGHTER_LEVEL))
        if not m or not run("DELETE FROM monsters WHERE id=? AND owner=? AND status='owned' AND level=?", (mid, uid, SLAUGHTER_LEVEL)):
            await go(q, context, "ما قدرنا نذبح الوحش دا.", back_kb("my", "🐉 وحوشي"))
            return
        sp = m[0]
        lines = [f"🔪 تم الذبح! الوحش {sp} م{SLAUGHTER_LEVEL} اتحوّل لـ {SLAUGHTER_COUNT} وحوش م{SLAUGHTER_YIELD_LEVEL}:\n"]
        for _ in range(SLAUGHTER_COUNT):
            nid = make_monster(uid, sp, SLAUGHTER_YIELD_LEVEL)
            run("UPDATE monsters SET born_at=?, life_warned=0 WHERE id=?", (int(now), nid))
            hp, atk, rar, code = fetch1("SELECT hp, atk, rarity, code FROM monsters WHERE id=?", (nid,))
            lines.append(f"• {sp} م{SLAUGHTER_YIELD_LEVEL} ({stats_line(hp, atk, rar)})\n   🔖 {code}")
        lines.append(f"\n⏳ عمر كل وحش: {dur_text(LIFE_HOURS.get(SLAUGHTER_YIELD_LEVEL, 72) * 3600)}")
        await go(q, context, "\n".join(lines), Kb([[Btn("🐉 وحوشي", callback_data="my")]]))

    # ── عرض للبيع ──
    elif data.startswith("sell_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m:
            await go(q, context, "الوحش دا ما متاح للعرض.", back_kb("my"))
        elif market_blocked(u):
            await go(q, context, "⛔ السوق مقفول ليك لحدي سداد العمولة.", back_kb())
        else:
            await go(q, context, f"⚠️ تأكيد العرض للبيع\n\n🐉 {m[0]} م{m[1]}\n💰 السعر العام: {PRICES[m[1]]} جنيه (أو تحدد سعر خاص بيك)\n\n"
                                 "• البوت بيمسك الوحش من لحظة العرض وبينتقل لقسم «معروضاتي».\n"
                                 "• عمر الوحش بيفضل ماشي لحدي ما يتباع (لو خلص قبل البيع بيموت)، وعند البيع عمرو بيرجع للصفر مع المشتري.\n"
                                 "• ما بتقدر تسحبو أو تلغي البيع بعد كدا، لكن تقدر تغيّر سعرو أي وقت من «معروضاتي» طالما ما اتحجز.\n"
                                 "• تسليمو للمشتري بيتم بس بواسطتك (بعد ما تتأكد من وصول القروش) أو بواسطة مدير المزرعة.",
                     Kb([[Btn(f"✅ أعرضو بالسعر العام ({PRICES[m[1]]})", callback_data=f"sellc_{mid}")],
                         [Btn("💲 أعرضو بسعر خاص", callback_data=f"setp_{mid}")],
                         [Btn("🔙 إلغاء", callback_data=f"view_{mid}")]]))

    elif data.startswith("sellc_"):
        mid = int(data.split("_")[1])
        lvl = fetch1("SELECT level FROM monsters WHERE id=?", (mid,))
        if lvl and not market_blocked(u) and run(
                "UPDATE monsters SET status='listed', seller=?, price=? WHERE id=? AND owner=? AND status='owned'",
                (uid, PRICES[lvl[0]], mid, uid)):
            await go(q, context, "✅ اتعرض الوحش في السوق وانتقل لقسم «معروضاتي». بتوصلك رسالة لما مشتري يحوّل.",
                     back_kb("mylist", "📦 معروضاتي"))
        else:
            await go(q, context, "ما قدرنا نعرض الوحش دا.", back_kb("my"))

    # ── عرض بسعر خاص ──
    elif data.startswith("setp_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m:
            await go(q, context, "الوحش دا ما متاح للعرض.", back_kb("my", "🐉 وحوشي"))
        elif market_blocked(u):
            await go(q, context, "⛔ السوق مقفول ليك لحدي سداد العمولة.", back_kb())
        else:
            context.user_data["step"] = f"sp_{mid}"
            await go(q, context, f"💲 اكتب السعر اللي عايز تبيع بيهو {m[0]} م{m[1]} (أرقام بس، من {MIN_PRICE} لحدي {MAX_PRICE}).\n"
                                 f"السعر العام: {PRICES[m[1]]} جنيه",
                     back_kb(f"view_{mid}", "🔙 إلغاء"))

    elif data.startswith("sellp_"):
        parts = data.split("_")
        mid = int(parts[1])
        price = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        if (not (MIN_PRICE <= price <= MAX_PRICE) or market_blocked(u) or not run(
                "UPDATE monsters SET status='listed', seller=?, price=? WHERE id=? AND owner=? AND status='owned'",
                (uid, price, mid, uid))):
            await go(q, context, "ما قدرنا نعرض الوحش دا.", back_kb("my", "🐉 وحوشي"))
        else:
            context.user_data["step"] = None
            await go(q, context, f"✅ اتعرض الوحش في السوق بسعر {price} جنيه وانتقل لقسم «معروضاتي». "
                                 "تقدر تغيّر السعر من هناك في أي وقت.",
                     back_kb("mylist", "📦 معروضاتي"))

    # ── تغيير سعر وحش معروض ──
    elif data.startswith("chp_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level, price, seller FROM monsters WHERE id=? AND status='listed'", (mid,))
        if not m or not (m[3] == uid or (m[3] == 0 and uid == ADMIN_ID)):
            await go(q, context, "ما نقدر نغيّر السعر هسه (الوحش ممكن اتحجز لمشتري أو اتباع).", back_kb("mylist", "📦 معروضاتي"))
        else:
            context.user_data["step"] = f"cp_{mid}"
            await go(q, context, f"💲 تغيير سعر {m[0]} م{m[1]}\nالسعر الحالي: {m[2]} جنيه\n\n"
                                 f"اكتب السعر الجديد (أرقام بس، من {MIN_PRICE} لحدي {MAX_PRICE}):",
                     back_kb("mylist", "🔙 إلغاء"))

    # ── تعديل بيانات اللاعب (من «معلوماتي») ──
    elif data == "ed_name":
        context.user_data["step"] = "ed_name"
        await go(q, context, f"✏️ اسمك الحالي: {u[1]}\n\nاكتب اسمك الرباعي الجديد:", back_kb("info", "🔙 إلغاء"))

    elif data in ("ed_bank", "ed_acc"):
        if seller_busy(uid):
            context.user_data["step"] = None
            await go(q, context, "⛔ عندك عملية بيع جارية (محجوز / ينتظر تأكيد / نزاع)، ما بتقدر تغيّر بيانات البنك لحدي ما تكتمل.",
                     back_kb("info", "🔙 رجوع"))
        elif data == "ed_bank":
            kb = [[Btn(b, callback_data=f"ebk_{i}")] for i, b in enumerate(BANKS)]
            kb.append([Btn("🔙 إلغاء", callback_data="info")])
            await go(q, context, f"🏦 البنك الحالي: {u[2]}\n\nاختر البنك الجديد:", Kb(kb))
        else:
            context.user_data["step"] = "ed_acc"
            await go(q, context, f"🔢 رقم حسابك الحالي: {u[3]} ({u[2]})\n\nاكتب رقم الحساب الجديد (أرقام بس):",
                     back_kb("info", "🔙 إلغاء"))

    elif data.startswith("ebk_"):
        try:
            bank = BANKS[int(data.split("_")[1])]
        except (ValueError, IndexError):
            return
        if seller_busy(uid):
            await go(q, context, "⛔ عندك عملية بيع جارية، ما بتقدر تغيّر البنك لحدي ما تكتمل.", back_kb("info", "🔙 رجوع"))
        else:
            run("UPDATE users SET bank_type=? WHERE id=?", (bank, uid))
            await go(q, context, f"✅ اتغيّر البنك لـ {bank}.\n⚠️ لو رقم حسابك مختلف في البنك الجديد، عدّلو بزر «تعديل رقم الحساب».\n\n"
                                 + info_text(uid), info_kb())

    # ── تأكيد البائع (صاحب الوحش) أو المدير فقط ──
    elif data.startswith(("sconf_", "snot_")):
        action, mid = data.split("_")[0], int(data.split("_")[1])
        m = fetch1("SELECT seller, buyer, species, level, price, receipt, status FROM monsters WHERE id=?", (mid,))
        allowed = False
        if m and m[6] in ("paid", "disputed"):
            is_owner = (m[0] == uid) or (m[0] == 0 and uid == ADMIN_ID)
            # التسليم: صاحب الوحش أو المدير فقط. "ما وصل": صاحب الوحش فقط
            allowed = is_owner or (action == "sconf" and uid == ADMIN_ID)
        if not allowed:
            await go(q, context, "العملية دي انتهت أو ما من صلاحياتك.", back_kb())
            return
        seller, buyer, sp, lv, price, receipt, _ = m
        if action == "sconf":
            if await finalize_sale(context, mid):
                if uid == ADMIN_ID and seller:
                    await notify(context, seller, f"ℹ️ المدير سلّم {sp} م{lv} للمشتري.")
                await go(q, context, f"✅ تم تأكيد البيع. الوحش {sp} م{lv} اتبعت للمشتري.", back_kb("mylist", "📦 معروضاتي"))
        elif m[6] == "paid":
            if seller == 0:
                run("UPDATE monsters SET status='listed', buyer=NULL, receipt=NULL, reserved_at=NULL, flags=NULL WHERE id=?", (mid,))
                await notify(context, buyer, f"⚠️ المبلغ ما وصل لحساب المزرعة. الوحش {sp} م{lv} رجع للسوق.")
                await go(q, context, "تم. الوحش رجع للسوق.", back_kb())
            else:
                run("UPDATE monsters SET status='disputed' WHERE id=?", (mid,))
                await notify(context, buyer, f"⚠️ البائع بقول المبلغ ما وصل لحسابو ({sp} م{lv}). الموضوع اتحول للمدير وبيتواصل معاك.")
                await go(q, context, "تم تحويل الموضوع للمدير 📨", back_kb("mylist", "📦 معروضاتي"))
                names = {r[0]: r[1] for r in fetch("SELECT id, name FROM users WHERE id IN (?,?)", (seller, buyer))}
                kind, _, content = (receipt or ":").partition(":")
                cap = (f"⚠️ نزاع على {sp} م{lv} ({price} جنيه)\nالبائع: {names.get(seller)} ({seller})\n"
                       f"المشتري: {names.get(buyer)} ({buyer})")
                kb = Kb([[Btn("✅ سلّم للمشتري", callback_data=f"adr_give_{mid}")],
                         [Btn("↩️ رجّع للسوق", callback_data=f"adr_back_{mid}")]])
                try:
                    if kind == "photo":
                        await context.bot.send_photo(ADMIN_ID, content, caption=cap, reply_markup=kb)
                    else:
                        await context.bot.send_message(ADMIN_ID, cap + f"\nرقم العملية: {content}", reply_markup=kb)
                except TelegramError as e:
                    log.warning("admin dispute notify failed: %s", e)

    # ── حسم النزاعات (مدير) ──
    elif data.startswith("adr_"):
        _, action, mid = data.split("_")
        mid = int(mid)
        if action == "give":
            info = fetch1("SELECT seller, species, level FROM monsters WHERE id=?", (mid,))
            ok = await finalize_sale(context, mid)
            if ok and info and info[0]:
                await notify(context, info[0], f"ℹ️ المدير سلّم {info[1]} م{info[2]} للمشتري بعد وصول التحويل.")
        else:
            m = fetch1("SELECT buyer, species, level FROM monsters WHERE id=? AND status='disputed'", (mid,))
            ok = bool(m) and run("UPDATE monsters SET status='listed', buyer=NULL, receipt=NULL, reserved_at=NULL, flags=NULL WHERE id=?", (mid,)) > 0
            if ok:
                await notify(context, m[0], f"↩️ المدير رجّع الوحش {m[1]} م{m[2]} للسوق.")
        await edit_any(q, "تم ✅" if ok else "العملية دي انتهت.", back_kb("adm_menu", "🛠️ لوحة المدير"))

    # ── تأكيد المدير لسداد العمولة / طلب التغذية ──
    elif data.startswith("adq_"):
        _, action, rid = data.split("_")
        rid = int(rid)
        r = fetch1("SELECT kind, user_id, amount, mid, species, level, status FROM payreqs WHERE id=?", (rid,))
        if not r or r[6] != "paid":
            await edit_any(q, "العملية دي انتهت.", back_kb("adm_menu", "🛠️ لوحة المدير"))
            return
        pk, puid, amount, pmid, sp, lv, _ = r
        if action == "show":
            await send_payreq_admin(context, rid)
        elif action == "conf":
            if not run("UPDATE payreqs SET status='done' WHERE id=? AND status='paid'", (rid,)):
                await edit_any(q, "العملية دي انتهت.", back_kb("adm_menu", "🛠️ لوحة المدير"))
                return
            if pk == "comm":
                run("UPDATE users SET commission_due=0, blocked=0 WHERE id=?", (puid,))
                await notify(context, puid, "✅ تم استلام العمولة، السوق مفتوح ليك من جديد 🏪")
            else:
                # نبدّل وحش اللاعب بالوحش الأعلى (الوحش من المخزن اتحجز وقت الطلب)
                if not run("DELETE FROM monsters WHERE id=? AND owner=? AND status='feedwait'", (pmid, puid)):
                    run("UPDATE payreqs SET status='paid' WHERE id=?", (rid,))
                    await edit_any(q, "⚠️ ما لقيت الوحش الأصلي عند اللاعب، العملية ما اتنفذت.", back_kb("adm_menu", "🛠️ لوحة المدير"))
                    return
                nid = make_monster(puid, sp, lv + 1)
                run("UPDATE monsters SET fed_at=?, born_at=?, life_warned=0 WHERE id=?", (int(now), int(now), nid))
                run("INSERT INTO feeds (user_id, ts, species, from_level, price) VALUES (?,?,?,?,?)", (puid, int(now), sp, lv, amount))
                run("UPDATE users SET feed_n=COALESCE(feed_n,0)+1 WHERE id=?", (puid,))
                card = fetch1("SELECT species, level, hp, atk, rarity, code FROM monsters WHERE id=?", (nid,))
                await notify_card(context, puid, "🍖 تم استلام المبلغ واتغذى الوحش وكبر! 🎉\n⏰ بتقدر تغذيه تاني بعد 24 ساعة.\n\n" + card_text(*card)
                                  + f"\n⏳ عمر الوحش: {dur_text(LIFE_HOURS.get(lv + 1, 72) * 3600)} — بيموت لو ما اتباع قبل ما يخلص.",
                                  get_photo(card[0], card[1]),
                                  Kb([[Btn("🍖 تغذية تانية", callback_data="feed")], [Btn("🐉 وحوشي", callback_data="my")]]))
            await edit_any(q, "تم ✅", back_kb("adm_menu", "🛠️ لوحة المدير"))
        else:  # no
            if pk == "comm":
                run("UPDATE payreqs SET status='rej' WHERE id=? AND status='paid'", (rid,))
                await notify(context, puid, "⚠️ المدير بقول المبلغ ما وصل لحسابو. لو حوّلت فعلاً راسلو من «الشكوى»، أو ارسل الإشعار تاني من «رصيدي».")
            else:
                release_feed(rid, "rej")
                await notify(context, puid, f"⚠️ المدير بقول مبلغ تغذية {sp} م{lv} ما وصل. اتفك الحجز. لو حوّلت فعلاً راسلو من «الشكوى».")
            await edit_any(q, "تم ✅ اتبلّغ اللاعب.", back_kb("adm_menu", "🛠️ لوحة المدير"))

    # ── أدوات المدير للتحويلات المنتظرة ──
    elif data.startswith("adp_"):
        _, action, mid = data.split("_")
        mid = int(mid)
        m = fetch1("SELECT species, level, price, seller, buyer, receipt FROM monsters WHERE id=? AND status='paid'", (mid,))
        if not m:
            await edit_any(q, "العملية دي انتهت.", back_kb("adm_waiting", "⏳ رجوع"))
            return
        sp, lv, price, seller, buyer, receipt = m
        if action == "remind":
            ok = await deliver_notice(context, mid, "🔔 تذكير: المشتري حوّل ومنتظر تأكيدك")
            await notify(context, uid, "✅ اتبعت التذكير للبائع." if ok else "⚠️ ما قدرت أوصل للبائع (ممكن حاجب البوت). كلّمو مباشرة.")
        elif action == "rcpt":
            kind, _, content = (receipt or ":").partition(":")
            try:
                if kind == "photo":
                    await context.bot.send_photo(uid, content, caption=f"🧾 إشعار #{mid} — {sp} م{lv} ({price} جنيه)")
                else:
                    await context.bot.send_message(uid, f"🧾 إشعار #{mid} — {sp} م{lv} ({price} جنيه)\nرقم العملية: {content}")
            except TelegramError as e:
                log.warning("receipt show failed: %s", e)
        elif action == "give":
            await edit_any(q, f"⚠️ تسليم {sp} م{lv} للمشتري بدون تأكيد البائع\n\n"
                              "اتأكد إنك شفت الإشعار وإن المبلغ وصل فعلاً. التسليم ما بيتراجع عنو.",
                           Kb([[Btn("✅ أيوه، سلّم للمشتري", callback_data=f"adr_give_{mid}")],
                               [Btn("🔙 إلغاء", callback_data="adm_waiting")]]))

    elif data == "adm_waiting":
        rows = fetch("SELECT m.id, m.species, m.level, m.price, m.reserved_at, m.seller, s.name, s.username, b.name "
                     "FROM monsters m LEFT JOIN users s ON s.id=m.seller LEFT JOIN users b ON b.id=m.buyer "
                     "WHERE m.status='paid' ORDER BY m.reserved_at")
        if not rows:
            await edit_any(q, "ما في بيوعات منتظرة ✅", admin_menu())
        else:
            lines, kb = ["⏳ تحويلات منتظرة تأكيد البائع:\n"], []
            for mid, sp, lv, price, ts, seller, sname, uname, bname in rows:
                mins = max((int(now) - (ts or int(now))) // 60, 0)
                lines.append(f"#{mid} 🐉 {sp} م{lv} — {price} جنيه\n   البائع: {sname or 'المزرعة'}\n"
                             f"   المشتري: {bname}\n   منتظر من {mins} دقيقة")
                if seller:
                    url = f"https://t.me/{uname}" if uname else f"tg://user?id={seller}"
                    kb.append([Btn(f"📞 تواصل #{mid}", url=url), Btn(f"🔔 ذكّر #{mid}", callback_data=f"adp_remind_{mid}")])
                kb.append([Btn(f"🧾 الإشعار #{mid}", callback_data=f"adp_rcpt_{mid}"),
                           Btn(f"🎁 سلّم #{mid}", callback_data=f"adp_give_{mid}")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "\n".join(lines)[:4000], Kb(kb))

    elif data == "adm_listed":  # تحكم المدير في كل الوحوش المعروضة للبيع
        rows = fetch("SELECT m.id, m.species, m.level, m.price, m.status, m.seller, s.name, s.num, b.name "
                     "FROM monsters m LEFT JOIN users s ON s.id=m.seller LEFT JOIN users b ON b.id=m.buyer "
                     "WHERE m.status IN ('listed','pending','paid','disputed') ORDER BY m.status, m.id DESC LIMIT 15")
        if not rows:
            await edit_any(q, "ما في وحوش معروضة ✅", admin_menu())
        else:
            st_l = {"listed": "🏪 معروض", "pending": "⏳ محجوز", "paid": "💸 ينتظر التأكيد", "disputed": "⚠️ نزاع"}
            lines, kb = ["📦 الوحوش المعروضة للبيع (آخر 15):\n"], []
            for mid, sp, lv, price, st, seller, sname, snum, bname in rows:
                who = f"{short_name(sname)} (#{snum})" if seller else "المزرعة 🏛️"
                lines.append(f"#{mid} 🐉 {sp} م{lv} — {price} جنيه\n   {st_l[st]} | البائع: {who}"
                             + (f"\n   المشتري: {short_name(bname)}" if bname else ""))
                if st == "listed":
                    kb.append([Btn(f"🗑️ الغِ عرض #{mid}", callback_data=f"adm_unl_{mid}")])
                elif st == "paid":
                    kb.append([Btn(f"🧾 الإشعار #{mid}", callback_data=f"adp_rcpt_{mid}"),
                               Btn(f"🎁 سلّم #{mid}", callback_data=f"adp_give_{mid}")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "\n".join(lines)[:4000], Kb(kb))

    elif data.startswith("adm_unl_"):  # المدير يلغي عرض وحش (لسه ما اتحجز)
        mid = int(data.split("_")[2])
        r = fetch1("SELECT seller, species, level FROM monsters WHERE id=? AND status='listed'", (mid,))
        if not r:
            await edit_any(q, "الوحش دا ما معروض هسه.", back_kb("adm_listed", "📦 رجوع"))
        else:
            seller, sp, lv = r
            if seller:
                run("UPDATE monsters SET status='owned', seller=NULL, price=NULL WHERE id=? AND status='listed'", (mid,))
                await notify(context, seller, f"ℹ️ المدير ألغى عرض {sp} م{lv} ورجع لوحوشك.")
            else:
                run("DELETE FROM monsters WHERE id=? AND status='listed'", (mid,))
            await edit_any(q, "تم ✅", back_kb("adm_listed", "📦 رجوع"))

    elif data == "adm_payreqs":
        rows = fetch("SELECT p.id, p.kind, p.amount, p.species, p.level, u.name, u.num FROM payreqs p "
                     "LEFT JOIN users u ON u.id=p.user_id WHERE p.status='paid' ORDER BY p.ts")
        if not rows:
            await edit_any(q, "ما في عمولات أو تغذية منتظرة ✅", admin_menu())
        else:
            lines, kb = ["🧾 إشعارات منتظرة تأكيدك:\n"], []
            for rid, pk, amount, sp, lv, name, num in rows:
                what = "💰 عمولة" if pk == "comm" else f"🍖 تغذية {sp} م{lv}"
                lines.append(f"#{rid} {what} — {amount} جنيه\n   {short_name(name)} (#{num})")
                kb.append([Btn(f"🧾 افتح #{rid}", callback_data=f"adq_show_{rid}")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "\n".join(lines)[:4000], Kb(kb))

    # ── الرصيد والمعلومات والشكوى ──
    elif data == "balance":
        t, due = u[4], u[5]
        sold_total, sold_n, bought_total, bought_n = fetch1(
            "SELECT COALESCE(sold_total,0), COALESCE(sold_n,0), COALESCE(bought_total,0), COALESCE(bought_n,0) "
            "FROM users WHERE id=?", (uid,))
        txt = (f"💰 رصيدي\n\n🛒 اشتريت: {bought_n} وحش بإجمالي {bought_total} جنيه\n"
               f"💵 بعت: {sold_n} وحش بإجمالي {sold_total} جنيه\n"
               f"🍖 عدد مرات التغذية اليوم: {feeds_today(uid)}\n\n"
               f"🔢 عمليات البيع والشراء: {t % TRADES_LIMIT}/{TRADES_LIMIT} (الإجمالي {t})")
        kb = main_menu()
        if due:
            txt += f"\n⛔ عليك عمولة {due} جنيه لمالك المزرعة:\n{owner_block()}\nبعد التحويل اضغط الزر وارسل الإشعار."
            kb = Kb([[Btn("📤 ارسل إشعار سداد العمولة", callback_data="cpay_start")],
                     [Btn("🔙 رجوع", callback_data="back")]])
        else:
            txt += f"\nكل {TRADES_LIMIT} عمليات بيع/شراء عليك عمولة {COMMISSION} جنيه."
        await go(q, context, txt, kb)

    elif data == "info":
        context.user_data["step"] = None
        await go(q, context, info_text(uid), info_kb())

    elif data == "complaint":
        context.user_data["step"] = "complaint"
        await go(q, context, "📩 اكتب شكواك وبتوصل للمدير مباشرة:", back_kb())

    # ── لوحة المدير: رسالة لكل اللاعبين ──
    elif data == "adm_bcast":
        context.user_data["step"] = "adm_bcast"
        await edit_any(q, "📢 رسالة لكل اللاعبين (متصلين وغير متصلين)\n\n"
                          "اكتب الرسالة، وقبل الإرسال بتشوف معاينة وتأكد.",
                       back_kb("adm_menu", "🔙 إلغاء"))

    elif data == "adm_bcgo":
        text = context.user_data.pop("bc_text", None)
        if not text:
            await edit_any(q, "ما في رسالة جاهزة للإرسال.", admin_menu())
            return
        n = fetch1("SELECT COUNT(*) FROM users WHERE id!=?", (ADMIN_ID,))[0]
        context.application.create_task(broadcast_job(context, text))
        await edit_any(q, f"⏳ بدأ الإرسال لـ {n} لاعب... بيجيك تقرير لما يخلص.", admin_menu())

    # ── لوحة المدير: مراسلة لاعب + إيقاف/تشغيل اللاعب ──
    elif data == "adm_dm" or data.startswith("adm_dmp_"):
        context.user_data["step"] = None
        await show_dm_list(q, context, int(data.split("_")[2]) if data.startswith("adm_dmp_") else 0)

    elif data == "adm_dmfind":
        context.user_data["step"] = "adm_dmfind"
        await edit_any(q, "🔎 اكتب الرقم الخاص للاعب (مثال 100001) أو رقم تيليجرام:", dm_kb())

    elif data.startswith("adm_dmto_"):
        pid = int(data.split("_")[2])
        if not fetch1("SELECT 1 FROM users WHERE id=?", (pid,)):
            await edit_any(q, "اللاعب دا ما موجود.", admin_menu())
            return
        context.user_data["step"] = f"chat_{pid}"
        await edit_any(q, dm_text(pid), dm_kb(pid))

    elif data == "adm_dmstop":
        context.user_data["step"] = None
        await edit_any(q, "⏹️ تم إيقاف المراسلة.", admin_menu())

    elif data.startswith(("adm_susp_", "adm_resume_")):
        pid = int(data.split("_")[2])
        if pid == ADMIN_ID or not fetch1("SELECT 1 FROM users WHERE id=?", (pid,)):
            await edit_any(q, "اللاعب دا ما موجود.", admin_menu())
            return
        stop = data.startswith("adm_susp_")
        run("UPDATE users SET suspended=? WHERE id=?", (1 if stop else 0, pid))
        if stop:
            await notify(context, pid, "⛔ تم إيقاف حسابك مؤقتاً من إدارة المزرعة.\nتقدر بس تراسل المدير.",
                         reply_markup=Kb([[Btn("💬 راسل المدير", callback_data=f"chat_{ADMIN_ID}")]]))
        else:
            await notify(context, pid, "✅ تم إعادة تشغيل حسابك، تقدر تستخدم البوت من جديد 🐉",
                         reply_markup=main_menu())
        context.user_data["step"] = f"chat_{pid}"  # نفضل في وضع المراسلة مع نفس اللاعب
        await edit_any(q, ("⛔ تم إيقاف اللاعب.\n\n" if stop else "✅ تم إعادة تشغيل اللاعب.\n\n") + dm_text(pid), dm_kb(pid))

    # ── لوحة المدير ──
    elif data == "adm_owner":
        context.user_data["step"] = "adm_owner"
        await edit_any(q, "👤 بيانات مالك المزرعة\n"
                          "الحساب دا بيستلم: تحويلات وحوش المزرعة (م1) + العمولات + قروش التغذية.\n\n"
                          f"الحالي:\n{owner_block()}\n\n"
                          "اكتب بالشكل:\nالاسم | البنك | الرقم\nالبنك: بنكك / ماي كاشي / فوري")
    elif data == "adm_life":
        context.user_data["step"] = "adm_life"
        await edit_any(q, "⏳ أعمار الوحوش عند اللاعبين (بالساعات)\n"
                          "وحوش المزرعة بدون عمر، والعمر بيبدأ من الصفر عند كل شراء.\n\n"
                          f"الحالي:\n{life_table()}\n\n"
                          "اكتب: مستوى=ساعات (مثال: 1=72)\nتقدر تكتب أكتر من سطر.\n"
                          "⚠️ لو قصّرت العمر، الوحوش اللي عدّت المدة الجديدة بتموت.")
    elif data == "adm_price":
        context.user_data["step"] = "adm_price"
        await edit_any(q, f"الأسعار: {PRICES}\nاكتب: 1=1200")
    elif data == "adm_feed":
        context.user_data["step"] = "adm_feed"
        await edit_any(q, f"🍖 سعر التغذية الحالي: {feed_price()} جنيه\nاكتب السعر الجديد (رقم بس):")
    elif data == "adm_mkt":
        context.user_data["step"] = "adm_mkt"
        await edit_any(q, "🏪 إضافة وحوش للسوق\n\n" + ADD_HELP.format(ex=1))
    elif data == "adm_vault":
        context.user_data["step"] = "adm_vaultadd"
        rows = fetch("SELECT species, level, count FROM vault WHERE count>0 ORDER BY species, level")
        stock = "\n".join(f"{s} م{l}: {c}" for s, l, c in rows) if rows else "فاضي"
        await edit_any(q, f"🏭 مخزن المزرعة (بيدّي منو البوت وحش أعلى بعد التغذية)\n\nالمتوفر:\n{stock}\n\n" + ADD_HELP.format(ex=2))

    # ── حذف وحوش السوق (وحوش المزرعة المعروضة) ──
    elif data == "adm_delmkt":
        context.user_data["step"] = None
        total = fetch1("SELECT COUNT(*) FROM monsters WHERE status='listed' AND seller=0")[0]
        rows = fetch("SELECT id, species, level, price FROM monsters WHERE status='listed' AND seller=0 ORDER BY id DESC LIMIT 20")
        if not rows:
            await edit_any(q, "ما في وحوش مزرعة معروضة في السوق ✅\n(عروض اللاعبين من «الوحوش المعروضة للبيع (تحكم)»)", admin_menu())
        else:
            kb = [[Btn(f"🗑️ {sp} م{lv} — {price} (#{mid})", callback_data=f"adm_mdel_{mid}")] for mid, sp, lv, price in rows]
            kb.append([Btn(f"🗑️ احذف كل وحوش المزرعة في السوق ({total})", callback_data="adm_mall")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, f"🗑️ وحوش المزرعة المعروضة في السوق ({total}) — اضغط على وحش لحذفو:\n"
                              "(الوحوش المحجوزة لمشتري ما بتتحذف. عروض اللاعبين بتتحكم فيها من «الوحوش المعروضة للبيع (تحكم)».)",
                           Kb(kb))

    elif data.startswith("adm_mdel_"):
        mid = int(data.split("_")[2])
        ok = run("DELETE FROM monsters WHERE id=? AND status='listed' AND seller=0", (mid,))
        await edit_any(q, "تم حذف الوحش من السوق ✅" if ok else "الوحش دا ما موجود أو اتحجز.",
                       back_kb("adm_delmkt", "🗑️ رجوع للقائمة"))

    elif data == "adm_mall":
        total = fetch1("SELECT COUNT(*) FROM monsters WHERE status='listed' AND seller=0")[0]
        await edit_any(q, f"⚠️ حذف كل وحوش المزرعة المعروضة في السوق ({total} وحش)؟\nالعملية ما بتتراجع.",
                       Kb([[Btn("✅ أيوه، احذف الكل", callback_data="adm_mallc")],
                           [Btn("🔙 إلغاء", callback_data="adm_delmkt")]]))

    elif data == "adm_mallc":
        n = run("DELETE FROM monsters WHERE status='listed' AND seller=0")
        await edit_any(q, f"تم ✅ اتحذف {max(n, 0)} وحش من السوق.", back_kb("adm_menu", "🛠️ لوحة المدير"))

    # ── حذف وحوش المخزن ──
    elif data == "adm_delvault":
        context.user_data["step"] = None
        rows = fetch("SELECT rowid, species, level, count FROM vault WHERE count>0 ORDER BY species, level")
        if not rows:
            await edit_any(q, "المخزن فاضي ✅", admin_menu())
        else:
            kb = [[Btn(f"🗑️ {sp} م{lv} ({c})", callback_data=f"adm_vdel_{rid}")] for rid, sp, lv, c in rows]
            kb.append([Btn("🗑️ فضّي المخزن كلو", callback_data="adm_vall")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "🗑️ مخزن المزرعة — اضغط على نوع لحذف كل عددو:", Kb(kb))

    elif data.startswith("adm_vdel_"):
        rid = int(data.split("_")[2])
        ok = run("UPDATE vault SET count=0 WHERE rowid=? AND count>0", (rid,))
        await edit_any(q, "تم حذفو من المخزن ✅" if ok else "ما لقيتو في المخزن.", back_kb("adm_delvault", "🗑️ رجوع للقائمة"))

    elif data == "adm_vall":
        total = fetch1("SELECT COALESCE(SUM(count),0) FROM vault")[0]
        await edit_any(q, f"⚠️ تفضّي المخزن كلو ({total} وحش)؟\nالعملية ما بتتراجع.",
                       Kb([[Btn("✅ أيوه، فضّيو", callback_data="adm_vallc")],
                           [Btn("🔙 إلغاء", callback_data="adm_delvault")]]))

    elif data == "adm_vallc":
        run("UPDATE vault SET count=0")
        await edit_any(q, "تم ✅ اتفضّى المخزن.", back_kb("adm_menu", "🛠️ لوحة المدير"))

    elif data == "adm_backup":
        await send_backup(context)
    elif data == "adm_players":
        n_susp = fetch1("SELECT COUNT(*) FROM users WHERE COALESCE(suspended,0)=1")[0]
        await edit_any(q, f"👥 عدد اللاعبين: {fetch1('SELECT COUNT(*) FROM users')[0]}\n⛔ الموقوفين: {n_susp}", admin_menu())
    elif data == "adm_rank":
        rows = fetch("SELECT name, id, trades, COALESCE(sold_total,0), COALESCE(sold_n,0), COALESCE(bought_total,0), COALESCE(bought_n,0), "
                     "(SELECT COUNT(*) FROM monsters WHERE owner=users.id), num "
                     "FROM users ORDER BY trades DESC, sold_total DESC LIMIT 10")
        if not rows:
            await edit_any(q, "ما في لاعبين لسه.", admin_menu())
        else:
            medals = ["🥇", "🥈", "🥉"]
            lines = ["🏆 ترتيب اللاعبين (حسب عدد العمليات)\n"]
            for i, (n, pid, tr, st, sn, bt, bn, mc, num) in enumerate(rows):
                lines.append(f"{medals[i] if i < 3 else str(i + 1) + '-'} {short_name(n)} (#{num} | {pid})\n"
                             f"   🔢 عمليات: {tr} | 🐉 وحوش: {mc}\n"
                             f"   💵 باع {sn} بـ {st} | 🛒 اشترى {bn} بـ {bt}")
            await edit_any(q, "\n".join(lines)[:4000], admin_menu())
    elif data == "adm_stats":
        tot = fetch1("SELECT COUNT(*) FROM users")[0]
        onl = fetch1("SELECT COUNT(*) FROM users WHERE last_seen>?", (int(now) - ONLINE_WINDOW,))[0]
        cnt = dict(fetch("SELECT status, COUNT(*) FROM monsters GROUP BY status"))
        fd = fetch1("SELECT COUNT(*) FROM feeds WHERE ts>=?", (day_start(),))[0]
        await edit_any(q, f"📊 اللاعبين: {tot} (🟢 متصل: {onl})\n🏪 معروض: {cnt.get('listed', 0)}\n"
                          f"⏳ محجوز: {cnt.get('pending', 0)}\n💸 ينتظر تأكيد: {cnt.get('paid', 0)}\n"
                          f"⚠️ نزاعات: {cnt.get('disputed', 0)}\n🍖 تغذية اليوم: {fd}\n"
                          f"💰 العمولة: {COMMISSION} لكل {TRADES_LIMIT} عمليات",
                       admin_menu())
    elif data == "adm_disputes":
        rows = fetch("SELECT id, species, level, price FROM monsters WHERE status='disputed'")
        if not rows:
            await edit_any(q, "ما في نزاعات ✅", admin_menu())
        else:
            kb = []
            for mid, sp, lv, price in rows:
                kb.append([Btn(f"✅ سلّم {sp} م{lv}", callback_data=f"adr_give_{mid}"),
                           Btn("↩️ رجّع للسوق", callback_data=f"adr_back_{mid}")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "⚠️ النزاعات المفتوحة:", Kb(kb))
    elif data == "adm_menu":
        context.user_data["step"] = None
        await go(q, context, "لوحة المدير 🛠️", admin_menu())
    elif data == "adm_complaints":
        rows = fetch("SELECT c.id, c.text, u.name, u.id, u.num FROM complaints c LEFT JOIN users u ON c.user_id=u.id WHERE c.status='new'")
        txt = "📩 الشكاوى غير المقروءة:\n" + "\n\n".join(f"{n} (#{num} | {i}): {t}" for _, t, n, i, num in rows) if rows else "ما في شكاوى جديدة (الشكاوى بتوصلك فوراً في الشات)"
        if rows:
            run("UPDATE complaints SET status='read' WHERE status='new'")
        await edit_any(q, txt[:4000], admin_menu())
    elif data == "adm_debt":
        c_rows = fetch("SELECT name, id, num, commission_due FROM users WHERE commission_due>0")
        txt = ("💰 عمولات مستحقة (التأكيد بيجي من إشعار اللاعب، أو يدوي: /paid رقم_تيليجرام):\n"
               + "\n".join(f"{n} — #{num} — {i} — {d} جنيه" for n, i, num, d in c_rows)) if c_rows else "ما في عمولات مستحقة"
        await edit_any(q, txt[:4000], admin_menu())
    elif data == "adm_toggle":
        new = "0" if is_bot_on() else "1"
        set_setting("bot_on", new)
        await edit_any(q, f"البوت الآن: {'شغال ✅' if new == '1' else 'متوقف ⏸️'}", admin_menu())


# ───────────── مهام خلفية ─────────────
async def expire_job(context):
    rows = fetch("SELECT id, buyer, species, level FROM monsters WHERE status='pending' AND reserved_at < ?",
                 (int(time.time()) - RESERVE_SECONDS,))
    for mid, buyer, sp, lv in rows:
        if run("UPDATE monsters SET status='listed', buyer=NULL, reserved_at=NULL WHERE id=? AND status='pending'", (mid,)):
            await notify(context, buyer, f"⏰ انتهت مهلة حجز {sp} م{lv} وراجع للسوق.")
    # طلبات تغذية ما اتحوّل ليها في المهلة: نفك الحجز
    for rid, puid, sp, lv in fetch("SELECT id, user_id, species, level FROM payreqs WHERE kind='feed' AND status='wait' AND ts < ?",
                                   (int(time.time()) - RESERVE_SECONDS,)):
        if release_feed(rid, "exp"):
            await notify(context, puid, f"⏰ انتهت مهلة طلب تغذية {sp} م{lv} واتفك الحجز. تقدر تطلب من جديد من «التغذية».")


async def remind_job(context):
    rows = fetch("SELECT id, species, level, seller FROM monsters WHERE status='paid' AND reminded=0 AND reserved_at < ?",
                 (int(time.time()) - WAIT_REMIND,))
    for mid, sp, lv, seller in rows:
        run("UPDATE monsters SET reminded=1 WHERE id=?", (mid,))
        await deliver_notice(context, mid, "🔔 تذكير: المشتري حوّل ومنتظر تأكيدك")
        if seller:
            await notify(context, ADMIN_ID, f"⏳ تحويل {sp} م{lv} ما اتأكد من البائع من أكتر من ساعة. شوف «بيوعات منتظرة» في لوحة المدير.")


async def life_job(context):
    """موت الوحوش اللي خلص عمرها + تنبيه قبل الموت (بس للوحوش الحرة أو المعروضة، مش وقت عملية بيع/تغذية)"""
    rows = fetch("SELECT id, owner, species, level, born_at, life_warned FROM monsters "
                 "WHERE born_at IS NOT NULL AND owner IS NOT NULL AND owner!=0 AND status IN ('owned','listed')")
    for mid, owner, sp, lv, born, warned in rows:
        left = life_left(born, lv)
        if left is None:
            continue
        if left <= 0:
            if run("DELETE FROM monsters WHERE id=? AND status IN ('owned','listed') AND born_at=?", (mid, born)):
                await notify(context, owner, f"💀 مات الوحش {sp} م{lv} لأنو انتهى عمرو ({dur_text(LIFE_HOURS.get(lv, 72) * 3600)}).")
        elif left <= LIFE_WARN_HOURS * 3600 and not warned:
            if run("UPDATE monsters SET life_warned=1 WHERE id=? AND status IN ('owned','listed')", (mid,)):
                await notify(context, owner, f"⚠️ الوحش {sp} م{lv} باقي ليهو {dur_text(left)} وبيموت! بيعو قبل ما يخلص عمرو.")


async def post_init(app):
    if fetch1("SELECT COUNT(*) FROM users")[0] == 0:
        try:
            await app.bot.send_message(ADMIN_ID, "🔄 البوت اشتغل وقاعدة البيانات فاضية. لو عندك نسخة احتياطية أرسل ملف .db هنا وبرجّعها.")
        except TelegramError:
            pass


async def on_error(update, context):
    log.error("Unhandled error", exc_info=context.error)


def main():
    global con
    if not TOKEN:
        raise SystemExit("TOKEN ما مضبوط!")
    if not ADMIN_ID:
        raise SystemExit("ADMIN_ID ما مضبوط! (رقم حسابك في تيليجرام من بوت @userinfobot)")
    con = connect()
    init_db()
    load_settings()
    Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(TOKEN).post_init(post_init).build()
    app.add_handler(TypeHandler(Update, track), group=-1)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("paid", paid_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    app.job_queue.run_repeating(expire_job, interval=60, first=30)
    app.job_queue.run_repeating(remind_job, interval=600, first=120)
    app.job_queue.run_repeating(life_job, interval=300, first=60)
    app.job_queue.run_repeating(send_backup, interval=6 * 3600, first=3600)
    print("Bot running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
