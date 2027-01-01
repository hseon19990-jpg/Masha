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

def up(file_id, project, env, service):
    """Uploads and builds the code. Also used on renewal: the project and its volume are kept."""
    with tempfile.TemporaryDirectory() as tmp:
        tg.download(file_id, tmp + "/a.zip")
        root = safe_extract(tmp + "/a.zip", tmp + "/src")
        ptoken = gql("mutation($input:ProjectTokenCreateInput!){projectTokenCreate(input:$input)}",
                     input={"projectId": project, "environmentId": env, "name": "up"})["projectTokenCreate"]
        # The CLI gets only this project's token, never the main bot's secrets.
        clean = {"PATH": os.environ["PATH"], "HOME": tmp, "RAILWAY_TOKEN": ptoken}
        r = subprocess.run(["railway", "up", "--ci", "--project", project, "--service", service,
                            "--environment", env], cwd=root, env=clean,
                           capture_output=True, text=True, timeout=900)
        if r.returncode:
            raise RuntimeError("فشل البناء:\n" + (r.stdout + r.stderr)[-700:])

def deploy(file_id, bot_token, owner_id, name):
    """One isolated Railway project per bot."""
    p = gql("mutation($input:ProjectCreateInput!){projectCreate(input:$input)"
            "{id environments{edges{node{id}}}}}",
            input={"name": name, "workspaceId": workspace_id()})["projectCreate"]
    try:
        pid, env = p["id"], p["environments"]["edges"][0]["node"]["id"]
        sid = gql("mutation($input:ServiceCreateInput!){serviceCreate(input:$input){id}}",
                  input={"projectId": pid, "name": "bot"})["serviceCreate"]["id"]
        values = {k: bot_token for k in ("BOT_TOKEN", "TOKEN", "TELEGRAM_BOT_TOKEN")}
        values.update(OWNER_ID=str(owner_id), ADMIN_ID=str(owner_id), DATA_DIR="/data",
                      MASTER_ID=os.environ.get("OWNER_ID", ""))
        gql("mutation($input:VariableCollectionUpsertInput!){variableCollectionUpsert(input:$input)}",
            input={"projectId": pid, "environmentId": env, "serviceId": sid,
                   "variables": values, "skipDeploys": True})
        gql("mutation($input:VolumeCreateInput!){volumeCreate(input:$input){id}}",
            input={"projectId": pid, "environmentId": env, "serviceId": sid, "mountPath": "/data"})
        up(file_id, pid, env, sid)
        return {"project": pid, "env": env, "service": sid}
    except Exception:
        delete(p["id"])
        raise

# Railway list prices: CPU and RAM per minute, egress per GB, volume per GB-minute.
RATES = {"CPU_USAGE": 0.000463, "MEMORY_USAGE_GB": 0.000231,
         "NETWORK_TX_GB": 0.05, "DISK_USAGE_GB": 0.000003472}

def cost(project, since, until):
    """Dollars this project used between two ISO times."""
    rows = gql("query($p:String!,$s:DateTime!,$e:DateTime!){usage(projectId:$p,startDate:$s,endDate:$e,"
               "includeDeleted:true,measurements:[%s]){measurement value}}" % ",".join(RATES),
               p=project, s=since, e=until)["usage"]
    return sum(r["value"] * RATES.get(r["measurement"], 0) for r in rows)

def stop(project, env, service):
    """Removes running deployments. The volume (bot memory) stays."""
    found = gql("query($i:DeploymentListInput!){deployments(input:$i){edges{node{id status}}}}",
                i={"projectId": project, "environmentId": env, "serviceId": service})
    for e in found["deployments"]["edges"]:
        if e["node"]["status"] not in ("REMOVED", "REMOVING"):
            gql("mutation($id:String!){deploymentRemove(id:$id)}", id=e["node"]["id"])
