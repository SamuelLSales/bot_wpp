"""
parser_texto.py — Extrai dados de sinais enviados como TEXTO no WhatsApp.

Formato esperado:
    ⚠️ ALERTA DE RECOMENDAÇÃO DE COMPRA
    🔎 Código da Opção: VALEQ794
    Preço de Entrada: 1,98
    📊 Tipo de Opção: PUT
    Vencimento :15/05/2026
    Primeiro Alvo 🎯 2,18
    Segundo Alvo  🎯 2,39
    Terceiro Alvo 🎯 2,63
    🛑 Stop: 1,38

Retorna um dicionário padronizado:
    {
        "symbol":      str,         # ex: "VALEQ794"
        "price":       float,       # ex: 1.98
        "option_type": str,         # "CALL" ou "PUT"
        "target":      float|None,  # Primeiro Alvo (usado como TP no MT5)
        "target2":     float|None,  # Segundo Alvo (informativo)
        "target3":     float|None,  # Terceiro Alvo (informativo)
        "stop":        float|None,  # Stop Loss
        "expiry":      str|None,    # Vencimento (ex: "15/05/2026")
        "source":      "text",
        "raw":         str,         # texto original
    }
"""

import re
from typing import Optional

from logger import get_logger

log = get_logger(__name__)

# ── Padrões regex ─────────────────────────────────────────────────────────────

_RE_HEADER = re.compile(
    r"ALERTA\s+DE\s+RECOMENDA[ÇC][AÃ]O\s+DE\s+COMPRA",
    re.IGNORECASE,
)

_RE_SYMBOL = re.compile(
    r"(?:C[oó]digo\s+da\s+Op[cç][aã]o\s*[:\-]?\s*)[^\w]*([A-Z]{4,5}\d{1,6})",
    re.IGNORECASE,
)

_RE_PRICE = re.compile(
    r"(?:Pre[cç]o\s+de\s+Entrada\s*[:\-]?\s*)[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)

_RE_TYPE = re.compile(
    r"(?:Tipo\s+de\s+Op[cç][aã]o\s*[:\-]?\s*)[^\w]*(CAL|CALL|PUT)",
    re.IGNORECASE,
)

# Alvos: captura individualmente Primeiro / Segundo / Terceiro
_RE_FIRST_TARGET = re.compile(
    r"(?:Primeiro\s+Alvo|Alvo\s*1?)\s*[:\-🎯\s]*[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)
_RE_SECOND_TARGET = re.compile(
    r"(?:Segundo\s+Alvo|Alvo\s*2)\s*[:\-🎯\s]*[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)
_RE_THIRD_TARGET = re.compile(
    r"(?:Terceiro\s+Alvo|Alvo\s*3)\s*[:\-🎯\s]*[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)
# Fallback: "Alvo" simples sem prefixo ordinal
_RE_TARGET_FALLBACK = re.compile(
    r"\bAlvo\b\s*[:\-🎯\s]*[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)

_RE_STOP = re.compile(
    r"(?:Stop\s*[:\-]?\s*)[^\d]*([\d]+[,\.][\d]+)",
    re.IGNORECASE,
)

_RE_EXPIRY = re.compile(
    r"(?:Vencimento\s*[:\-]?\s*)(\d{1,2}/\d{1,2}/\d{2,4})",
    re.IGNORECASE,
)


def _to_float(raw: str) -> Optional[float]:
    """Converte string numérica (vírgula ou ponto) para float."""
    if raw is None:
        return None
    return float(raw.replace(",", "."))


def parse_text_signal(text: str) -> Optional[dict]:
    """
    Analisa uma mensagem de texto e retorna o dicionário de sinal.
    Retorna None se o texto não for reconhecido como alerta válido.
    """
    if not text:
        return None

    if not _RE_HEADER.search(text):
        log.debug("Texto sem cabeçalho de ALERTA — ignorado.")
        return None

    # ── Extração dos campos ───────────────────────────────────────────────────
    symbol_match  = _RE_SYMBOL.search(text)
    price_match   = _RE_PRICE.search(text)
    type_match    = _RE_TYPE.search(text)
    stop_match    = _RE_STOP.search(text)
    expiry_match  = _RE_EXPIRY.search(text)

    # Alvos — tenta específicos primeiro, depois fallback
    first_match   = _RE_FIRST_TARGET.search(text)
    second_match  = _RE_SECOND_TARGET.search(text)
    third_match   = _RE_THIRD_TARGET.search(text)
    if not first_match:
        first_match = _RE_TARGET_FALLBACK.search(text)

    if not symbol_match or not price_match:
        log.warning("Sinal de texto reconhecido mas sem símbolo/preço. Conteúdo: %s", text[:200])
        return None

    symbol = symbol_match.group(1).upper()
    price  = _to_float(price_match.group(1))

    raw_type    = type_match.group(1).upper() if type_match else "CALL"
    option_type = "CALL" if raw_type in ("CAL", "CALL") else "PUT"

    target  = _to_float(first_match.group(1))  if first_match  else None
    target2 = _to_float(second_match.group(1)) if second_match else None
    target3 = _to_float(third_match.group(1))  if third_match  else None
    stop    = _to_float(stop_match.group(1))   if stop_match   else None
    expiry  = expiry_match.group(1)            if expiry_match else None

    signal = {
        "symbol":      symbol,
        "price":       price,
        "option_type": option_type,
        "target":      target,   # Primeiro Alvo → usado como TP no MT5
        "target2":     target2,
        "target3":     target3,
        "stop":        stop,
        "expiry":      expiry,
        "source":      "text",
        "raw":         text,
    }

    log.info(
        "✅ Sinal extraído | %s | %s | Entrada: %.2f | Alvos: %s / %s / %s | Stop: %s | Venc: %s",
        symbol, option_type, price, target, target2, target3, stop, expiry,
    )

    return signal
