import asyncio
import json
import os
import plistlib
import re
import subprocess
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

TARGETS = [
    {
        "key": "infinitok",
        "name": "InfiniTok",
        "match": r"infinitok.*\.ipa$",
        "developer": "SideloadLabs",
        "iconURL": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6f/68/66/6f686648-0461-6a4b-03dc-aefd10ff85e1/TikTok_AppIcon26-0-0-1x_U007epad-0-1-0-85-220.png/512x512bb.jpg",
        "description": "Modified TikTok client from SideloadLabs.",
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


async def main():
    api_id = int(os.environ["TG_API_ID"])
    api_hash = os.environ["TG_API_HASH"]
    session = os.environ["TG_SESSION"]

    state = load_json(STATE_FILE, {})
    source = load_json(OUT_JSON, {
        "name": "My InfiniTok Source",
        "identifier": "com.lng810.feather-source",
        "subtitle": "Auto-updated for Feather",
        "description": "Automatically synced from Telegram.",
        "iconURL": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/6f/68/66/6f686648-0461-6a4b-03dc-aefd10ff85e1/TikTok_AppIcon26-0-0-1x_U007epad-0-1-0-85-220.png/512x512bb.jpg",
        "sourceURL": "https://raw.githubusercontent.com/lng810/feather-source/refs/heads/main/apps.json",
        "apps": [],
        "userInfo": {},
    })

    apps_by_id = {app["bundleIdentifier"]: app for app in source.get("apps", [])}
    changed = False

    async with TelegramClient(StringSession(session), api_id, api_hash) as client:
        entity = await client.get_entity(CHANNEL)
        messages = await client.get_messages(entity, limit=60)

        for target in TARGETS:
            pattern = re.compile(target["match"], re.IGNORECASE)
            found = None
            for msg in messages:
                if not msg.document or not msg.file or not msg.file.name:
                    continue
                if pattern.search(msg.file.name):
                    found = msg
                    break

            if not found:
                continue

            if state.get(target["key"]) == found.id:
                continue

            safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", found.file.name)
            ipa_path = Path(safe_name)
            print(f"Downloading {found.file.name} (msg {found.id}, {found.file.size // (1024*1024)} MB)...", flush=True)
            last_pct = -10
            def progress(current, total):
                nonlocal last_pct
                if not total:
                    return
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
            app_entry = {
                "name": target["name"],
                "bundleIdentifier": meta["bundleIdentifier"],
                "developerName": target["developer"],
                "downloadURL": download_url,
                "iconURL": target["iconURL"],
                "localizedDescription": target["description"],
                "size": meta["size"],
                "subtitle": target["description"],
                "tintColor": "FE2C55",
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
            apps_by_id[meta["bundleIdentifier"]] = app_entry

            state[target["key"]] = found.id
            changed = True
            ipa_path.unlink(missing_ok=True)

    if changed:
        source["apps"] = list(apps_by_id.values())
        OUT_JSON.write_text(json.dumps(source, indent=2), encoding="utf-8")
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print("Updated apps.json and state.json")
    else:
        print("No new IPA found.")


if __name__ == "__main__":
    asyncio.run(main())
