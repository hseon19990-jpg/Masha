import json, os, time, urllib.error, urllib.request

TOKEN = os.environ.get("BOT_TOKEN", "")

def call(method, token=None, **data):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token or TOKEN}/{method}",
        json.dumps(data).encode(), {"Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=70) as r:
                return json.load(r)["result"]
        except urllib.error.HTTPError:
            raise
        except OSError:
            # dropped connection: wait and try again
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))

def send(chat, text, rows=None):
    extra = {}
    if rows:
        extra["reply_markup"] = {"inline_keyboard": [[{"text": t, ("url" if d.startswith("https://") else "callback_data"): d}] for t, d in rows]}
    return call("sendMessage", chat_id=chat, text=text, **extra)

def download(file_id, dest):
    path = call("getFile", file_id=file_id)["file_path"]
    urllib.request.urlretrieve(f"https://api.telegram.org/file/bot{TOKEN}/{path}", dest)
