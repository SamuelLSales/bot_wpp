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
from datetime import datetime, timedelta, timezone, time as dt_time
from typing import Optional

import MetaTrader5 as mt5

import config
from logger import get_logger

log = get_logger("position_monitor")

# Fuso horário de Brasília (UTC-3)
_BRT = timezone(timedelta(hours=-3))

# ── Estado interno ────────────────────────────────────────────────────────────
# ticket → {symbol, entry_price, volume, capital_r, option_type, target, stop}
_tracked: dict[int, dict] = {}
_lock = threading.Lock()
_last_auto_close_date: Optional[object] = None

_POLL_INTERVAL_SECONDS = 5   # Verifica a cada 5 segundos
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
    global _last_auto_close_date
    if config.AUTO_CLOSE_ENABLED:
        now_brt = datetime.now(_BRT)
        target_time = dt_time(config.AUTO_CLOSE_HOUR, config.AUTO_CLOSE_MIN)
        if now_brt.time() >= target_time:
            # Se iniciou depois do horário, já considera como "executado" para hoje
            # para evitar encerramento indesejado de posições de teste abertas pós-horário.
            _last_auto_close_date = now_brt.date()
            log.info(
                "⏰ Bot iniciado após o horário de auto-close (%02d:%02d). Auto-close desativado para hoje.",
                config.AUTO_CLOSE_HOUR, config.AUTO_CLOSE_MIN
            )

    t = threading.Thread(target=_loop, daemon=True, name="PositionMonitor")
    t.start()
    log.info("📊 Monitor de posições iniciado (verificação a cada %ds)", _POLL_INTERVAL_SECONDS)


def _loop() -> None:
    """Loop principal do monitor."""
    while True:
        time.sleep(_POLL_INTERVAL_SECONDS)
        try:
            _check_closed_positions()
            _check_auto_close_time()
        except Exception as exc:
            log.error("Erro no monitor de posições: %s", exc)


def _check_auto_close_time() -> None:
    """Verifica se chegou o horário de encerramento automático das operações."""
    global _last_auto_close_date

    if not config.AUTO_CLOSE_ENABLED:
        return

    now_brt = datetime.now(_BRT)

    # Ignora finais de semana
    if now_brt.weekday() >= 5:
        return

    # Horário alvo para fechamento
    target_time = dt_time(config.AUTO_CLOSE_HOUR, config.AUTO_CLOSE_MIN)

    # Se o horário atual for maior ou igual ao horário alvo
    if now_brt.time() >= target_time:
        current_date = now_brt.date()
        # Se ainda não fechamos as operações hoje
        if _last_auto_close_date != current_date:
            log.info(
                "⏰ Horário de fechamento automático atingido (%s BRT). Encerrando todas as operações...",
                now_brt.strftime("%H:%M:%S")
            )

            import mt5_executor as mt5_exec
            try:
                results = mt5_exec.close_all_positions()
                if results:
                    log.info("Resultados do fechamento automático: %s", results)

                    # Notifica via WhatsApp que as ordens foram encerradas automaticamente
                    import greenapi_client as wpp
                    wpp.send_text_to_self(
                        f"⏰ BOT — ENCERRAMENTO AUTOMÁTICO\n"
                        f"Horário limite de {config.AUTO_CLOSE_HOUR:02d}:{config.AUTO_CLOSE_MIN:02d} atingido.\n"
                        f"Todas as operações ativas foram encerradas automaticamente."
                    )
                else:
                    log.info("Nenhuma operação ativa para encerramento automático.")
            except Exception as e:
                log.error("Erro ao executar encerramento automático de posições: %s", e)
            finally:
                _last_auto_close_date = current_date


def _check_closed_positions() -> None:
    """Verifica se alguma posição monitorada foi fechada ou atingiu Stop Loss / Take Profit locais."""
    with _lock:
        tickets = list(_tracked.keys())

    if not tickets:
        return

    # Conjunto de tickets ainda abertos no MT5
    open_mt5 = mt5.positions_get()
    open_positions_by_ticket = {p.ticket: p for p in open_mt5} if open_mt5 else {}

    for ticket in tickets:
        # Se a posição não está mais no MT5 (foi fechada externamente)
        if ticket not in open_positions_by_ticket:
            with _lock:
                info = _tracked.pop(ticket, None)
            if info:
                _handle_closed_position(ticket, info)
        else:
            # Posição ainda aberta - verifica limites locais de SL e TP
            pos = open_positions_by_ticket[ticket]
            with _lock:
                info = _tracked.get(ticket)

            if info:
                symbol = info["symbol"]
                current_price = pos.price_current
                target = info.get("target")
                stop = info.get("stop")

                # Verifica limites (operações são de COMPRA, logo estamos long)
                hit_tp = target is not None and target > 0 and current_price >= target
                hit_sl = stop is not None and stop > 0 and current_price <= stop

                if hit_tp or hit_sl:
                    reason = "TAKE PROFIT (Alvo)" if hit_tp else "STOP LOSS"
                    log.info(
                        "🎯 Limite local atingido | %s | Ticket: %d | Preço Atual: %.2f | Limite: %.2f (%s)",
                        symbol, ticket, current_price, target if hit_tp else stop, reason
                    )
                    
                    import mt5_executor as mt5_exec
                    # Envia ordem para fechar a posição pelo ticket específico
                    res = mt5_exec.close_mt5_position(symbol, ticket=ticket)
                    if res.get("success"):
                        with _lock:
                            _tracked.pop(ticket, None)
                        _handle_closed_position(ticket, info)
                    else:
                        log.error(
                            "❌ Falha ao tentar fechar posição de %s (ticket: %d) automaticamente: %s",
                            symbol, ticket, res.get("message")
                        )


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
