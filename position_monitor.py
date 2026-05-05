"""
position_monitor.py — Monitor de posições abertas no MT5.

Roda em background (thread daemon) e detecta quando uma posição
gerenciada pelo bot é fechada (TP, SL ou manual). Ao detectar o
fechamento, registra no CSV o resultado em R$ e em %.
"""
import csv
import os
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

import MetaTrader5 as mt5

from logger import get_logger

log = get_logger("position_monitor")

# ── Estado interno ────────────────────────────────────────────────────────────
# ticket → {symbol, entry_price, volume, capital_r, option_type, target, stop}
_tracked: dict[int, dict] = {}
_lock = threading.Lock()

_POLL_INTERVAL_SECONDS = 30   # Verifica a cada 30 segundos
_CSV_FILE = "operacoes.csv"

_FIELDNAMES = [
    "timestamp", "action", "symbol", "success", "ticket",
    "price_ref", "option_type", "volume", "capital_r",
    "result_r", "result_pct", "message",
]


# ═════════════════════════════════════════════════════════════════════════════
# API pública
# ═════════════════════════════════════════════════════════════════════════════

def track_position(ticket: int, symbol: str, entry_price: float,
                   volume: float, option_type: str = "",
                   target: Optional[float] = None,
                   stop: Optional[float] = None) -> None:
    """Registra uma posição aberta para ser monitorada."""
    capital_r = round(entry_price * volume, 2)
    with _lock:
        _tracked[ticket] = {
            "symbol":      symbol,
            "entry_price": entry_price,
            "volume":      volume,
            "capital_r":   capital_r,
            "option_type": option_type,
            "target":      target,
            "stop":        stop,
            "open_time":   datetime.now(),
        }
    log.info(
        "📊 Monitorando posição | Ticket: %d | %s | Vol: %.0f | Capital: R$ %.2f",
        ticket, symbol, volume, capital_r,
    )


def log_open_to_csv(ticket: int, symbol: str, entry_price: float,
                    volume: float, option_type: str,
                    target: Optional[float], stop: Optional[float],
                    message: str) -> None:
    """Registra a abertura da ordem no CSV com todos os campos."""
    capital_r = round(entry_price * volume, 2)
    _write_csv_row({
        "timestamp":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action":      "OPEN",
        "symbol":      symbol,
        "success":     True,
        "ticket":      ticket,
        "price_ref":   entry_price,
        "option_type": option_type,
        "volume":      int(volume),
        "capital_r":   f"{capital_r:.2f}",
        "result_r":    "",
        "result_pct":  "",
        "message":     message,
    })


def log_open_failed_to_csv(symbol: str, price: float, option_type: str, message: str) -> None:
    """Registra uma tentativa de abertura que falhou."""
    _write_csv_row({
        "timestamp":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action":      "OPEN_FAILED",
        "symbol":      symbol,
        "success":     False,
        "ticket":      "",
        "price_ref":   price,
        "option_type": option_type,
        "volume":      "",
        "capital_r":   "",
        "result_r":    "",
        "result_pct":  "",
        "message":     message,
    })


# ═════════════════════════════════════════════════════════════════════════════
# Monitor interno
# ═════════════════════════════════════════════════════════════════════════════

def start() -> None:
    """Inicia o monitor em thread daemon."""
    t = threading.Thread(target=_loop, daemon=True, name="PositionMonitor")
    t.start()
    log.info("📊 Monitor de posições iniciado (verificação a cada %ds)", _POLL_INTERVAL_SECONDS)


def _loop() -> None:
    """Loop principal do monitor."""
    while True:
        time.sleep(_POLL_INTERVAL_SECONDS)
        try:
            _check_closed_positions()
        except Exception as exc:
            log.error("Erro no monitor de posições: %s", exc)


def _check_closed_positions() -> None:
    """Verifica se alguma posição monitorada foi fechada."""
    with _lock:
        tickets = list(_tracked.keys())

    if not tickets:
        return

    # Conjunto de tickets ainda abertos no MT5
    open_mt5 = mt5.positions_get()
    open_tickets = {p.ticket for p in open_mt5} if open_mt5 else set()

    for ticket in tickets:
        if ticket not in open_tickets:
            with _lock:
                info = _tracked.pop(ticket, None)
            if info:
                _handle_closed_position(ticket, info)


def _handle_closed_position(ticket: int, info: dict) -> None:
    """Obtém o resultado de uma posição fechada e registra no CSV."""
    result_r    = _get_profit_from_history(ticket)
    capital_r   = info["capital_r"]
    result_pct  = (result_r / capital_r * 100) if capital_r else 0.0
    exit_price  = _get_exit_price_from_history(ticket)

    icon = "✅" if result_r >= 0 else "🔴"
    log.info(
        "%s Posição fechada | %s | Ticket: %d | Resultado: R$ %.2f (%.2f%%)",
        icon, info["symbol"], ticket, result_r, result_pct,
    )

    _write_csv_row({
        "timestamp":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action":      "CLOSE",
        "symbol":      info["symbol"],
        "success":     True,
        "ticket":      ticket,
        "price_ref":   exit_price or "",
        "option_type": info["option_type"],
        "volume":      int(info["volume"]),
        "capital_r":   f"{capital_r:.2f}",
        "result_r":    f"{result_r:.2f}",
        "result_pct":  f"{result_pct:.2f}%",
        "message":     f"Fechado em {exit_price or 'N/A'} | {icon} R$ {result_r:.2f}",
    })


def _get_profit_from_history(ticket: int) -> float:
    """Soma o lucro de todos os deals relacionados ao ticket (posição)."""
    try:
        deals = mt5.history_deals_get(position=ticket)
        if deals:
            return round(sum(d.profit for d in deals), 2)
    except Exception as exc:
        log.error("Erro ao buscar histórico do ticket %d: %s", ticket, exc)
    return 0.0


def _get_exit_price_from_history(ticket: int) -> Optional[float]:
    """Retorna o preço de saída da posição."""
    try:
        deals = mt5.history_deals_get(position=ticket)
        if deals:
            for d in deals:
                if d.entry == mt5.DEAL_ENTRY_OUT:
                    return d.price
    except Exception:
        pass
    return None


# ═════════════════════════════════════════════════════════════════════════════
# Utilitário CSV
# ═════════════════════════════════════════════════════════════════════════════

def _write_csv_row(row: dict) -> None:
    """Escreve uma linha no CSV, criando o header se necessário."""
    try:
        file_exists = os.path.isfile(_CSV_FILE)
        with open(_CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=_FIELDNAMES, extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)
    except Exception as exc:
        log.error("Erro ao escrever no CSV: %s", exc)
