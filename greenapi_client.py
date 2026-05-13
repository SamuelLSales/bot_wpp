"""
greenapi_client.py — Integração com Green-API para WhatsApp.

Responsabilidades:
    - Configurar o webhook para receber notificações
    - Enviar mensagens de texto para o número do próprio bot (confirmações)
    - Baixar mídia (imagens) de notificações
"""

import httpx

import config
from logger import get_logger

log = get_logger(__name__)

# ── URLs base ─────────────────────────────────────────────────────────────────
_BASE  = config.GREENAPI_BASE_URL
_TOKEN = config.GREENAPI_API_TOKEN


# ═════════════════════════════════════════════════════════════════════════════
# Configuração do Webhook
# ═════════════════════════════════════════════════════════════════════════════

def set_webhook_settings(webhook_url: str) -> bool:
    """
    Configura o servidor de notificações da instância Green-API
    para apontar para o webhook local/público.

    Parâmetros
    ----------
    webhook_url : str
        URL completa que a Green-API chamará ao receber mensagens.
        Exemplo: "https://meu-servidor.com/webhook"

    Retorna True se bem-sucedido.
    """
    url = f"{_BASE}/setSettings/{_TOKEN}"
    payload = {
        "webhookUrl":              webhook_url,
        "outgoingWebhook":         "yes",
        "outgoingMessageWebhook":  "yes",
        "stateWebhook":            "no",
        "incomingWebhook":         "yes",
    }
    try:
        resp = httpx.post(url, json=payload, timeout=15)
        resp.raise_for_status()
        log.info("Webhook configurado: %s → %s", webhook_url, resp.json())
        return True
    except Exception as exc:
        log.error("Erro ao configurar webhook: %s", exc)
        return False



def clear_notifications_queue() -> int:
    """
    Limpa a fila de notificações pendentes da instância Green-API.

    Útil para evitar que mensagens antigas acumuladas (backlog) sejam
    entregues no startup e bloqueiem a chegada de mensagens novas.

    Retorna o número de notificações removidas, ou -1 em caso de erro.
    """
    url = f"{_BASE}/clearMessagesQueue/{_TOKEN}"
    try:
        resp = httpx.get(url, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        count = data.get("deletedMessages", 0)
        log.info("🧹 Fila de notificações limpa: %d mensagens removidas", count)
        return count
    except Exception as exc:
        log.warning("Não foi possível limpar fila de notificações: %s", exc)
        return -1


# ═════════════════════════════════════════════════════════════════════════════
# Envio de Mensagens (apenas para uso interno / confirmações)
# ═════════════════════════════════════════════════════════════════════════════

def send_text_to_self(message: str) -> bool:
    """
    Envia uma mensagem de texto para o chat privado do próprio bot.

    ⚠️ NUNCA enviar mensagens para o grupo de sinais.

    Retorna True se bem-sucedido.
    """
    chat_id = f"{config.BOT_PHONE_NUMBER}@c.us"
    url = f"{_BASE}/sendMessage/{_TOKEN}"
    payload = {
        "chatId":  chat_id,
        "message": message,
    }
    try:
        resp = httpx.post(url, json=payload, timeout=15)
        resp.raise_for_status()
        log.info("📩 Confirmação enviada para %s", chat_id)
        return True
    except Exception as exc:
        log.error("Erro ao enviar mensagem para si mesmo: %s", exc)
        return False


# ═════════════════════════════════════════════════════════════════════════════
# Download de Mídia
# ═════════════════════════════════════════════════════════════════════════════

def download_file(download_url: str, dest_path: str) -> bool:
    """
    Baixa um arquivo de mídia da Green-API para o caminho local informado.

    A Green-API fornece URLs temporárias para download de mídia
    no campo `downloadUrl` da notificação.
    """
    try:
        resp = httpx.get(download_url, timeout=30, follow_redirects=True)
        resp.raise_for_status()
        with open(dest_path, "wb") as f:
            f.write(resp.content)
        log.info("Imagem salva em: %s (%d bytes)", dest_path, len(resp.content))
        return True
    except Exception as exc:
        log.error("Erro ao baixar mídia: %s", exc)
        return False
