# -*- coding: utf-8 -*-
"""
بوت مزرعة الوحوش - النسخة المحسّنة

متغيرات البيئة المطلوبة على السيرفر:
  TOKEN     = توكن البوت من BotFather
  ADMIN_ID  = رقم حسابك في تيليجرام (اعرفو من بوت @userinfobot)
اختيارية:
  DB_PATH   = مسار قاعدة البيانات (الافتراضي farm.db)

بيانات المالك (الاسم/البنك/الرقم) بتتضبط من لوحة المدير وبتتخزن في قاعدة البيانات، مافي حاجة مكتوبة هنا.
"""
import os, time, random, string, shutil, sqlite3, logging, tempfile
from threading import Thread
from flask import Flask
from telegram import Update, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
from telegram.error import TelegramError
from telegram.ext import (ApplicationBuilder, CommandHandler, CallbackQueryHandler,
                          MessageHandler, TypeHandler, ContextTypes, filters)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("farm")

# ───────────── الإعدادات ─────────────
TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
DB_PATH = os.environ.get("DB_PATH", "farm.db")

BANKS = ["بنكك", "ماي كاشي", "فوري"]
PRICES = {1: 1000, 2: 2000, 3: 3000, 4: 4000, 5: 5000}
TRADES_LIMIT = 10        # كل كم عملية تتحسب عمولة
COMMISSION = 200         # قيمة العمولة
ONLINE_WINDOW = 300      # الزول يعتبر متصل لو نشط في آخر 5 دقايق
RESERVE_SECONDS = 1800   # مهلة حجز الوحش للمشتري (30 دقيقة)
PAGE_SIZE = 5
WAIT_REMIND = 3600       # بعد ساعة بدون تأكيد البائع: تذكير للبائع وتنبيه للمدير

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
    # status: owned (مع اللاعب) | listed (معروض والبوت ماسكو) | pending (محجوز للمشتري)
    #         paid (المشتري حوّل وينتظر تأكيد البائع) | disputed (نزاع)
    con.execute("CREATE TABLE IF NOT EXISTS monsters (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, species TEXT, level INTEGER, "
                "code TEXT, in_market INTEGER DEFAULT 0, in_breed INTEGER DEFAULT 0, price INTEGER, photo TEXT, "
                "status TEXT DEFAULT 'owned', seller INTEGER, buyer INTEGER, receipt TEXT, reserved_at INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS vault (species TEXT, level INTEGER, count INTEGER DEFAULT 0, PRIMARY KEY(species, level))")
    con.execute("CREATE TABLE IF NOT EXISTS complaints (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, status TEXT DEFAULT 'new')")
    con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT)")
    # ترقية قاعدة بيانات قديمة
    add_col("users", "last_seen", "INTEGER DEFAULT 0")
    add_col("users", "username", "TEXT")
    add_col("monsters", "reminded", "INTEGER DEFAULT 0")
    for col, decl in [("seller", "INTEGER"), ("buyer", "INTEGER"), ("receipt", "TEXT"), ("reserved_at", "INTEGER")]:
        add_col("monsters", col, decl)
    if add_col("monsters", "status", "TEXT DEFAULT 'owned'"):
        con.execute("UPDATE monsters SET status='listed', seller=0 WHERE in_market=1")
    con.commit()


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


def is_bot_on():
    return get_setting("bot_on", "1") == "1"


def get_user(uid):
    return fetch1("SELECT id, name, bank_type, bank_acc, trades, commission_due, blocked FROM users WHERE id=?", (uid,))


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


def owner_info():
    return get_setting("owner_name"), get_setting("owner_bank"), get_setting("owner_acc")


def pay_info(seller):
    """بيانات الدفع: حساب البائع، أو حساب المالك لو الوحش من المزرعة"""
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


async def edit_any(q, text, kb=None):
    try:
        if q.message.photo:
            await q.edit_message_caption(caption=text, reply_markup=kb)
        else:
            await q.edit_message_text(text, reply_markup=kb)
    except TelegramError as e:
        if "not modified" not in str(e).lower():
            log.warning("edit failed: %s", e)


def bump_trades(uid):
    """يزيد عدد العمليات؛ يرجع True لو وصل حد العمولة"""
    run("UPDATE users SET trades=trades+1 WHERE id=?", (uid,))
    t = fetch1("SELECT trades FROM users WHERE id=?", (uid,))
    if t and t[0] % TRADES_LIMIT == 0:
        run("UPDATE users SET commission_due=commission_due+?, blocked=1 WHERE id=?", (COMMISSION, uid))
        return True
    return False


def market_blocked(u):
    return bool(u and u[6])


# ───────────── القوائم ─────────────
def main_menu():
    return Kb([
        [Btn("🏪 1- السوق", callback_data="market"), Btn("🌱 2- التربية", callback_data="breed")],
        [Btn("🐉 3- وحوشي", callback_data="my"), Btn("👤 4- معلوماتي", callback_data="info")],
        [Btn("💰 5- رصيدي", callback_data="balance"), Btn("📩 6- الشكوى", callback_data="complaint")],
    ])


def admin_menu():
    return Kb([
        [Btn("💲 تغيير الأسعار", callback_data="adm_price")],
        [Btn("👤 تغيير بيانات المالك", callback_data="adm_owner")],
        [Btn("➕ إضافة وحوش للسوق", callback_data="adm_add")],
        [Btn("🗄️ الخزنة", callback_data="adm_vault"), Btn("💾 نسخة احتياطية", callback_data="adm_backup")],
        [Btn("👥 عدد اللاعبين", callback_data="adm_players"), Btn("📊 إحصائيات", callback_data="adm_stats")],
        [Btn("⚠️ النزاعات", callback_data="adm_disputes"), Btn("📩 الشكاوى", callback_data="adm_complaints")],
        [Btn("⏳ بيوعات منتظرة التأكيد", callback_data="adm_waiting")],
        [Btn("💰 ديون العمولة", callback_data="adm_debt")],
        [Btn("⏸️ إيقاف / تشغيل البوت", callback_data="adm_toggle")],
        [Btn("🔙 رجوع", callback_data="back")],
    ])


def back_kb(to="back", label="🔙 رجوع"):
    return Kb([[Btn(label, callback_data=to)]])


# ───────────── تتبع النشاط (متصل / غير متصل) ─────────────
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
    context.user_data["step"] = None
    if get_user(uid):
        await update.message.reply_text("أهلاً بيك 🐉 اختر قسم:", reply_markup=main_menu())
    else:
        context.user_data["step"] = "name"
        await update.message.reply_text("أهلاً بيك في مزرعة الوحوش 🐉\nاكتب اسمك الرباعي:")


async def cancel_cmd(update, context):
    context.user_data["step"] = None
    await update.message.reply_text("تم الإلغاء.", reply_markup=main_menu())


async def admin_cmd(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text("لوحة المدير 🛠️", reply_markup=admin_menu())


async def paid_cmd(update, context):
    """/paid رقم_اللاعب  ← تصفير عمولة لاعب وفك الإيقاف"""
    if update.effective_user.id != ADMIN_ID:
        return
    try:
        target = int(context.args[0])
    except (IndexError, ValueError):
        await update.message.reply_text("اكتب: /paid رقم_اللاعب")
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
    """استرجاع نسخة احتياطية: المدير يرسل ملف .db"""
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


# ───────────── استقبال النصوص ─────────────
async def on_text(update, context):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step") or ""

    if not is_bot_on() and uid != ADMIN_ID:
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return

    if step.startswith("adm_"):
        if uid == ADMIN_ID:
            await admin_step(update, context, step, txt)
        context.user_data["step"] = None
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
        await update.message.reply_text("تم استلام شكواك ✅", reply_markup=main_menu())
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
        run("INSERT INTO users (id, name, bank_type, bank_acc, last_seen) VALUES (?,?,?,?,?)",
            (uid, context.user_data["name"], context.user_data["bank_type"], acc, int(time.time())))
        context.user_data["step"] = None
        await update.message.reply_text(
            f"تم تسجيلك ✅\n{context.user_data['name']} | {context.user_data['bank_type']} {acc}",
            reply_markup=main_menu())
        return

    await update.message.reply_text("اكتب /start عشان تبدأ.")


async def on_photo(update, context):
    uid = update.effective_user.id
    if not is_bot_on() and uid != ADMIN_ID:
        return
    # الصور بتتعامل كإيصال بس لو عند اللاعب حجز شراء مفتوح (غير كدا نتجاهلها بصمت)
    if fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
        await submit_receipt(update, context, "photo", update.message.photo[-1].file_id)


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
        await msg.reply_text("تم ✅ اتحفظت بيانات المالك.", reply_markup=admin_menu())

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

    elif step == "adm_add":
        species = txt[:30]
        for lvl in range(1, 6):
            if lvl == 1:
                code = f"{species[:3].upper()}-2026-{random.randint(1000, 9999)}-{''.join(random.choices(string.ascii_uppercase, k=2))}"
                run("INSERT INTO monsters (owner, species, level, code, price, status, seller) VALUES (0,?,?,?,?,'listed',0)",
                    (species, 1, code, PRICES[1]))
            else:
                run("INSERT INTO vault (species, level, count) VALUES (?,?,1) "
                    "ON CONFLICT(species,level) DO UPDATE SET count=count+1", (species, lvl))
        await msg.reply_text(f"تم ✅ {species} نزل السوق", reply_markup=admin_menu())


# ───────────── منطق البيع والشراء ─────────────
def payment_text(mid):
    m = fetch1("SELECT species, level, price, seller FROM monsters WHERE id=?", (mid,))
    sp, lv, price, seller = m
    name, bank, acc = pay_info(seller)
    return (f"🐉 {sp} م{lv}\n💰 المبلغ: {price} جنيه\n\n"
            f"حوّل المبلغ إلى:\n👤 {name}\n🏦 {bank}\n🔢 {acc}\n\n"
            "بعد التحويل ارسل هنا صورة إشعار التحويل (أو رقم العملية كنص) وبيوصل للبائع مباشرة.")


async def deliver_notice(context, mid, title):
    """يرسل للبائع (أو المدير لو الوحش من المزرعة) إشعار التحويل مع أزرار التأكيد"""
    m = fetch1("SELECT species, level, price, seller, buyer, receipt FROM monsters WHERE id=?", (mid,))
    sp, lv, price, seller, buyer, receipt = m
    bname = (fetch1("SELECT name FROM users WHERE id=?", (buyer,)) or ("",))[0]
    kind, _, content = (receipt or ":").partition(":")
    caption = (f"{title}\n🐉 {sp} م{lv}\n💰 {price} جنيه\n👤 المشتري: {bname}\n\n"
               "تأكد إن المبلغ وصل حسابك، وبعدين اضغط تأكيد.\n⚠️ بعد التأكيد الوحش بيروح للمشتري ولا رجعة فيه.")
    kb = Kb([[Btn("✅ تأكيد استلام المبلغ", callback_data=f"sconf_{mid}")],
             [Btn("❌ المبلغ ما وصل", callback_data=f"snot_{mid}")]])
    target = seller or ADMIN_ID
    try:
        if kind == "photo":
            await context.bot.send_photo(target, content, caption=caption, reply_markup=kb)
        else:
            await context.bot.send_message(target, caption + f"\n🧾 رقم العملية: {content}", reply_markup=kb)
        return True
    except TelegramError as e:
        log.warning("deliver_notice failed: %s", e)
        return False


async def submit_receipt(update, context, kind, content):
    uid = update.effective_user.id
    m = fetch1("SELECT id, species, level, price, seller FROM monsters WHERE buyer=? AND status='pending'", (uid,))
    if not m:
        await update.message.reply_text("ما عندك طلب شراء نشط. اختار وحش من السوق أول.", reply_markup=main_menu())
        return
    mid, sp, lv, price, seller = m
    if not run("UPDATE monsters SET status='paid', receipt=?, reserved_at=?, reminded=0 WHERE id=? AND status='pending'",
               (f"{kind}:{content}", int(time.time()), mid)):
        return
    context.user_data["step"] = None
    if not await deliver_notice(context, mid, "💸 إشعار تحويل جديد"):
        run("UPDATE monsters SET status='pending', receipt=NULL WHERE id=?", (mid,))
        await update.message.reply_text("⚠️ ما قدرنا نوصّل الإشعار للبائع هسه. حاول تاني بعد شوية أو اكتب شكوى.")
        return
    await update.message.reply_text(
        "✅ وصل إيصالك للبائع. الوحش محجوز ليك وبيجيك فور ما البائع يأكد استلام المبلغ.",
        reply_markup=main_menu())


async def finalize_sale(context, mid):
    m = fetch1("SELECT seller, buyer, species, level FROM monsters WHERE id=? AND status IN ('paid','disputed')", (mid,))
    if not m:
        return False
    seller, buyer, sp, lv = m
    if not run("UPDATE monsters SET owner=buyer, status='owned', seller=NULL, buyer=NULL, price=NULL, "
               "receipt=NULL, reserved_at=NULL WHERE id=? AND status IN ('paid','disputed')", (mid,)):
        return False
    await notify(context, buyer, f"🎉 تمت العملية! الوحش {sp} م{lv} بقى ملكك — شوفو في «وحوشي».")
    name, bank, acc = owner_info()
    pay = f"\nحوّل لـ {name} - {bank} {acc}" if acc else "\nتواصل مع المدير."
    for u in {seller, buyer}:
        if u and bump_trades(u):
            await notify(context, u, f"💰 وصلت {TRADES_LIMIT} عمليات. العمولة {COMMISSION} جنيه.{pay}\n"
                                     "السوق بيتقفل ليك لحدي السداد.")
    return True


async def show_market(q, page):
    total = fetch1("SELECT COUNT(*) FROM monsters WHERE status='listed'")[0]
    if not total:
        await edit_any(q, "السوق فاضي حالياً", back_kb())
        return
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1))
    rows = fetch("SELECT m.id, m.species, m.level, m.price, m.seller, u.name, u.last_seen "
                 "FROM monsters m LEFT JOIN users u ON u.id = m.seller WHERE m.status='listed' "
                 "ORDER BY (COALESCE(u.last_seen,0) > ?) DESC, m.id DESC LIMIT ? OFFSET ?",
                 (int(time.time()) - ONLINE_WINDOW, PAGE_SIZE, page * PAGE_SIZE))
    uid = q.from_user.id
    lines, kb = [f"🏪 السوق — صفحة {page + 1}/{pages}\n(التجار المتصلين بيظهروا أول)\n"], []
    for mid, sp, lv, price, seller, sname, seen in rows:
        if seller:
            who = f"{short_name(sname)}\n   {seen_text(seen)}"
        else:
            who = "المزرعة 🏛️"
        mine = " (معروض منك)" if seller == uid else ""
        lines.append(f"🐉 {sp} م{lv} — {price} جنيه{mine}\n   👤 {who}")
        if seller != uid:
            kb.append([Btn(f"اشتري {sp} م{lv} ({price})", callback_data=f"buy_{mid}")])
    nav = []
    if page > 0:
        nav.append(Btn("◀️ السابق", callback_data=f"market_{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("التالي ▶️", callback_data=f"market_{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([Btn("🔙 رجوع", callback_data="back")])
    await edit_any(q, "\n".join(lines), Kb(kb))


async def show_my(q, uid):
    mine = fetch("SELECT id, species, level, status, price FROM monsters WHERE owner=? ORDER BY id", (uid,))
    buying = fetch("SELECT id, species, level, status FROM monsters WHERE buyer=? AND status IN ('pending','paid','disputed')", (uid,))
    lines, kb = ["🐉 وحوشي\n"], []
    labels = {"listed": "🔒 معروض للبيع", "pending": "🔒 بيعه جاري", "paid": "🔒 ينتظر تأكيدك للتحويل", "disputed": "⚠️ نزاع عند المدير"}
    for mid, sp, lv, st, price in mine:
        if st == "owned":
            lines.append(f"• {sp} م{lv}")
            kb.append([Btn(f"💲 اعرض {sp} م{lv} للبيع", callback_data=f"sell_{mid}")])
        else:
            lines.append(f"• {sp} م{lv} — {labels.get(st, st)}")
            if st == "paid":
                kb.append([Btn(f"✅ أكد استلام مبلغ {sp} م{lv}", callback_data=f"sconf_{mid}"),
                           Btn("❌ ما وصل", callback_data=f"snot_{mid}")])
    if not mine:
        lines.append("ما عندك وحوش لسه. اشتري من السوق 🏪")
    if buying:
        lines.append("\n🛒 طلبات الشراء:")
        bl = {"pending": "في انتظار إيصالك", "paid": "ينتظر تأكيد البائع", "disputed": "نزاع عند المدير"}
        for mid, sp, lv, st in buying:
            lines.append(f"• {sp} م{lv} — {bl[st]}")
            if st == "pending":
                kb.append([Btn(f"📤 ارسل إيصال {sp} م{lv}", callback_data=f"rcpt_{mid}")])
    kb.append([Btn("🔙 رجوع", callback_data="back")])
    await edit_any(q, "\n".join(lines), Kb(kb))


# ───────────── الأزرار ─────────────
async def on_button(update, context):
    q = update.callback_query
    uid = q.from_user.id
    data = q.data

    # منع الضغط المتكرر السريع (اشعارات زايدة / تكرار عمليات)
    now = time.time()
    if now - context.user_data.get("_t", 0) < 0.7:
        await q.answer("⏳ على مهلك شوية")
        return
    context.user_data["_t"] = now
    await q.answer()

    if not is_bot_on() and uid != ADMIN_ID:
        await edit_any(q, "⏸️ البوت متوقف حالياً للصيانة.")
        return
    if data.startswith(("adm_", "adr_", "adp_")) and uid != ADMIN_ID:
        return
    u = get_user(uid)
    if not u and not data.startswith(("adm_", "adr_", "adp_")):
        await edit_any(q, "اكتب /start للتسجيل أول.")
        return

    if data == "back":
        await edit_any(q, "اختر قسم:", main_menu())

    # ── السوق ──
    elif data == "market" or data.startswith("market_"):
        await show_market(q, int(data.split("_")[1]) if "_" in data else 0)

    elif data.startswith("buy_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT m.species, m.level, m.price, m.seller, m.status, u.name, u.last_seen "
                   "FROM monsters m LEFT JOIN users u ON u.id=m.seller WHERE m.id=?", (mid,))
        if not m or m[4] != "listed":
            await edit_any(q, "الوحش دا ما متاح هسه (ممكن زول تاني حجزو).", back_kb("market", "🏪 رجوع للسوق"))
        elif m[3] == uid:
            await edit_any(q, "دا وحشك أنت 😄", back_kb("market", "🏪 رجوع للسوق"))
        elif market_blocked(u):
            await edit_any(q, "⛔ السوق مقفول ليك لحدي سداد العمولة. شوف «رصيدي».", back_kb())
        elif fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
            await edit_any(q, "عندك طلب شراء مفتوح. أكملو من «وحوشي» أو انتظر انتهاء مهلتو.", back_kb())
        else:
            sp, lv, price, seller, _, sname, seen = m
            who = f"{short_name(sname)}\n{seen_text(seen)}" if seller else "المزرعة 🏛️"
            await edit_any(q, f"🛒 تأكيد الشراء\n\n🐉 {sp} م{lv}\n💰 {price} جنيه\n👤 البائع: {who}\n\n"
                              f"بعد التأكيد بيتحجز الوحش ليك {RESERVE_SECONDS // 60} دقيقة عشان تحوّل وترسل الإيصال.",
                           Kb([[Btn("✅ تأكيد الشراء", callback_data=f"buyc_{mid}")],
                               [Btn("🔙 إلغاء", callback_data="market")]]))

    elif data.startswith("buyc_"):
        mid = int(data.split("_")[1])
        if market_blocked(u):
            await edit_any(q, "⛔ السوق مقفول ليك لحدي سداد العمولة.", back_kb())
            return
        if fetch1("SELECT 1 FROM monsters WHERE buyer=? AND status='pending'", (uid,)):
            await edit_any(q, "عندك طلب شراء مفتوح بالفعل.", back_kb())
            return
        if not run("UPDATE monsters SET status='pending', buyer=?, reserved_at=? WHERE id=? AND status='listed' AND seller!=?",
                   (uid, int(now), mid, uid)):
            await edit_any(q, "الوحش دا ما متاح هسه (زول تاني حجزو).", back_kb("market", "🏪 رجوع للسوق"))
            return
        seller = fetch1("SELECT seller FROM monsters WHERE id=?", (mid,))[0]
        if not pay_info(seller)[2]:  # ما في حساب دفع
            run("UPDATE monsters SET status='listed', buyer=NULL, reserved_at=NULL WHERE id=?", (mid,))
            await edit_any(q, "⚠️ بيانات الدفع لهذا الوحش غير متوفرة حالياً. تواصل مع المدير.", back_kb())
            return
        context.user_data["step"] = "receipt"
        await edit_any(q, f"✅ تم حجز الوحش لك لمدة {RESERVE_SECONDS // 60} دقيقة ⏳\n\n" + payment_text(mid), back_kb())

    elif data.startswith("rcpt_"):
        mid = int(data.split("_")[1])
        if fetch1("SELECT 1 FROM monsters WHERE id=? AND buyer=? AND status='pending'", (mid, uid)):
            context.user_data["step"] = "receipt"
            await edit_any(q, payment_text(mid), back_kb())
        else:
            await edit_any(q, "الطلب دا انتهى أو اتنفذ.", back_kb())

    # ── عرض للبيع (ما في رجوع بعد التأكيد) ──
    elif data == "my":
        await show_my(q, uid)

    elif data.startswith("sell_"):
        mid = int(data.split("_")[1])
        m = fetch1("SELECT species, level FROM monsters WHERE id=? AND owner=? AND status='owned'", (mid, uid))
        if not m:
            await edit_any(q, "الوحش دا ما متاح للعرض.", back_kb("my"))
        elif market_blocked(u):
            await edit_any(q, "⛔ السوق مقفول ليك لحدي سداد العمولة.", back_kb())
        else:
            await edit_any(q, f"⚠️ تأكيد العرض للبيع\n\n🐉 {m[0]} م{m[1]}\n💰 السعر: {PRICES[m[1]]} جنيه\n\n"
                              "• البوت بيمسك الوحش من لحظة العرض.\n"
                              "• ما بتقدر تسحبو أو تلغي البيع بعد كدا.\n"
                              "• بيروح للمشتري بعد ما تأكد استلام المبلغ.",
                           Kb([[Btn("✅ أؤكد العرض للبيع", callback_data=f"sellc_{mid}")],
                               [Btn("🔙 إلغاء", callback_data="my")]]))

    elif data.startswith("sellc_"):
        mid = int(data.split("_")[1])
        lvl = fetch1("SELECT level FROM monsters WHERE id=?", (mid,))
        if lvl and not market_blocked(u) and run(
                "UPDATE monsters SET status='listed', seller=?, price=? WHERE id=? AND owner=? AND status='owned'",
                (uid, PRICES[lvl[0]], mid, uid)):
            await edit_any(q, "✅ اتعرض الوحش في السوق والبوت ماسكو. بتوصلك رسالة لما مشتري يحوّل.", back_kb("my", "🐉 وحوشي"))
        else:
            await edit_any(q, "ما قدرنا نعرض الوحش دا.", back_kb("my"))

    # ── تأكيد البائع ──
    elif data.startswith(("sconf_", "snot_")):
        action, mid = data.split("_")[0], int(data.split("_")[1])
        m = fetch1("SELECT seller, buyer, species, level, price, receipt, status FROM monsters WHERE id=?", (mid,))
        if not m or m[6] not in ("paid", "disputed") or not ((m[0] == uid) or (m[0] == 0 and uid == ADMIN_ID)):
            await edit_any(q, "العملية دي انتهت أو ما من صلاحياتك.")
            return
        seller, buyer, sp, lv, price, receipt, _ = m
        if action == "sconf":
            if await finalize_sale(context, mid):
                await edit_any(q, f"✅ تم تأكيد البيع. الوحش {sp} م{lv} راح للمشتري.")
        elif m[6] == "paid":
            if seller == 0:  # المزرعة نفسها: يرجع للسوق
                run("UPDATE monsters SET status='listed', buyer=NULL, receipt=NULL, reserved_at=NULL WHERE id=?", (mid,))
                await notify(context, buyer, f"⚠️ المبلغ ما وصل لحساب المزرعة. الوحش {sp} م{lv} رجع للسوق.")
                await edit_any(q, "تم. الوحش رجع للسوق.")
            else:
                run("UPDATE monsters SET status='disputed' WHERE id=?", (mid,))
                await notify(context, buyer, f"⚠️ البائع بقول المبلغ ما وصل لحسابو ({sp} م{lv}). الموضوع اتحول للمدير وبيتواصل معاك.")
                await edit_any(q, "تم تحويل الموضوع للمدير 📨")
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
            ok = bool(m) and run("UPDATE monsters SET status='listed', buyer=NULL, receipt=NULL, reserved_at=NULL WHERE id=?", (mid,)) > 0
            if ok:
                await notify(context, m[0], f"↩️ المدير رجّع الوحش {m[1]} م{m[2]} للسوق.")
        await edit_any(q, "تم ✅" if ok else "العملية دي انتهت.", back_kb("adm_menu", "🛠️ لوحة المدير"))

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
                    await context.bot.send_photo(uid, content, caption=f"🧾 إيصال #{mid} — {sp} م{lv} ({price} جنيه)")
                else:
                    await context.bot.send_message(uid, f"🧾 إيصال #{mid} — {sp} م{lv} ({price} جنيه)\nرقم العملية: {content}")
            except TelegramError as e:
                log.warning("receipt show failed: %s", e)
        elif action == "give":
            await edit_any(q, f"⚠️ تسليم {sp} م{lv} للمشتري بدون تأكيد البائع\n\n"
                              "اتأكد إنك شفت الإيصال وإن المبلغ وصل فعلاً. التسليم ما بيتراجع عنو.",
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
                kb.append([Btn(f"🧾 الإيصال #{mid}", callback_data=f"adp_rcpt_{mid}"),
                           Btn(f"🎁 سلّم #{mid}", callback_data=f"adp_give_{mid}")])
            kb.append([Btn("🔙 رجوع", callback_data="adm_menu")])
            await edit_any(q, "\n".join(lines)[:4000], Kb(kb))

    # ── معلومات ──
    elif data == "balance":
        t, due = u[4], u[5]
        name, bank, acc = owner_info()
        pay = f"\nحوّل لـ {name} - {bank} {acc}" if acc else "\nتواصل مع المدير للسداد."
        txt = f"💰 عملياتك: {t % TRADES_LIMIT}/{TRADES_LIMIT} (الإجمالي {t})"
        if due:
            txt += f"\n⛔ عليك عمولة {due} جنيه.{pay}\nبعد السداد بلّغ المدير عشان يفتح ليك السوق."
        else:
            txt += f"\nكل {TRADES_LIMIT} عمليات عليك عمولة {COMMISSION} جنيه."
        await edit_any(q, txt, main_menu())

    elif data == "info":
        await edit_any(q, f"👤 {u[1]}\n{u[2]} - {u[3]}\n🆔 {uid}", main_menu())

    elif data == "breed":
        await edit_any(q, "قسم التربية جاي في النسخة الكاملة 🌱", main_menu())

    elif data == "complaint":
        context.user_data["step"] = "complaint"
        await edit_any(q, "📩 اكتب شكواك:")

    # ── لوحة المدير ──
    elif data == "adm_owner":
        context.user_data["step"] = "adm_owner"
        await edit_any(q, "اكتب: الاسم | البنك | الرقم")
    elif data == "adm_price":
        context.user_data["step"] = "adm_price"
        await edit_any(q, f"الأسعار: {PRICES}\nاكتب: 1=1200")
    elif data == "adm_add":
        context.user_data["step"] = "adm_add"
        await edit_any(q, "اكتب اسم الوحش: مثال تنين")
    elif data == "adm_backup":
        await send_backup(context)
    elif data == "adm_vault":
        rows = fetch("SELECT species, level, count FROM vault")
        txt = "🗄️ الخزنة:\n" + "\n".join(f"{s} م{l}: {c}" for s, l, c in rows) if rows else "الخزنة فاضية"
        await edit_any(q, txt, admin_menu())
    elif data == "adm_players":
        await edit_any(q, f"👥 عدد اللاعبين: {fetch1('SELECT COUNT(*) FROM users')[0]}", admin_menu())
    elif data == "adm_stats":
        tot = fetch1("SELECT COUNT(*) FROM users")[0]
        onl = fetch1("SELECT COUNT(*) FROM users WHERE last_seen>?", (int(now) - ONLINE_WINDOW,))[0]
        cnt = dict(fetch("SELECT status, COUNT(*) FROM monsters GROUP BY status"))
        await edit_any(q, f"📊 اللاعبين: {tot} (🟢 متصل: {onl})\n🏪 معروض: {cnt.get('listed', 0)}\n"
                          f"⏳ محجوز: {cnt.get('pending', 0)}\n💸 ينتظر تأكيد: {cnt.get('paid', 0)}\n"
                          f"⚠️ نزاعات: {cnt.get('disputed', 0)}\n💰 العمولة: {COMMISSION} لكل {TRADES_LIMIT} عمليات",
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
        await edit_any(q, "لوحة المدير 🛠️", admin_menu())
    elif data == "adm_complaints":
        rows = fetch("SELECT c.id, c.text, u.name, u.id FROM complaints c LEFT JOIN users u ON c.user_id=u.id WHERE c.status='new'")
        txt = "📩 الشكاوى:\n" + "\n\n".join(f"{n} ({i}): {t}" for _, t, n, i in rows) if rows else "ما في شكاوى"
        if rows:
            run("UPDATE complaints SET status='read' WHERE status='new'")
        await edit_any(q, txt[:4000], admin_menu())
    elif data == "adm_debt":
        rows = fetch("SELECT name, id, commission_due FROM users WHERE commission_due>0")
        txt = "💰 ديون العمولة:\n" + "\n".join(f"{n} — {i} — {d} جنيه" for n, i, d in rows) + "\n\nللتصفير: /paid رقم_اللاعب" if rows else "ما في ديون"
        await edit_any(q, txt, admin_menu())
    elif data == "adm_toggle":
        new = "0" if is_bot_on() else "1"
        set_setting("bot_on", new)
        await edit_any(q, f"البوت الآن: {'شغال ✅' if new == '1' else 'متوقف ⏸️'}", admin_menu())


# ───────────── مهام خلفية ─────────────
async def expire_job(context):
    """يفك حجز الوحوش اللي المشتري ما أرسل ليها إيصال في المهلة"""
    rows = fetch("SELECT id, buyer, species, level FROM monsters WHERE status='pending' AND reserved_at < ?",
                 (int(time.time()) - RESERVE_SECONDS,))
    for mid, buyer, sp, lv in rows:
        if run("UPDATE monsters SET status='listed', buyer=NULL, reserved_at=NULL WHERE id=? AND status='pending'", (mid,)):
            await notify(context, buyer, f"⏰ انتهت مهلة حجز {sp} م{lv} وراجع للسوق.")


async def remind_job(context):
    """بعد ساعة من تحويل المشتري بدون تأكيد: تذكير للبائع وتنبيه للمدير (مرة واحدة)"""
    rows = fetch("SELECT id, species, level, seller FROM monsters WHERE status='paid' AND reminded=0 AND reserved_at < ?",
                 (int(time.time()) - WAIT_REMIND,))
    for mid, sp, lv, seller in rows:
        run("UPDATE monsters SET reminded=1 WHERE id=?", (mid,))
        await deliver_notice(context, mid, "🔔 تذكير: المشتري حوّل ومنتظر تأكيدك")
        if seller:
            await notify(context, ADMIN_ID, f"⏳ تحويل {sp} م{lv} ما اتأكد من البائع من أكتر من ساعة. شوف «بيوعات منتظرة» في لوحة المدير.")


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
    app.job_queue.run_repeating(send_backup, interval=6 * 3600, first=3600)
    print("Bot running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
