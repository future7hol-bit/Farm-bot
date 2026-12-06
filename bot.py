# بوت مزرعة الوحوش - النسخة المعدلة
TOKEN ="9037542474:AAHHV6k7EYtiqYYEeBfada0JapLyYcRi5eA"
ADMIN_KEY = "AWAB-2026"  # مفتاح لوحة التحكم

OWNER = {
    "name": "اواب الطيب نايل الريح",
    "bank": "ماي كاشي",
    "acc": "07040278017298"
}

PRICES = {1:1000, 2:2000, 3:3000, 4:4000, 5:5000}
FEED_PRICE = 100

import sqlite3, random, string
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters

con = sqlite3.connect("farm.db", check_same_thread=False)
cur = con.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, bank_type TEXT, bank_acc TEXT, trades INTEGER DEFAULT 0, commission_due INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS monsters (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, species TEXT, level INTEGER, code TEXT, in_market INTEGER DEFAULT 0, in_breed INTEGER DEFAULT 0, price INTEGER)")
cur.execute("CREATE TABLE IF NOT EXISTS vault (species TEXT, level INTEGER, count INTEGER DEFAULT 0, PRIMARY KEY(species, level))")
cur.execute("CREATE TABLE IF NOT EXISTS complaints (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, status TEXT DEFAULT 'new')")
cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT)")
con.commit()

def is_bot_on():
    cur.execute("SELECT val FROM settings WHERE key='bot_on'")
    r = cur.fetchone()
    return (r[0] == "1") if r else True

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏪 1- السوق", callback_data="market"), InlineKeyboardButton("🌱 2- التربية", callback_data="breed")],
        [InlineKeyboardButton("🐉 3- وحوشي", callback_data="my"), InlineKeyboardButton("👤 4- معلوماتي", callback_data="info")],
        [InlineKeyboardButton("💰 5- رصيدي", callback_data="balance"), InlineKeyboardButton("📩 6- الشكوى", callback_data="complaint")],
    ])

def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💲 تغيير الأسعار", callback_data="adm_price")],
        [InlineKeyboardButton("👤 تغيير بيانات المالك (اسم+حساب)", callback_data="adm_owner")],
        [InlineKeyboardButton("➕ إضافة وحوش للسوق", callback_data="adm_add")],
        [InlineKeyboardButton("🗄️ الخزنة", callback_data="adm_vault")],
        [InlineKeyboardButton("👥 عدد اللاعبين", callback_data="adm_players")],
        [InlineKeyboardButton("📊 إحصائيات اليوم", callback_data="adm_stats")],
        [InlineKeyboardButton("📩 الشكاوى", callback_data="adm_complaints")],
        [InlineKeyboardButton("💰 ديون العمولة", callback_data="adm_debt")],
        [InlineKeyboardButton("⏸️ إيقاف / تشغيل البوت", callback_data="adm_toggle")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="back")],
    ])

async def start(update, context):
    print(f"📩 /start من: {update.effective_user.id}")
    if not is_bot_on():
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return
    uid = update.effective_user.id
    cur.execute("SELECT * FROM users WHERE id=?", (uid,))
    if cur.fetchone():
        await update.message.reply_text("أهلاً بيك 🐉 اختر قسم:", reply_markup=main_menu())
    else:
        context.user_data["step"] = "name"
        await update.message.reply_text("أهلاً بيك في مزرعة الوحوش 🐉\nاكتب اسمك الرباعي:")

async def admin_cmd(update, context):
    if not context.args or context.args[0] != ADMIN_KEY:
        await update.message.reply_text("❌ مفتاح غلط، ما عندك صلاحية")
        return
    await update.message.reply_text(f"لوحة المدير - {OWNER['name']} 🛠️\nالمالك الحالي: {OWNER['name']} | {OWNER['bank']} {OWNER['acc']}", reply_markup=admin_menu())

async def on_text(update, context):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step")
    print(f"💬 رسالة من {uid} | النص: {txt} | الخطوة: {step}")

    if not is_bot_on() and not str(step).startswith("adm_"):
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return

    # تغيير بيانات المالك
    if step == "adm_owner":
        try:
            name, bank, acc = [x.strip() for x in txt.split("|")]
            if bank not in ["بنكك", "ماي كاشي", "فوري"]:
                await update.message.reply_text("البنك لازم يكون: بنكك / ماي كاشي / فوري")
                return
            OWNER["name"] = name; OWNER["bank"] = bank; OWNER["acc"] = acc
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_name',?)", (name,))
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_bank',?)", (bank,))
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_acc',?)", (acc,))
            con.commit()
            await update.message.reply_text(f"تم ✅ بيانات المالك الجديدة:\nالاسم: {name}\nالبنك: {bank} - {acc}")
        except:
            await update.message.reply_text("اكتب بالصيغة دي:\nالاسم | البنك | الرقم\nمثال: اواب الطيب نايل الريح | ماي كاشي | 07040278017298")
        context.user_data["step"] = None
        return

    # تغيير الأسعار
    if step == "adm_price":
        try:
            lvl, price = txt.split("=")
            PRICES[int(lvl)] = int(price)
            await update.message.reply_text(f"تم ✅ سعر المستوى {lvl} بقى {price}")
        except:
            await update.message.reply_text("اكتب: 1=1200")
        context.user_data["step"] = None
        return

    # إضافة وحش
    if step == "adm_add":
        species = txt
        for lvl in range(1, 6):
            if lvl == 1:
                code = f"{species[:3].upper()}-2026-{random.randint(1000,9999)}-{''.join(random.choices(string.ascii_uppercase, k=2))}"
                cur.execute("INSERT INTO monsters (owner, species, level, code, in_market, price) VALUES (0,?,?,?,1,?)", (species, 1, code, PRICES[1]))
            else:
                cur.execute("INSERT INTO vault (species, level, count) VALUES (?,?,1) ON CONFLICT(species,level) DO UPDATE SET count=count+1", (species, lvl))
        con.commit()
        await update.message.reply_text(f"تم ✅ {species} - مستوى 1 نزل السوق، والباقي في الخزنة")
        context.user_data["step"] = None
        return

    # الشكوى
    if step == "complaint":
        cur.execute("INSERT INTO complaints (user_id, text) VALUES (?,?)", (uid, txt))
        con.commit()
        cur.execute("SELECT name, bank_type, bank_acc FROM users WHERE id=?", (uid,))
        res = cur.fetchone()
        if res:
            n, b, a = res
            await update.message.reply_text("تم استلام شكواك ✅ حتصل للمدير، وحيرد عليك")
            try:
                await context.bot.send_message(9037542474, f"🚨 شكوى جديدة!\nمن: {n} - {b} {a}\nالشكوى: {txt}\nاكتب /admin {ADMIN_KEY} عشان تشوفها")
            except:
                pass
        context.user_data["step"] = None
        return

    # التسجيل
    if step == "name":
        if len(txt.split()) < 4:
            await update.message.reply_text("اكتب اسمك الرباعي كامل (4 أسماء)")
            return
        context.user_data["name"] = txt
        context.user_data["step"] = "bank_type"
        await update.message.reply_text("اختر البنك: بنكك / ماي كاشي / فوري")
        return

    if step == "bank_type":
        if txt not in ["بنكك", "ماي كاشي", "فوري"]:
            await update.message.reply_text("مسموح بس: بنكك / ماي كاشي / فوري")
            return
        context.user_data["bank_type"] = txt
        context.user_data["step"] = "bank_acc"
        await update.message.reply_text("اكتب رقم حسابك في " + txt)
        return

    if step == "bank_acc":
        cur.execute("SELECT id FROM users WHERE bank_acc=?", (txt,))
        if cur.fetchone():
            await update.message.reply_text("الرقم دا مسجل قبل كدا ❌")
            return
        cur.execute("INSERT INTO users (id, name, bank_type, bank_acc) VALUES (?,?,?,?)", (uid, context.user_data["name"], context.user_data["bank_type"], txt))
        con.commit()
        context.user_data["step"] = None
        await update.message.reply_text(f"تم تسجيلك ✅\n{context.user_data['name']} | {context.user_data['bank_type']} {txt}", reply_markup=main_menu())
        return

    # لو أرسل نص بدون خطوة محددة
    await update.message.reply_text("اكتب /start عشان تبدأ أو تفتح القائمة.")

async def on_button(update, context):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data == "back":
        await q.edit_message_text("اختر قسم:", reply_markup=main_menu()); return
    if data == "adm_owner":
        context.user_data["step"] = "adm_owner"
        await q.edit_message_text(f"بيانات المالك الحالية:\nالاسم: {OWNER['name']}\nالبنك: {OWNER['bank']} - {OWNER['acc']}\n\nاكتب الجديد كدا:\nالاسم | البنك | الرقم\nمثال: اواب الطيب نايل الريح | ماي كاشي | 07040278017298"); return
    if data == "adm_price":
        context.user_data["step"] = "adm_price"
        await q.edit_message_text(f"الأسعار: 1:{PRICES[1]} 2:{PRICES[2]} 3:{PRICES[3]} 4:{PRICES[4]} 5:{PRICES[5]}\nاكتب: 1=1200"); return
    if data == "adm_add":
        context.user_data["step"] = "adm_add"
        await q.edit_message_text("اكتب اسم الوحش: مثال تنين"); return
    if data == "adm_vault":
        cur.execute("SELECT species, level, count FROM vault"); rows = cur.fetchall()
        txt = "🗄️ الخزنة:\n" + "\n".join([f"{s} م{l}: {c}" for s, l, c in rows]) if rows else "الخزنة فاضية"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_players":
        cur.execute("SELECT COUNT(*) FROM users"); total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE blocked=1"); blocked = cur.fetchone()[0]
        await q.edit_message_text(f"👥 عدد اللاعبين: {total}\n✅ نشطين: {total-blocked}\n⛔ موقوفين: {blocked}", reply_markup=admin_menu()); return
    if data == "adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM complaints"); comp = cur.fetchone()[0]
        await q.edit_message_text(f"📊 إحصائيات اليوم:\n👥 إجمالي اللاعبين: {total}\n📩 إجمالي الشكاوى: {comp}\n💰 العمولة: 200 لكل 10 عمليات لـ {OWNER['name']} - {OWNER['bank']} {OWNER['acc']}", reply_markup=admin_menu()); return
    if data == "adm_complaints":
        cur.execute("SELECT c.text, u.name, u.bank_acc FROM complaints c JOIN users u ON c.user_id=u.id WHERE c.status='new'"); rows = cur.fetchall()
        txt = "📩 الشكاوى:\n" + "\n".join([f"{n} ({a}): {t}" for t, n, a in rows]) if rows else "ما في شكاوى جديدة"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_debt":
        cur.execute("SELECT name, bank_acc, trades FROM users WHERE trades>=10"); rows = cur.fetchall()
        txt = "💰 ديون العمولة (10 عمليات):\n" + "\n".join([f"{n} - {a} - {t} عمليات - عليه 200 لـ {OWNER['name']}" for n, a, t in rows]) if rows else "ما في ديون"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_toggle":
        new = "0" if is_bot_on() else "1"
        cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('bot_on',?)", (new,)); con.commit()
        await q.edit_message_text(f"البوت الآن: {'شغال ✅' if new=='1' else 'متوقف ⏸️'}", reply_markup=admin_menu()); return
    if data == "complaint":
        context.user_data["step"] = "complaint"
        await q.edit_message_text("📩 اكتب شكواك، وحتصل للمدير طوالي:\nمثال: حولت 2000 لأحمد وما استلمت الوحش"); return
    if data == "market":
        cur.execute("SELECT id, species, level, price FROM monsters WHERE in_market=1"); rows = cur.fetchall()
        if not rows: await q.edit_message_text("السوق فاضي", reply_markup=main_menu()); return
        txt = "🏪 السوق:\n" + "\n".join([f"{s} م{l} - {p} جنيه - كود {mid}" for mid, s, l, p in rows])
        btns = [[InlineKeyboardButton(f"اشتري {s} م{l}", callback_data=f"buy_{mid}")] for mid, s, l, p in rows]
        btns.append([InlineKeyboardButton("🔙", callback_data="back")])
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(btns)); return
    if data == "balance":
        cur.execute("SELECT trades FROM users WHERE id=?", (uid,)); r = cur.fetchone()
        t = r[0] if r else 0
        await q.edit_message_text(f"💰 رصيدك:\nعملياتك: {t}/10\nلو تميت 10، حول 200 لـ {OWNER['name']} - {OWNER['bank']} {OWNER['acc']}", reply_markup=main_menu()); return
    if data == "info":
        cur.execute("SELECT name, bank_type, bank_acc FROM users WHERE id=?", (uid,)); r = cur.fetchone()
        if r:
            n, b, a = r
            await q.edit_message_text(f"👤 معلوماتك:\n{n}\n{b} - {a}\nما بتتغير", reply_markup=main_menu()); return
    if data in ["breed", "my"]:
        await q.edit_message_text("القسم دا شغال في النسخة الكاملة - السوق والشكوى واللوحة شغالة هسي", reply_markup=main_menu()); return

if __name__ == "__main__":
    cur.execute("SELECT key,val FROM settings WHERE key IN ('owner_name','owner_bank','owner_acc')")
    for k, v in cur.fetchall():
        if k == "owner_name": OWNER["name"] = v
        if k == "owner_bank": OWNER["bank"] = v
        if k == "owner_acc": OWNER["acc"] = v

    app = ApplicationBuilder().token(TOKEN).connect_timeout(15).read_timeout(15).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("Bot running... Owner:", OWNER)
    app.run_polling(drop_pending_updates=True)
# بوت مزرعة الوحوش - النسخة المعدلة
TOKEN = "حط_التوكن_الجديد_هنا"
ADMIN_KEY = "AWAB-2026"  # مفتاح لوحة التحكم

OWNER = {
    "name": "اواب الطيب نايل الريح",
    "bank": "ماي كاشي",
    "acc": "07040278017298"
}

PRICES = {1:1000, 2:2000, 3:3000, 4:4000, 5:5000}
FEED_PRICE = 100

import sqlite3, random, string
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters

con = sqlite3.connect("farm.db", check_same_thread=False)
cur = con.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, bank_type TEXT, bank_acc TEXT, trades INTEGER DEFAULT 0, commission_due INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS monsters (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, species TEXT, level INTEGER, code TEXT, in_market INTEGER DEFAULT 0, in_breed INTEGER DEFAULT 0, price INTEGER)")
cur.execute("CREATE TABLE IF NOT EXISTS vault (species TEXT, level INTEGER, count INTEGER DEFAULT 0, PRIMARY KEY(species, level))")
cur.execute("CREATE TABLE IF NOT EXISTS complaints (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, status TEXT DEFAULT 'new')")
cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, val TEXT)")
con.commit()

def is_bot_on():
    cur.execute("SELECT val FROM settings WHERE key='bot_on'")
    r = cur.fetchone()
    return (r[0] == "1") if r else True

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏪 1- السوق", callback_data="market"), InlineKeyboardButton("🌱 2- التربية", callback_data="breed")],
        [InlineKeyboardButton("🐉 3- وحوشي", callback_data="my"), InlineKeyboardButton("👤 4- معلوماتي", callback_data="info")],
        [InlineKeyboardButton("💰 5- رصيدي", callback_data="balance"), InlineKeyboardButton("📩 6- الشكوى", callback_data="complaint")],
    ])

def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💲 تغيير الأسعار", callback_data="adm_price")],
        [InlineKeyboardButton("👤 تغيير بيانات المالك (اسم+حساب)", callback_data="adm_owner")],
        [InlineKeyboardButton("➕ إضافة وحوش للسوق", callback_data="adm_add")],
        [InlineKeyboardButton("🗄️ الخزنة", callback_data="adm_vault")],
        [InlineKeyboardButton("👥 عدد اللاعبين", callback_data="adm_players")],
        [InlineKeyboardButton("📊 إحصائيات اليوم", callback_data="adm_stats")],
        [InlineKeyboardButton("📩 الشكاوى", callback_data="adm_complaints")],
        [InlineKeyboardButton("💰 ديون العمولة", callback_data="adm_debt")],
        [InlineKeyboardButton("⏸️ إيقاف / تشغيل البوت", callback_data="adm_toggle")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="back")],
    ])

async def start(update, context):
    print(f"📩 /start من: {update.effective_user.id}")
    if not is_bot_on():
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return
    uid = update.effective_user.id
    cur.execute("SELECT * FROM users WHERE id=?", (uid,))
    if cur.fetchone():
        await update.message.reply_text("أهلاً بيك 🐉 اختر قسم:", reply_markup=main_menu())
    else:
        context.user_data["step"] = "name"
        await update.message.reply_text("أهلاً بيك في مزرعة الوحوش 🐉\nاكتب اسمك الرباعي:")

async def admin_cmd(update, context):
    if not context.args or context.args[0] != ADMIN_KEY:
        await update.message.reply_text("❌ مفتاح غلط، ما عندك صلاحية")
        return
    await update.message.reply_text(f"لوحة المدير - {OWNER['name']} 🛠️\nالمالك الحالي: {OWNER['name']} | {OWNER['bank']} {OWNER['acc']}", reply_markup=admin_menu())

async def on_text(update, context):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step")
    print(f"💬 رسالة من {uid} | النص: {txt} | الخطوة: {step}")

    if not is_bot_on() and not str(step).startswith("adm_"):
        await update.message.reply_text("⏸️ البوت متوقف حالياً للصيانة.")
        return

    # تغيير بيانات المالك
    if step == "adm_owner":
        try:
            name, bank, acc = [x.strip() for x in txt.split("|")]
            if bank not in ["بنكك", "ماي كاشي", "فوري"]:
                await update.message.reply_text("البنك لازم يكون: بنكك / ماي كاشي / فوري")
                return
            OWNER["name"] = name; OWNER["bank"] = bank; OWNER["acc"] = acc
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_name',?)", (name,))
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_bank',?)", (bank,))
            cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('owner_acc',?)", (acc,))
            con.commit()
            await update.message.reply_text(f"تم ✅ بيانات المالك الجديدة:\nالاسم: {name}\nالبنك: {bank} - {acc}")
        except:
            await update.message.reply_text("اكتب بالصيغة دي:\nالاسم | البنك | الرقم\nمثال: اواب الطيب نايل الريح | ماي كاشي | 07040278017298")
        context.user_data["step"] = None
        return

    # تغيير الأسعار
    if step == "adm_price":
        try:
            lvl, price = txt.split("=")
            PRICES[int(lvl)] = int(price)
            await update.message.reply_text(f"تم ✅ سعر المستوى {lvl} بقى {price}")
        except:
            await update.message.reply_text("اكتب: 1=1200")
        context.user_data["step"] = None
        return

    # إضافة وحش
    if step == "adm_add":
        species = txt
        for lvl in range(1, 6):
            if lvl == 1:
                code = f"{species[:3].upper()}-2026-{random.randint(1000,9999)}-{''.join(random.choices(string.ascii_uppercase, k=2))}"
                cur.execute("INSERT INTO monsters (owner, species, level, code, in_market, price) VALUES (0,?,?,?,1,?)", (species, 1, code, PRICES[1]))
            else:
                cur.execute("INSERT INTO vault (species, level, count) VALUES (?,?,1) ON CONFLICT(species,level) DO UPDATE SET count=count+1", (species, lvl))
        con.commit()
        await update.message.reply_text(f"تم ✅ {species} - مستوى 1 نزل السوق، والباقي في الخزنة")
        context.user_data["step"] = None
        return

    # الشكوى
    if step == "complaint":
        cur.execute("INSERT INTO complaints (user_id, text) VALUES (?,?)", (uid, txt))
        con.commit()
        cur.execute("SELECT name, bank_type, bank_acc FROM users WHERE id=?", (uid,))
        res = cur.fetchone()
        if res:
            n, b, a = res
            await update.message.reply_text("تم استلام شكواك ✅ حتصل للمدير، وحيرد عليك")
            try:
                await context.bot.send_message(9037542474, f"🚨 شكوى جديدة!\nمن: {n} - {b} {a}\nالشكوى: {txt}\nاكتب /admin {ADMIN_KEY} عشان تشوفها")
            except:
                pass
        context.user_data["step"] = None
        return

    # التسجيل
    if step == "name":
        if len(txt.split()) < 4:
            await update.message.reply_text("اكتب اسمك الرباعي كامل (4 أسماء)")
            return
        context.user_data["name"] = txt
        context.user_data["step"] = "bank_type"
        await update.message.reply_text("اختر البنك: بنكك / ماي كاشي / فوري")
        return

    if step == "bank_type":
        if txt not in ["بنكك", "ماي كاشي", "فوري"]:
            await update.message.reply_text("مسموح بس: بنكك / ماي كاشي / فوري")
            return
        context.user_data["bank_type"] = txt
        context.user_data["step"] = "bank_acc"
        await update.message.reply_text("اكتب رقم حسابك في " + txt)
        return

    if step == "bank_acc":
        cur.execute("SELECT id FROM users WHERE bank_acc=?", (txt,))
        if cur.fetchone():
            await update.message.reply_text("الرقم دا مسجل قبل كدا ❌")
            return
        cur.execute("INSERT INTO users (id, name, bank_type, bank_acc) VALUES (?,?,?,?)", (uid, context.user_data["name"], context.user_data["bank_type"], txt))
        con.commit()
        context.user_data["step"] = None
        await update.message.reply_text(f"تم تسجيلك ✅\n{context.user_data['name']} | {context.user_data['bank_type']} {txt}", reply_markup=main_menu())
        return

    # لو أرسل نص بدون خطوة محددة
    await update.message.reply_text("اكتب /start عشان تبدأ أو تفتح القائمة.")

async def on_button(update, context):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data == "back":
        await q.edit_message_text("اختر قسم:", reply_markup=main_menu()); return
    if data == "adm_owner":
        context.user_data["step"] = "adm_owner"
        await q.edit_message_text(f"بيانات المالك الحالية:\nالاسم: {OWNER['name']}\nالبنك: {OWNER['bank']} - {OWNER['acc']}\n\nاكتب الجديد كدا:\nالاسم | البنك | الرقم\nمثال: اواب الطيب نايل الريح | ماي كاشي | 07040278017298"); return
    if data == "adm_price":
        context.user_data["step"] = "adm_price"
        await q.edit_message_text(f"الأسعار: 1:{PRICES[1]} 2:{PRICES[2]} 3:{PRICES[3]} 4:{PRICES[4]} 5:{PRICES[5]}\nاكتب: 1=1200"); return
    if data == "adm_add":
        context.user_data["step"] = "adm_add"
        await q.edit_message_text("اكتب اسم الوحش: مثال تنين"); return
    if data == "adm_vault":
        cur.execute("SELECT species, level, count FROM vault"); rows = cur.fetchall()
        txt = "🗄️ الخزنة:\n" + "\n".join([f"{s} م{l}: {c}" for s, l, c in rows]) if rows else "الخزنة فاضية"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_players":
        cur.execute("SELECT COUNT(*) FROM users"); total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE blocked=1"); blocked = cur.fetchone()[0]
        await q.edit_message_text(f"👥 عدد اللاعبين: {total}\n✅ نشطين: {total-blocked}\n⛔ موقوفين: {blocked}", reply_markup=admin_menu()); return
    if data == "adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM complaints"); comp = cur.fetchone()[0]
        await q.edit_message_text(f"📊 إحصائيات اليوم:\n👥 إجمالي اللاعبين: {total}\n📩 إجمالي الشكاوى: {comp}\n💰 العمولة: 200 لكل 10 عمليات لـ {OWNER['name']} - {OWNER['bank']} {OWNER['acc']}", reply_markup=admin_menu()); return
    if data == "adm_complaints":
        cur.execute("SELECT c.text, u.name, u.bank_acc FROM complaints c JOIN users u ON c.user_id=u.id WHERE c.status='new'"); rows = cur.fetchall()
        txt = "📩 الشكاوى:\n" + "\n".join([f"{n} ({a}): {t}" for t, n, a in rows]) if rows else "ما في شكاوى جديدة"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_debt":
        cur.execute("SELECT name, bank_acc, trades FROM users WHERE trades>=10"); rows = cur.fetchall()
        txt = "💰 ديون العمولة (10 عمليات):\n" + "\n".join([f"{n} - {a} - {t} عمليات - عليه 200 لـ {OWNER['name']}" for n, a, t in rows]) if rows else "ما في ديون"
        await q.edit_message_text(txt, reply_markup=admin_menu()); return
    if data == "adm_toggle":
        new = "0" if is_bot_on() else "1"
        cur.execute("INSERT OR REPLACE INTO settings (key,val) VALUES ('bot_on',?)", (new,)); con.commit()
        await q.edit_message_text(f"البوت الآن: {'شغال ✅' if new=='1' else 'متوقف ⏸️'}", reply_markup=admin_menu()); return
    if data == "complaint":
        context.user_data["step"] = "complaint"
        await q.edit_message_text("📩 اكتب شكواك، وحتصل للمدير طوالي:\nمثال: حولت 2000 لأحمد وما استلمت الوحش"); return
    if data == "market":
        cur.execute("SELECT id, species, level, price FROM monsters WHERE in_market=1"); rows = cur.fetchall()
        if not rows: await q.edit_message_text("السوق فاضي", reply_markup=main_menu()); return
        txt = "🏪 السوق:\n" + "\n".join([f"{s} م{l} - {p} جنيه - كود {mid}" for mid, s, l, p in rows])
        btns = [[InlineKeyboardButton(f"اشتري {s} م{l}", callback_data=f"buy_{mid}")] for mid, s, l, p in rows]
        btns.append([InlineKeyboardButton("🔙", callback_data="back")])
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(btns)); return
    if data == "balance":
        cur.execute("SELECT trades FROM users WHERE id=?", (uid,)); r = cur.fetchone()
        t = r[0] if r else 0
        await q.edit_message_text(f"💰 رصيدك:\nعملياتك: {t}/10\nلو تميت 10، حول 200 لـ {OWNER['name']} - {OWNER['bank']} {OWNER['acc']}", reply_markup=main_menu()); return
    if data == "info":
        cur.execute("SELECT name, bank_type, bank_acc FROM users WHERE id=?", (uid,)); r = cur.fetchone()
        if r:
            n, b, a = r
            await q.edit_message_text(f"👤 معلوماتك:\n{n}\n{b} - {a}\nما بتتغير", reply_markup=main_menu()); return
    if data in ["breed", "my"]:
        await q.edit_message_text("القسم دا شغال في النسخة الكاملة - السوق والشكوى واللوحة شغالة هسي", reply_markup=main_menu()); return

if __name__ == "__main__":
    cur.execute("SELECT key,val FROM settings WHERE key IN ('owner_name','owner_bank','owner_acc')")
    for k, v in cur.fetchall():
        if k == "owner_name": OWNER["name"] = v
        if k == "owner_bank": OWNER["bank"] = v
        if k == "owner_acc": OWNER["acc"] = v

    app = ApplicationBuilder().token(TOKEN).connect_timeout(15).read_timeout(15).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("Bot running... Owner:", OWNER)
    app.run_polling(drop_pending_updates=True)
