"""
webhook_handler.py — Processamento de notificações recebidas da Green-API.

Lógica simplificada:
  - Apenas mensagens de texto do remetente configurado são processadas
  - Apenas o formato "ALERTA DE RECOMENDAÇÃO DE COMPRA" dispara uma ordem
  - Sem IA, sem CLOSE/REVERSE automático — gerenciamento de posições manual (MT5 no celular)
  - Filtros: remetente autorizado, horário de mercado B3 (10:00–17:25 BRT), mensagens recentes (<120s)
"""

import re
import time
from datetime import datetime, timezone, timedelta
from typing import Optional

from logger import get_logger
import config
import greenapi_client as wpp
from parser_texto import parse_text_signal
from mt5_executor import execute_mt5_order

log = get_logger(__name__)

# Fuso horário de Brasília (UTC-3)
_BRT = timezone(timedelta(hours=-3))

# ── Controle de anti-duplicação ───────────────────────────────────────────────
_recent_signals: dict[str, float] = {}   # symbol → timestamp da última execução
_DEDUP_WINDOW_SECONDS = 60


def _is_duplicate(symbol: str) -> bool:
    last_ts = _recent_signals.get(symbol)
    if last_ts and (time.time() - last_ts) < _DEDUP_WINDOW_SECONDS:
        log.warning("⚠️  Sinal duplicado ignorado: %s (último há %.0f s)", symbol, time.time() - last_ts)
        return True
    return False


def _mark_executed(symbol: str) -> None:
    _recent_signals[symbol] = time.time()


# ── Verificação de horário de mercado (B3) ────────────────────────────────────
def _is_market_open() -> bool:
    """Retorna True se o horário atual estiver dentro do pregão de opções B3."""
    now_brt = datetime.now(_BRT)

    # Ignora fins de semana
    if now_brt.weekday() >= 5:  # 5=sábado, 6=domingo
        return False

    open_time  = now_brt.replace(hour=config.MARKET_OPEN_HOUR,  minute=config.MARKET_OPEN_MIN,  second=0, microsecond=0)
    close_time = now_brt.replace(hour=config.MARKET_CLOSE_HOUR, minute=config.MARKET_CLOSE_MIN, second=0, microsecond=0)

    return open_time <= now_brt <= close_time


# ═════════════════════════════════════════════════════════════════════════════
# Processamento principal
# ═════════════════════════════════════════════════════════════════════════════

def process_notification(payload: dict) -> Optional[dict]:
    """
    Processa uma notificação recebida da Green-API.
    Só age em alertas completos de compra, enviados pelo remetente autorizado,
    dentro do horário de mercado e com menos de 120 segundos de idade.
    """
    # ── 1. Filtrar tipo de evento ─────────────────────────────────────────────
    webhook_type = payload.get("typeWebhook", "")
    if webhook_type != "incomingMessageReceived":
        log.debug("Evento ignorado (tipo: %s)", webhook_type)
        return None

    # ── 2. Filtrar mensagens antigas (buffer da Green-API ao reiniciar) ───────
    msg_timestamp = payload.get("timestamp")
    if msg_timestamp:
        age = int(time.time()) - msg_timestamp
        if age > 120:
            log.warning("⏳ Mensagem ignorada — muito antiga (%d s atrás).", age)
            return None

    # ── 3. Verificar grupo alvo ───────────────────────────────────────────────
    sender_data = payload.get("senderData", {})
    chat_id     = sender_data.get("chatId", "")
    sender      = sender_data.get("sender", "")       # Ex: "5515997320962@c.us"
    sender_name = sender_data.get("senderName", "Desconhecido")

    if chat_id != config.TARGET_GROUP_ID:
        log.debug("Chat ignorado: %s", chat_id)
        return None

    # ── 4. Filtrar por remetente autorizado ───────────────────────────────────
    if config.SIGNAL_SENDER_PHONE:
        # O sender vem no formato "5515997320962@c.us"
        sender_number = sender.replace("@c.us", "").replace("@s.whatsapp.net", "")
        if sender_number != config.SIGNAL_SENDER_PHONE:
            log.debug("Remetente não autorizado ignorado: %s (%s)", sender_name, sender_number)
            return None

    log.info("📨 Mensagem autorizada | De: %s (%s)", sender_name, sender)

    # ── 5. Verificar horário de mercado ───────────────────────────────────────
    if not _is_market_open():
        now_brt = datetime.now(_BRT)
        log.info(
            "🕐 Fora do horário de mercado (%s BRT). Mensagem ignorada.",
            now_brt.strftime("%H:%M"),
        )
        return None

    # ── 6. Extrair texto da mensagem ──────────────────────────────────────────
    message_data = payload.get("messageData", {})
    msg_type     = message_data.get("typeMessage", "")

    # Imagens são ignoradas
    if msg_type == "imageMessage":
        log.debug("Imagem recebida — ignorada.")
        return None

    extracted_text = ""
    if msg_type == "textMessage":
        extracted_text = message_data.get("textMessageData", {}).get("textMessage", "")
    elif msg_type == "extendedTextMessage":
        extracted_text = message_data.get("extendedTextMessageData", {}).get("text", "")

    if not extracted_text:
        log.debug("Nenhum texto extraído.")
        return None

    log.info("Texto recebido: %s", extracted_text[:200])

    # ── 7. Tentar extrair sinal de alerta de compra ───────────────────────────
    signal = parse_text_signal(extracted_text)

    if not signal:
        log.debug("Mensagem não é um alerta de compra — ignorada.")
        return None

    # ── 8. Anti-duplicação ────────────────────────────────────────────────────
    symbol = signal["symbol"]
    if _is_duplicate(symbol):
        return None

    log.info(
        "🚀 Executando | Símbolo: %s | Tipo: %s | Preço: %.2f | Alvo1: %s | Stop: %s",
        symbol,
        signal.get("option_type"),
        signal.get("price", 0),
        signal.get("target"),
        signal.get("stop"),
    )

    # ── 9. Enviar ordem ao MT5 ────────────────────────────────────────────────
    result = execute_mt5_order(signal)
    _mark_executed(symbol)

    icon = "✅" if result["success"] else "❌"
    wpp.send_text_to_self(
        f"{icon} BOT — ORDEM ENVIADA\n"
        f"Símbolo: {symbol}\n"
        f"Tipo: {signal.get('option_type')}\n"
        f"Preço ref: {signal.get('price', 0):.2f}\n"
        f"Alvo 1: {signal.get('target', 'N/A')}\n"
        f"Stop: {signal.get('stop', 'N/A')}\n"
        f"Resultado: {result['message']}"
    )

    return result
