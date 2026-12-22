"""
dedup.py — Evita publicar temas repetidos.

Compara un título/tema contra los videos publicados en los últimos N días
(memory.json, que el learning loop sincroniza con YouTube varias veces al día).
Dos textos se consideran el mismo tema si comparten >= 2 palabras significativas
(ej. "NETFLIX ficha al MUNDIAL" vs "NETFLIX HACE HISTORIA: El Mundial 2026").
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

MEMORY_FILE = Path(__file__).parent / "memory.json"
DEDUP_DAYS = 7
MIN_SHARED = 2

_STOP = {
    "para", "pero", "como", "porque", "sobre", "entre", "desde", "hasta", "hace", "hacer",
    "este", "esta", "estos", "estas", "todo", "todos", "nadie", "nada", "solo", "cuando",
    "donde", "quien", "que", "con", "sin", "los", "las", "del", "una", "uno", "por",
    "mas", "muy", "hoy", "ya", "asi", "sus", "son", "fue", "ser", "tiene", "tras",
    "historia", "verdad", "shock", "impacto", "viral", "revienta", "explota", "sacude",
    "rompe", "increible", "nuevo", "nueva", "parte", "shorts", "noticia", "noticias",
    "sorteo", "octavos", "cuartos", "semifinal", "semifinales", "final", "ficha", "fichaje",
    "partido", "goles", "equipo", "mercado", "temporada", "renueva", "contra", "futbol",
    "liga", "copa", "club", "jugador", "jugadores", "gana", "pierde", "elimina", "europa",
    "2025", "2026", "2027", "the", "and", "with", "this", "that", "from", "just",
}


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFKD", word.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return w


# Nombres compuestos que deben contar como UNA sola palabra
_COMPOUNDS = [
    "real madrid", "atletico madrid", "atletico de madrid", "manchester city", "manchester united",
    "bayern munich", "paris saint germain", "inter miami", "inter de milan", "boca juniors",
    "river plate", "champions league", "copa america", "copa libertadores", "copa sudamericana",
    "premier league", "la liga", "serie a", "copa del rey", "copa de francia", "vinicius jr",
]


def keywords(text: str) -> set:
    t = _norm(text or "")
    for c in _COMPOUNDS:
        t = t.replace(c, c.replace(" ", ""))
    words = re.findall(r"\w+", t)
    out = set()
    for w in words:
        n = _norm(w)
        if len(n) >= 4 and n not in _STOP and not n.isdigit():
            out.add(n)
    return out


def recent_titles(days: int = DEDUP_DAYS) -> list:
    try:
        videos = json.loads(MEMORY_FILE.read_text()).get("videos", [])
    except Exception:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for v in videos:
        try:
            pub = datetime.fromisoformat(v["published"].replace("Z", "+00:00"))
        except Exception:
            continue
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        if pub >= cutoff:
            out.append(v.get("titulo", ""))
    return out


def find_repeat(text: str, titles: list = None):
    """Devuelve el título previo que coincide con `text`, o None si es tema nuevo."""
    titles = recent_titles() if titles is None else titles
    kw = keywords(text)
    if not kw:
        return None
    for t in titles:
        if len(kw & keywords(t)) >= MIN_SHARED:
            return t
    return None


def filter_headlines(headlines: list, titles: list = None) -> list:
    titles = recent_titles() if titles is None else titles
    return [h for h in headlines if not find_repeat(h, titles)]
