import os, threading, time, traceback
from datetime import datetime, timezone
import deploy, store, tg

OWNER = int(os.environ.get("OWNER_ID", "0"))
OWNER_LINK = os.environ.get("OWNER_LINK", "")
MAX_BOTS = int(os.environ.get("MAX_BOTS", "5"))
db, lock, state, busy = store.db, store.lock, {}, set()

# key: (name, price in points, duration in seconds, Railway cost limit in dollars)
PLANS = {"day": ("يومي", 15, 86400, 0.15),
         "week": ("أسبوعي", 80, 7 * 86400, 0.80),
         "month": ("شهري", 250, 30 * 86400, 2.50)}
METHODS = {"usdt_ton": "USDT (شبكة TON)", "usdt_bsc": "USDT (BNB Smart Chain)",
           "ton": "عملة TON", "bnb": "عملة BNB", "master": "ماستر كارد"}
RATE = "كل 0.20$ = 15 نقطة"

def contact():
    return [("📞 التواصل مع المالك", OWNER_LINK)] if OWNER_LINK.startswith("https://") else []

def notify(uid, text, rows=None):
    try:
        tg.send(uid, text, rows)
    except Exception:
        traceback.print_exc()

def points(uid):
    return db["points"].get(str(uid), 0)

def add_points(uid, n):
    with lock:
        db["points"][str(uid)] = points(uid) + n
        store.save()

def menu(uid):
    rows = [("📤 توظيف بوت", "own"), ("📋 بوتاتي", "mine"), ("💰 نقاطي", "points")] + contact()
    if uid == OWNER:
        rows.append(("⚙️ لوحة المالك", "admin"))
    tg.send(uid, "اختر:", rows)

def count(uid):
    return sum(b["user"] == uid and b.get("status") != "stopped" for b in db["bots"].values())

def plans(uid, prefix):
    tg.send(uid, "اختر الاشتراك:\n(يتوقف البوت عند انتهاء المدة أو بلوغ حد الاستهلاك، أيهما أسبق)",
            [(f"{n}: {p} نقطة (حد {c:.2f}$)", prefix + k) for k, (n, p, s, c) in PLANS.items()])

def charge(uid, plan):
    """Takes the price. Returns the amount taken, or None if the balance is too low."""
    price = 0 if uid == OWNER else PLANS[plan][1]
    with lock:
        if points(uid) < price:
            tg.send(uid, f"رصيدك {points(uid)} والمطلوب {price} نقطة.", [("💰 شحن النقاط", "points")])
            return None
        add_points(uid, -price)
    return price

def activate(key, plan):
    with lock:
        db["bots"][key].update(status="active", plan=plan, start=time.time())
        store.save()

def run(uid, key, token):
    """First deployment (token given) or renewal (token is None)."""
    b = db["bots"][key]
    try:
        if token:
            b.update(deploy.deploy(b["file"], token, uid, b["name"]))
        else:
            deploy.up(b["file"], b["project"], b["env"], b["service"])
        activate(key, b["plan"])
        notify(uid, f"✅ بوتك @{b['name']} اشتغل. الاشتراك: {PLANS[b['plan']][0]}.")
    except Exception as e:
        traceback.print_exc()
        with lock:
            add_points(uid, b["paid"])
            if token:
                del db["bots"][key]
            else:
                b["status"] = "stopped"
            store.save()
        text = str(e).replace(token, "***") if token else str(e)
        notify(uid, "❌ ما اشتغل ورجعت نقاطك: " + text[:900])
    finally:
        busy.discard(uid)

def start_job(uid, key, token):
    busy.add(uid)
    tg.send(uid, "⏳ دا أنشر البوت، انتظر دقايق...")
    threading.Thread(target=run, args=(uid, key, token), daemon=True).start()

def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()

def check_bot(key, b, now):
    name, price, seconds, limit = PLANS[b["plan"]]
    reason = "انتهت مدة الاشتراك" if now >= b["start"] + seconds else None
    if not reason and deploy.cost(b["project"], iso(b["start"]), iso(now)) >= limit:
        reason = "وصل حد الاستهلاك"
    if reason:
        deploy.stop(b["project"], b["env"], b["service"])
        with lock:
            b["status"] = "stopped"
            store.save()
        notify(b["user"], f"⛔ توقف بوتك @{b['name']}: {reason}. بياناته محفوظة، وتقدر تجدد من «بوتاتي».")

def monitor():
    while True:
        for key, b in list(db["bots"].items()):
            if b.get("status") == "active":
                try:
                    check_bot(key, b, time.time())
                except Exception:
                    traceback.print_exc()   # tried again on the next round
        time.sleep(180)

def recover():
    """A restart during a build: give the points back."""
    for key, b in list(db["bots"].items()):
        if b.get("status") == "building":
            add_points(b["user"], b["paid"])
            b["status"] = "stopped"
            notify(b["user"], "انقطع النشر ورجعت نقاطك. حاول مرة ثانية.")
            if "project" not in b:
                del db["bots"][key]
    store.save()

def on_button(uid, data):
    old = state.pop(uid, None)
    kind, _, key = data.partition(":")
    owner = uid == OWNER
    bot = db["bots"].get(key)
    mine = bot is not None and (owner or bot["user"] == uid)
    if kind == "own":
        if uid in busy or (not owner and count(uid) >= MAX_BOTS):
            return tg.send(uid, "وصلت الحد المسموح، أو عندك نشر شغال.")
        state[uid] = ("zip", None)
        tg.send(uid, "قم بإرسال بوتك: ملف ZIP (أقل من 20MB)")
    elif kind == "plan" and key in PLANS and old and old[0] == "plan":
        price = 0 if owner else PLANS[key][1]
        if points(uid) < price:
            state[uid] = old
            return tg.send(uid, f"رصيدك {points(uid)} والمطلوب {price} نقطة.", [("💰 شحن النقاط", "points")])
        state[uid] = ("token", (old[1], key))
        tg.send(uid, "أرسل توكن بوتك من @BotFather")
    elif kind == "mine":
        rows = []
        for k, b in db["bots"].items():
            if owner or b["user"] == uid:
                if b.get("status") == "stopped":
                    rows.append(("🔄 تجديد " + b["name"], "renew:" + k))
                rows.append(("🗑 حذف " + b["name"], "del:" + k))
        tg.send(uid, "البوتات:" if rows else "ما عندك بوتات.", rows)
    elif kind == "renew" and mine and bot["user"] == uid and bot.get("status") == "stopped":
        plans(uid, f"again:{key}:")
    elif kind == "again":
        key, _, plan = key.partition(":")
        bot = db["bots"].get(key)
        if not bot or bot["user"] != uid or bot.get("status") != "stopped" or plan not in PLANS or uid in busy:
            return
        paid = charge(uid, plan)
        if paid is not None:
            bot.update(status="building", plan=plan, paid=paid)
            store.save()
            start_job(uid, key, None)
    elif kind == "del" and mine:
        tg.send(uid, f"حذف {bot['name']} يمسح بياناته ولا يرجع النقاط. متأكد؟", [("نعم، احذف", "delok:" + key)])
    elif kind == "delok" and mine:
        if bot.get("status") == "building":
            return tg.send(uid, "انتظر حتى ينتهي النشر.")
        deploy.delete(bot["project"])
        with lock:
            db["bots"].pop(key, None)
            store.save()
        tg.send(uid, "تم الحذف.")
    elif kind == "points":
        tg.send(uid, f"رصيدك: {points(uid)} نقطة\nالنجوم: نجمة = نقطة\nالتحويل اليدوي: {RATE}",
                [("⭐ شحن بالنجوم", "stars")] +
                [(METHODS[m], "pay:" + m) for m in METHODS if m in db["pay"]] + contact())
    elif kind == "stars":
        state[uid] = ("stars", None)
        tg.send(uid, "كم نقطة تريد؟ أرسل رقم (1 - 10000)")
    elif kind == "pay" and key in db["pay"] and key in METHODS:
        state[uid] = ("receipt", key)
        tg.send(uid, f"{METHODS[key]}:\n{db['pay'][key]}\n\n{RATE}\nبعد التحويل أرسل صورة الوصل هنا.")
    elif owner and kind == "admin":
        tg.send(uid, "لوحة المالك:", [("➕ إرسال نقاط", "give")] +
                [(("✅ " if m in db["pay"] else "➕ ") + n, "set:" + m) for m, n in METHODS.items()])
    elif owner and kind == "give":
        state[uid] = ("give_id", None)
        tg.send(uid, "أرسل آيدي العضو")
    elif owner and kind == "set" and key in METHODS:
        state[uid] = ("set", key)
        tg.send(uid, f"أرسل العنوان أو الرقم لـ {METHODS[key]} (أرسل - للإلغاء)")
    elif owner and kind == "add" and key in db["receipts"]:
        state[uid] = ("add", key)
        tg.send(uid, "كم نقطة تضيف؟")
    elif owner and kind == "no" and key in db["receipts"]:
        r = db["receipts"].pop(key)
        store.save()
        notify(r["user"], "❌ انرفض الوصل. تواصل مع المالك.", contact())
        tg.send(uid, "تم.")

def number(text, top=1_000_000):
    return int(text) if text.isdecimal() and 0 < int(text) <= top else None

def on_message(uid, m):
    paid = m.get("successful_payment")
    if paid:
        with lock:
            charge_id = paid["telegram_payment_charge_id"]
            if paid["currency"] == "XTR" and charge_id not in db["charges"]:
                db["charges"].append(charge_id)
                add_points(uid, paid["total_amount"])
        return tg.send(uid, f"✅ انشحنت. رصيدك {points(uid)} نقطة.")
    text = m.get("text", "").strip()
    if text.startswith("/start"):
        state.pop(uid, None)
        return menu(uid)
    if text.startswith("/paysupport"):
        return tg.send(uid, "لأي مشكلة في الدفع تواصل مع المالك.", contact())
    step, value = state.get(uid, (None, None))
    doc, photo = m.get("document"), m.get("photo")
    if step == "zip" and doc:
        if not doc.get("file_name", "").lower().endswith(".zip") or doc.get("file_size", 0) > 20_000_000:
            return tg.send(uid, "لازم ملف ZIP أقل من 20MB")
        deploy.check_zip(doc["file_id"])
        state[uid] = ("plan", doc["file_id"])
        plans(uid, "plan:")
    elif step == "token" and text:
        tg.call("deleteMessage", chat_id=uid, message_id=m["message_id"])
        try:
            name = tg.call("getMe", token=text)["username"]
        except Exception:
            return tg.send(uid, "التوكن غلط، أرسله مرة ثانية.")
        if text == tg.TOKEN or uid in busy or any(b["name"] == name for b in db["bots"].values()):
            return tg.send(uid, "هذا البوت مستخدم، أو عندك نشر شغال.")
        file_id, plan = value
        price = charge(uid, plan)
        if price is None:
            return
        state.pop(uid)
        key = store.add("bots", {"user": uid, "name": name, "file": file_id,
                                 "plan": plan, "paid": price, "status": "building"})
        start_job(uid, key, text)
    elif step == "stars" and number(text, 10000):
        n = number(text, 10000)
        state.pop(uid)
        tg.call("sendInvoice", chat_id=uid, title="شحن نقاط", description=f"{n} نقطة",
                payload=f"points:{n}", currency="XTR", prices=[{"label": "نقاط", "amount": n}])
    elif step == "receipt" and photo:
        state.pop(uid)
        rid = store.add("receipts", {"user": uid, "method": value})
        tg.call("sendPhoto", chat_id=OWNER, photo=photo[-1]["file_id"],
                caption=f"وصل من {uid}\n{METHODS[value]}\n{RATE}")
        tg.send(OWNER, "قرارك:", [("➕ إضافة نقاط", "add:" + rid), ("❌ رفض", "no:" + rid)])
        tg.send(uid, "وصل طلبك للمالك.")
    elif uid == OWNER and step == "give_id" and number(text, 10**16):
        state[uid] = ("give_n", int(text))
        tg.send(uid, "كم نقطة؟")
    elif uid == OWNER and step in ("give_n", "add") and number(text):
        state.pop(uid)
        if step == "add":
            r = db["receipts"].pop(value, None)
            if not r:
                return tg.send(uid, "هذا الوصل انعالج.")
            value = r["user"]
        add_points(value, number(text))
        notify(value, f"✅ انضاف {text} نقطة. رصيدك {points(value)}.")
        tg.send(uid, "تم.")
    elif uid == OWNER and step == "set" and text:
        state.pop(uid)
        if text == "-":
            db["pay"].pop(value, None)
        else:
            db["pay"][value] = text
        store.save()
        tg.send(uid, "تم.")
    else:
        menu(uid)

def handle(u):
    pre = u.get("pre_checkout_query")
    if pre:
        ok = pre["currency"] == "XTR" and pre["invoice_payload"] == f"points:{pre['total_amount']}"
        extra = {} if ok else {"error_message": "فاتورة غير صالحة"}
        return tg.call("answerPreCheckoutQuery", pre_checkout_query_id=pre["id"], ok=ok, **extra)
    cq = u.get("callback_query")
    m = cq["message"] if cq else u.get("message")
    if not m or m["chat"]["type"] != "private":
        return
    uid = m["chat"]["id"]
    try:
        if cq:
            tg.call("answerCallbackQuery", callback_query_id=cq["id"])
            on_button(uid, cq["data"])
        else:
            on_message(uid, m)
    except ValueError as e:
        tg.send(uid, "❌ " + str(e))
    except Exception:
        traceback.print_exc()
        tg.send(uid, "صار خطأ، حاول مرة ثانية.")

def main():
    for k in ("BOT_TOKEN", "OWNER_ID", "RAILWAY_API_TOKEN"):
        if not os.environ.get(k):
            raise SystemExit("Missing variable: " + k)
    recover()
    threading.Thread(target=monitor, daemon=True).start()
    offset = 0
    while True:
        try:
            for u in tg.call("getUpdates", offset=offset, timeout=50):
                offset = u["update_id"] + 1
                handle(u)
        except Exception:
            traceback.print_exc()
            time.sleep(3)

if __name__ == "__main__":
    main()
