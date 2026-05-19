"""
config.py — Configurações centralizadas carregadas do .env
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Carrega o .env a partir da raiz do projeto
_ROOT = Path(__file__).parent
load_dotenv(_ROOT / ".env")


def _require(key: str) -> str:
    """Lança erro se a variável obrigatória não estiver definida."""
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(
            f"Variável de ambiente obrigatória não definida: {key}\n"
            f"Verifique o arquivo .env (veja .env.example como referência)."
        )
    return value


# ── Green-API ────────────────────────────────────────────────────────────────
GREENAPI_INSTANCE_ID: str = _require("GREENAPI_INSTANCE_ID")
GREENAPI_API_TOKEN:   str = _require("GREENAPI_API_TOKEN")
TARGET_GROUP_ID:      str = _require("TARGET_GROUP_ID")   # Ex: XXXXXXXXXX@g.us
BOT_PHONE_NUMBER:     str = _require("BOT_PHONE_NUMBER")  # Ex: 5511999999999

# Base URL da Green-API
GREENAPI_BASE_URL = (
    f"https://api.green-api.com/waInstance{GREENAPI_INSTANCE_ID}"
)

# ── Inteligência Artificial ──────────────────────────────────────────────────
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL_NAME: str = os.getenv("GEMINI_MODEL_NAME", "gemini-1.5-flash")

# ── Filtro de Remetente ───────────────────────────────────────────────────────
# Número de telefone do dono do grupo, sem @c.us (deixe vazio para aceitar qualquer remetente)
SIGNAL_SENDER_PHONE: str = os.getenv("SIGNAL_SENDER_PHONE", "")

# ── Horário de Mercado (B3) ───────────────────────────────────────────────────
# Opções da B3 operam das 10:00 às 17:25 (horário de Brasília, UTC-3)
MARKET_OPEN_HOUR:   int = int(os.getenv("MARKET_OPEN_HOUR",  "10"))
MARKET_OPEN_MIN:    int = int(os.getenv("MARKET_OPEN_MIN",   "0"))
MARKET_CLOSE_HOUR:  int = int(os.getenv("MARKET_CLOSE_HOUR", "17"))
MARKET_CLOSE_MIN:   int = int(os.getenv("MARKET_CLOSE_MIN",  "25"))

# ── Horário de Encerramento Automático ────────────────────────────────────────
AUTO_CLOSE_ENABLED: bool = os.getenv("AUTO_CLOSE_ENABLED", "True").upper() == "TRUE"
AUTO_CLOSE_HOUR:    int  = int(os.getenv("AUTO_CLOSE_HOUR", "16"))
AUTO_CLOSE_MIN:     int  = int(os.getenv("AUTO_CLOSE_MIN",  "40"))


# ── MetaTrader 5 ─────────────────────────────────────────────────────────────
MT5_LOGIN:    int = int(_require("MT5_LOGIN"))
MT5_PASSWORD: str = _require("MT5_PASSWORD")
MT5_SERVER:   str = _require("MT5_SERVER")
MT5_PATH:     str = os.getenv("MT5_PATH", "")  # Opcional

# ── Operação ─────────────────────────────────────────────────────────────────
TRADING_MODE:     str = os.getenv("TRADING_MODE", "DEMO").upper()   # DEMO | REAL
DEFAULT_VOLUME:   float = float(os.getenv("DEFAULT_VOLUME", "100"))
MAGIC_NUMBER:     int   = int(os.getenv("MAGIC_NUMBER", "20240101"))
PRICE_DEVIATION:  int   = int(os.getenv("PRICE_DEVIATION", "20"))
MAX_RISK_PERCENT: float = float(os.getenv("MAX_RISK_PERCENT", "0"))
TARGET_PERCENT:   float = float(os.getenv("TARGET_PERCENT", "10"))
STOP_PERCENT:     float = float(os.getenv("STOP_PERCENT", "30"))
FIXED_CAPITAL_PER_TRADE: float = float(os.getenv("FIXED_CAPITAL_PER_TRADE", "0"))

# ── Webhook ──────────────────────────────────────────────────────────────────
WEBHOOK_HOST: str = os.getenv("WEBHOOK_HOST", "0.0.0.0")
WEBHOOK_PORT: int = int(os.getenv("WEBHOOK_PORT", "5000"))
WEBHOOK_URL:  str = os.getenv("WEBHOOK_URL", "")

# ── Logging ──────────────────────────────────────────────────────────────────
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FILE:  str = os.getenv("LOG_FILE", "logs/bot.log")

# Cria pasta de logs se necessário
Path(LOG_FILE).parent.mkdir(parents=True, exist_ok=True)
