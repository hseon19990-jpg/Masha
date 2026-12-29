import json, os, stat, subprocess, tempfile, urllib.request, zipfile
import tg

API = "https://backboard.railway.com/graphql/v2"
MAX_FILES, MAX_SIZE = 500, 100 * 1024 * 1024

def gql(query, **variables):
    req = urllib.request.Request(API, json.dumps({"query": query, "variables": variables}).encode(), {
        "Authorization": "Bearer " + os.environ["RAILWAY_API_TOKEN"],
        "Content-Type": "application/json", "User-Agent": "bot-host/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get("errors"):
        raise RuntimeError(out["errors"][0].get("message", "Railway error"))
    return out["data"]

def workspace_id():
    wid = os.environ.get("RAILWAY_WORKSPACE_ID", "").strip()
    if wid:
        return wid
    found = gql("query{me{workspaces{id name}}}")["me"]["workspaces"]
    if not found:
        raise RuntimeError("ماكو workspace بهذا التوكن")
    return found[0]["id"]

def safe_extract(zpath, dest):
    """Extracts without running anything; returns the project root."""
    with zipfile.ZipFile(zpath) as z:
        infos = z.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_SIZE:
            raise ValueError("الملف كبير جداً")
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError("الملف يحتوي مسارات غير آمنة")
        z.extractall(dest)
    root = dest
    while True:
        items = [x for x in os.listdir(root) if x != "__MACOSX"]
        if len(items) == 1 and os.path.isdir(os.path.join(root, items[0])):
            root = os.path.join(root, items[0])
            continue
        if not any(x in items for x in ("Dockerfile", "requirements.txt", "package.json")):
            raise ValueError("لازم الملف يحتوي Dockerfile أو requirements.txt أو package.json")
        return root

def check_zip(file_id):
    with tempfile.TemporaryDirectory() as tmp:
        tg.download(file_id, tmp + "/a.zip")
        safe_extract(tmp + "/a.zip", tmp + "/src")

def delete(project_id):
    gql("mutation($id:String!){projectDelete(id:$id)}", id=project_id)

def deploy(file_id, bot_token, owner_id, name):
    """One isolated Railway project per bot."""
    with tempfile.TemporaryDirectory() as tmp:
        tg.download(file_id, tmp + "/a.zip")
        root = safe_extract(tmp + "/a.zip", tmp + "/src")
        inp = {"name": name}
        inp["workspaceId"] = workspace_id()
        p = gql("mutation($input:ProjectCreateInput!){projectCreate(input:$input)"
                "{id environments{edges{node{id}}}}}", input=inp)["projectCreate"]
        try:
            pid, env = p["id"], p["environments"]["edges"][0]["node"]["id"]
            sid = gql("mutation($input:ServiceCreateInput!){serviceCreate(input:$input){id}}",
                      input={"projectId": pid, "name": "bot"})["serviceCreate"]["id"]
            values = {k: bot_token for k in ("BOT_TOKEN", "TOKEN", "TELEGRAM_BOT_TOKEN")}
            values.update(OWNER_ID=str(owner_id), ADMIN_ID=str(owner_id),
                          MASTER_ID=os.environ.get("OWNER_ID", ""))
            gql("mutation($input:VariableCollectionUpsertInput!){variableCollectionUpsert(input:$input)}",
                input={"projectId": pid, "environmentId": env, "serviceId": sid,
                       "variables": values, "skipDeploys": True})
            gql("mutation($input:VolumeCreateInput!){volumeCreate(input:$input){id}}",
                input={"projectId": pid, "environmentId": env, "serviceId": sid, "mountPath": "/data"})
            ptoken = gql("mutation($input:ProjectTokenCreateInput!){projectTokenCreate(input:$input)}",
                         input={"projectId": pid, "environmentId": env, "name": "up"})["projectTokenCreate"]
            # The CLI gets only this project's token, never the main bot's secrets.
            clean = {"PATH": os.environ["PATH"], "HOME": tmp, "RAILWAY_TOKEN": ptoken}
            r = subprocess.run(["railway", "up", "--ci", "--project", pid, "--service", sid,
                                "--environment", env], cwd=root, env=clean,
                               capture_output=True, text=True, timeout=900)
            if r.returncode:
                raise RuntimeError("فشل البناء:\n" + (r.stdout + r.stderr)[-700:])
            return pid
        except Exception:
            delete(p["id"])
            raise
