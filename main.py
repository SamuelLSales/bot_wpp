"""
main.py — Entrada principal do Bot WhatsApp → MT5.

Inicia o servidor FastAPI que recebe webhooks da Green-API,
processa os sinais de opções e executa as ordens no MetaTrader 5.

Uso:
    python main.py

O servidor ficará escutando na porta definida em WEBHOOK_PORT (.env).
Use ngrok ou um servidor com IP público para expor o webhook:
    ngrok http 5000
"""

import signal
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request, Response, status

import config
import greenapi_client as wpp
import mt5_executor as mt5_exec
import position_monitor
from logger import get_logger
from webhook_handler import process_notification

log = get_logger("main")


# ═════════════════════════════════════════════════════════════════════════════
# Ciclo de vida da aplicação (startup / shutdown)
# ═════════════════════════════════════════════════════════════════════════════

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Executado na inicialização e no encerramento do servidor."""
    # ── Startup ───────────────────────────────────────────────────────────────
    log.info("=" * 60)
    log.info("  BOT WPP → MT5  |  Modo: %s", config.TRADING_MODE)
    log.info("=" * 60)
    log.info("Grupo alvo: %s", config.TARGET_GROUP_ID)

    # Conecta ao MT5
    if not mt5_exec.connect():
        log.critical("Não foi possível conectar ao MT5. Encerrando.")
        sys.exit(1)

    # Inicia o monitor de posições em background
    position_monitor.start()

    # Limpa backlog de notificações antes de registrar o webhook
    # (evita que mensagens antigas acumuladas bloqueiem alertas novos)
    wpp.clear_notifications_queue()

    # Configura o webhook na Green-API (se WEBHOOK_URL estiver definida)
    if config.WEBHOOK_URL:
        webhook_endpoint = f"{config.WEBHOOK_URL.rstrip('/')}/webhook"
        wpp.set_webhook_settings(webhook_endpoint)
    else:
        log.warning(
            "WEBHOOK_URL não definida no .env. "
            "Configure manualmente o webhook na Green-API."
        )

    log.info(
        "Servidor pronto. Aguardando mensagens em :%d/webhook",
        config.WEBHOOK_PORT,
    )

    yield  # A aplicação fica rodando aqui

    # ── Shutdown ──────────────────────────────────────────────────────────────
    log.info("Encerrando bot…")
    mt5_exec.disconnect()
    log.info("Bot encerrado.")


# ═════════════════════════════════════════════════════════════════════════════
# Aplicação FastAPI
# ═════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="Bot WhatsApp → MT5",
    description="Monitora grupo de sinais no WhatsApp e executa opções na B3 via MT5.",
    version="1.0.0",
    lifespan=lifespan,
)


# ── Rota de saúde (health check) ──────────────────────────────────────────────
@app.get("/health", tags=["Status"])
async def health_check():
    """Verifica se o serviço está no ar."""
    return {
        "status":  "ok",
        "mode":    config.TRADING_MODE,
        "group":   config.TARGET_GROUP_ID,
    }


# ── Rota principal — recebe notificações da Green-API ────────────────────────
@app.post("/webhook", tags=["Webhook"])
async def receive_webhook(request: Request):
    """
    Endpoint POST chamado pela Green-API para cada nova notificação.

    A Green-API espera uma resposta 200 OK imediata; o processamento
    deve ser rápido ou delegado a uma tarefa assíncrona.
    """
    try:
        payload = await request.json()
        log.debug(
            "Webhook recebido: typeWebhook=%s",
            payload.get("typeWebhook", "?"),
        )
    except Exception as exc:
        log.error("Payload de webhook inválido: %s", exc)
        return Response(status_code=status.HTTP_400_BAD_REQUEST)

    # Processa a notificação (pode ser síncrono pois o OCR já está
    # carregado em memória após a primeira chamada)
    try:
        result = process_notification(payload)
        if result:
            return {"processed": True, "success": result.get("success"), "ticket": result.get("ticket")}
        return {"processed": False, "reason": "Notificação ignorada ou sem sinal válido"}
    except Exception as exc:
        log.exception("Erro inesperado ao processar webhook: %s", exc)
        # Retorna 200 para que a Green-API não reintente indefinidamente
        return Response(status_code=status.HTTP_200_OK)


# ── Rota de teste manual ──────────────────────────────────────────────────────
@app.post("/test/text", tags=["Testes"])
async def test_text_signal(request: Request):
    """
    Testa o parser de texto com uma mensagem simulada.

    Corpo JSON:
        { "text": "ALERTA DE RECOMENDAÇÃO DE COMPRA\\nCódigo da Opção: BBCD194\\n..." }
    """
    from parser_texto import parse_text_signal
    body = await request.json()
    text = body.get("text", "")
    signal = parse_text_signal(text)
    return {"signal": signal}


@app.post("/test/order", tags=["Testes"])
async def test_order(request: Request):
    """
    Testa a execução de uma ordem no MT5 (CUIDADO: executa de verdade!).

    Corpo JSON:
        { "symbol": "BBCD194", "option_type": "CALL", "price": 0.65 }
    """
    body = await request.json()
    result = mt5_exec.execute_mt5_order(body)
    return result


# ═════════════════════════════════════════════════════════════════════════════
# Entrada
# ═════════════════════════════════════════════════════════════════════════════

def _handle_signal(sig, frame):
    """Encerra graciosamente ao receber SIGINT/SIGTERM."""
    log.info("Sinal de encerramento recebido (%s). Saindo…", sig)
    sys.exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGINT,  _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    uvicorn.run(
        "main:app",
        host=config.WEBHOOK_HOST,
        port=config.WEBHOOK_PORT,
        log_level=config.LOG_LEVEL.lower(),
        access_log=False,  # Desativa logs de requisições HTTP (evita poluição no console)
        reload=False,
    )
