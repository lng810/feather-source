import asyncio
import json
import os
import plistlib
import re
import subprocess
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession

try:
    from FastTelethonhelper import fast_download
except ImportError:
    fast_download = None

CHANNEL = os.environ.get("TG_CHANNEL", "compiledipas")
REPO = os.environ["GITHUB_REPOSITORY"]
OUT_JSON = Path("apps.json")
STATE_FILE = Path("state.json")
SOURCE_URL = f"https://raw.githubusercontent.com/{REPO}/refs/heads/main/apps.json"
TIKTOK_ICON = "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6f/68/66/6f686648-0461-6a4b-03dc-aefd10ff85e1/TikTok_AppIcon26-0-0-1x_U007epad-0-1-0-85-220.png/512x512bb.jpg"

# Telegram-synced targets (hosted in GitHub Releases)
TARGETS = [
    {
        "key": "infinitok",
        "name": "TikTok (InfiniTok)",
        "match": r"infinitok.*\.ipa$",
        "developer": "SideloadLabs",
        "iconURL": TIKTOK_ICON,
        "tintColor": "FE2C55",
        "description": "Modified TikTok client from SideloadLabs.",
    },
]

# External AltSource apps to merge into apps.json (NOT re-hosted; keeps official downloadURLs)
EXTERNAL_APPS = [
    {
        "url": "https://source.ryuksign.com",
        "bundleIdentifier": "com.burbn.instagram",
        "name": "RyukGram",
        "displayName": "Instagram (RyukGram)",
        "iconURL": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/5d/98/51/5d98512a-c223-3a97-feee-5a77f92cf44a/Prod-0-0-1x_U007epad-0-0-0-1-0-0-sRGB-85-220.png/512x512bb.jpg",
    },
    {
        "url": "https://raw.githubusercontent.com/SideloadLabs/SideloasLabs-AltSource/refs/heads/main/apps.json",
        "bundleIdentifier": "com.spotify.client",
        "name": "EeveeSpotifyReincarnated",
        "displayName": "Spotify (EeveeReincarnated)",
        "iconURL": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/b6/7e/e9/b67ee97c-2d08-5e8d-b010-730e05436421/AppIcon-0-0-1x_U007epad-0-1-0-0-85-220.png/512x512bb.jpg",
    },
    {
        "url": "https://gorlev.github.io/stremio-altstore/stremio-ios.json",
        "bundleIdentifier": "com.stremio.pal",
        "name": "Stremio",
        "displayName": "Stremio",
        "iconURL": "https://raw.githubusercontent.com/lng810/feather-source/refs/heads/main/stremio-icon.png",
    },
    {
        "url": "https://raw.githubusercontent.com/mrdrvt99/Altstore-Repository/main/apps.json",
        "bundleIdentifier": "com.google.ios.youtube",
        "name": "YTKACE",
        "displayName": "YouTube (YTKACE)",
    },
    {
        "url": "https://raw.githubusercontent.com/mrdrvt99/Altstore-Repository/main/apps.json",
        "bundleIdentifier": "com.google.ios.youtubemusic",
        "name": "YTMACE",
        "displayName": "YouTube Music (YTMACE)",
    },
    {
        "url": "https://raw.githubusercontent.com/faroukbmiled/RyukSign/main/app-repo.json",
        "bundleIdentifier": "ryuk2.anoxclan.com",
        "name": "RyukSign",
        "displayName": "RyukSign",
    },
]

# GitHub Release-tracked apps (no AltSource JSON; pulls latest release incl. prereleases)
GITHUB_RELEASE_APPS = [
    {
        "repo": "NeoFreeBird/app",
        "asset_regex": r"^NeoFreeBird-sideloaded-X_.*_([0-9]+(?:\.[0-9]+)*)\.ipa$",
        "name": "X (NeoFreeBird)",
        "bundleIdentifier": "com.atebits.Tweetie2",
        "developerName": "NeoFreeBird",
        "iconURL": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/d3/48/49/d3484936-afa9-2221-710e-468a8ce83cc0/ProductionAppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/512x512bb.jpg",
        "tintColor": "000000",
        "subtitle": "NeoFreeBird X build (keeps X icon & name).",
        "description": "NeoFreeBird tweak keeping the official X branding, icon, and name.",
        "minOSVersion": "15.4",
    },
    {
        "repo": "lng810/stardive",
        "asset": "Stardive.ipa",
        "name": "Stardive",
        "bundleIdentifier": "io.github.danielou1208.stardive",
        "developerName": "lng810",
        "iconURL": "https://github.com/lng810.png",
        "tintColor": "5856D6",
        "subtitle": "Voice-driven iPhone agent (Direct Gemini fork).",
        "description": "Custom Stardive fork with direct Google AI Studio Gemini API key support (no OpenRouter fee), low-latency thinking, and wait-until-finished speech.",
        "minOSVersion": "26.2",
    },
    {
        "repo": "lng810/verbatim-ios",
        "asset": "Verbatim.ipa",
        "name": "Verbatim",
        "bundleIdentifier": "app.tryverbatim.mobile",
        "developerName": "Verbatim",
        "iconURL": "https://raw.githubusercontent.com/lng810/verbatim-ios/main/src-tauri/icons/128x128@2x.png",
        "tintColor": "18181B",
        "subtitle": "Voice dictation with web-verified spellings.",
        "description": "Verbatim iOS test build (unsigned IPA) built automatically via GitHub Actions.",
        "minOSVersion": "15.0",
    },
]


def read_ipa_metadata(ipa_path: Path) -> dict:
    with zipfile.ZipFile(ipa_path, "r") as zf:
        plist_names = [
            n for n in zf.namelist()
            if re.match(r"^Payload/[^/]+\.app/Info\.plist$", n)
        ]
        if not plist_names:
            raise RuntimeError(f"No Info.plist found inside {ipa_path}")
        with zf.open(plist_names[0]) as f:
            plist = plistlib.load(f)

    return {
        "bundleIdentifier": plist.get("CFBundleIdentifier", ""),
        "version": plist.get("CFBundleShortVersionString") or plist.get("CFBundleVersion", "1.0"),
        "minOSVersion": plist.get("MinimumOSVersion", "15.0"),
        "size": ipa_path.stat().st_size,
    }


def upload_release(tag: str, ipa_path: Path) -> str:
    check = subprocess.run(["gh", "release", "view", tag], capture_output=True)
    if check.returncode != 0:
        subprocess.run(
            ["gh", "release", "create", tag, "--title", tag, "--notes", f"Auto-synced {ipa_path.name}"],
            check=True,
        )
    subprocess.run(
        ["gh", "release", "upload", tag, str(ipa_path), "--clobber"],
        check=True,
    )
    return f"https://github.com/{REPO}/releases/download/{tag}/{ipa_path.name}"


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def fetch_json(url: str) -> dict:
    headers = {"User-Agent": "FeatherSourceMerger/1.0"}
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
        gh_token = os.environ.get("GH_TOKEN", "").strip()
        if gh_token:
            headers["Authorization"] = f"Bearer {gh_token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))

def send_ntfy(title: str, body: str) -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{topic}",
            data=body.encode("utf-8"),
            method="POST",
            headers={
                "Title": title,
                "Tags": "package,iphone",
                "Click": SOURCE_URL,
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"Sent ntfy alert ({resp.status})", flush=True)
    except Exception as exc:
        print(f"Failed to send ntfy alert: {exc}", flush=True)


def normalize_app(app: dict) -> dict:
    """Ensure both AltStore v1 top-level fields and v2 versions[] exist for Feather."""
    app = dict(app)
    versions = app.get("versions") or []
    latest = versions[0] if versions else None

    if latest:
        if not app.get("version") and latest.get("version"):
            app["version"] = latest["version"]
        if not app.get("versionDate") and latest.get("date"):
            app["versionDate"] = str(latest["date"])[:10]
        if not app.get("versionDescription") and latest.get("localizedDescription"):
            app["versionDescription"] = latest["localizedDescription"]
        if not app.get("downloadURL") and latest.get("downloadURL"):
            app["downloadURL"] = latest["downloadURL"]
        if not app.get("size") and latest.get("size"):
            app["size"] = latest["size"]
    elif app.get("downloadURL"):
        app["versions"] = [
            {
                "version": app.get("version", "1.0"),
                "date": app.get("versionDate", datetime.now(timezone.utc).strftime("%Y-%m-%d")),
                "localizedDescription": app.get("versionDescription", app.get("localizedDescription", "")),
                "downloadURL": app["downloadURL"],
                "size": app.get("size", 0),
            }
        ]

    if not app.get("subtitle"):
        app["subtitle"] = app.get("localizedDescription", app.get("name", ""))
    if not app.get("localizedDescription"):
        app["localizedDescription"] = app.get("subtitle", "")
    if app.get("tintColor"):
        app["tintColor"] = str(app["tintColor"]).lstrip("#")
    else:
        app["tintColor"] = "007AFF"
    return app


def merge_external_apps(existing_apps: list[dict]) -> tuple[list[dict], bool]:
    existing_by_key = {
        (a.get("bundleIdentifier"), a.get("name")): a for a in existing_apps
    }
    cache = {}
    merged = []
    changed = False

    for spec in EXTERNAL_APPS:
        url = spec["url"]
        bid = spec["bundleIdentifier"]
        target_name = spec["name"]
        display_name = spec.get("displayName", target_name)
        try:
            if url not in cache:
                print(f"Fetching {url} ...", flush=True)
                cache[url] = fetch_json(url)
            upstream_apps = cache[url].get("apps", [])
            match = next(
                (
                    a for a in upstream_apps
                    if a.get("bundleIdentifier") == bid
                    and a.get("name") == target_name
                ),
                None,
            )
            if not match:
                raise RuntimeError(f"App '{target_name}' ({bid}) not found in {url}")
            norm = normalize_app(match)
            if spec.get("displayName"):
                norm["name"] = spec["displayName"]
            if spec.get("iconURL"):
                norm["iconURL"] = spec["iconURL"]
            merged.append(norm)
            if existing_by_key.get((bid, display_name)) != norm:
                changed = True
            print(f"  + {display_name} v{norm.get('version', '?')}", flush=True)
        except Exception as exc:
            print(f"  ! Failed to sync {display_name} from {url}: {exc}", flush=True)
            prev = existing_by_key.get((bid, display_name))
            if prev:
                merged.append(prev)
                print(f"    (kept previous cached entry for {display_name})", flush=True)

    return merged, changed


def merge_github_release_apps(existing_apps: list[dict]) -> tuple[list[dict], bool]:
    existing_by_key = {
        (a.get("bundleIdentifier"), a.get("name")): a for a in existing_apps
    }
    cache = {}
    merged = []
    changed = False

    for spec in GITHUB_RELEASE_APPS:
        repo = spec["repo"]
        asset_name = spec.get("asset")
        asset_regex = spec.get("asset_regex")
        name = spec["name"]
        bid = spec["bundleIdentifier"]
        try:
            if repo not in cache:
                url = f"https://api.github.com/repos/{repo}/releases?per_page=5"
                print(f"Fetching GitHub releases for {repo} ...", flush=True)
                cache[repo] = fetch_json(url)
            releases = cache[repo]
            if not releases:
                raise RuntimeError(f"No releases found for {repo}")
            latest = releases[0]
            if asset_regex:
                pat = re.compile(asset_regex)
                asset = None
                ver_match = None
                for a in latest.get("assets", []):
                    m = pat.match(a.get("name", ""))
                    if m:
                        asset = a
                        ver_match = m
                        break
                if not asset:
                    raise RuntimeError(f"No asset matched '{asset_regex}' in {latest.get('tag_name')}")
                version = ver_match.group(1) if ver_match.lastindex else str(latest.get("tag_name", "0.0.0")).lstrip("v")
            else:
                asset = next((a for a in latest.get("assets", []) if a.get("name") == asset_name), None)
                if not asset:
                    raise RuntimeError(f"Asset '{asset_name}' not found in {latest.get('tag_name')}")
                version = str(latest.get("tag_name", "0.0.0")).lstrip("v")
            date = str(latest.get("published_at", datetime.now(timezone.utc).isoformat()))[:10]
            download_url = asset["browser_download_url"]
            size = int(asset.get("size", 0))
            notes = f"From {repo} release {latest.get('tag_name')}."

            entry = {
                "name": name,
                "bundleIdentifier": bid,
                "developerName": spec["developerName"],
                "downloadURL": download_url,
                "iconURL": spec["iconURL"],
                "localizedDescription": spec["description"],
                "minOSVersion": spec["minOSVersion"],
                "size": size,
                "subtitle": spec["subtitle"],
                "tintColor": spec["tintColor"],
                "version": version,
                "versionDate": date,
                "versionDescription": notes,
                "versions": [
                    {
                        "version": version,
                        "date": date,
                        "localizedDescription": notes,
                        "downloadURL": download_url,
                        "size": size,
                    }
                ],
            }
            merged.append(entry)
            if existing_by_key.get((bid, name)) != entry:
                changed = True
            print(f"  + {name} v{version}", flush=True)
        except Exception as exc:
            print(f"  ! Failed to sync {name} from {repo}: {exc}", flush=True)
            prev = existing_by_key.get((bid, name))
            if prev:
                merged.append(prev)
                print(f"    (kept previous cached entry for {name})", flush=True)

    return merged, changed


async def main():
    api_id = int(os.environ["TG_API_ID"])
    api_hash = os.environ["TG_API_HASH"]
    session = os.environ["TG_SESSION"]

    state = load_json(STATE_FILE, {})
    source = load_json(OUT_JSON, {
        "name": "LNG810's Source",
        "identifier": "com.lng810.feather-source",
        "subtitle": "All-in-one auto-updated source",
        "description": "InfiniTok (Telegram) + Twitter (NeoFreeBird), Rocket for Instagram, EeveeSpotifyReincarnated, Stremio, YTKACE, and YTMACE.",
        "iconURL": f"https://raw.githubusercontent.com/{REPO}/refs/heads/main/source-icon.png?v=2",
        "sourceURL": SOURCE_URL,
        "apps": [],
        "userInfo": {},
    })

    # Update header metadata cleanly
    source["name"] = "LNG810's Source"
    source["identifier"] = "com.lng810.feather-source"
    source["subtitle"] = "All-in-one auto-updated source"
    source["description"] = "InfiniTok (Telegram) + Twitter (NeoFreeBird), Rocket for Instagram, EeveeSpotifyReincarnated, Stremio, YTKACE, and YTMACE."
    source["sourceURL"] = SOURCE_URL
    source["iconURL"] = f"https://raw.githubusercontent.com/{REPO}/refs/heads/main/source-icon.png?v=2"
    source.setdefault("userInfo", {})

    existing_apps = source.get("apps", [])
    tg_apps_by_name = {}
    for a in existing_apps:
        if a.get("name") in ("InfiniTok", "TikTok (InfiniTok)"):
            a = dict(a)
            a["name"] = "TikTok (InfiniTok)"
            a["iconURL"] = TIKTOK_ICON
            tg_apps_by_name["TikTok (InfiniTok)"] = a
    changed = False

    # 1. Sync Telegram targets
    async with TelegramClient(StringSession(session), api_id, api_hash) as client:
        entity = await client.get_entity(CHANNEL)
        messages = await client.get_messages(entity, limit=60)

        for target in TARGETS:
            pattern = re.compile(target["match"], re.IGNORECASE)
            found = next(
                (
                    msg for msg in messages
                    if msg.document and msg.file and msg.file.name and pattern.search(msg.file.name)
                ),
                None,
            )
            if not found:
                print(f"No message matched {target['name']}", flush=True)
                continue

            if state.get(target["key"]) == found.id:
                print(f"{target['name']} is up to date (msg {found.id})", flush=True)
                continue

            safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", found.file.name)
            ipa_path = Path(safe_name)
            print(f"Downloading {found.file.name} (msg {found.id}, {found.file.size // (1024*1024)} MB)...", flush=True)
            last_pct = -10

            def progress(current, total):
                nonlocal last_pct
                if not total:
                    return ""
                pct = int(current * 100 / total)
                if pct >= last_pct + 10 or pct == 100:
                    last_pct = pct
                    print(f"  {pct}% ({current // (1024*1024)}/{total // (1024*1024)} MB)", flush=True)
                return ""

            if fast_download is not None:
                print("  Using parallel downloader (FastTelethonhelper)...", flush=True)
                downloaded = await fast_download(
                    client=client,
                    msg=found,
                    download_folder="./",
                    progress_bar_function=progress,
                )
                Path(downloaded).rename(ipa_path)
            else:
                await client.download_media(found, file=ipa_path, progress_callback=progress)

            meta = read_ipa_metadata(ipa_path)
            tag = f"{target['key']}-v{meta['version']}-{found.id}"
            download_url = upload_release(tag, ipa_path)

            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            tg_apps_by_name[target["name"]] = {
                "name": target["name"],
                "bundleIdentifier": meta["bundleIdentifier"],
                "developerName": target["developer"],
                "downloadURL": download_url,
                "iconURL": target["iconURL"],
                "localizedDescription": target["description"],
                "size": meta["size"],
                "subtitle": target["description"],
                "tintColor": target["tintColor"],
                "version": meta["version"],
                "versionDate": today,
                "versionDescription": f"Synced from Telegram ({found.file.name}).",
                "versions": [
                    {
                        "version": meta["version"],
                        "date": today,
                        "localizedDescription": f"Synced from Telegram ({found.file.name}).",
                        "downloadURL": download_url,
                        "size": meta["size"],
                    }
                ],
            }

            state[target["key"]] = found.id
            changed = True
            ipa_path.unlink(missing_ok=True)

    # 2. Merge external AltSource apps
    external_merged, ext_changed = merge_external_apps(existing_apps)
    gh_merged, gh_changed = merge_github_release_apps(existing_apps)
    new_apps = [tg_apps_by_name[t["name"]] for t in TARGETS if t["name"] in tg_apps_by_name] + external_merged + gh_merged

    old_versions = {a.get("name"): a.get("version") for a in existing_apps}
    updates = []
    for app in new_apps:
        name = app.get("name")
        new_ver = app.get("version")
        old_ver = old_versions.get(name)
        if new_ver and new_ver != old_ver:
            short_name = re.sub(r"\s*\([^)]*\)", "", name).strip()
            if old_ver:
                updates.append(f"{short_name}: {old_ver} → {new_ver}")
            else:
                updates.append(f"{short_name}: {new_ver} (added)")

    if changed or ext_changed or gh_changed or new_apps != existing_apps:
        source["apps"] = new_apps
        OUT_JSON.write_text(json.dumps(source, indent=2), encoding="utf-8")
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"Updated apps.json with {len(new_apps)} apps.", flush=True)
        if updates:
            title = "1 app update" if len(updates) == 1 else f"{len(updates)} app updates"
            send_ntfy(title, "\n".join(updates))
    else:
        print("Everything is already up to date.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
