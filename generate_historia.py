#!/usr/bin/env python3
"""
generate_historia.py — Short de HISTORIAS/ANÉCDOTAS animadas por código (estilo figuras de palo).
100% gratis: Gemini texto (free tier) + Edge-TTS + historia_engine (Pillow) + FFmpeg.

Uso:
  DRY_RUN=1 python3 generate_historia.py                  # genera en ./out_historia/ sin subir
  HISTORIA_TEMA="..." DRY_RUN=1 python3 generate_historia.py
"""
import os, re, json, time, random, asyncio, subprocess, shutil, tempfile
from pathlib import Path
from datetime import datetime

import edge_tts, imageio_ffmpeg
from google import genai
from mutagen.mp3 import MP3

import historia_engine as he
from PIL import Image

BASE = Path(__file__).parent
OUT  = BASE / "out_historia"
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
VOICE = os.environ.get("HISTORIA_VOZ", "es-MX-JorgeNeural")
GEMINI_MODELS = ["gemini-2.5-pro", "gemini-2.5-flash"]
HIST_FILE = BASE / "historias_publicadas.json"

TEMAS_SEMILLA = [
    "El error de programación que hizo agresiva a la policía en el primer GTA (Race'n'Chase, DMA Design) y terminó definiendo la saga",
    "Cómo Rockstar North pasó de ser DMA Design, un estudio escocés pequeño, a crear GTA",
    "El origen de la Copa Libertadores",
    "La historia del Maracanazo de 1950",
    "Cómo Chile ganó su primera Copa América en 2015 tras 99 años de espera",
    "El terremoto de Valdivia de 1960, el más fuerte registrado en la historia",
    "La historia de los 33 mineros de Atacama rescatados en 2010",
    "Cómo nació el Tetris en la Unión Soviética y la batalla por sus derechos",
    "Nintendo empezó vendiendo cartas de naipes en 1889",
    "La historia de Super Mario: el carpintero que se convirtió en fontanero",
    "Cómo Pelé fue declarado tesoro nacional para que no se fuera a Europa",
    "El gol de Maradona a Inglaterra en 1986 y la mano de Dios",
    "La invención accidental del microondas por Percy Spencer",
    "Cómo un error creó las notas Post-it",
    "La historia de Minecraft: un juego hecho por una persona vendido por 2.500 millones",
]

def _fmt(obj): return json.dumps(obj, ensure_ascii=False)

def load_env():
    env = {}
    p = BASE / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1); env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items() if k == "GEMINI_API_KEY"})
    return env

def _ffmpeg():
    import platform
    if platform.system() == "Linux":
        return shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    return imageio_ffmpeg.get_ffmpeg_exe() if not shutil.which("ffmpeg") else shutil.which("ffmpeg")
FFMPEG = _ffmpeg()


# ── 1. Historia en escenas ────────────────────────────────────────────────────
def pick_topic():
    forced = os.environ.get("HISTORIA_TEMA", "").strip()
    if forced: return forced
    done = json.loads(HIST_FILE.read_text()) if HIST_FILE.exists() else []
    pend = [t for t in TEMAS_SEMILLA if t not in done]
    return random.choice(pend) if pend else None   # None → Gemini propone uno nuevo

def write_story(topic):
    client = genai.Client(api_key=load_env()["GEMINI_API_KEY"])
    done = json.loads(HIST_FILE.read_text()) if HIST_FILE.exists() else []
    tema = (f"TEMA: {topic}" if topic else
            "TEMA: elige tú una anécdota real, poco conocida y verificable de fútbol, videojuegos, Chile o inventos. "
            f"NO repitas ninguna de estas: {_fmt(done[-40:])}")
    prompt = f"""Eres guionista de Shorts de historias que enganchan (estilo "datos curiosos" narrados con animación de figuras de palo).
{tema}

Escribe una historia REAL contada como relato: gancho fuerte → conflicto/fracasos → giro → desenlace → frase final que deje pensando.
- 105 a 125 palabras en total, español latino neutro, frases cortas y con ritmo.
- SOLO hechos bien documentados. Si no estás seguro de una cifra, no la uses. Nada inventado.
- Sin llamados a seguir ni a comentar, sin "link en el perfil".
- Divide en 9 a 12 escenas; cada escena = 1 frase narrada (8 a 18 palabras).

Para CADA escena describe la animación usando SOLO este vocabulario:
- fondo: {he.FONDOS}
- personajes (0 a 3): accion ∈ {he.ACCIONES}, x (0.1-0.9), direccion (1 derecha / -1 izquierda), escala (0.7-1.2)
  ("multitud" dibuja una fila de gente al fondo; úsala sola, sin x)
- objetos (0 a 2): tipo ∈ {he.OBJETOS}, x (0.1-0.9)
- numero: entero opcional que se anima contando (solo si la frase menciona una cifra clave)
- camara: zoom_in | zoom_out | pan
Elige lo que mejor ilustre la frase y varía los fondos.

Responde SOLO este JSON (sin markdown):
{{"titulo": "título gancho, máx 70 caracteres, 1 emoji al final",
  "descripcion": "1-2 frases + 4 hashtags",
  "tema_corto": "resumen del tema en 8 palabras",
  "escenas": [{{"texto": "...", "fondo": "...", "personajes": [{{"accion": "...", "x": 0.5, "direccion": 1, "escala": 1.0}}],
               "objetos": [{{"tipo": "...", "x": 0.5}}], "numero": null, "camara": "zoom_in"}}]}}"""
    last = None
    for model in GEMINI_MODELS:
        for attempt in range(3):
            try:
                r = client.models.generate_content(model=model, contents=prompt)
                txt = r.text.strip()
                data = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
                esc = [e for e in data.get("escenas", []) if e.get("texto")]
                words = sum(len(e["texto"].split()) for e in esc)
                if len(esc) >= 7 and 85 <= words <= 150:
                    data["escenas"] = esc
                    return data
                last = f"{len(esc)} escenas / {words} palabras"
            except Exception as e:
                last = e
                if "429" in str(e): break
                time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"No se pudo escribir la historia: {str(last)[:200]}")


# ── 2. Voz con tiempos por palabra ────────────────────────────────────────────
async def _tts_words(text, path):
    com = edge_tts.Communicate(text, VOICE, rate="+6%", pitch="-2Hz", boundary="WordBoundary")
    words = []
    with open(path, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                s = ch["offset"] / 1e7
                words.append((ch["text"], s, s + ch["duration"] / 1e7))
    return words

def build_voice(scenes, tmp):
    PAUSE = 0.30
    parts, timeline, all_words, breaks, t = [], [], [], [], 0.0
    for i, sc in enumerate(scenes):
        p = os.path.join(tmp, f"v{i:02d}.mp3")
        for attempt in range(3):
            try:
                ws = asyncio.run(_tts_words(sc["texto"], p))
                if os.path.getsize(p) > 1000: break
            except Exception as e:
                print(f"      TTS reintento {attempt + 1}: {str(e)[:60]}"); time.sleep(4)
        else:
            raise RuntimeError(f"TTS falló en escena {i}")
        dur = MP3(p).info.length
        # emparejar palabras del TTS con las del texto (para mantener puntuación)
        orig = sc["texto"].split()
        if len(orig) == len(ws):
            ws = [(o, s, e) for o, (_, s, e) in zip(orig, ws)]
        breaks.append(len(all_words))
        all_words += [(w, s + t, e + t) for w, s, e in ws]
        timeline.append((t, t + dur + PAUSE))
        parts.append(p); t += dur + PAUSE
    sil = os.path.join(tmp, "sil.mp3")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(PAUSE),
                    "-c:a", "libmp3lame", "-b:a", "64k", sil], check=True)
    lst = os.path.join(tmp, "voz.txt")
    Path(lst).write_text("".join(f"file '{p}'\nfile '{sil}'\n" for p in parts))
    voz = os.path.join(tmp, "voz.mp3")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "24000", voz], check=True)
    return voz, timeline, (all_words, breaks), t


# ── 3. Render ─────────────────────────────────────────────────────────────────
def render(scenes, timeline, words, total, out_mp4, voz):
    words, breaks = words
    groups = he.group_words(words, 3, breaks)
    renderers = [he.SceneRenderer(sc, i, e - s) for i, (sc, (s, e)) in enumerate(zip(scenes, timeline))]
    n_frames = int(total * he.FPS) + 1
    # música ambiente suave generada (sin derechos de autor) + voz
    cmd = [FFMPEG, "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{he.W}x{he.H}", "-r", str(he.FPS), "-i", "-",
           "-i", voz,
           "-f", "lavfi", "-t", f"{total:.2f}", "-i",
           "anoisesrc=color=brown:amplitude=0.05:sample_rate=24000,lowpass=f=400,volume=0.6",
           "-f", "lavfi", "-t", f"{total:.2f}", "-i",
           "sine=frequency=55:sample_rate=24000,volume=0.05",
           "-filter_complex", "[2:a][3:a]amix=inputs=2,volume=0.5[amb];[1:a][amb]amix=inputs=2:duration=first:weights=1 0.35[a]",
           "-map", "0:v", "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    si = 0
    for f in range(n_frames):
        t = f / he.FPS
        while si < len(timeline) - 1 and t >= timeline[si][1]:
            si += 1
        s0 = timeline[si][0]
        img = renderers[si].frame(t - s0)
        XF = 0.28                                   # transición suave entre escenas
        if si > 0 and t - s0 < XF:
            prev = renderers[si - 1].frame(timeline[si - 1][1] - timeline[si - 1][0])
            img = Image.blend(prev, img, (t - s0) / XF)
        he.draw_captions(img, groups, t)
        he.draw_watermark(img)
        proc.stdin.write(img.convert("RGB").tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg falló al codificar")


def main():
    print(f"\n{'=' * 56}\n  IA al Día — HISTORIA ANIMADA {datetime.now():%Y-%m-%d %H:%M}"
          f"{'  [DRY RUN]' if DRY_RUN else ''}\n{'=' * 56}")
    topic = pick_topic()
    print(f"[1/4] Historia: {topic or '(Gemini elige)'}")
    reuse = os.environ.get("HISTORIA_JSON", "")
    story = json.loads(Path(reuse).read_text()) if reuse else write_story(topic)
    scenes = story["escenas"]
    print(f"      {story['titulo']} | {len(scenes)} escenas | {sum(len(e['texto'].split()) for e in scenes)} palabras")
    with tempfile.TemporaryDirectory() as tmp:
        print("[2/4] Voz con tiempos por palabra...")
        voz, timeline, words, total = build_voice(scenes, tmp)
        print(f"      {total:.1f}s | {len(words[0])} palabras sincronizadas")
        print("[3/4] Animando y codificando...")
        t0 = time.time()
        out = os.path.join(tmp, "historia.mp4")
        render(scenes, timeline, words, total, out, voz)
        print(f"      Render: {time.time() - t0:.0f}s")
        OUT.mkdir(exist_ok=True)
        shutil.copy(out, OUT / "historia.mp4")
        (OUT / "historia.json").write_text(json.dumps(story, ensure_ascii=False, indent=2))
    print(f"[4/4] Listo → {OUT / 'historia.mp4'}")
    if DRY_RUN:
        return
    titulo = story["titulo"][:95]
    desc = (f"{story.get('descripcion', '')}\n\n"
            "📚 Historias reales contadas en 1 minuto. Nueva historia todos los días.\n"
            "▶️ Fútbol, GTA y Chile al día: https://youtube.com/@iaaldia-i\n\n#Shorts #Historias #DatosCuriosos")
    tags = ["historias", "datos curiosos", "historias reales", "curiosidades", "anecdotas", "shorts",
            "historia en 1 minuto", "sabias que", "iaaldia"] + [w.strip("#") for w in story.get("descripcion", "").split() if w.startswith("#")][:6]
    vid = upload_youtube(str(OUT / "historia.mp4"), titulo, desc, tags)
    print(f"      YouTube: https://youtube.com/shorts/{vid}")
    try:
        from telegram_send import send_video_for_tiktok
        send_video_for_tiktok(str(OUT / "historia.mp4"), titulo, story.get("descripcion", ""),
                              "#historias #datoscuriosos #curiosidades #fyp")
    except Exception as e:
        print(f"      Telegram: {str(e)[:60]}")
    done = json.loads(HIST_FILE.read_text()) if HIST_FILE.exists() else []
    HIST_FILE.write_text(json.dumps(done + [topic or story.get("tema_corto", story["titulo"])], ensure_ascii=False, indent=2))


def upload_youtube(path, title, desc, tags):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    tok = BASE / "token.json"
    creds = Credentials.from_authorized_user_file(str(tok), ["https://www.googleapis.com/auth/youtube"])
    if not creds.valid:
        creds.refresh(Request()); tok.write_text(creds.to_json())
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": title, "description": desc[:4900], "tags": tags[:30],
                        "categoryId": "27", "defaultLanguage": "es", "defaultAudioLanguage": "es"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    for attempt in range(4):
        try:
            req = yt.videos().insert(part="snippet,status", body=body,
                                     media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True))
            resp = None
            while resp is None:
                _, resp = req.next_chunk()
            return resp["id"]
        except Exception as e:
            if attempt == 3: raise
            print(f"      Upload reintento {attempt + 1}: {str(e)[:60]}"); time.sleep(10 * (attempt + 1))


if __name__ == "__main__":
    main()
