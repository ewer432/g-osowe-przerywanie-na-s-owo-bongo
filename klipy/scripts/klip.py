"""Transkrybuje długie nagranie i tnie z niego pionowe klipy 1080x1920 z napisami.

  klip.py transcribe film.mp4 --lang pl     -> film.transcript.json i film.transcript.txt
  klip.py cut plan.json                     -> gotowe klipy .mp4
"""
import argparse
import json
import re
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

W, H, FPS = 1080, 1920, 30
SILENCE_DB, SILENCE_MIN, PAD = -35, 0.55, 0.12
HOOK_SECONDS = 3.0
FACE_MODEL = Path(__file__).resolve().parent.parent / "models" / "face_detection_yunet_2023mar.onnx"


def run(cmd):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{cmd[0]} zakończył się błędem:\n{done.stderr[-1500:]}")
    return done.stderr + done.stdout


def probe(video):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", video])
    data = json.loads(out)
    stream = data["streams"][0]
    w, h = stream["width"], stream["height"]
    if any(abs(int(s.get("rotation", 0))) in (90, 270) for s in stream.get("side_data_list", [])):
        w, h = h, w
    return w, h, float(data["format"]["duration"])


def clock(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02}:{t % 60:04.1f}"


# ---------- transkrypcja ----------

def transcribe(args):
    try:
        import numpy
        from faster_whisper import WhisperModel
    except ImportError:
        raise SystemExit("Brak faster-whisper. Zainstaluj: pip install faster-whisper opencv-python-headless")
    video = Path(args.video)
    if not video.is_file():
        raise SystemExit(f"Nie ma pliku {video}.")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "a.raw"
        run(["ffmpeg", "-loglevel", "error", "-i", video, "-vn", "-ac", 1, "-ar", 16000, "-f", "s16le", raw])
        audio = numpy.fromfile(raw, dtype=numpy.int16).astype(numpy.float32) / 32768
    model = WhisperModel(args.model, compute_type="int8")
    found, info = model.transcribe(audio, language=args.lang, word_timestamps=True, vad_filter=True)
    segments = []
    for s in found:
        words = [{"s": round(w.start, 2), "e": round(w.end, 2), "w": w.word.strip()} for w in s.words or []]
        segments.append({"s": round(s.start, 2), "e": round(s.end, 2), "text": s.text.strip(), "words": words})
        print(f"{s.end / info.duration:4.0%} {s.text.strip()[:70]}", flush=True)
    base = video.with_suffix("")
    Path(f"{base}.transcript.json").write_text(
        json.dumps({"video": str(video.resolve()), "language": info.language, "segments": segments},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    Path(f"{base}.transcript.txt").write_text(
        "\n".join(f"[{s['s']:.1f}-{s['e']:.1f} | {clock(s['s'])}] {s['text']}" for s in segments), encoding="utf-8")
    print(f"Transkrypcja: {base}.transcript.txt")


# ---------- cięcie ----------

def speech_parts(video, start, end):
    """Dzieli zakres na części bez długiej ciszy. Śmiech i reakcje zostają, bo nie są ciszą."""
    log = run(["ffmpeg", "-hide_banner", "-ss", start, "-t", end - start, "-i", video, "-vn", "-af",
               f"silencedetect=noise={SILENCE_DB}dB:d={SILENCE_MIN}", "-f", "null", "-"])
    marks = re.findall(r"silence_(start|end): (-?[\d.]+)", log)
    parts, pos = [], start
    for kind, value in marks:
        t = start + max(0.0, float(value))
        if kind == "start":
            if t + PAD > pos:
                parts.append((pos, min(t + PAD, end)))
            pos = end
        else:
            pos = max(start, t - PAD)
    if pos < end:
        parts.append((pos, end))
    return [(a, b) for a, b in parts if b - a > 0.15] or [(start, end)]


def split_on_cuts(video, parts, start, end):
    """Dokłada podział tam, gdzie zmienia się ujęcie, żeby każde miało własny kadr."""
    log = run(["ffmpeg", "-hide_banner", "-ss", start, "-t", end - start, "-i", video, "-an", "-vf",
               "scale=320:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"])
    cuts = [start + float(t) for t in re.findall(r"pts_time:([\d.]+)", log)]
    out = []
    for a, b in parts:
        for c in cuts:
            if a + 0.3 < c < b - 0.3:
                out.append((a, c))
                a = c
        out.append((a, b))
    return out


def face_centers(video, a, b, detector, cv2):
    """Zwraca poziome środki twarzy (0-1) z kilku klatek ujęcia."""
    cap, xs = cv2.VideoCapture(str(video)), []
    count = max(3, min(8, int((b - a) * 2)))
    for i in range(count):
        cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * (a + (b - a) * (i + 0.5) / count))
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (640, round(640 * frame.shape[0] / frame.shape[1])))
        detector.setInputSize((small.shape[1], small.shape[0]))
        faces = detector.detect(small)[1]
        faces = [] if faces is None else [f for f in faces if f[2] >= 28]
        big = max((f[2] for f in faces), default=0)
        xs.append([float(f[0] + f[2] / 2) / 640 for f in faces if f[2] > big * 0.5])
    cap.release()
    return xs


def framing(video, parts, clip, width, height):
    """Dla każdej części zwraca środek kadru 0-1 albo None (cały obraz na rozmytym tle)."""
    layout = clip.get("layout", "auto")
    if layout == "blur":
        return [None] * len(parts)
    if "focus" in clip:
        return [float(clip["focus"])] * len(parts)
    if width / height <= W / H + 0.02:
        return [0.5] * len(parts)
    try:
        import cv2
        detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (640, 360), 0.6)
    except ImportError:
        print("  Brak OpenCV: pokazuję cały obraz na rozmytym tle.")
        return [None] * len(parts)
    window, out = (height * W / H) / width, []
    for a, b in parts:
        seen = face_centers(video, a, b, detector, cv2)
        hits = [x for x in seen if x]
        if len(hits) * 2 < max(1, len(seen)):
            out.append(0.5 if layout == "crop" else None)
            continue
        flat = [x for h in hits for x in h]
        center = statistics.median(flat)
        wide = sum(abs(x - center) > window / 2 for x in flat) > len(flat) * 0.3
        out.append(None if wide and layout != "crop" else center)
    return out


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02}:{t % 60:05.2f}"


def clean(text):
    return re.sub(r"[{}\\\n\r]", " ", text).strip()


def wrap(text, width=23):
    lines = [""]
    for word in clean(text).split():
        if lines[-1] and len(lines[-1]) + len(word) + 1 > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return r"\N".join(lines)


def translated(lines):
    """Rozkłada przetłumaczone zdania na słowa z czasem proporcjonalnym do długości."""
    words = []
    for line in lines:
        tokens = clean(line["text"]).split()
        total, t = sum(len(x) + 1 for x in tokens), float(line["s"])
        step = (float(line["e"]) - t) / max(1, total)
        for x in tokens:
            words.append({"s": t, "e": t + step * (len(x) + 1), "w": x})
            t = words[-1]["e"]
    return words


def captions(words, parts, hook, font):
    """Napisy po 1-3 słowa z podświetlonym słowem mówionym i haczyk u góry."""
    timed, offset = [], 0.0
    for a, b in parts:
        for w in words:
            mid = (w["s"] + w["e"]) / 2
            if a <= mid < b:
                timed.append([offset + max(w["s"], a) - a, offset + min(w["e"], b) - a, clean(w["w"])])
        offset += b - a
    timed = [t for t in timed if t[2]]
    groups, group = [], []
    for w in timed:
        full = group and (len(group) == 3 or len(" ".join(g[2] for g in group)) + len(w[2]) > 18
                          or w[0] - group[-1][1] > 0.6 or group[-1][2][-1] in ".?!")
        if full:
            groups.append(group)
            group = []
        group.append(w)
    if group:
        groups.append(group)
    lines = []
    for i, g in enumerate(groups):
        limit = groups[i + 1][0][0] if i + 1 < len(groups) else offset
        for k, w in enumerate(g):
            stop = g[k + 1][0] if k + 1 < len(g) else min(limit, w[1] + 0.4)
            text = " ".join((r"{\c&H00E5FF&}" + x[2].upper() + r"{\c&HFFFFFF&}") if j == k else x[2].upper()
                            for j, x in enumerate(g))
            if stop > w[0]:
                lines.append(f"Dialogue: 0,{ass_time(w[0])},{ass_time(stop)},Cap,,0,0,0,,{text}")
    if hook:
        lines.append(f"Dialogue: 1,0:00:00.00,{ass_time(min(HOOK_SECONDS, offset))},Hook,,0,0,0,,{wrap(hook)}")
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},84,&H00FFFFFF,&H00000000,&H00000000,-1,1,7,2,2,90,150,560,1
Style: Hook,{font},72,&H00111111,&H00FFFFFF,&H00FFFFFF,-1,3,18,0,8,90,150,200,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lines) + "\n"


def render(video, parts, frames, ass, out, width, height):
    base, graph, labels = max(0.0, parts[0][0] - 2), [], ""
    n = len(parts)
    graph.append(f"[0:v]fps={FPS},split={n}" + "".join(f"[s{i}]" for i in range(n)))
    graph.append(f"[0:a]aresample=48000,asplit={n}" + "".join(f"[t{i}]" for i in range(n)))
    for i, ((a, b), x) in enumerate(zip(parts, frames)):
        trim = f"trim={a - base:.3f}:{b - base:.3f},setpts=PTS-STARTPTS"
        if x is None:
            graph.append(f"[s{i}]{trim},split[g{i}][f{i}]")
            graph.append(f"[g{i}]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=12,"
                         f"eq=brightness=-0.12,scale={W}:{H},setsar=1[h{i}]")
            graph.append(f"[f{i}]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:"
                         f"flags=lanczos,setsar=1[k{i}]")
            graph.append(f"[h{i}][k{i}]overlay=(W-w)/2:(H-h)/2[v{i}]")
        else:
            graph.append(f"[s{i}]{trim},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                         f"crop={W}:{H}:'min(max(iw*{x:.4f}-{W / 2},0),iw-{W})':(ih-{H})/2,setsar=1[v{i}]")
        fade = max(0.0, b - a - 0.01)
        graph.append(f"[t{i}]atrim={a - base:.3f}:{b - base:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.01,afade=t=out:st={fade:.3f}:d=0.01[a{i}]")
        labels += f"[v{i}][a{i}]"
    graph.append(f"{labels}concat=n={n}:v=1:a=1[vc][ac]")
    graph.append(f"[vc]ass={ass.name},format=yuv420p[v]")
    graph.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    done = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{base:.3f}", "-t", f"{parts[-1][1] - base + 1:.3f}",
         "-i", str(video), "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out)], cwd=ass.parent, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"ffmpeg zakończył się błędem:\n{done.stderr[-1500:]}")


def cut(args):
    plan_file = Path(args.plan).resolve()
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    data = json.loads((plan_file.parent / plan["transcript"]).read_text(encoding="utf-8"))
    video = Path(data["video"])
    words = [w for s in data["segments"] for w in s["words"]]
    width, height, duration = probe(video)
    out_dir = Path(args.out).resolve() if args.out else plan_file.parent / "klipy"
    out_dir.mkdir(parents=True, exist_ok=True)
    for clip in plan["clips"]:
        start, end = float(clip["start"]), float(clip["end"])
        inside = [w for w in words if start - 0.05 <= (w["s"] + w["e"]) / 2 <= end + 0.05]
        if not inside or end <= start:
            raise SystemExit(f"{clip['name']}: w tym zakresie nie ma słów. Sprawdź start i end.")
        start, end = max(0.0, inside[0]["s"] - 0.1), min(duration, inside[-1]["e"] + 0.35)
        later = [w["s"] for w in words if w["s"] >= inside[-1]["e"]]
        if later:
            end = max(inside[-1]["e"], min(end, later[0] - 0.02))
        parts = split_on_cuts(video, speech_parts(video, start, end), start, end)
        frames = framing(video, parts, clip, width, height)
        name = re.sub(r"[^\w-]+", "-", clip["name"]).strip("-")
        out = out_dir / f"{name}.mp4"
        shown = translated(clip["subtitles"]) if clip.get("subtitles") else inside
        fixes = {k.lower(): v for k, v in clip.get("replace", {}).items()}
        shown = [{**w, "w": re.sub(r"[\w-]+", lambda m: fixes.get(m[0].lower(), m[0]), w["w"])} for w in shown]
        with tempfile.TemporaryDirectory() as tmp:
            ass = Path(tmp) / "c.ass"
            ass.write_text(captions(shown, parts, clip.get("hook", ""), args.font), encoding="utf-8")
            render(video, parts, frames, ass, out, width, height)
        length = probe(out)[2]
        faces = sum(x is not None for x in frames)
        print(f"{out}\n  {length:.1f} s (wycięto {end - start - length:.1f} s ciszy), kadr na osobę: {faces}/{len(frames)} ujęć",
              flush=True)


def main():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise SystemExit(f"Brak programu {tool}. Na Macu: brew install ffmpeg")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("transcribe")
    t.add_argument("video")
    t.add_argument("--lang", help="np. pl, en; domyślnie wykrywa sam")
    t.add_argument("--model", default="small", help="small, medium, large-v3 (dokładniejszy, wolniejszy)")
    t.set_defaults(go=transcribe)
    c = sub.add_parser("cut")
    c.add_argument("plan")
    c.add_argument("--out", help="folder na klipy")
    c.add_argument("--font", default="Arial", help="czcionka napisów")
    c.set_defaults(go=cut)
    args = parser.parse_args()
    args.go(args)


if __name__ == "__main__":
    main()
