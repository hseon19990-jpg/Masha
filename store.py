import json, os, threading

PATH = os.path.join(os.environ.get("DATA_DIR", "/data"), "data.json")
lock = threading.RLock()
db = {"bots": {}, "seq": 0, "points": {}, "pay": {}, "receipts": {}, "charges": []}
if os.path.exists(PATH):
    with open(PATH, encoding="utf-8") as f:
        db.update(json.load(f))

def save():
    with lock:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH + ".tmp", "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False)
        os.replace(PATH + ".tmp", PATH)

def add(table, item):
    with lock:
        db["seq"] += 1
        key = str(db["seq"])
        db[table][key] = item
        save()
        return key
