"""
telegram_send.py — Envía el video final al bot de Telegram, listo para subirlo a TikTok desde el celular.
Incluye: texto para TikTok (gancho + descripción) + hashtags sugeridos + tendencias del día en Chile.
Usa los secrets TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID y GEMINI_API_KEY (ya existen en el repo).
"""
import os
import re
import json
from pathlib import Path

import requests

BASE = Path(__file__).parent
DISCOVERY = ["#parati", "#fyp", "#viral"]


def _gemini_key():
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    if k:
        return k
    env = BASE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip()
    return ""


def trending_chile(n=12):
    """Tendencias de búsqueda del día en Chile (Google Trends RSS, gratis)."""
    try:
        r = requests.get("https://trends.google.com/trending/rss?geo=CL", timeout=15,
                         headers={"User-Agent": "Mozilla/5.0"})
        return re.findall(r"<title>([^<]+)</title>", r.text)[1:n + 1]
    except Exception:
        return []


def build_tiktok_caption(titulo, descripcion="", hashtags_base="", tendencias=None):
    """Devuelve (texto_para_copiar, hashtags_list). Gemini si está disponible; si no, fallback fijo."""
    tendencias = tendencias if tendencias is not None else trending_chile()
    base_tags = [h for h in re.findall(r"#\w+", f"{descripcion} {hashtags_base}")]
    key = _gemini_key()
    if key:
        try:
            from google import genai
            client = genai.Client(api_key=key)
            desc_limpia = re.sub(r"#\w+", "", descripcion).strip()
            prompt = f"""Escribe el texto para publicar este video en TikTok (cuenta @iaaldia.cl, público Chile/LATAM).
TÍTULO DEL VIDEO: {titulo}
DESCRIPCIÓN: {desc_limpia}
TENDENCIAS DE HOY EN CHILE (Google): {json.dumps(tendencias, ensure_ascii=False)}

Reglas:
- "texto": 1-2 frases cortas que generen curiosidad (máx 150 caracteres), con 1-2 emojis. Sin decir "link en bio".
- "hashtags": 7 a 9 en total, en minúsculas y sin tildes: 2-3 de descubrimiento (#parati #fyp #viral),
  3-4 específicos del tema, 1-2 de Chile/LATAM. Agrega una tendencia de hoy SOLO si tiene relación real con el video.
- "tendencias_relacionadas": lista de las tendencias de hoy que se relacionan con el video (puede ser vacía).
Responde SOLO JSON: {{"texto": "...", "hashtags": ["#..."], "tendencias_relacionadas": []}}"""
            r = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            t = r.text.strip()
            data = json.loads(t[t.find("{"): t.rfind("}") + 1])
            tags = [h if h.startswith("#") else "#" + h for h in data.get("hashtags", [])][:9]
            if data.get("texto") and len(tags) >= 5:
                return data["texto"].strip(), tags, data.get("tendencias_relacionadas", [])
        except Exception as e:
            print(f"      Caption TikTok (Gemini) falló, uso fallback: {str(e)[:60]}")
    tags = list(dict.fromkeys([t.lower() for t in base_tags] + DISCOVERY + ["#chile", "#latam"]))[:9]
    return titulo, tags, []


def send_video_for_tiktok(video_path: str, titulo: str, descripcion: str = "", hashtags: str = "") -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("      Telegram: sin TELEGRAM_BOT_TOKEN/CHAT_ID — no se envía")
        return False
    if not os.path.exists(video_path) or os.path.getsize(video_path) > 49 * 1024 * 1024:
        print("      Telegram: archivo inexistente o > 49 MB")
        return False

    tendencias = trending_chile()
    texto, tags, relacionadas = build_tiktok_caption(titulo, descripcion, hashtags, tendencias)
    copiar = f"{texto}\n\n{' '.join(tags)}"
    caption = (f"🎬 <b>Listo para TikTok</b> — {_esc(titulo)}\n\n"
               f"📋 <b>Texto para copiar</b> (toca para copiar):\n<code>{_esc(copiar)}</code>")
    if relacionadas:
        caption += f"\n\n🔥 Relacionado con tendencias de hoy: {_esc(', '.join(relacionadas[:3]))}"
    caption += "\n\n🎵 Tip: agrega un audio en tendencia al 5-10% de volumen."
    try:
        with open(video_path, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendVideo",
                              data={"chat_id": chat, "caption": caption[:1020], "parse_mode": "HTML",
                                    "supports_streaming": "true"},
                              files={"video": ("short.mp4", f, "video/mp4")}, timeout=180)
        ok = r.ok and r.json().get("ok")
        print(f"      Telegram: {'video enviado ✓' if ok else 'error ' + r.text[:120]}")
        # Tendencias generales del día en un mensaje aparte (informativo, para ideas)
        if ok and tendencias:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "parse_mode": "HTML", "disable_notification": "true",
                                "text": "📈 <b>Tendencias de hoy en Chile</b> (Google):\n" +
                                        "\n".join(f"• {_esc(x)}" for x in tendencias[:10])}, timeout=30)
        return bool(ok)
    except Exception as e:
        print(f"      Telegram: error {str(e)[:100]}")
        return False


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
