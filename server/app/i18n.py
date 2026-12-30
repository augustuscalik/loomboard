"""Language: the source text is English, the other languages are in locales/<code>.json.

The request language is picked from the cookie (dil) or the Accept-Language header and holds for the whole request (contextvar);
background jobs born from a request (e.g. a Claude reply) carry the same language. Text going to someone else (a notification) is written in the recipient's language.

t("Saved")                         -> translation, or the English if there is none
t("Hello {name}", name=x)          -> placeholders
t("Order##part status")            -> what follows ## is context for the translator only
tn("{n} part", "{n} parts", n)     -> singular/plural; in the dictionary the key is the plural form, the value is text or [singular, plural]
In all of them the language can be given explicitly with lang="tr".
"""
import json
import re
from contextvars import ContextVar
from pathlib import Path

from . import config

LANGS = ("en", "tr", "de", "es", "fr")
NAMES = {"en": "English", "tr": "Turkish", "de": "German", "es": "Spanish", "fr": "French"}
_dir = Path(__file__).parent / "locales"
_D = {code: json.loads((_dir / f"{code}.json").read_text("utf-8")) for code in LANGS if (_dir / f"{code}.json").exists()}
cur: ContextVar[str] = ContextVar("dil", default="")


def norm(code: str | None) -> str:
    code = (code or "")[:2].lower()
    return code if code in LANGS else ""


def lang() -> str:
    return cur.get() or config.LANG


def pick(cookie: str | None, accept: str | None) -> str:
    for part in [cookie or ""] + [p.split(";")[0].strip() for p in (accept or "").split(",")]:
        if norm(part):
            return norm(part)
    return config.LANG


def _fill(s: str, v: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(v[m[1]]) if m[1] in v else m[0], s) if v else s


def t(key: str, lang: str | None = None, **v) -> str:
    e = _D.get(norm(lang) or globals()["lang"](), {}).get(key)
    if isinstance(e, list):
        e = e[-1]
    return _fill(e or key.split("##")[0], v)


def tn(one: str, other: str, n, lang: str | None = None, **v) -> str:
    code = norm(lang) or globals()["lang"]()
    single = n in (0, 1) if code == "fr" else n == 1
    e = _D.get(code, {}).get(other)
    if isinstance(e, list):
        e = e[0 if single else -1]
    return _fill(e or (one if single else other).split("##")[0], {"n": n, **v})
