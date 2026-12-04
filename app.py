# -*- coding: utf-8 -*-
"""
مُحسِّن الصوت — تحسين جودة التسجيلات وضبطها على المعايير العالمية:
EBU R128 وBBC وATSC A/85 وOP-59 وARIB، ومنصات البث (Spotify وApple وYouTube…)، والبودكاست، وAudible/ACX.
التنقية، وإزالة الهمهمة والطقطقة والصفير، والضغط، والتسوية بمرورين، والتحقق من المطابقة — عبر FFmpeg المضمّن.
"""
import concurrent.futures as cf
import functools
import hashlib
import json
import math
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid

APP_NAME = "مُحسِّن الصوت"
APP_VERSION = "1.0.0"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
MEDIA_EXT = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff", ".amr", ".mp2",
             ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".3gp", ".mpg", ".mpeg", ".ts")

# ================================================================ المعايير
# I: الجهارة المتكاملة (LUFS)، TP: أقصى ذروة حقيقية (dBTP)، LRA: مدى الجهارة الأقصى المسموح به عند التسوية
# المصادر: EBU R128 v5، ATSC A/85، Free TV OP-59، ARIB TR-B32، مواصفات Netflix وACX، وتوصيات المنصات المنشورة.
PRESETS = [
    {"id": "ebu", "group": "البث الإذاعي والتلفزيوني", "name": "EBU R128 (أوروبا)", "I": -23, "TP": -1, "LRA": 20, "tol": 1.0, "sr": 48000, "fmt": "wav24",
     "note": "المعيار الأوروبي للإذاعة والتلفزيون: ‎-23 LUFS وذروة لا تتجاوز ‎-1 dBTP."},
    {"id": "bbc", "group": "البث الإذاعي والتلفزيوني", "name": "BBC (إذاعة وتلفزيون)", "I": -23, "TP": -1, "LRA": 20, "tol": 1.0, "sr": 48000, "fmt": "bwf24",
     "note": "تعتمد BBC معيار EBU R128 بتفاوت مسموح ±1 LU: ‎-23 LUFS وذروة ‎-1 dBTP، بملف Broadcast WAV ‏48 كيلوهرتز."},
    {"id": "bbcpod", "group": "البث الإذاعي والتلفزيوني", "name": "BBC Sounds / بودكاست BBC", "I": -18, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 48000, "fmt": "mp3_192",
     "note": "بودكاستات BBC تُضبط على ‎-18 LUFS."},
    {"id": "atsc", "group": "البث الإذاعي والتلفزيوني", "name": "ATSC A/85 (أمريكا)", "I": -24, "TP": -2, "LRA": 20, "tol": 2.0, "sr": 48000, "fmt": "wav24",
     "note": "المعيار الأمريكي (CALM Act): ‎-24 LKFS ±2 وذروة ‎-2 dBTP."},
    {"id": "op59", "group": "البث الإذاعي والتلفزيوني", "name": "OP-59 (أستراليا)", "I": -24, "TP": -2, "LRA": 20, "tol": 1.0, "sr": 48000, "fmt": "wav24",
     "note": "Free TV Australia: ‎-24 LKFS وذروة ‎-2 dBTP."},
    {"id": "arib", "group": "البث الإذاعي والتلفزيوني", "name": "ARIB TR-B32 (اليابان)", "I": -24, "TP": -1, "LRA": 20, "tol": 1.0, "sr": 48000, "fmt": "wav24",
     "note": "المعيار الياباني: ‎-24 LKFS وذروة ‎-1 dBTP."},
    {"id": "radio_mp2", "group": "البث الإذاعي والتلفزيوني", "name": "إذاعة رقمية (MP2 بث)", "I": -23, "TP": -1, "LRA": 20, "tol": 1.0, "sr": 48000, "fmt": "mp2_384",
     "note": "EBU R128 بصيغة MPEG-1 Layer II ‏384 ك.ب/ث المستعملة في أنظمة البث."},
    {"id": "netflix", "group": "البث الإذاعي والتلفزيوني", "name": "Netflix (البرنامج كاملاً)", "I": -24, "TP": -2, "LRA": 20, "tol": 2.0, "sr": 48000, "fmt": "wav24",
     "note": "مواصفة Netflix الأساسية ‎-27 LKFS مقيسة على الحوار فقط، وتحتاج مقياس حوار متخصص. هنا القياس على البرنامج كاملاً ‎-24 LKFS وذروة ‎-2 dBTP، وهو ما تقبله مراجعتها كبديل."},
    {"id": "spotify", "group": "منصات الموسيقى والفيديو", "name": "Spotify", "I": -14, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 44100, "fmt": "wav16",
     "note": "Spotify تسوّي التشغيل عند ‎-14 LUFS وتوصي بذروة لا تتجاوز ‎-1 dBTP."},
    {"id": "youtube", "group": "منصات الموسيقى والفيديو", "name": "YouTube", "I": -14, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 48000, "fmt": "m4a_256",
     "note": "YouTube يخفض الصوت الأعلى من ‎-14 LUFS تقريباً."},
    {"id": "apple", "group": "منصات الموسيقى والفيديو", "name": "Apple Music", "I": -16, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 44100, "fmt": "wav24",
     "note": "Apple Music (Sound Check) يسوّي عند ‎-16 LUFS."},
    {"id": "amazon", "group": "منصات الموسيقى والفيديو", "name": "Amazon Music / Tidal", "I": -14, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 44100, "fmt": "flac16",
     "note": "مستوى التشغيل الملاحظ ‎-14 LUFS تقريباً."},
    {"id": "deezer", "group": "منصات الموسيقى والفيديو", "name": "Deezer", "I": -15, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 44100, "fmt": "flac16",
     "note": "Deezer يسوّي عند ‎-15 LUFS تقريباً."},
    {"id": "applepod", "group": "البودكاست والكتب الصوتية", "name": "Apple Podcasts (ستيريو)", "I": -16, "TP": -1, "LRA": 11, "tol": 1.0, "sr": 44100, "fmt": "mp3_192",
     "note": "التوصية الأشهر للبودكاست: ‎-16 LUFS ±1 وذروة ‎-1 dBTP."},
    {"id": "podmono", "group": "البودكاست والكتب الصوتية", "name": "بودكاست أحادي (Mono)", "I": -19, "TP": -1, "LRA": 11, "tol": 1.0, "sr": 44100, "fmt": "mp3_96m", "mono": True,
     "note": "‎-19 LUFS للملفات الأحادية، تعادل ‎-16 للستيريو في السماع."},
    {"id": "spotpod", "group": "البودكاست والكتب الصوتية", "name": "Spotify للبودكاست", "I": -14, "TP": -1, "LRA": 11, "tol": 1.0, "sr": 44100, "fmt": "mp3_192",
     "note": "توصية Spotify للبودكاست ‎-14 LUFS."},
    {"id": "aes", "group": "البودكاست والكتب الصوتية", "name": "AES للكلام عبر الإنترنت", "I": -18, "TP": -1, "LRA": 15, "tol": 2.0, "sr": 48000, "fmt": "m4a_192",
     "note": "توصية AES TD1004 لبث الكلام: ‎-18 LUFS تقريباً."},
    {"id": "acx", "group": "البودكاست والكتب الصوتية", "name": "Audible / ACX (كتب صوتية)", "mode": "rms", "RMS": -20, "rms_min": -23, "rms_max": -18, "TP": -3.5, "peak_max": -3, "noise_max": -60,
     "sr": 44100, "fmt": "mp3_192", "mono": True,
     "note": "متطلبات ACX: مستوى RMS بين ‎-23 و‎-18 dB، وذروة لا تتجاوز ‎-3 dB، وضوضاء خلفية أقل من ‎-60 dB، وملف MP3 ‏192 ك.ب/ث ثابت ‏44.1 كيلوهرتز."},
    {"id": "custom", "group": "مخصص", "name": "إعدادات مخصصة", "I": -16, "TP": -1, "LRA": 15, "tol": 1.0, "sr": 48000, "fmt": "wav24",
     "note": "اختر الجهارة والذروة والصيغة بنفسك."},
]
FORMATS = {
    "wav24": {"name": "WAV ‏24 بت", "ext": ".wav", "args": ["-c:a", "pcm_s24le"]},
    "wav16": {"name": "WAV ‏16 بت", "ext": ".wav", "args": ["-c:a", "pcm_s16le"], "dither": True},
    "bwf24": {"name": "Broadcast WAV ‏24 بت", "ext": ".wav", "args": ["-c:a", "pcm_s24le", "-write_bext", "1", "-rf64", "auto"], "bwf": True},
    "flac24": {"name": "FLAC ‏24 بت", "ext": ".flac", "args": ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]},
    "flac16": {"name": "FLAC ‏16 بت", "ext": ".flac", "args": ["-c:a", "flac", "-sample_fmt", "s16"], "dither": True},
    "mp3_320": {"name": "MP3 ‏320", "ext": ".mp3", "args": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"]},
    "mp3_192": {"name": "MP3 ‏192 (ثابت)", "ext": ".mp3", "args": ["-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3"]},
    "mp3_128": {"name": "MP3 ‏128", "ext": ".mp3", "args": ["-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3"]},
    "mp3_96m": {"name": "MP3 ‏96 أحادي", "ext": ".mp3", "args": ["-c:a", "libmp3lame", "-b:a", "96k", "-id3v2_version", "3"]},
    "mp2_384": {"name": "MP2 ‏384 (بث)", "ext": ".mp2", "args": ["-c:a", "mp2", "-b:a", "384k"]},
    "m4a_256": {"name": "AAC/M4A ‏256", "ext": ".m4a", "args": ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]},
    "m4a_192": {"name": "AAC/M4A ‏192", "ext": ".m4a", "args": ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]},
    "opus_128": {"name": "Opus ‏128", "ext": ".opus", "args": ["-c:a", "libopus", "-b:a", "128k"]},
    "ogg_q6": {"name": "OGG Vorbis", "ext": ".ogg", "args": ["-c:a", "libvorbis", "-q:a", "6"]},
}
# حزم التحسين الجاهزة
ENHANCE = {
    "speech": {"name": "كلام (درس أو محاضرة)", "hp": 80, "hum": 0, "denoise": .5, "ai": True, "declick": False, "deess": .4, "clarity": .6, "comp": "medium", "gate": .3, "level": False, "silence": 0},
    "podcast": {"name": "بودكاست ومقابلات", "hp": 70, "hum": 0, "denoise": .4, "ai": True, "declick": False, "deess": .4, "clarity": .5, "comp": "radio", "gate": .2, "level": True, "silence": 0},
    "phone": {"name": "مكالمة أو اجتماع عبر الإنترنت", "hp": 120, "hum": 0, "denoise": .7, "ai": True, "declick": True, "deess": .2, "clarity": .8, "comp": "medium", "gate": .4, "level": True, "silence": 0},
    "old": {"name": "تسجيل قديم (كاسيت أو إذاعة)", "hp": 60, "hum": 50, "denoise": .7, "ai": False, "declick": True, "deess": .2, "clarity": .7, "comp": "light", "gate": 0, "level": False, "silence": 0},
    "music": {"name": "موسيقى وأناشيد (خفيف)", "hp": 25, "hum": 0, "denoise": 0, "ai": False, "declick": False, "deess": 0, "clarity": 0, "comp": "none", "gate": 0, "level": False, "silence": 0},
    "none": {"name": "بدون تحسين (ضبط المستوى فقط)", "hp": 0, "hum": 0, "denoise": 0, "ai": False, "declick": False, "deess": 0, "clarity": 0, "comp": "none", "gate": 0, "level": False, "silence": 0},
}


# ================================================================ مساعدات
def resource_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def data_dir():
    d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AudioMaster")
    os.makedirs(d, exist_ok=True)
    return d


def log(msg):
    try:
        with open(os.path.join(data_dir(), "debug.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def tool(name):
    exe = name + (".exe" if sys.platform == "win32" else "")
    p = resource_path("ffmpeg", exe)
    return p if os.path.isfile(p) else shutil.which(name)


def rnn_model():
    d = resource_path("models")
    if os.path.isdir(d):
        for n in ("std.rnnn", "cb.rnnn", "sh.rnnn", "bd.rnnn", "mp.rnnn", "lq.rnnn"):
            if os.path.isfile(os.path.join(d, n)):
                return d, n
    return None, None


def safe(fn):
    @functools.wraps(fn)
    def w(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:
            log(traceback.format_exc())
            return {"__error": str(e) or e.__class__.__name__}
    return w


def run(cmd, timeout=None, cwd=None):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, cwd=cwd)


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def unique_path(p):
    if not os.path.exists(p):
        return p
    b, e = os.path.splitext(p)
    i = 1
    while os.path.exists(f"{b} ({i}){e}"):
        i += 1
    return f"{b} ({i}){e}"


def preset(pid):
    return next((p for p in PRESETS if p["id"] == pid), PRESETS[0])


def probe(path):
    r = run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=60)
    d = json.loads(r.stdout.decode("utf-8", "ignore") or "{}")
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    try:
        dur = float(d.get("format", {}).get("duration") or 0)
    except Exception:
        dur = 0.0
    if a is None:
        return {"dur": dur, "audio": False}
    return {"dur": round(dur, 2), "audio": True, "codec": a.get("codec_name"), "sr": int(a.get("sample_rate") or 0), "ch": int(a.get("channels") or 0),
            "bits": int(a.get("bits_per_raw_sample") or a.get("bits_per_sample") or 0), "br": int(a.get("bit_rate") or d.get("format", {}).get("bit_rate") or 0)}


# ================================================================ القياس
def measure(path, ss=None, t=None, chain=None):
    """الجهارة المتكاملة والذروة الحقيقية ومدى الجهارة (BS.1770 / EBU R128) ومستوى RMS والضوضاء الخلفية."""
    cmd = [tool("ffmpeg"), "-hide_banner", "-nostats", "-nostdin"]
    if ss:
        cmd += ["-ss", f"{ss:.2f}"]
    cmd += ["-i", path]
    if t:
        cmd += ["-t", f"{t:.2f}"]
    af = (chain + "," if chain else "") + "ebur128=peak=true:framelog=quiet,astats=measure_perchannel=none:measure_overall=RMS_level+Peak_level+Noise_floor"
    cmd += ["-map", "0:a:0", "-af", af, "-f", "null", "-"]
    d, _ = rnn_model()
    r = run(cmd, timeout=7200, cwd=d)
    txt = r.stderr.decode("utf-8", "ignore")
    out = {}
    m = re.search(r"Integrated loudness:\s*I:\s*(-?[\d.]+|-inf)\s*LUFS.*?LRA:\s*(-?[\d.]+)\s*LU.*?True peak:\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS", txt, re.S)
    if m:
        out["I"] = float(m.group(1)) if m.group(1) != "-inf" else -70.0
        out["LRA"] = float(m.group(2))
        out["TP"] = float(m.group(3)) if m.group(3) != "-inf" else -99.0
    ov = txt.split("Overall")[-1] if "Overall" in txt else txt
    for key, rx in (("RMS", r"RMS level dB:\s*(-?[\d.]+|-inf)"), ("peak", r"Peak level dB:\s*(-?[\d.]+|-inf)"), ("noise", r"Noise floor dB:\s*(-?[\d.]+|-inf)")):
        mm = re.findall(rx, ov)
        if mm:
            v = mm[-1]
            out[key] = float(v) if v != "-inf" else -99.0
    if "I" not in out:
        log("measure failed: " + " ".join(cmd) + "\n" + txt[-3000:])
        raise RuntimeError("تعذر قياس الصوت: " + "\n".join(txt.strip().splitlines()[-3:]))
    return out


def check(meas, p):
    """هل يطابق القياس المعيار؟ يعيد قائمة بنود (الاسم، القيمة، الحد، ناجح؟)."""
    items = []
    if p.get("mode") == "rms":
        items.append(("مستوى RMS", meas.get("RMS"), f"{p['rms_min']} إلى {p['rms_max']} dB", p["rms_min"] <= meas.get("RMS", -99) <= p["rms_max"]))
        items.append(("الذروة", meas.get("peak"), f"≤ {p['peak_max']} dB", meas.get("peak", 0) <= p["peak_max"]))
        items.append(("الضوضاء الخلفية", meas.get("noise"), f"≤ {p['noise_max']} dB", meas.get("noise", 0) <= p["noise_max"]))
    else:
        items.append(("الجهارة المتكاملة", meas.get("I"), f"{p['I']} ±{p.get('tol', 1)} LUFS", abs(meas.get("I", -99) - p["I"]) <= p.get("tol", 1) + 0.05))
        items.append(("الذروة الحقيقية", meas.get("TP"), f"≤ {p['TP']} dBTP", meas.get("TP", 0) <= p["TP"] + 0.05))
    return [{"name": a, "value": b, "limit": c, "ok": bool(d)} for a, b, c, d in items]


# ================================================================ سلسلة التحسين
def build_chain(e, cwd_model=False):
    f = []
    if e.get("declick"):
        f.append("adeclip")
        f.append("adeclick=w=55:o=75")
    if e.get("hp"):
        f.append(f"highpass=f={int(e['hp'])}:poles=2")
    if e.get("hum"):
        base = int(e["hum"])
        for k in range(1, 5):
            f.append(f"bandreject=f={base * k}:width_type=h:width={2 + k}")
    if e.get("denoise", 0) > 0:
        d, n = rnn_model()
        if e.get("ai") and n:
            mix = min(1.0, 0.4 + float(e["denoise"]) * 0.7)
            f.append(f"arnndn=m={n}:mix={mix:.2f}")
        else:
            nr = 4 + float(e["denoise"]) * 22
            f.append(f"afftdn=nr={nr:.1f}:nf=-42:tn=1")
    if e.get("gate", 0) > 0:
        thr = 10 ** ((-62 + 22 * float(e["gate"])) / 20)
        f.append(f"agate=threshold={thr:.5f}:ratio=2.5:range={10 ** (-14 / 20):.4f}:attack=8:release=220")
    if e.get("clarity", 0) > 0:
        c = float(e["clarity"])
        f.append(f"equalizer=f=250:t=q:w=1.1:g={-2.5 * c:.2f}")
        f.append(f"equalizer=f=3200:t=q:w=1.3:g={3.5 * c:.2f}")
        f.append(f"treble=g={2 * c:.2f}:f=9000")
    if e.get("deess", 0) > 0:
        f.append(f"deesser=i={0.2 + 0.6 * float(e['deess']):.2f}:m=0.5:f=0.5")
    comp = {"light": "acompressor=threshold=-20dB:ratio=2:attack=15:release=200:knee=4",
            "medium": "acompressor=threshold=-22dB:ratio=3:attack=8:release=160:knee=4:makeup=2",
            "radio": "acompressor=threshold=-24dB:ratio=4:attack=5:release=120:knee=3:makeup=3"}.get(e.get("comp", "none"))
    if comp:
        f.append(comp)
    if e.get("level"):
        f.append("dynaudnorm=f=300:g=15:p=0.9:m=6:s=8")
    if e.get("silence", 0) > 0:
        f.append(f"silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.3:stop_periods=-1:stop_duration={float(e['silence']):.1f}:stop_threshold=-48dB:stop_silence=0.6")
    return f


def rms_tail(m, p):
    """مرحلة كتب Audible: رفع المستوى إلى RMS المطلوب، وبوابة ضوضاء تلقائية إذا ارتفعت الخلفية فوق ‎-60 dB، ثم محدِّد الذروة."""
    gain = p["RMS"] - m.get("RMS", -30)
    out = [f"volume={gain:.2f}dB"]
    noise = m.get("noise", -99) + gain
    if noise > p.get("noise_max", -60) - 1.5:
        thr = 10 ** ((noise + 7) / 20)
        rng = 10 ** (max(-40, (p.get("noise_max", -60) - 4) - noise) / 20)
        out.append(f"agate=threshold={thr:.5f}:ratio=8:range={rng:.5f}:attack=5:release=250:detection=rms")
    out.append(f"alimiter=limit={10 ** (p['TP'] / 20):.4f}:attack=3:release=60:level=false")
    return out, gain, noise


def measure_chain(path, chain, log_fn=None):
    """يقيس ناتج سلسلة التحسين. إذا تعطّل FFmpeg مع مرشح التنقية الذكية (arnndn) يعيد المحاولة بالتنقية الطيفية."""
    try:
        return measure(path, chain=",".join(chain) if chain else None), chain
    except Exception as ex:
        if not any(x.startswith("arnndn") for x in chain):
            raise
        log("arnndn failed, falling back to afftdn: " + str(ex))
        chain = [("afftdn=nr=18:nf=-42:tn=1" if x.startswith("arnndn") else x) for x in chain]
        if log_fn:
            log_fn("تعذرت التنقية الذكية مع هذا الملف، استُعملت التنقية الطيفية بدلاً منها")
        return measure(path, chain=",".join(chain) if chain else None), chain


def lufs_tail(gain, tp, sr, dither=False):
    """رفع المستوى ثم محدِّد ذروة يعمل بدقة 192 كيلوهرتز ليضبط الذروة الحقيقية (True Peak) لا ذروة العينات فقط."""
    lim = 10 ** ((tp - 0.3) / 20)
    return [f"volume={gain:.2f}dB", "aresample=192000",
            f"alimiter=limit={max(0.0625, lim):.5f}:attack=1:release=80:level=false",
            f"aresample={sr}" + (":dither_method=triangular_hp" if dither else "")]


def final_filters(path, e, p, fmt, log_fn=None):
    """سلسلة التحسين ثم القياس الأولي. يعيد (السلسلة، قياس ناتج التحسين)."""
    chain = build_chain(e)
    if p.get("mono"):
        chain.append("pan=mono|c0=0.5*c0+0.5*c1" if (probe(path).get("ch") or 1) >= 2 else "anull")
    m, chain = measure_chain(path, chain, log_fn)
    if log_fn:
        if p.get("mode") == "rms":
            log_fn(f"RMS بعد التحسين {m.get('RMS', 0):.1f} dB ← الهدف {p['RMS']} dB")
        else:
            log_fn(f"بعد التحسين: {m['I']:.1f} LUFS، ذروة {m['TP']:.1f} dBTP ← الهدف {p['I']} LUFS")
    return chain, m


def tail_for(m, p, fmt, adj_gain=0.0, adj_tp=0.0):
    """المرحلة الأخيرة: ضبط المستوى والذروة. adj_* تصحيحات من محاولة سابقة."""
    F = FORMATS[fmt]
    sr = p.get("sr", 48000)
    if p.get("mode") == "rms":
        q = dict(p, TP=p["TP"] + adj_tp)
        t, gain, _ = rms_tail(m, q)
        if adj_gain:
            t[0] = f"volume={gain + adj_gain:.2f}dB"
        return t + [f"aresample={sr}" + (":dither_method=triangular_hp" if F.get("dither") else "")]
    gain = p["I"] - m["I"] + adj_gain
    return lufs_tail(gain, p["TP"] + adj_tp, sr, F.get("dither"))


# ================================================================ خادم المعاينة
class MediaServer:
    def __init__(self):
        from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
        self.files = {}
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                key = self.path.split("/")[-1].split("?")[0]
                p = srv.files.get(key)
                if not p or not os.path.isfile(p):
                    self.send_response(404)
                    self.end_headers()
                    return
                size = os.path.getsize(p)
                rng = self.headers.get("Range")
                a, b = 0, size - 1
                if rng and rng.startswith("bytes="):
                    x, _, y = rng[6:].partition("-")
                    a = int(x) if x else 0
                    b = min(int(y) if y else size - 1, size - 1)
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(b - a + 1))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    with open(p, "rb") as f:
                        f.seek(a)
                        left = b - a + 1
                        while left > 0:
                            ch = f.read(min(262144, left))
                            if not ch:
                                break
                            self.wfile.write(ch)
                            left -= len(ch)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self.port = free_port()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, path):
        k = hashlib.sha1(path.encode("utf-8")).hexdigest()[:16] + os.path.splitext(path)[1].lower()
        self.files[k] = path
        return f"http://127.0.0.1:{self.port}/m/{k}?v={int(os.path.getmtime(path) * 1000)}"


def wave_png(path, out, color="#8a6417"):
    run([tool("ffmpeg"), "-hide_banner", "-y", "-i", path, "-filter_complex", f"aformat=channel_layouts=mono,showwavespic=s=1200x110:colors={color}:scale=sqrt", "-frames:v", "1", out], timeout=300)
    return out if os.path.isfile(out) else None


# ================================================================ واجهة البرنامج
class Api:
    def __init__(self, dev=False):
        self._dev = dev
        self._window = None
        self._media = MediaServer()
        self._files = []
        self._events = []
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._running = False
        self._last_dir = None
        self._settings_path = os.path.join(data_dir(), "settings.json")
        self._cache = os.path.join(data_dir(), "preview")
        os.makedirs(self._cache, exist_ok=True)

    def _ev(self, k, v=None):
        with self._lock:
            self._events.append([k, v])

    @safe
    def poll(self):
        with self._lock:
            ev, self._events = self._events, []
        return {"events": ev, "running": self._running}

    @safe
    def info(self):
        return {"version": APP_VERSION, "presets": PRESETS, "formats": {k: v["name"] for k, v in FORMATS.items()}, "enhance": ENHANCE,
                "ffmpeg": bool(tool("ffmpeg")), "ai": bool(rnn_model()[1])}

    @safe
    def get_settings(self):
        try:
            with open(self._settings_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @safe
    def set_settings(self, d):
        cur = self.get_settings() or {}
        cur.update(d or {})
        with open(self._settings_path, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False)
        return True

    def _dlg(self, kind, **kw):
        if self._dev:
            return None
        import webview
        fd = getattr(webview, "FileDialog", None)
        const = getattr(fd, kind) if fd is not None else getattr(webview, kind + "_DIALOG")
        for o in (dict(kw, directory=self._last_dir or os.path.expanduser("~")), kw):
            try:
                return self._window.create_file_dialog(const, **o)
            except Exception as e:
                log("dialog: " + repr(e))
        return None

    @safe
    def pick_files(self):
        res = self._dlg("OPEN", allow_multiple=True, file_types=("ملفات الصوت والفيديو (" + ";".join("*" + e for e in MEDIA_EXT) + ")", "كل الملفات (*.*)"))
        paths = list(res) if isinstance(res, (list, tuple)) else ([res] if res else [])
        if paths:
            self._last_dir = os.path.dirname(paths[0])
        return self.add_paths(paths)

    @safe
    def pick_folder(self):
        r = self._dlg("FOLDER")
        p = r[0] if isinstance(r, (list, tuple)) else r
        if p:
            self._last_dir = p
        return p

    @safe
    def add_paths(self, paths):
        known = {f["path"] for f in self._files}
        new = []
        for p in paths or []:
            items = []
            if os.path.isdir(p):
                for root, _, fs in os.walk(p):
                    items += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(MEDIA_EXT)]
            elif os.path.isfile(p):
                items.append(p)
            for q in items:
                if q in known:
                    continue
                known.add(q)
                f = {"id": uuid.uuid4().hex[:10], "path": q, "name": os.path.basename(q), "size": os.path.getsize(q), "status": "probing",
                     "info": None, "before": None, "after": None, "out": None, "error": None, "progress": 0}
                self._files.append(f)
                new.append(f)
        threading.Thread(target=self._analyze, args=(new,), daemon=True).start()
        return {"added": len(new), "files": self._files}

    def _analyze(self, files):
        def one(f):
            try:
                f["info"] = probe(f["path"])
                if not f["info"].get("audio"):
                    f["status"], f["error"] = "error", "لا يحتوي الملف على صوت"
                else:
                    f["status"] = "measuring"
                    self._ev("file", f)
                    f["before"] = measure(f["path"])
                    f["status"] = "ready"
                    w = os.path.join(self._cache, f["id"] + "_w0.png")
                    if wave_png(f["path"], w, "#8a8270"):
                        f["wave0"] = self._media.url(w)
            except Exception as e:
                f["status"], f["error"] = "error", str(e)
            self._ev("file", f)
        with cf.ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(one, files))

    @safe
    def files(self):
        return self._files

    @safe
    def remove(self, fid):
        self._files = [f for f in self._files if f["id"] != fid or f["status"] == "running"]
        return self._files

    @safe
    def clear_done(self):
        self._files = [f for f in self._files if f["status"] not in ("done", "error")]
        return self._files

    @safe
    def check(self, fid, pid):
        f = next(x for x in self._files if x["id"] == fid)
        p = preset(pid)
        return {"before": check(f["before"], p) if f.get("before") else None, "after": check(f["after"], p) if f.get("after") else None}

    # ----- المعاينة (أ/ب)
    @safe
    def preview(self, fid, start, opts):
        f = next(x for x in self._files if x["id"] == fid)
        p = dict(preset(opts["preset"]), **(opts.get("custom") or {}))
        e = opts["enhance"]
        dur = f["info"]["dur"] or 0
        ln = min(30.0, dur) if dur else 30.0
        ss = max(0.0, min(float(start or 0), max(0.0, dur - ln)))
        key = hashlib.sha1(json.dumps([f["path"], ss, e, p["id"], p.get("I"), p.get("TP")], sort_keys=True).encode()).hexdigest()[:12]
        a, b = os.path.join(self._cache, key + "_a.wav"), os.path.join(self._cache, key + "_b.wav")
        d, _ = rnn_model()
        if not os.path.isfile(a):
            run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-ss", f"{ss:.2f}", "-t", f"{ln:.2f}", "-i", f["path"], "-map", "0:a:0", "-ac", "2", "-ar", "48000", a], timeout=300)
        if not os.path.isfile(b):
            chain = build_chain(e)
            if p.get("mono"):
                chain.append("pan=mono|c0=0.5*c0+0.5*c1" if (f["info"].get("ch") or 1) >= 2 else "anull")
            # القياس على الملف كاملاً مرة واحدة حتى يطابق مستوى المعاينة النتيجة النهائية
            ck = json.dumps([e, p["id"], p.get("I"), p.get("TP")], sort_keys=True)
            if f.get("_m_key") != ck:
                f["_m"] = measure_chain(f["path"], chain)
                f["_m_key"] = ck
            m, chain = f["_m"]
            chain = chain + tail_for(m, p, "wav24")[:-1]
            r = run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-ss", f"{ss:.2f}", "-t", f"{ln:.2f}", "-i", f["path"], "-map", "0:a:0", "-af", ",".join(chain + ["aresample=48000"]), "-ac", "2", b], timeout=900, cwd=d)
            if r.returncode != 0:
                raise RuntimeError("تعذرت المعاينة: " + r.stderr.decode("utf-8", "ignore").strip().splitlines()[-1])
        wa, wb = a[:-4] + ".png", b[:-4] + ".png"
        if not os.path.isfile(wa):
            wave_png(a, wa, "#8a8270")
        if not os.path.isfile(wb):
            wave_png(b, wb, "#4a5d23")
        return {"a": self._media.url(a), "b": self._media.url(b), "wa": self._media.url(wa) if os.path.isfile(wa) else None,
                "wb": self._media.url(wb) if os.path.isfile(wb) else None, "start": ss, "len": ln}

    # ----- المعالجة
    @safe
    def start(self, opts):
        if self._running:
            return False
        todo = [f for f in self._files if f["status"] in ("ready", "done", "canceled") and (not opts.get("ids") or f["id"] in opts["ids"])]
        if not todo:
            raise RuntimeError("لا توجد ملفات جاهزة للمعالجة")
        self._cancel.clear()
        self._running = True
        for f in todo:
            f["status"], f["progress"], f["error"] = "queued", 0, None
            f["after"] = f["result"] = f["out"] = None
            f.pop("wave1", None)
        threading.Thread(target=self._run, args=(todo, opts), daemon=True).start()
        return True

    @safe
    def stop(self):
        self._cancel.set()
        return True

    def _run(self, todo, opts):
        try:
            workers = max(1, min(int(opts.get("parallel", 2)), 4))
            with cf.ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(lambda f: self._one(f, opts), todo))
        finally:
            self._running = False
            self._ev("done")

    def _encode(self, f, p, F, base, chain, tmp):
        cmd = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-i", f["path"], "-map", "0:a:0", "-af", ",".join(chain)]
        cmd += ["-ac", "1" if p.get("mono") else str(min(2, max(1, f["info"].get("ch") or 2)))]
        cmd += F["args"]
        cmd += ["-metadata", f"title={base}", "-metadata", f"comment=مُحسِّن الصوت — {p['name']}"]
        if F.get("bwf"):
            cmd += ["-metadata", f"description={base} — {p['name']}", "-metadata", "originator=AudioMaster",
                    "-metadata", f"origination_date={time.strftime('%Y-%m-%d')}", "-metadata", f"origination_time={time.strftime('%H:%M:%S')}",
                    "-metadata", f"coding_history=A=PCM,F={p.get('sr', 48000)},W=24,M={'mono' if p.get('mono') else 'stereo'},T=AudioMaster {APP_VERSION}"]
        fmt_name = {".wav": "wav", ".flac": "flac", ".mp3": "mp3", ".mp2": "mp2", ".m4a": "ipod", ".opus": "opus", ".ogg": "ogg"}[F["ext"]]
        cmd += ["-progress", "pipe:1", "-nostats", "-f", fmt_name, tmp]
        f["status"], f["progress"] = "running", 0
        self._ev("file", f)
        d, _ = rnn_model()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW, cwd=d)
        err = []
        threading.Thread(target=lambda: [err.append(l.decode("utf-8", "ignore")) or err.__delitem__(slice(0, -20)) for l in proc.stderr], daemon=True).start()
        dur = f["info"]["dur"] or 1
        last = 0
        for raw in proc.stdout:
            line = raw.decode("utf-8", "ignore").strip()
            if line.startswith("out_time_us="):
                try:
                    f["progress"] = min(.97, int(line.split("=")[1]) / 1e6 / dur)
                    if time.time() - last > .5:
                        self._ev("prog", {"id": f["id"], "p": f["progress"]})
                        last = time.time()
                except ValueError:
                    pass
            if self._cancel.is_set():
                proc.kill()
                break
        proc.wait()
        if self._cancel.is_set():
            raise InterruptedError()
        if proc.returncode != 0 or not os.path.isfile(tmp):
            log("encode failed: " + " ".join(cmd) + "\n" + "".join(err))
            raise RuntimeError("فشلت المعالجة: " + "".join(err[-4:]).strip())

    def _one(self, f, opts):
        if self._cancel.is_set():
            f["status"] = "canceled"
            self._ev("file", f)
            return
        p = dict(preset(opts["preset"]), **(opts.get("custom") or {}))
        fmt = opts.get("format") or p["fmt"]
        F = FORMATS[fmt]
        e = opts["enhance"]
        lg = lambda m: self._ev("log", f"{f['name']}: {m}")
        tmp = None
        try:
            f["status"] = "analyzing"
            self._ev("file", f)
            chain, m0 = final_filters(f["path"], e, p, fmt, lg)
            if self._cancel.is_set():
                raise InterruptedError()
            outdir = opts.get("outdir") or os.path.dirname(f["path"])
            os.makedirs(outdir, exist_ok=True)
            base = os.path.splitext(f["name"])[0]
            tag = re.sub(r'[\\/:*?"<>|]+', " ", opts.get("suffix") if opts.get("suffix") is not None else p["name"].split(" (")[0]).strip()
            out = unique_path(os.path.join(outdir, f"{base}{' - ' + tag if tag else ''}{F['ext']}"))
            tmp = out + ".part" + F["ext"]
            # حلقة مغلقة: نرمّز ثم نقيس الملف الناتج نفسه، ونصحح المستوى والذروة إن لم يطابق (حتى 3 محاولات)
            adj_gain = adj_tp = 0.0
            for attempt in range(3):
                self._encode(f, p, F, base, chain + tail_for(m0, p, fmt, adj_gain, adj_tp), tmp)
                f["status"] = "verifying"
                self._ev("file", f)
                after = measure(tmp)
                res = check(after, p)
                close = abs(after.get("RMS", 0) - p["RMS"]) <= 0.7 if p.get("mode") == "rms" else abs(after["I"] - p["I"]) <= 0.4
                if (all(x["ok"] for x in res) and close) or attempt == 2:
                    break
                if p.get("mode") == "rms":
                    adj_gain += p["RMS"] - after.get("RMS", p["RMS"])
                    adj_tp -= max(0.0, after.get("peak", -99) - p["peak_max"]) + 0.3
                else:
                    adj_gain += p["I"] - after["I"]
                    adj_tp -= max(0.0, after["TP"] - p["TP"]) + 0.2
                lg(f"تصحيح ({attempt + 2}): الجهارة {after.get('I', 0):.1f} والذروة {after.get('TP', 0):.1f} — إعادة الضبط")
            os.replace(tmp, out)
            tmp = None
            f["after"] = after
            f["out"] = out
            f["out_size"] = os.path.getsize(out)
            f["fmt"] = F["name"]
            w = os.path.join(self._cache, f["id"] + "_w1.png")
            if wave_png(out, w, "#4a5d23"):
                f["wave1"] = self._media.url(w)
            f["result"] = check(f["after"], p)
            f["status"], f["progress"] = "done", 1
            lg("✓ " + ("مطابق للمعيار" if all(x["ok"] for x in f["result"]) else "انتهى مع ملاحظات"))
        except InterruptedError:
            f["status"] = "canceled"
        except Exception as ex:
            log(traceback.format_exc())
            f["status"], f["error"] = "error", str(ex)
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
            self._ev("file", f)

    @safe
    def report(self, pid):
        """تقرير نصي بالقياسات قبل وبعد لكل الملفات المكتملة."""
        p = preset(pid)
        L = [f"تقرير مُحسِّن الصوت — {time.strftime('%Y-%m-%d %H:%M')}", f"المعيار: {p['name']}", ""]
        for f in self._files:
            if not f.get("after"):
                continue
            b, a = f["before"], f["after"]
            L.append(f"■ {f['name']}  →  {os.path.basename(f['out'])}")
            L.append(f"   الجهارة: {b['I']:.1f} → {a['I']:.1f} LUFS | الذروة الحقيقية: {b['TP']:.1f} → {a['TP']:.1f} dBTP | مدى الجهارة: {b['LRA']:.1f} → {a['LRA']:.1f} LU")
            L.append(f"   RMS: {b.get('RMS', 0):.1f} → {a.get('RMS', 0):.1f} dB | الضوضاء الخلفية: {b.get('noise', 0):.1f} → {a.get('noise', 0):.1f} dB")
            L.append("   " + " | ".join(f"{x['name']}: {'✓' if x['ok'] else '✗'}" for x in f.get("result", [])))
            L.append("")
        out = os.path.join(os.path.dirname(next((f["out"] for f in self._files if f.get("out")), data_dir())), "تقرير الجودة.txt")
        with open(out, "w", encoding="utf-8-sig") as fh:
            fh.write("\n".join(L))
        return out

    @safe
    def show_in_folder(self, path):
        if sys.platform == "win32" and path:
            if os.path.isfile(path):
                subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
            else:
                os.startfile(path)
        return True

    @safe
    def open_file(self, path):
        if sys.platform == "win32":
            os.startfile(path)
        return True


# ================================================================ اختبار ذاتي
def selftest(out_path):
    lines = []
    try:
        ff = tool("ffmpeg")
        lines.append(f"OK   ffmpeg: {ff}")
        d, n = rnn_model()
        lines.append(f"OK   rnnoise model: {n or 'غير موجود (سيُستعمل afftdn)'}")
        tmpd = os.path.join(data_dir(), "selftest")
        shutil.rmtree(tmpd, ignore_errors=True)
        os.makedirs(tmpd)
        src = os.path.join(tmpd, "src.wav")
        # كلام اصطناعي متقطع مع ضوضاء وهمهمة 50 هرتز وذروات عالية
        run([ff, "-hide_banner", "-y", "-f", "lavfi", "-i", "sine=f=220:d=12,volume='if(lt(mod(t,2),1.2),0.9,0.02)':eval=frame",
             "-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:a=0.02", "-f", "lavfi", "-i", "sine=f=50:d=12,volume=0.05",
             "-filter_complex", "[0][1][2]amix=inputs=3:normalize=0,pan=stereo|c0=c0|c1=c0", "-ar", "44100", src], timeout=120)
        lines.append(("OK   " if os.path.isfile(src) else "FAIL ") + "make source")
        # ملف أحادي MP3 بذروات حادة قرب 0 dBFS (الحالة التي كانت تفشل)
        src2 = os.path.join(tmpd, "peaky_mono.mp3")
        run([ff, "-hide_banner", "-y", "-f", "lavfi", "-i", "anoisesrc=d=40:c=pink:a=1,bandpass=f=500:w=900,volume=14,volume='if(lt(mod(t,0.9),0.5),1,0.08)':eval=frame",
             "-f", "lavfi", "-i", "aevalsrc='0.95*sin(2*PI*2500*t)*lt(mod(t,1.7),0.004)':d=40:s=48000",
             "-filter_complex", "[0][1]amix=inputs=2:normalize=0,alimiter=limit=0.97", "-ac", "1", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "320k", src2], timeout=120)
        lines.append(("OK   " if os.path.isfile(src2) else "FAIL ") + "make peaky source")
        b = measure(src)
        lines.append(f"OK   measure before: {b}")
        api = Api(dev=True)
        api.add_paths([src])
        t0 = time.time()
        while any(f["status"] in ("probing", "measuring") for f in api._files) and time.time() - t0 < 120:
            time.sleep(.2)
        for pid, fmt in (("bbc", "bwf24"), ("applepod", "mp3_192"), ("acx", "mp3_192"), ("atsc", "flac24"), ("radio_mp2", "mp2_384")):
            f = api._files[0]
            f["status"] = "ready"
            api.start({"preset": pid, "format": fmt, "enhance": ENHANCE["speech"], "outdir": os.path.join(tmpd, pid), "suffix": pid})
            t0 = time.time()
            while api._running and time.time() - t0 < 300:
                time.sleep(.3)
            ok = f["status"] == "done" and all(x["ok"] for x in f.get("result", []))
            lines.append(("OK   " if ok else "FAIL ") + f"{pid}/{fmt}: {f['status']} {f.get('error') or ''} {f.get('after')} {[(x['name'], x['ok']) for x in f.get('result', [])]}")
        api2 = Api(dev=True)
        api2.add_paths([src2])
        t0 = time.time()
        while any(f["status"] in ("probing", "measuring") for f in api2._files) and time.time() - t0 < 120:
            time.sleep(.2)
        for pid, fmt in (("atsc", "bwf24"), ("youtube", "m4a_256"), ("spotify", "wav16"), ("applepod", "mp3_192")):
            f = api2._files[0]
            f["status"] = "ready"
            api2.start({"preset": pid, "format": fmt, "enhance": ENHANCE["speech"], "outdir": os.path.join(tmpd, "peaky_" + pid), "suffix": pid})
            t0 = time.time()
            while api2._running and time.time() - t0 < 300:
                time.sleep(.3)
            ok = f["status"] == "done" and all(x["ok"] for x in f.get("result") or [])
            lines.append(("OK   " if ok else "FAIL ") + f"peaky {pid}/{fmt}: {f['status']} {f.get('error') or ''} {f.get('after')}")
        pv = api.preview(api._files[0]["id"], 2, {"preset": "ebu", "enhance": ENHANCE["podcast"]})
        lines.append(("OK   " if isinstance(pv, dict) and pv.get("b") else "FAIL ") + f"preview {str(pv)[:120]}")
    except Exception as e:
        lines.append("FAIL " + repr(e) + traceback.format_exc())
    try:
        import webview  # noqa: F401
        lines.append("OK   import webview")
    except Exception as e:
        lines.append("FAIL import webview: " + repr(e))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def run_dev(port=8769):
    from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
    api = Api(dev=True)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            p = self.path.split("?")[0].lstrip("/") or "index.html"
            f = resource_path(*p.split("/"))
            if not os.path.isfile(f):
                self.send_response(404); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f)[0] or "application/octet-stream")
            self.end_headers()
            with open(f, "rb") as fh:
                self.wfile.write(fh.read())

        def do_POST(self):
            name = self.path.split("/api/")[-1]
            args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"[]")
            fn = getattr(api, name, None)
            res = fn(*args) if fn and not name.startswith("_") else {"__error": "unknown"}
            out = json.dumps(res, ensure_ascii=False, default=str).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8"); self.end_headers(); self.wfile.write(out)

    print(f"dev on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


def main():
    if "--selftest" in sys.argv:
        selftest(sys.argv[sys.argv.index("--selftest") + 1])
        return
    if "--dev" in sys.argv:
        run_dev()
        return
    import webview
    api = Api()
    window = webview.create_window(APP_NAME, url=resource_path("index.html"), js_api=api, width=1360, height=860, min_size=(1100, 680), background_color="#F6F3EA")
    api._window = window

    def bind_drop():
        try:
            from webview.dom import DOMEventHandler

            def on_drop(e):
                files = (e.get("dataTransfer") or {}).get("files") or []
                paths = [x.get("pywebviewFullPath") for x in files if x.get("pywebviewFullPath")]
                if paths:
                    window.evaluate_js(f"window.onDroppedPaths({json.dumps(paths, ensure_ascii=False)})")
            window.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
            window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        except Exception as e:
            log("drop: " + repr(e))
    window.events.loaded += bind_drop
    webview.start(gui="edgechromium", private_mode=False, http_port=free_port(), storage_path=os.path.join(data_dir(), "webview"))


if __name__ == "__main__":
    if sys.stdout is None or sys.stderr is None:
        try:
            _f = open(os.path.join(data_dir(), "debug.log"), "a", encoding="utf-8", buffering=1)
        except Exception:
            _f = open(os.devnull, "w")
        sys.stdout = sys.stdout or _f
        sys.stderr = sys.stderr or _f
    main()
