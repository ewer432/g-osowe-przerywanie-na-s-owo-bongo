"""Pobiera film z YouTube programem yt-dlp do folderu yt-opera."""
import argparse
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PENDING = "pending"
FAILED = "failed"
DONE = "downloaded"
NS = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def video_id(url):
    """Zwraca ID filmu albo None, jeśli to nie jest link do filmu na YouTube."""
    parts = urlparse(url.strip())
    if parts.scheme not in ("http", "https"):
        return None
    host = re.sub(r"^(www|m|music)\.", "", (parts.hostname or "").lower())
    path = [p for p in parts.path.split("/") if p]
    found = ""
    if host == "youtu.be" and path:
        found = path[0]
    elif host == "youtube.com" and path == ["watch"]:
        found = parse_qs(parts.query).get("v", [""])[0]
    elif host == "youtube.com" and len(path) > 1 and path[0] in ("shorts", "live", "embed"):
        found = path[1]
    return found if re.fullmatch(r"[\w-]{11}", found, re.ASCII) else None


def latest_video_id(channel_id):
    if not re.fullmatch(r"UC[\w-]{22}", channel_id, re.ASCII):
        raise SystemExit("ID kanału powinno zaczynać się od UC i mieć 24 znaki.")
    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        with urllib.request.urlopen(feed_url, timeout=15) as resp:
            root = ET.fromstring(resp.read())
    except (urllib.error.URLError, TimeoutError, ET.ParseError) as err:
        raise SystemExit(f"Nie udało się odczytać RSS kanału: {err}")
    found = root.findtext("atom:entry/yt:videoId", namespaces=NS)
    if not found:
        raise SystemExit("Nie znaleziono filmów w RSS kanału.")
    return found


def load_queue(path):
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise SystemExit(f"Plik {path} jest uszkodzony ({err}). Popraw go lub zmień mu nazwę.")


def save_queue(path, queue):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def find_entry(queue, vid):
    return next((e for e in queue if video_id(e.get("url", "")) == vid), None)


def download(url, out_dir, height, force):
    """Pobiera film i zwraca ścieżkę gotowego pliku .mp4 albo None."""
    # Najpierw rozdzielczość, potem H.264 + AAC, które otwiera QuickTime
    cmd = ["yt-dlp", "--ignore-config", "--no-playlist", "--progress", "--newline",
           "-f", "bv*+ba/b", "-S", f"res:{height},vcodec:h264,acodec:aac",
           "--merge-output-format", "mp4", "--remux-video", "mp4"]
    if force:
        cmd.append("--force-overwrites")
    cmd += ["-o", str(out_dir).replace("%", "%%") + "/%(title).120B [%(id)s].%(ext)s",
            "--print-to-file", "after_move:filepath", str(out_dir / ".last-file").replace("%", "%%"), "--", url]
    marker = out_dir / ".last-file"
    marker.unlink(missing_ok=True)
    try:
        code = subprocess.run(cmd).returncode
        path = Path(marker.read_text(encoding="utf-8").strip()) if marker.exists() else None
    finally:
        marker.unlink(missing_ok=True)
    return path if code == 0 and path and path.is_file() and path.stat().st_size else None


def resolution(path):
    """Zwraca (szerokość, wysokość) filmu albo None."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
                         capture_output=True, text=True).stdout
    found = re.match(r"(\d+)x(\d+)", out)
    return (int(found[1]), int(found[2])) if found else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="Link do filmu na YouTube")
    source.add_argument("--channel-id", help="ID kanału YouTube (UC...)")
    parser.add_argument("--out", default="~/Desktop/yt-opera", help="Folder docelowy")
    parser.add_argument("--height", type=int, default=1080, help="Najwyższa rozdzielczość (domyślnie 1080)")
    parser.add_argument("--force", action="store_true", help="Pobierz ponownie pobrany film")
    args = parser.parse_args()

    missing = [p for p in ("yt-dlp", "ffmpeg", "ffprobe") if not shutil.which(p)]
    if missing:
        raise SystemExit(f"Brakuje: {', '.join(missing)}. Na Macu: brew install yt-dlp ffmpeg deno")
    vid = video_id(args.url) if args.url else latest_video_id(args.channel_id)
    if not vid:
        raise SystemExit("To nie jest link do filmu na YouTube.")
    url = f"https://www.youtube.com/watch?v={vid}"

    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    queue_file = out_dir / "queue.json"
    queue = load_queue(queue_file)
    entry = find_entry(queue, vid)
    if entry and entry.get("status") == DONE and not args.force:
        saved = out_dir / entry.get("file", "")
        if saved.is_file():
            print(f"Ten film jest już pobrany: {saved}. Użyj --force, aby pobrać ponownie.")
            return
    if not entry:
        entry = {"url": url, "added_at": datetime.now(timezone.utc).isoformat()}
        queue.append(entry)
    entry["status"] = PENDING
    save_queue(queue_file, queue)

    print(f"Link: {url}\nFolder: {out_dir}", flush=True)
    target = download(url, out_dir, args.height, args.force)
    if not target:
        entry["status"] = FAILED
        save_queue(queue_file, queue)
        raise SystemExit("Nie udało się pobrać filmu. Powód jest w komunikacie yt-dlp powyżej.")
    entry.update(status=DONE, file=target.name, downloaded_at=datetime.now(timezone.utc).isoformat())
    save_queue(queue_file, queue)
    print(f"Pobrano: {target}")
    size = resolution(target)
    if size:
        print(f"Jakość: {size[0]}x{size[1]}" + ("" if min(size) >= 720 else " (poniżej HD)"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("\nZatrzymano.")
