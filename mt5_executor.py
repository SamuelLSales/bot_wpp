"""
mt5_executor.py — Execução de ordens no MetaTrader 5.

Responsabilidades:
    - Inicializar e encerrar a conexão com o MT5
    - Adicionar o símbolo ao Market Watch
    - Verificar conta (DEMO vs. REAL)
    - Enviar ordens de compra/venda a mercado
    - Retornar resultado estruturado
"""

from __future__ import annotations

import math
import time
from typing import Optional

import MetaTrader5 as mt5

import config
from logger import get_logger
import position_monitor

log = get_logger(__name__)

# ── Estado da conexão ─────────────────────────────────────────────────────────
_connected: bool = False


# ═════════════════════════════════════════════════════════════════════════════
# Conexão
# ═════════════════════════════════════════════════════════════════════════════

def connect() -> bool:
    """
    Inicializa a conexão com o MetaTrader 5.

    Retorna True se bem-sucedido, False caso contrário.
    """
    global _connected

    if _connected:
        return True

    log.info("Conectando ao MetaTrader 5…")

    kwargs = {
        "login":    config.MT5_LOGIN,
        "password": config.MT5_PASSWORD,
        "server":   config.MT5_SERVER,
    }
    if config.MT5_PATH:
        kwargs["path"] = config.MT5_PATH

    if not mt5.initialize(**kwargs):
        log.error(
            "Falha na inicialização do MT5. Erro: %s",
            mt5.last_error(),
        )
        return False

    # ── Verificação do modo de conta ──────────────────────────────────────────
    account = mt5.account_info()
    if account is None:
        log.error("Não foi possível obter informações da conta MT5.")
        mt5.shutdown()
        return False

    account_type = "DEMO" if account.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "REAL"
    log.info(
        "MT5 conectado | Conta: %d | Servidor: %s | Tipo: %s | "
        "Saldo: %.2f %s",
        account.login, account.server, account_type,
        account.balance, account.currency,
    )

    # Bloqueia conta REAL se o modo configurado for DEMO
    if config.TRADING_MODE == "DEMO" and account_type == "REAL":
        log.critical(
            "⛔ MODO DEMO configurado mas a conta é REAL. "
            "Altere TRADING_MODE=REAL no .env se deseja operar ao vivo. "
            "Desconectando por segurança."
        )
        mt5.shutdown()
        return False

    _connected = True
    return True


def disconnect() -> None:
    """Encerra a conexão com o MT5."""
    global _connected
    if _connected:
        mt5.shutdown()
        _connected = False
        log.info("Conexão com MT5 encerrada.")


def ensure_connected() -> bool:
    """Garante que a conexão está ativa antes de qualquer operação."""
    global _connected
    if not _connected:
        return connect()
    # Verifica se o terminal ainda está ativo
    if mt5.account_info() is None:
        log.warning("Conexão com MT5 perdida. Reconectando…")
        _connected = False
        return connect()
    return True


# ═════════════════════════════════════════════════════════════════════════════
# Execução de Ordens
# ═════════════════════════════════════════════════════════════════════════════

def _add_symbol(symbol: str) -> bool:
    """Adiciona o símbolo ao Market Watch se não estiver presente."""
    info = mt5.symbol_info(symbol)
    if info is None:
        log.error("Símbolo não encontrado no MT5: %s", symbol)
        return False

    if not info.visible:
        log.info("Adicionando símbolo ao Market Watch: %s", symbol)
        if not mt5.symbol_select(symbol, True):
            log.error("Falha ao adicionar símbolo: %s | Erro: %s", symbol, mt5.last_error())
            return False
        time.sleep(0.3)  # Aguarda o terminal atualizar o tick

    return True


def _get_tick(symbol: str) -> Optional[object]:
    """Retorna o tick mais recente para o símbolo."""
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        log.error("Tick não disponível para: %s | Erro: %s", symbol, mt5.last_error())
    return tick


def execute_mt5_order(signal: dict) -> dict:
    """
    Envia uma ordem de compra ou venda ao MT5 com base no sinal.

    Parâmetros
    ----------
    signal : dict
        Dicionário com chaves:
            - symbol       : str   (ex: "BBCD194")
            - option_type  : str   ("CALL" ou "PUT")
            - price        : float (preço de referência, não usado como limite)
            - volume       : float (opcional, usa DEFAULT_VOLUME se ausente)

    Retorna
    -------
    dict
        {
            "success": bool,
            "ticket":  int | None,
            "message": str,
            "retcode": int | None,
        }
    """
    symbol      = signal.get("symbol", "")
    option_type = signal.get("option_type", "CALL").upper()
    volume      = float(signal.get("volume", config.DEFAULT_VOLUME))

    result_base = {"success": False, "ticket": None, "message": "", "retcode": None}

    # ── Validações básicas ────────────────────────────────────────────────────
    if not symbol:
        result_base["message"] = "Símbolo não informado."
        log.error(result_base["message"])
        return result_base

    if not ensure_connected():
        result_base["message"] = "Sem conexão com MT5."
        log.error(result_base["message"])
        return result_base

    # ── Adicionar símbolo ─────────────────────────────────────────────────────
    if not _add_symbol(symbol):
        result_base["message"] = f"Símbolo {symbol} não disponível no MT5."
        return result_base

    # ── Obter tick ───────────────────────────────────────────────────────────
    tick = _get_tick(symbol)
    if tick is None:
        result_base["message"] = f"Tick indisponível para {symbol}."
        return result_base

    # ── Tipo de ordem ─────────────────────────────────────────────────────────
    # A mensagem é "RECOMENDAÇÃO DE COMPRA", seja de CALL ou de PUT.
    # O código da opção (ex: ITUBQ550) já define se é Call ou Put.
    # Portanto, em ambos os casos, devemos COMPRAR (ORDER_TYPE_BUY).
    order_type = mt5.ORDER_TYPE_BUY
    price      = tick.ask

    # Fallback se tick.ask vier 0 (sem liquidez, recém-adicionado no Market Watch, etc)
    if price <= 0.0:
        if getattr(tick, 'last', 0.0) > 0.0:
            price = tick.last
        elif getattr(tick, 'bid', 0.0) > 0.0:
            price = tick.bid
        elif signal.get("price"):
            price = float(signal.get("price"))

    if price <= 0.0:
        result_base["message"] = f"Preço inválido (0.0) para {symbol}. O mercado pode estar fechado ou sem liquidez."
        log.error(result_base["message"])
        return result_base

    action_str = "COMPRA"

    # ── Montar requisição ─────────────────────────────────────────────────────
    symbol_info = mt5.symbol_info(symbol)
    if symbol_info is None:
        result_base["message"] = f"Não foi possível obter informações de {symbol}."
        return result_base

    # Obtém limites do contrato (mínimo e passo)
    vol_min  = symbol_info.volume_min
    vol_step = symbol_info.volume_step
    
    # Volume base inicial (padrão do config ou do sinal)
    volume = float(signal.get("volume", config.DEFAULT_VOLUME))

    # ── Calcular Volume Dinâmico (Financeiro Fixo) ────────────────────────────
    if config.FIXED_CAPITAL_PER_TRADE > 0:
        raw_volume = config.FIXED_CAPITAL_PER_TRADE / price
        # Arredonda o volume baseando-se no passo do lote (para cima, garantindo >= capital alvo)
        volume = math.ceil(raw_volume / vol_step) * vol_step
        log.info("💰 Capital Fixo Alvo: R$ %.2f | Preço: %.2f | Volume Calculado: %.0f", 
                 config.FIXED_CAPITAL_PER_TRADE, price, volume)

    # ── Garantir Volume Mínimo e Múltiplo do Passo ────────────────────────────
    if volume < vol_min:
        log.warning("⚠️ Volume %.0f abaixo do mínimo (%.0f) para %s. Ajustando para o mínimo.", 
                    volume, vol_min, symbol)
        volume = vol_min
    else:
        # Garante que o volume é múltiplo do passo (ex: 100 em 100)
        volume = (volume // vol_step) * vol_step

    log.info("📊 Volume Final para execução: %.0f (Mín: %.0f | Passo: %.0f)", volume, vol_min, vol_step)

    # ── Verificação de risco da banca de garantia ─────────────────────────────
    if config.MAX_RISK_PERCENT > 0:
        account = mt5.account_info()
        max_value = account.balance * (config.MAX_RISK_PERCENT / 100)
        order_value = price * volume
        if order_value > max_value:
            msg = (
                f"Ordem bloqueada por limite de risco. "
                f"Valor: R${order_value:.2f} > Limite: R${max_value:.2f}"
            )
            log.warning(msg)
            result_base["message"] = msg
            return result_base

    # ── Calcular SL e TP ──────────────────────────────────────────────────────
    if signal.get("target"):
        tp_price = float(signal["target"])
    else:
        tp_price = price * (1 + config.TARGET_PERCENT / 100.0)

    if signal.get("stop"):
        sl_price = float(signal["stop"])
    else:
        sl_price = price * (1 - config.STOP_PERCENT / 100.0)

    request = {
        "action":     mt5.TRADE_ACTION_DEAL,
        "symbol":     symbol,
        "volume":     volume,
        "type":       order_type,
        "price":      price,
        "deviation":  config.PRICE_DEVIATION,
        "sl":         0.0,
        "tp":         0.0,
        "magic":      config.MAGIC_NUMBER,
        "comment":    f"BOT_WPP {option_type}",
        "type_time":  mt5.ORDER_TIME_GTC,
        "type_filling": _get_filling_mode(symbol_info),
    }

    log.info(
        "📤 Enviando ordem | %s | %s | Vol: %.0f | Preço: %.4f",
        symbol, action_str, volume, price,
    )

    # ── Enviar ────────────────────────────────────────────────────────────────
    order_result = mt5.order_send(request)

    if order_result.retcode == mt5.TRADE_RETCODE_DONE:
        msg = (
            f"✅ Ordem executada | Ticket: {order_result.order} | "
            f"Preço: {order_result.price:.4f} | Vol: {order_result.volume:.0f}"
        )
        log.info(msg)

        # Registra abertura no CSV com todos os campos
        position_monitor.log_open_to_csv(
            ticket=order_result.order,
            symbol=symbol,
            entry_price=order_result.price,
            volume=order_result.volume,
            option_type=option_type,
            target=round(tp_price, 2),
            stop=round(sl_price, 2),
            message=msg,
        )

        # Inicia monitoramento para detectar o fechamento e registrar resultado
        position_monitor.track_position(
            ticket=order_result.order,
            symbol=symbol,
            entry_price=order_result.price,
            volume=order_result.volume,
            option_type=option_type,
            target=round(tp_price, 2),
            stop=round(sl_price, 2),
        )

        return {
            "success": True,
            "ticket":  order_result.order,
            "message": msg,
            "retcode": order_result.retcode,
        }
    else:
        msg = (
            f"❌ Falha na ordem | retcode: {order_result.retcode} | "
            f"Comentário: {order_result.comment}"
        )
        log.error(msg)

        position_monitor.log_open_failed_to_csv(symbol, price, option_type, msg)

        return {
            "success": False,
            "ticket":  None,
            "message": msg,
            "retcode": order_result.retcode,
        }


def _get_filling_mode(symbol_info) -> int:
    """
    Determina o modo de preenchimento suportado pelo símbolo.
    Tenta FOK → IOC → RETURN nessa ordem.
    """
    filling = symbol_info.filling_mode if symbol_info else 0

    if filling & mt5.ORDER_FILLING_FOK:
        return mt5.ORDER_FILLING_FOK
    if filling & mt5.ORDER_FILLING_IOC:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def close_mt5_position(symbol: str, ticket: Optional[int] = None) -> dict:
    """
    Fecha a posição aberta para o símbolo informado enviando uma ordem a mercado inversa.
    Pode opcionalmente especificar um ticket específico da posição a ser fechada.
    """
    if not ensure_connected():
        return {"success": False, "message": "Sem conexão com MT5."}
    
    if ticket is not None:
        positions = mt5.positions_get(ticket=ticket)
    else:
        positions = mt5.positions_get(symbol=symbol)
        
    if not positions:
        log.warning("Nenhuma posição aberta encontrada para %s (ticket: %s).", symbol, ticket)
        return {"success": False, "message": f"Nenhuma posição aberta para {symbol}."}
        
    position = positions[0]  # Pega a posição correspondente
    tick = _get_tick(symbol)
    if not tick:
        return {"success": False, "message": f"Tick indisponível para {symbol}."}
        
    # Se está comprado (0), vende para fechar. Se vendido (1), compra.
    action_type = mt5.ORDER_TYPE_SELL if position.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
    price = tick.bid if action_type == mt5.ORDER_TYPE_SELL else tick.ask
    
    symbol_info = mt5.symbol_info(symbol)
    
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": position.volume,
        "type": action_type,
        "position": position.ticket,
        "price": price,
        "deviation": config.PRICE_DEVIATION,
        "magic": config.MAGIC_NUMBER,
        "comment": "BOT_WPP CLOSE",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _get_filling_mode(symbol_info),
    }
    
    log.info("🛑 Enviando ordem para FECHAR posição | %s | Ticket ref: %s", symbol, position.ticket)
    result = mt5.order_send(request)
    
    if result is None:
        msg = f"mt5.order_send retornou None. Erro: {mt5.last_error()}"
        log.error(msg)
        return {"success": False, "message": msg}
        
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        msg = f"❌ Erro ao fechar posição: {result.retcode} - {result.comment}"
        log.error(msg)
        return {"success": False, "message": msg}
        
    msg = f"✅ Posição {symbol} fechada com sucesso. Ticket da ordem de fechamento: {result.order}"
    log.info(msg)
    return {"success": True, "message": msg, "ticket": result.order}


def get_open_positions(symbol: Optional[str] = None) -> list:
    """Retorna posições abertas (filtrando por símbolo se informado)."""
    if not ensure_connected():
        return []
    if symbol:
        positions = mt5.positions_get(symbol=symbol)
    else:
        positions = mt5.positions_get()
    return positions



def close_all_positions() -> list[dict]:
    """
    Fecha todas as posições abertas no terminal (relacionadas ao magic number do bot).
    Retorna uma lista de resultados de fechamento.
    """
    if not ensure_connected():
        return [{"success": False, "message": "Sem conexão com MT5."}]
    
    # Busca todas as posições
    positions = mt5.positions_get()
    if not positions:
        log.info("Nenhuma posição aberta para fechar.")
        return []
    
    results = []
    for pos in positions:
        # Só fecha se for do nosso magic number para não interferir em operações manuais
        if pos.magic == config.MAGIC_NUMBER:
            res = close_mt5_position(pos.symbol)
            results.append(res)
            
    return results

