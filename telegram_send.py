"""
telegram_send.py — Envía el video final al bot de Telegram, listo para subirlo a TikTok desde el celular.
Usa los secrets TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID (ya existen en el repo).
"""
import os
import requests


def send_video_for_tiktok(video_path: str, titulo: str, descripcion: str = "", hashtags: str = "") -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("      Telegram: sin TELEGRAM_BOT_TOKEN/CHAT_ID — no se envía")
        return False
    if not os.path.exists(video_path) or os.path.getsize(video_path) > 49 * 1024 * 1024:
        print("      Telegram: archivo inexistente o > 49 MB")
        return False
    texto_tiktok = f"{titulo}\n\n{descripcion}\n{hashtags}".strip()
    caption = ("🎬 <b>Listo para TikTok</b> (@iaaldia.cl)\n"
               "Copia el texto de abajo, sube el video y elige un audio en tendencia a volumen bajo.\n\n"
               f"<code>{_esc(texto_tiktok)[:850]}</code>")
    try:
        with open(video_path, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendVideo",
                              data={"chat_id": chat, "caption": caption, "parse_mode": "HTML",
                                    "supports_streaming": "true"},
                              files={"video": ("short.mp4", f, "video/mp4")}, timeout=180)
        ok = r.ok and r.json().get("ok")
        print(f"      Telegram: {'video enviado ✓' if ok else 'error ' + r.text[:120]}")
        return bool(ok)
    except Exception as e:
        print(f"      Telegram: error {str(e)[:100]}")
        return False


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
