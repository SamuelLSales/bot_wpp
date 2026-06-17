"""
logger.py — Configuração centralizada de logging.

Produz saída simultânea no console (colorida) e em arquivo rotativo.
"""
import logging
import sys
from logging.handlers import RotatingFileHandler

import config

# ── Formatadores ─────────────────────────────────────────────────────────────
_FMT_FILE    = "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
_FMT_CONSOLE = "%(asctime)s | %(levelname)-8s | %(message)s"
_DATE_FMT    = "%Y-%m-%d %H:%M:%S"


def get_logger(name: str) -> logging.Logger:
    """
    Retorna um logger configurado.

    Uso:
        from logger import get_logger
        log = get_logger(__name__)
        log.info("Mensagem")
    """
    logger = logging.getLogger(name)

    # Evita adicionar handlers duplicados se o logger já foi configurado
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))

    # ── Handler de arquivo (rotativo, 5 MB × 5 backups) ──────────────────────
    fh = RotatingFileHandler(
        config.LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    fh.setFormatter(logging.Formatter(_FMT_FILE, datefmt=_DATE_FMT))
    logger.addHandler(fh)

    # ── Handler de console ────────────────────────────────────────────────────
    # Força a codificação UTF-8 no console para suportar emojis no Windows
    stream = sys.stdout
    if sys.platform == 'win32':
        import io
        stream = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    
    ch = logging.StreamHandler(stream)
    ch.setFormatter(logging.Formatter(_FMT_CONSOLE, datefmt=_DATE_FMT))
    logger.addHandler(ch)

    # Não propaga para o root logger (evita duplicação)
    logger.propagate = False

    return logger
