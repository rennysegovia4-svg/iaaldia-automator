#!/usr/bin/env python3
"""
Video largo semanal — IA al Día (v2, dic 2026)
"Lo más importante de la semana": fútbol + GTA 6 + Chile, 7-9 minutos, horizontal 16:9.
Objetivo: horas de reproducción (requisito de monetización: 4.000 h en videos largos).

Pipeline: titulares de la semana (RSS de niches.py) → guion por capítulos (Gemini)
          → TTS Edge Lorenzo → clips Pexels landscape por capítulo → subtítulos SRT
          → miniatura 1280x720 → YouTube con capítulos (timestamps) en la descripción.

DRY_RUN=1 → genera el video en ./out_long/ y NO sube nada.
"""

import os, json, random, requests, subprocess, tempfile, time, math, shutil, asyncio, re
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import feedparser, edge_tts, imageio_ffmpeg
from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from niches import NICHES

def _pick_ffmpeg():
    """Linux (Actions): ffmpeg del sistema. macOS: el primero que tenga libass + drawtext."""
    import platform
    if platform.system() == "Linux":
        return shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    for c in filter(None, [shutil.which("ffmpeg"), imageio_ffmpeg.get_ffmpeg_exe()]):
        try:
            out = subprocess.run([c, "-hide_banner", "-filters"], capture_output=True, timeout=5).stdout
            if b"drawtext" in out and b"subtitles" in out:
                return c
        except Exception:
            pass
    return imageio_ffmpeg.get_ffmpeg_exe()

FFMPEG         = _pick_ffmpeg()
BASE_DIR       = Path(__file__).parent
ENV_FILE       = BASE_DIR / ".env"
CLIENT_SECRETS = BASE_DIR / "client_secrets.json"
TOKEN_FILE     = BASE_DIR / "token.json"
SCOPES         = ["https://www.googleapis.com/auth/youtube"]
TTS_VOICE      = "es-CL-LorenzoNeural"
GEMINI_MODELS  = ["gemini-2.5-pro", "gemini-2.5-flash"]
DRY_RUN        = os.environ.get("DRY_RUN", "") == "1"
W, H           = 1920, 1080

SECTIONS = [  # (clave de nicho, nombre del bloque, nº de titulares)
    ("deportes",       "Fútbol",        14),
    ("gaming_gta",     "GTA 6",         10),
    ("chile_noticias", "Chile",         12),
]

CYAN, WHITE, GRAY = (0, 220, 255), (255, 255, 255), (170, 180, 205)
BG_DARK, BG_MID   = (8, 12, 28), (14, 22, 54)


def _font(bold=True):
    for p in (["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "/System/Library/Fonts/Supplemental/Arial Bold.ttf"] if bold else
              ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
               "/System/Library/Fonts/Supplemental/Arial.ttf"]):
        if os.path.exists(p):
            return p
    return None


def load_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items() if k in ("GEMINI_API_KEY", "PEXELS_API_KEY")})
    return env

ENV            = load_env()
GEMINI_API_KEY = ENV["GEMINI_API_KEY"]
PEXELS_API_KEY = ENV["PEXELS_API_KEY"]


# ── 1. Titulares de la semana ────────────────────────────────────────────────
def _entry_date(e):
    for k in ("published", "updated"):
        if e.get(k):
            try:
                return parsedate_to_datetime(e[k])
            except Exception:
                pass
    return None

def weekly_headlines() -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    out = {}
    for key, label, n in SECTIONS:
        seen, items = set(), []
        for url in NICHES[key]["rss_feeds"]:
            try:
                for e in feedparser.parse(url).entries[:25]:
                    t = re.sub(r"\s+-\s+[^-]{2,40}$", "", e.get("title", "").strip())  # quita " - Medio"
                    d = _entry_date(e)
                    if len(t) < 15 or t.lower() in seen or (d and d < cutoff):
                        continue
                    seen.add(t.lower())
                    items.append(t)
            except Exception:
                continue
        out[label] = items[: n * 2]
        print(f"      {label}: {len(out[label])} titulares")
    return out


# ── 2. Guion por capítulos ───────────────────────────────────────────────────
def generate_script(headlines: dict) -> dict:
    client = genai.Client(api_key=GEMINI_API_KEY)
    hoy = datetime.now().strftime("%d de %B de %Y")
    blocks = "\n\n".join(f"[{k}]\n" + "\n".join(f"- {h}" for h in v) for k, v in headlines.items() if v)
    prompt = f"""Eres el conductor de "IA al Día", un programa semanal en YouTube para jóvenes de Chile y LATAM.
Hoy es {hoy}. Escribe el guion del RESUMEN SEMANAL: lo más importante de la semana en fútbol, GTA 6 y Chile.

TITULARES REALES DE LA SEMANA (única fuente de datos):
{blocks}

ESTRUCTURA (1.150-1.350 palabras en total, unos 8 minutos narrados):
1. intro (60-80 palabras): gancho con la noticia más fuerte de la semana + qué viene en el video.
2. capítulos: 6 a 8 capítulos, cada uno sobre UNA noticia distinta (150-190 palabras c/u).
   Mezcla los tres temas; al menos 2 de fútbol, 2 de GTA 6 y 2 de Chile si hay titulares.
   Cada capítulo: qué pasó → contexto → por qué importa → tu opinión breve.
   Entre capítulos, una transición natural que mantenga la atención ("y ojo con lo que viene, porque…").
3. cierre (60-80 palabras): pregunta para comentarios + invitación a suscribirse.

REGLAS CRÍTICAS:
- SOLO hechos presentes en los titulares. Nunca inventes cifras, resultados, citas ni fechas.
  Si un titular es un rumor, dilo como rumor.
- En política o casos judiciales: neutral, "acusado/investigado", sin tomar partido.
- Voz conversacional, oraciones cortas, español latino neutro con toque chileno suave.
- Sin asteriscos, emojis, guiones ni símbolos dentro de los textos narrados.

SEO:
- titulo: 55-70 caracteres, empieza con la noticia más buscada, 1 emoji al final.
- 15 tags de 2-4 palabras (fútbol, GTA 6, noticias Chile).

Responde SOLO este JSON (sin markdown):
{{
  "titulo": "...",
  "descripcion_intro": "2-3 líneas: resumen del video con keywords",
  "tags": ["..."],
  "intro": "texto narrado",
  "capitulos": [
    {{"titulo": "título corto del capítulo (máx 45 chars)", "texto": "texto narrado",
      "pexels_query": "2-4 palabras en inglés para clips de fondo (ej: soccer stadium crowd, video game controller, santiago chile city)"}}
  ],
  "cierre": "texto narrado"
}}"""
    last = None
    for model in GEMINI_MODELS:
        for attempt in range(3):
            try:
                r = client.models.generate_content(model=model, contents=prompt)
                text = r.text.strip()
                if "```" in text:
                    text = next(p.strip().lstrip("json").strip() for p in text.split("```") if "{" in p)
                data = json.loads(text[text.find("{"): text.rfind("}") + 1])
                caps = []
                for c in data.get("capitulos", []):
                    # Gemini a veces renombra la clave del texto: tomar el string más largo
                    longest = max((v for v in c.values() if isinstance(v, str)), key=len, default="")
                    c["texto"] = c.get("texto") or longest
                    if len(c["texto"].split()) >= 60:
                        caps.append(c)
                data["capitulos"] = caps
                total = sum(len(c["texto"].split()) for c in caps) + len(str(data.get("intro", "")).split())
                if len(caps) >= 4 and data.get("intro") and data.get("cierre") and total >= 1000:
                    return data
                last = f"guion corto ({total} palabras, {len(caps)} capítulos)"
                prompt += (f"\n\nIMPORTANTE: el intento anterior quedó en {total} palabras. "
                           "Necesito 7-8 capítulos de 160-190 palabras cada uno (mínimo 1.150 palabras en total).")
                last = "pocos capítulos"
            except Exception as e:
                last = e
                if "429" in str(e):
                    break
                time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"No se pudo generar el guion: {str(last)[:200]}")


def _clean(t: str) -> str:
    return re.sub(r"[*#_~`|<>]", "", t).strip()


# ── 3. Audio (un MP3 por segmento → tiempos exactos de capítulos) ─────────────
async def _tts(text, path):
    await edge_tts.Communicate(text, TTS_VOICE, rate="-4%", pitch="-3Hz", volume="+10%").save(path)

def build_audio(segments: list, tmp: str):
    """segments: [(titulo_capitulo, texto)] → (audio_final, [(titulo, inicio_s)], [(texto, ini, fin)])"""
    parts, chapters, timeline, t = [], [], [], 0.0
    for i, (title, text) in enumerate(segments):
        p = os.path.join(tmp, f"seg_{i:02d}.mp3")
        for attempt in range(3):
            try:
                asyncio.run(_tts(text, p))
                if os.path.getsize(p) > 1000:
                    break
            except Exception as e:
                print(f"      TTS intento {attempt + 1} falló: {str(e)[:80]}")
                time.sleep(5)
        if not os.path.exists(p) or os.path.getsize(p) < 1000:
            raise RuntimeError(f"TTS no generó audio para el segmento '{title}'")
        d = MP3(p).info.length
        chapters.append((title, t))
        timeline.append((text, t, t + d))
        parts.append(p)
        t += d + 0.6  # pausa entre segmentos
    silence = os.path.join(tmp, "sil.mp3")
    subprocess.run([FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.6",
                    "-c:a", "libmp3lame", "-b:a", "48k", silence], capture_output=True, check=True)
    lst = os.path.join(tmp, "audio.txt")
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{p}'\nfile '{silence}'\n")
    out = os.path.join(tmp, "audio.mp3")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "24000", out], capture_output=True, check=True)
    return out, chapters, timeline


# ── 4. Subtítulos SRT (frases de ~7 palabras repartidas por segmento) ────────
def _ts(s):
    h, rem = divmod(s, 3600); m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{int((sec % 1) * 1000):03d}"

def build_srt(timeline, path):
    n, lines = 1, []
    for text, a, b in timeline:
        words = text.split()
        if not words:
            continue
        per = (b - a) / len(words)
        for i in range(0, len(words), 7):
            chunk = words[i:i + 7]
            s, e = a + i * per, a + (i + len(chunk)) * per
            lines.append(f"{n}\n{_ts(s)} --> {_ts(e)}\n{' '.join(chunk)}\n")
            n += 1
    Path(path).write_text("\n".join(lines), encoding="utf-8")


# ── 5. Fondo: clips Pexels landscape por capítulo ─────────────────────────────
def _pexels_clips(query, n, used):
    try:
        r = requests.get("https://api.pexels.com/videos/search",
                         headers={"Authorization": PEXELS_API_KEY},
                         params={"query": query, "orientation": "landscape", "per_page": 15}, timeout=20)
        vids = [v for v in r.json().get("videos", []) if v["id"] not in used and v.get("duration", 0) >= 5]
    except Exception:
        return []
    random.shuffle(vids)
    out = []
    for v in vids[:n]:
        files = [f for f in v["video_files"] if f.get("width") and 1280 <= f["width"] <= 2560] or v["video_files"]
        f = min(files, key=lambda x: abs((x.get("width") or 0) - 1920))
        used.add(v["id"])
        out.append(f["link"])
    return out

def build_background(chapters, timeline, tmp):
    used, segs = set(), []
    fallback = ["soccer stadium crowd", "video game controller", "santiago chile city", "news studio"]
    for idx, ((title, start), (_, a, b)) in enumerate(zip(chapters, timeline)):
        q = CHAPTER_QUERIES[idx] if idx < len(CHAPTER_QUERIES) else random.choice(fallback)
        need = max(1, math.ceil((b - a + 0.6) / 7))
        links = _pexels_clips(q, min(need, 4), used) or _pexels_clips(random.choice(fallback), min(need, 4), used)
        if not links:
            continue
        per = (b - a + 0.6) / len(links)
        for j, link in enumerate(links):
            raw = os.path.join(tmp, f"raw_{idx:02d}_{j}.mp4")
            seg = os.path.join(tmp, f"bg_{idx:02d}_{j}.mp4")
            try:
                with requests.get(link, stream=True, timeout=60) as dl, open(raw, "wb") as f:
                    for c in dl.iter_content(1 << 16):
                        f.write(c)
            except Exception:
                continue
            r = subprocess.run([FFMPEG, "-y", "-stream_loop", "-1", "-i", raw, "-t", f"{per:.2f}", "-an",
                                "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                                       "fps=30,eq=brightness=-0.06:saturation=1.1,format=yuv420p",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", seg],
                               capture_output=True, text=True)
            os.remove(raw)
            if r.returncode == 0:
                segs.append(seg)
    if not segs:
        raise RuntimeError("Pexels no devolvió clips para el fondo")
    lst = os.path.join(tmp, "bg.txt")
    Path(lst).write_text("".join(f"file '{s}'\n" for s in segs))
    out = os.path.join(tmp, "background.mp4")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out],
                   capture_output=True, check=True)
    return out

CHAPTER_QUERIES = []


# ── 6. Ensamblar ──────────────────────────────────────────────────────────────
def assemble(bg, audio, srt, chapters, out):
    duration = MP3(audio).info.length
    font = _font()
    fontdir = os.path.dirname(font) if font else ""
    srt_esc = srt.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    style = ("FontName=DejaVu Sans,Bold=1,FontSize=17,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
             "BorderStyle=1,Outline=2,Shadow=1,MarginV=40")
    vf = [f"subtitles='{srt_esc}'" + (f":fontsdir='{fontdir}'" if fontdir else "") + f":force_style='{style}'"]
    ff = f"fontfile='{font}':" if font else ""
    # Branding fijo + título del capítulo actual arriba a la izquierda
    vf.append(f"drawbox=x=0:y=0:w=iw:h=110:color=black@0.45:t=fill")
    vf.append(f"drawtext={ff}text='IA al Dia':fontsize=40:fontcolor=white:x=40:y=34")
    vf.append(f"drawbox=x=40:y=84:w=180:h=4:color=0x00DCFF:t=fill")
    ends = [c[1] for c in chapters[1:]] + [duration + 1]
    for (title, start), end in zip(chapters, ends):
        safe = re.sub(r"[':\\%,]", "", title)[:48]
        vf.append(f"drawtext={ff}text='{safe}':fontsize=34:fontcolor=0x00DCFF:x=w-tw-40:y=40"
                  f":enable='between(t,{start:.2f},{end:.2f})'")
    cmd = [FFMPEG, "-y", "-stream_loop", "-1", "-i", bg, "-i", audio, "-t", f"{duration:.2f}",
           "-map", "0:v", "-map", "1:a", "-vf", ",".join(vf),
           "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"FFmpeg ensamblado: {r.stderr[-600:]}")
    return duration


# ── 7. Miniatura ──────────────────────────────────────────────────────────────
def create_thumbnail(title, path):
    TW, TH = 1280, 720
    img = Image.new("RGB", (TW, TH), BG_DARK)
    d = ImageDraw.Draw(img)
    for x in range(TW):
        t = x / TW
        d.line([(x, 0), (x, TH)], fill=tuple(int(BG_DARK[i] + (BG_MID[i] - BG_DARK[i]) * t) for i in range(3)))
    d.rectangle([0, 0, 14, TH], fill=CYAN)
    fb, fr = _font(True), _font(False)
    f_logo = ImageFont.truetype(fb, 42) if fb else ImageFont.load_default()
    f_tit  = ImageFont.truetype(fb, 76) if fb else ImageFont.load_default()
    f_sub  = ImageFont.truetype(fr, 34) if fr else ImageFont.load_default()
    d.text((40, 30), "IA al Día", font=f_logo, fill=WHITE)
    d.rectangle([40, 86, 250, 90], fill=CYAN)
    d.text((TW - 40, 30), "RESUMEN SEMANAL", font=f_logo, fill=CYAN, anchor="ra")
    clean = re.sub(r"[^\w\sáéíóúñÁÉÍÓÚÑ¿?¡!:,.0-9]", "", title).strip().upper()
    lines, cur = [], ""
    for w in clean.split():
        if len(cur + " " + w) > 22 and cur:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    lines = (lines + [cur])[:3]
    y0 = TH // 2 - len(lines) * 45 + 10
    for i, ln in enumerate(lines):
        d.text((TW // 2, y0 + i * 92), ln, font=f_tit, fill=WHITE if i else CYAN, anchor="mm",
               stroke_width=4, stroke_fill=BG_DARK)
    d.rectangle([40, TH - 78, TW - 40, TH - 75], fill=CYAN)
    d.text((TW // 2, TH - 44), "Fútbol • GTA 6 • Chile", font=f_sub, fill=GRAY, anchor="mm")
    img.save(path)


# ── 8. YouTube ────────────────────────────────────────────────────────────────
def get_youtube_client():
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES) if TOKEN_FILE.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), SCOPES).run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds)

def upload(yt, video, title, desc, tags, thumb):
    body = {"snippet": {"title": title[:100], "description": desc[:4900], "tags": tags[:30],
                        "categoryId": "25", "defaultLanguage": "es", "defaultAudioLanguage": "es"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(video, mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb, mimetype="image/png")).execute()
    except Exception as e:
        print(f"      Miniatura omitida: {str(e)[:80]}")
    return vid


def _fmt(s):
    s = int(s); return f"{s // 60:02d}:{s % 60:02d}" if s < 3600 else f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def main():
    print(f"\n{'=' * 56}\n  IA al Día — RESUMEN SEMANAL {datetime.now():%Y-%m-%d %H:%M}"
          f"{'  [DRY RUN]' if DRY_RUN else ''}\n{'=' * 56}\n")
    with tempfile.TemporaryDirectory() as tmp:
        print("[1/7] Titulares de la semana...")
        heads = weekly_headlines()
        if sum(len(v) for v in heads.values()) < 8:
            raise RuntimeError("Muy pocos titulares para el resumen semanal")

        print("[2/7] Guion por capítulos (Gemini)...")
        sc = generate_script(heads)
        caps = sc["capitulos"][:8]
        segments = ([("Intro", _clean(sc["intro"]))] +
                    [(_clean(c["titulo"]), _clean(c["texto"])) for c in caps] +
                    [("Cierre", _clean(sc["cierre"]))])
        CHAPTER_QUERIES[:] = (["news studio presenter"] + [c.get("pexels_query", "news") for c in caps] +
                              ["city night lights"])
        print(f"      {sc['titulo']} | {len(caps)} capítulos | "
              f"{sum(len(t.split()) for _, t in segments)} palabras")

        print("[3/7] Narración...")
        audio, chapters, timeline = build_audio(segments, tmp)
        print(f"      Duración: {MP3(audio).info.length / 60:.1f} min")

        print("[4/7] Subtítulos...")
        srt = os.path.join(tmp, "subs.srt"); build_srt(timeline, srt)

        print("[5/7] Fondo Pexels por capítulo...")
        bg = build_background(chapters, timeline, tmp)

        print("[6/7] Ensamblando 1920x1080...")
        out = os.path.join(tmp, "video.mp4")
        duration = assemble(bg, audio, srt, chapters, out)
        thumb = os.path.join(tmp, "thumb.png"); create_thumbnail(sc["titulo"], thumb)

        chap_txt = "\n".join(f"{_fmt(0 if i == 0 else s)} {t}" for i, (t, s) in enumerate(chapters))
        desc = (f"{sc.get('descripcion_intro', '')}\n\n⏱️ Capítulos\n{chap_txt}\n\n"
                "🔔 Cada semana, lo más importante de fútbol, GTA 6 y Chile en un solo video.\n"
                "📲 Y todos los días, Shorts con lo último: https://youtube.com/@iaaldia-i\n\n"
                "⚠️ Video producido con asistencia de IA a partir de titulares de medios. "
                "Verifica siempre en las fuentes oficiales.\n\n#Futbol #GTA6 #NoticiasChile #ResumenSemanal")

        if DRY_RUN:
            dst = BASE_DIR / "out_long"; dst.mkdir(exist_ok=True)
            shutil.copy(out, dst / "video.mp4"); shutil.copy(thumb, dst / "thumb.png")
            (dst / "descripcion.txt").write_text(f"{sc['titulo']}\n\n{desc}\n\nTAGS: {', '.join(sc['tags'])}")
            print(f"\n  DRY RUN listo ({duration / 60:.1f} min) → {dst}")
            return

        print("[7/7] Subiendo a YouTube...")
        vid = upload(get_youtube_client(), out, sc["titulo"], desc, sc["tags"], thumb)
        print(f"\n  Publicado: https://youtube.com/watch?v={vid} ({duration / 60:.1f} min)")


if __name__ == "__main__":
    main()
