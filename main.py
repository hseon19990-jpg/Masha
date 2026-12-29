import os, threading, time, traceback
import deploy, store, tg

OWNER = int(os.environ.get("OWNER_ID", "0"))
MAX_BOTS = int(os.environ.get("MAX_BOTS", "1"))
db, state, busy = store.db, {}, set()

def menu(uid):
    rows = [("🤖 " + t["name"], "tpl:" + k) for k, t in db["templates"].items()]
    rows += [("📤 توظيف بوت", "own"), ("📋 بوتاتي", "mine")]
    if uid == OWNER:
        rows.append(("⚙️ إعدادات المالك", "admin"))
    tg.send(uid, "اختر:", rows)

def count(uid):
    return sum(b["user"] == uid for b in db["bots"].values())

def run(uid, file_id, token, name):
    try:
        pid = deploy.deploy(file_id, token, uid, name)
        store.add("bots", {"user": uid, "name": name, "project": pid})
        tg.send(uid, f"✅ انتهى بناء بوتك @{name}. جربه بعد دقيقة.")
    except Exception as e:
        tg.send(uid, "❌ ما اشتغل: " + str(e).replace(token, "***")[:900])
    finally:
        busy.discard(uid)

def ask_token(uid, file_id):
    if (uid != OWNER and count(uid) >= MAX_BOTS) or uid in busy:
        return tg.send(uid, "وصلت الحد المسموح، أو عندك نشر شغال.")
    state[uid] = ("token", file_id)
    tg.send(uid, "أرسل توكن بوتك من @BotFather")

def on_button(uid, data):
    state.pop(uid, None)
    kind, _, key = data.partition(":")
    owner = uid == OWNER
    if kind == "tpl" and key in db["templates"]:
        ask_token(uid, db["templates"][key]["file"])
    elif kind == "own":
        state[uid] = ("zip", None)
        tg.send(uid, "قم بإرسال بوتك: ملف ZIP (أقل من 20MB)")
    elif kind == "mine":
        rows = [("🗑 حذف " + b["name"], "del:" + k) for k, b in db["bots"].items() if b["user"] == uid]
        tg.send(uid, "بوتاتك:" if rows else "ما عندك بوتات.", rows)
    elif kind == "del" and key in db["bots"] and (owner or db["bots"][key]["user"] == uid):
        deploy.delete(db["bots"][key]["project"])
        del db["bots"][key]
        store.save()
        tg.send(uid, "تم الحذف.")
    elif kind == "use" and key in db["pending"] and db["pending"][key]["user"] == uid and db["pending"][key].get("ok"):
        ask_token(uid, db["pending"][key]["file"])
    elif owner and kind == "admin":
        tg.send(uid, "إعدادات المالك:", [("➕ إنشاء بوت", "new"), ("🗂 حذف قالب", "tpls"), ("🤖 كل البوتات", "all")])
    elif owner and kind == "new":
        state[uid] = ("name", None)
        tg.send(uid, "شنو اسم البوت الجديد؟")
    elif owner and kind == "tpls":
        tg.send(uid, "اختر قالب للحذف:", [(t["name"], "rmt:" + k) for k, t in db["templates"].items()] or None)
    elif owner and kind == "rmt" and db["templates"].pop(key, None):
        store.save()
        tg.send(uid, "تم.")
    elif owner and kind == "all":
        tg.send(uid, "البوتات:", [(f"🗑 {b['name']} ({b['user']})", "del:" + k) for k, b in db["bots"].items()] or None)
    elif owner and kind in ("ok", "no") and key in db["pending"]:
        p = db["pending"][key]
        if kind == "ok":
            p["ok"] = True
            tg.send(p["user"], "✅ تمت الموافقة على ملفك.", [("🚀 شغّل بوتي", "use:" + key)])
        else:
            del db["pending"][key]
            tg.send(p["user"], "❌ انرفض ملفك.")
        store.save()
        tg.send(uid, "تم.")

def on_message(uid, m):
    text = m.get("text", "").strip()
    if text.startswith("/start"):
        state.pop(uid, None)
        return menu(uid)
    step, value = state.get(uid, (None, None))
    doc = m.get("document")
    if step == "name" and text and uid == OWNER:
        state[uid] = ("template", text[:40])
        tg.send(uid, "أرسل الملف المضغوط للقالب (ZIP)")
    elif step in ("zip", "template") and doc:
        if not doc.get("file_name", "").lower().endswith(".zip") or doc.get("file_size", 0) > 20_000_000:
            return tg.send(uid, "لازم ملف ZIP أقل من 20MB")
        deploy.check_zip(doc["file_id"])
        state.pop(uid)
        if step == "template":
            store.add("templates", {"name": value, "file": doc["file_id"]})
            tg.send(uid, "✅ انحفظ القالب.")
        elif uid == OWNER:
            ask_token(uid, doc["file_id"])
        else:
            key = store.add("pending", {"user": uid, "file": doc["file_id"]})
            tg.call("sendDocument", chat_id=OWNER, document=doc["file_id"], caption=f"طلب توظيف من {uid}")
            tg.send(OWNER, "قرارك:", [("✅ موافقة", "ok:" + key), ("❌ رفض", "no:" + key)])
            tg.send(uid, "انرسل للمالك للموافقة.")
    elif step == "token" and text:
        tg.call("deleteMessage", chat_id=uid, message_id=m["message_id"])
        try:
            name = tg.call("getMe", token=text)["username"]
        except Exception:
            return tg.send(uid, "التوكن غلط، أرسله مرة ثانية.")
        if text == tg.TOKEN or (uid != OWNER and count(uid) >= MAX_BOTS) or uid in busy:
            return tg.send(uid, "ما يصير.")
        state.pop(uid)
        busy.add(uid)
        tg.send(uid, "⏳ دا أنشر البوت، انتظر دقايق...")
        threading.Thread(target=run, args=(uid, value, text, name), daemon=True).start()
    else:
        menu(uid)

def handle(u):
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
