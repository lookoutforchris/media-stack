"""Local-only application configuration. Never persist HTTP responses or print credentials."""

import copy
import getpass
import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from host import MANAGERS, Stop, need, policy, write_private

SPEC = policy("integrations")


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Stop("Application redirect refused")


class API:
    def __init__(self, port, prefix="", key=None):
        self.base = f"http://127.0.0.1:{int(port)}"
        self.prefix = prefix
        self.headers = {"Referer": self.base + "/"}
        if key:
            self.headers["X-Api-Key"] = key
        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            LocalOnly(),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    def call(self, path, data=None, method=None, form=False):
        headers = self.headers.copy()
        if data is not None:
            if form:
                data = urllib.parse.urlencode(data).encode()
            else:
                headers["Content-Type"] = "application/json"
                data = json.dumps(data).encode()
        req = urllib.request.Request(
            self.base + self.prefix + "/" + path, data, headers, method=method
        )
        try:
            with self.client.open(req, timeout=30) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise Stop(
                f"{self.prefix}/{path} returned HTTP {exc.code}. Check local setup and credentials."
            ) from None
        except OSError:
            raise Stop(
                f"No response on {self.base}. Check service readiness."
            ) from None
        if form:
            return raw.strip()
        return json.loads(raw) if raw else None


def connect(h):
    clients = {}
    for app in MANAGERS:
        path = h.state / app / "config.xml"
        need(
            path.is_file() and not path.is_symlink(),
            f"{app} has not created its config yet",
        )
        key = ET.parse(path).findtext("ApiKey")
        need(key and re.fullmatch("[A-Za-z0-9]+", key), f"{app} API key unavailable")
        clients[app] = API(
            SPEC[app]["port"], "/api/v1" if app == "prowlarr" else "/api/v3", key
        )
        clients[app].call("system/status")
    return clients


def one(rows, why):
    need(len(rows) == 1, "Expected one " + why)
    return rows[0]


def update(api, path, obj, changes, apply):
    diff = [k for k, v in changes.items() if obj.get(k) != v]
    if not diff:
        return
    need(
        apply, "Settings differ at " + path + ": " + ", ".join(diff) + " (left intact)"
    )
    need(
        all(k in obj or v is None for k, v in changes.items()),
        "Unsupported field at " + path,
    )
    api.call(f"{path}/{obj['id']}", dict(obj, **changes), "PUT")


def item_name(item):
    return item.get("name") if item.get("items") else item["quality"]["name"]


def item_id(item):
    return item["id"] if item.get("items") else item["quality"]["id"]


def new_profile(schema, name, wanted, language=None):
    data = copy.deepcopy(schema)
    items = data["items"]
    by_name = {item_name(i): i for i in items}
    need(
        len(items) == len(by_name) and set(wanted["allowed"]) <= by_name.keys(),
        "Incompatible quality definitions",
    )
    for n, item in by_name.items():
        item["allowed"] = n in wanted["allowed"]
        if item.get("items"):
            if item["allowed"]:
                resolution = n.split()[-1]
                need(
                    {item_name(i) for i in item["items"]}
                    == {f"WEBDL-{resolution}", f"WEBRip-{resolution}"},
                    "Unknown WEB group",
                )
            for child in item["items"]:
                child["allowed"] = item["allowed"]
    data.update(
        name=name,
        items=[i for i in items if not i["allowed"]]
        + [by_name[n] for n in wanted["allowed"]],
        cutoff=item_id(by_name[wanted["cutoff"]]),
        minFormatScore=0,
        cutoffFormatScore=0,
        minUpgradeFormatScore=1,
        upgradeAllowed=True,
    )
    if language:
        data["language"] = language
    data.pop("id", None)
    return data


def check_profile(q, want, verify_scores=False):
    allowed = [i for i in q["items"] if i["allowed"]]
    need(
        [item_name(i) for i in allowed] == want["allowed"]
        and item_id(allowed[-1]) == q["cutoff"],
        "Quality order or cutoff conflict in " + q["name"],
    )
    need(
        q.get("upgradeAllowed")
        and q.get("minFormatScore") == 0
        and q.get("cutoffFormatScore") == 0
        and q.get("minUpgradeFormatScore") == 1,
        "Scoring thresholds differ in " + q["name"],
    )
    if verify_scores:
        got = {i["name"]: i["score"] for i in q["formatItems"]}
        need(
            all(got.get(n) == s for n, s in want["scores"].items()),
            "Review custom-format scores for " + q["name"],
        )


def profiles(app, api, apply, verify=False):
    spec = policy(app)
    existing = api.call("qualityprofile")
    for name, wanted in spec["profiles"].items():
        matched = [q for q in existing if q["name"].casefold() == name.casefold()]
        if matched:
            q = one(matched, name)
            need(q["name"] == name, "Conflicting profile name")
            check_profile(q, wanted, verify)
            if app == "radarr":
                need(q["language"]["name"] == "Original", "Language conflict")
        else:
            need(apply, "Missing " + name)
            schema = api.call("qualityprofile/schema")
            if isinstance(schema, list):
                schema = one(schema, "schema")
            lang = None
            if app == "radarr":
                lang = one(
                    [x for x in api.call("language") if x["name"] == "Original"],
                    "Original language",
                )
            api.call("qualityprofile", new_profile(schema, name, wanted, lang))


def size_map(spec):
    out = {}
    for n, limits in spec["sizes"].items():
        names = [n]
        if n.startswith("WEB "):
            names = ["WEBDL-" + n[4:], "WEBRip-" + n[4:]]
        if n == "Bluray 480p/576p":
            names = ["Bluray-480p", "Bluray-576p"]
        for key in names:
            out[key] = dict(zip(("minSize", "preferredSize", "maxSize"), limits))
    return out


def manager(app, api, apply):
    info = SPEC[app]
    if not any(x["path"].rstrip("/") == info["root"] for x in api.call("rootfolder")):
        need(apply, "Missing root folder for " + app)
        api.call("rootfolder", {"path": info["root"]})
    mm = dict(
        copyUsingHardlinks=True, importExtraFiles=True, extraFileExtensions=".srt, .nfo"
    )
    mm["createEmptyMovieFolders" if app == "radarr" else "createEmptySeriesFolders"] = (
        True
    )
    for resource, wanted in [
        ("naming", info["naming"]),
        ("mediamanagement", mm),
        ("downloadclient", {"enableCompletedDownloadHandling": True}),
    ]:
        path = "config/" + resource
        obj = api.call(path)
        update(api, path, obj, wanted, apply)
    sizes = api.call("qualitydefinition")
    for name, limits in size_map(policy(app)).items():
        row = one([x for x in sizes if x["quality"]["name"] == name], name)
        # Unlimited Radarr rows omit both nullable size fields.
        for key in ("preferredSize", "maxSize"):
            row.setdefault(key, None)
        update(api, "qualitydefinition", row, limits, apply)
    profiles(app, api, apply)


def add_link(api, path, impl, name, fields, values, apply):
    rows = [
        o for o in api.call(path) if o["implementation"] == impl or o["name"] == name
    ]
    if rows:
        obj = one(rows, impl)
        need(
            obj["implementation"] == impl and obj["name"] == name,
            "Unmanaged " + impl + " integration. Review in the UI.",
        )
    else:
        need(apply, "Missing " + name)
        obj = one(
            [o for o in api.call(path + "/schema") if o["implementation"] == impl],
            impl + " schema",
        )
    available = {f["name"]: f for f in obj["fields"]}
    need(fields.keys() <= available.keys(), f"Unsupported {impl} fields")
    if rows:
        for k, v in fields.items():
            if k not in ("password", "apiKey", "authToken"):
                current = available[k].get("value")
                need(
                    str(current) == str(v)
                    or (isinstance(v, list) and sorted(current or []) == sorted(v)),
                    name + " field conflict: " + k,
                )
        for k, v in values.items():
            need(obj.get(k) == v, name + " setting conflict: " + k)
        return
    for k, v in fields.items():
        available[k]["value"] = v
    obj.update(values, name=name)
    obj.pop("id", None)
    api.call(path, obj)


def preferences(c):
    fields = SPEC["qbittorrent"].copy()
    delete = c["CLEANUP_MODE"] == "five-minute"
    fields.update(
        listen_port=int(c["PEER_PORT"]),
        max_ratio_enabled=False,
        max_seeding_time_enabled=delete,
        max_inactive_seeding_time_enabled=delete,
    )
    if delete:
        fields.update(
            max_seeding_time=5,
            max_inactive_seeding_time=5,
            max_ratio_act=3,
            torrent_content_remove_option="MoveToTrash",
        )
    return fields


def downloader(h, user, password, apply):
    q = API(h.c["QBT_WEB_PORT"], "/api/v2")
    need(
        q.call("auth/login", dict(username=user, password=password), form=True)
        in (b"Ok.", b""),
        "Downloader login failed. Verify credentials before retrying.",
    )
    target = preferences(h.c)
    # An empty 5.3 login response is provisional until this protected read.
    live = q.call("app/preferences")
    need(isinstance(live, dict), "Downloader session not authenticated")
    need(target.keys() <= live.keys(), "Unsupported downloader preference schema")
    if apply and any(live[k] != v for k, v in target.items()):
        need(
            not q.call("torrents/info?limit=1"),
            "Refusing to change settings on an active downloader",
        )
        if h.c["CLEANUP_MODE"] == "five-minute":
            need(
                input(
                    "Unimported downloads can be deleted. Type DELETE AFTER FIVE MINUTES to accept: "
                )
                == "DELETE AFTER FIVE MINUTES",
                "Cleanup choice not confirmed",
            )
        q.call("app/setPreferences", {"json": json.dumps(target)}, form=True)
        live = q.call("app/preferences")
    changed = [k for k, v in target.items() if live.get(k) != v]
    need(not changed, "Check downloader options: " + ", ".join(changed))
    categories = q.call("torrents/categories")
    for name in MANAGERS:
        if name not in categories:
            need(apply, "Missing category " + name)
            q.call(
                "torrents/createCategory", dict(category=name, savePath=""), form=True
            )
        else:
            need(
                not categories[name].get("savePath"),
                "Conflicting category folder for " + name,
            )


def integrations(h, clients, user, password, apply):
    for app, api in clients.items():
        fields = dict(
            host="gluetun",
            port=int(h.c["QBT_WEB_PORT"]),
            useSsl=False,
            username=user,
            password=password,
            sequentialOrder=True,
            firstAndLast=True,
            initialState=0,
        )
        fields[
            dict(radarr="movieCategory", sonarr="tvCategory", prowlarr="category")[app]
        ] = app
        flags = dict(enable=True, priority=1)
        if app != "prowlarr":
            # Retention mode also prevents manager-initiated completed job deletion.
            flags.update(
                removeCompletedDownloads=h.c["CLEANUP_MODE"] == "five-minute",
                removeFailedDownloads=True,
            )
        add_link(
            api,
            "downloadclient",
            "QBittorrent",
            "Media downloader",
            fields,
            flags,
            apply,
        )
    p = clients["prowlarr"]
    default = one(
        [x for x in p.call("appprofile") if x.get("default") or x.get("isDefault")]
        or p.call("appprofile"),
        "default sync profile",
    )
    update(
        p,
        "appprofile",
        default,
        dict(
            enableRss=True,
            enableAutomaticSearch=True,
            enableInteractiveSearch=True,
            minimumSeeders=5,
        ),
        apply,
    )
    for app in ("radarr", "sonarr"):
        spec = SPEC[app]
        fields = dict(
            prowlarrUrl="http://prowlarr:9696",
            baseUrl=f"http://{app}:{spec['port']}",
            apiKey=clients[app].headers["X-Api-Key"],
            syncCategories=spec["categories"],
        )
        if app == "sonarr":
            fields.update(animeSyncCategories=spec["anime"])
        add_link(
            p,
            "applications",
            app.title(),
            app.title(),
            fields,
            dict(syncLevel="fullSync", enable=True),
            apply,
        )


def plex(h, clients, apply):
    host = h.c["PLEX_HOST"]
    need(
        host,
        "No Plex callback host selected. Configure notifications in each manager manually.",
    )
    token = (
        getpass.getpass("Plex server token for both managers (hidden): ")
        if apply
        else ""
    )
    if apply:
        need(token, "No token supplied")
    for app in ("radarr", "sonarr"):
        fields = dict(
            host=host, port=32400, useSsl=False, authToken=token, updateLibrary=True
        )
        add_link(
            clients[app],
            "notification",
            "PlexServer",
            "Plex refresh",
            fields,
            {event: True for event in SPEC[app]["events"]},
            apply,
        )


def render(app, key):
    spec = policy(app)
    need(re.fullmatch("[A-Za-z0-9]+", key), "Unexpected local key format")
    formats = []
    for name, tid in spec["trash_ids"].items():
        scores = [
            dict(name=n, score=p["scores"][name]) for n, p in spec["profiles"].items()
        ]
        formats.append(dict(trash_ids=[tid], assign_scores_to=scores))
    return (
        json.dumps(
            {
                app: {
                    app: dict(
                        base_url=f"http://{app}:{SPEC[app]['port']}",
                        api_key=key,
                        delete_old_custom_formats=False,
                        custom_formats=formats,
                    )
                }
            },
            indent=2,
        )
        + "\n"
    )


def sync(h, clients):
    folder = h.state / "recyclarr" / "configs"
    folder.mkdir(mode=0o700, exist_ok=True)
    need(not folder.is_symlink(), "Unexpected configuration link")
    for app in ("radarr", "sonarr"):
        text = render(app, clients[app].headers["X-Api-Key"])
        file = folder / (app + ".yml")
        if file.exists():
            need(
                not file.is_symlink() and file.read_text() == text,
                "Review existing Recyclarr configuration",
            )
        else:
            write_private(file, text)
    h.compose(
        "run",
        "--rm",
        "--no-deps",
        "recyclarr",
        "sync",
        "--preview",
        visible=True,
        timeout=900,
    )
    need(
        input("Review the preview. Type SYNC to apply on this fresh installation: ")
        == "SYNC",
        "Preview only",
    )
    h.compose(
        "run", "--rm", "--no-deps", "recyclarr", "sync", timeout=900, visible=True
    )
    for app in ("radarr", "sonarr"):
        profiles(app, clients[app], False, True)
    h.compose("up", "-d", "recyclarr", visible=True)
