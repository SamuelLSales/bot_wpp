"""
webhook_handler.py — Processamento de notificações recebidas da Green-API.

Lógica:
  - Texto com alerta completo → parser regex extrai TP/SL → executa a ordem
  - Filtros: remetente autorizado, horário de mercado B3 (10:00–17:25 BRT), mensagens <120s
"""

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
# symbol → timestamp da última execução
_recent_signals: dict[str, float] = {}
_DEDUP_WINDOW_SECONDS = 90

# Registrar o momento de inicialização do bot
BOT_STARTUP_TIME = time.time()


def _is_duplicate(symbol: str) -> bool:
    last_ts = _recent_signals.get(symbol)
    if last_ts and (time.time() - last_ts) < _DEDUP_WINDOW_SECONDS:
        log.warning("⚠️  Sinal duplicado: %s (último há %.0f s)", symbol, time.time() - last_ts)
        return True
    return False


def _mark_executed(symbol: str) -> None:
    _recent_signals[symbol] = time.time()


# ── Verificação de horário de mercado (B3) ────────────────────────────────────
def _is_market_open() -> bool:
    now_brt = datetime.now(_BRT)
    if now_brt.weekday() >= 5:
        return False
    open_time  = now_brt.replace(hour=config.MARKET_OPEN_HOUR,  minute=config.MARKET_OPEN_MIN,  second=0, microsecond=0)
    if config.AUTO_CLOSE_ENABLED:
        close_time = now_brt.replace(hour=config.AUTO_CLOSE_HOUR, minute=config.AUTO_CLOSE_MIN, second=0, microsecond=0)
    else:
        close_time = now_brt.replace(hour=config.MARKET_CLOSE_HOUR, minute=config.MARKET_CLOSE_MIN, second=0, microsecond=0)
    return open_time <= now_brt <= close_time


# ═════════════════════════════════════════════════════════════════════════════
# Processamento principal
# ═════════════════════════════════════════════════════════════════════════════

def process_notification(payload: dict) -> Optional[dict]:
    """
    Processa uma notificação recebida da Green-API.
    Focado exclusivamente em alertas de texto.
    """
    # ── 1. Filtrar tipo de evento ─────────────────────────────────────────────
    if payload.get("typeWebhook") != "incomingMessageReceived":
        return None

    # ── 2. Filtrar mensagens antigas ──────────────────────────────────────────
    msg_timestamp = payload.get("timestamp")
    if msg_timestamp:
        age = int(time.time()) - msg_timestamp
        if age > 300:
            # Se a mensagem foi enviada antes do bot ser ligado, ignoramos silenciosamente (backlog)
            # Caso contrário, logamos um warning pois houve atraso na entrega com o bot rodando
            if msg_timestamp < BOT_STARTUP_TIME:
                log.debug("Mensagem antiga do backlog descartada silenciosamente: %d (idade: %d s)", msg_timestamp, age)
            else:
                log.warning("⏳ Mensagem ignorada — muito antiga (%d s).", age)
            return None

    # ── 3. Verificar grupo alvo ───────────────────────────────────────────────
    sender_data = payload.get("senderData", {})
    chat_id     = sender_data.get("chatId", "")
    sender      = sender_data.get("sender", "")
    sender_name = sender_data.get("senderName", "Desconhecido")

    if chat_id != config.TARGET_GROUP_ID:
        return None

    # ── 4. Filtrar por remetente autorizado ───────────────────────────────────
    if config.SIGNAL_SENDER_PHONE:
        sender_number = sender.replace("@c.us", "").replace("@s.whatsapp.net", "")
        if sender_number != config.SIGNAL_SENDER_PHONE:
            log.debug("Remetente não autorizado: %s (%s)", sender_name, sender_number)
            return None

    log.info("📨 Mensagem autorizada | De: %s", sender_name)

    # ── 5. Verificar horário de mercado ───────────────────────────────────────
    if not _is_market_open():
        log.info("🕐 Fora do horário de mercado (%s BRT). Ignorando.", datetime.now(_BRT).strftime("%H:%M"))
        return None

    # ── 6. Identificar tipo de mensagem ───────────────────────────────────────
    message_data = payload.get("messageData", {})
    msg_type     = message_data.get("typeMessage", "")

    # ─────────────────────────────────────────────────────────────────────────
    # CAMINHO: Texto → Alerta completo
    # ─────────────────────────────────────────────────────────────────────────
    extracted_text = ""
    if msg_type == "textMessage":
        extracted_text = message_data.get("textMessageData", {}).get("textMessage", "")
    elif msg_type == "extendedTextMessage":
        extracted_text = message_data.get("extendedTextMessageData", {}).get("text", "")
    elif msg_type == "imageMessage":
        extracted_text = message_data.get("fileMessageData", {}).get("caption", "")

    if not extracted_text:
        return None

    log.info("Texto recebido: %s", extracted_text[:200])

    signal = parse_text_signal(extracted_text)
    if not signal:
        log.debug("Mensagem de texto não é um alerta de compra — ignorada.")
        return None

    symbol = signal["symbol"]
    target = signal.get("target")
    stop   = signal.get("stop")

    # ── Verificar duplicidade ─────────────────────────────────────────────────
    if _is_duplicate(symbol):
        return None

    # ── Executar Ordem ────────────────────────────────────────────────────────
    log.info(
        "🚀 Executando | %s | %s | Entrada: %.2f | Alvo: %s | Stop: %s",
        symbol, signal.get("option_type"), signal.get("price", 0),
        target, stop,
    )

    result = execute_mt5_order(signal)
    _mark_executed(symbol)

    icon = "✅" if result["success"] else "❌"
    wpp.send_text_to_self(
        f"{icon} BOT — ORDEM ENVIADA\n"
        f"Símbolo: {symbol}\n"
        f"Tipo: {signal.get('option_type')}\n"
        f"Preço ref: {signal.get('price', 0):.2f}\n"
        f"Primeiro Alvo (TP): {target or 'padrão'}\n"
        f"Stop (SL): {stop or 'padrão'}\n"
        f"Resultado: {result['message']}"
    )
    return result

