# Runs the owner's templates inside this one service: one thread per bot, separate data folder each.
import importlib.util, os, shutil, tempfile, threading, traceback
from concurrent.futures import ThreadPoolExecutor
import deploy, store, tg

ROOT = os.path.dirname(store.PATH)
lock, running = threading.Lock(), {}
downloads = ThreadPoolExecutor(2)  # shared limit keeps peak memory low

def source(tid):
    return os.path.join(ROOT, "templates", tid, "bot.py")

def install(tid, file_id):
    if os.path.exists(source(tid)):
        return
    with tempfile.TemporaryDirectory() as tmp:
        tg.download(file_id, tmp + "/a.zip")
        path = os.path.join(deploy.safe_extract(tmp + "/a.zip", tmp + "/src"), "bot.py")
        code = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if "def main" not in code or "not STOP" not in code:
            raise ValueError("القالب لا يصلح للمحرك، ارفع النسخة الجديدة")
        compile(code, "bot.py", "exec")
        os.makedirs(os.path.dirname(source(tid)), exist_ok=True)
        shutil.copy(path, source(tid))

def start(bot_id, tid, token, owner):
    with lock:
        old = dict(os.environ)
        os.environ.update(BOT_TOKEN=token, OWNER_ID=str(owner),
                          MASTER_ID=old.get("OWNER_ID", ""),
                          DATA_DIR=os.path.join(ROOT, "bots", bot_id))
        try:
            spec = importlib.util.spec_from_file_location("bot_" + bot_id, source(tid))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        finally:
            os.environ.clear()
            os.environ.update(old)
        if hasattr(mod, "pool"):
            mod.pool = downloads
        running[bot_id] = mod
        threading.Thread(target=mod.main, daemon=True).start()

def stop(bot_id):
    mod = running.pop(bot_id, None)
    if mod:
        mod.STOP = True
    shutil.rmtree(os.path.join(ROOT, "bots", bot_id), ignore_errors=True)

def start_all():
    for key, b in list(store.db["bots"].items()):
        if "tpl" in b:
            try:
                start(key, b["tpl"], b["token"], b["user"])
            except Exception:
                traceback.print_exc()
