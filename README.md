# bot_wpp — WhatsApp → MT5 Options Bot

Bot Python que monitora um grupo de sinais no WhatsApp e executa automaticamente
operações de opções na B3 via MetaTrader 5.

---

## 📁 Estrutura de Arquivos

```
bot_wpp/
├── main.py                  # Servidor FastAPI + ciclo de vida do bot
├── config.py                # Carrega e valida todas as variáveis de ambiente
├── logger.py                # Logging centralizado (arquivo + console)
├── parser_texto.py          # Extrai sinal a partir de mensagens de texto (regex)
├── parser_imagem_ocr.py     # Extrai sinal a partir de imagens (EasyOCR)
├── mt5_executor.py          # Conecta ao MT5 e executa ordens
├── greenapi_client.py       # Integração com Green-API (webhook + download de mídia)
├── webhook_handler.py       # Roteamento e orquestração de notificações
├── test_parsers.py          # Testes locais dos parsers (sem MT5/WhatsApp)
├── requirements.txt
├── .env.example
└── logs/                    # Criado automaticamente
    └── bot.log
```

---

## ⚙️ Pré-requisitos

| Requisito | Versão mínima |
|-----------|--------------|
| Python    | 3.10+        |
| MetaTrader 5 (instalado no Windows) | Qualquer |
| Conta na [Green-API](https://green-api.com) | Plano gratuito funciona |
| ngrok (para desenvolvimento local) | Qualquer |

> ⚠️ O MT5 **precisa estar rodando** no mesmo Windows onde o bot executa.

---

## 🚀 Instalação

### 1. Clonar / abrir a pasta do projeto

```powershell
cd C:\Users\samue\bot_wpp
```

### 2. Criar e ativar o ambiente virtual

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Instalar dependências

```powershell
pip install -r requirements.txt
```

> A primeira instalação do EasyOCR baixa modelos (~500 MB). Seja paciente.

### 4. Configurar variáveis de ambiente

```powershell
Copy-Item .env.example .env
notepad .env
```

Preencha todas as variáveis obrigatórias:

| Variável | O que é |
|----------|---------|
| `GREENAPI_INSTANCE_ID` | ID da instância Green-API |
| `GREENAPI_API_TOKEN` | Token da instância |
| `TARGET_GROUP_ID` | ID do grupo WhatsApp (formato `XXXXXXXXXX@g.us`) |
| `BOT_PHONE_NUMBER` | Número do WhatsApp do bot (sem +55, ex: `5511999999999`) |
| `MT5_LOGIN` | Login numérico da conta MT5 |
| `MT5_PASSWORD` | Senha da conta MT5 |
| `MT5_SERVER` | Nome do servidor do broker (ex: `XPInvestimentos-Demo`) |
| `WEBHOOK_URL` | URL pública do servidor (use ngrok para testes) |

---

## 📡 Configuração do Green-API

1. Acesse [console.green-api.com](https://console.green-api.com).
2. Crie uma instância gratuita.
3. Escaneie o QR Code com o celular do bot.
4. Copie o **Instance ID** e o **API Token** para o `.env`.
5. O webhook será configurado automaticamente na inicialização do bot.

### Como encontrar o ID do grupo

Envie qualquer mensagem para o grupo e execute no Postman / curl:

```bash
curl "https://api.green-api.com/waInstanceXXXXXXXXXX/getChats/SEU_TOKEN"
```

Procure o `id` do grupo (termina em `@g.us`).

---

## 🖥️ Executando o Bot

### Desenvolvimento (com ngrok)

```powershell
# Terminal 1 — expor a porta localmente
ngrok http 5000
# Copie a URL https://XXXX.ngrok.io para WEBHOOK_URL no .env

# Terminal 2 — iniciar o bot
python main.py
```

### Produção (servidor com IP fixo)

```powershell
python main.py
# Defina WEBHOOK_URL=https://seu-servidor.com:5000 no .env
```

### Como serviço do Windows (opcional)

```powershell
pip install pywin32
python -m win32serviceutil  # Consulte a documentação do pywin32
```

---

## 🧪 Testes

### Testar parsers sem WhatsApp nem MT5

```powershell
python test_parsers.py
```

### Testar via API REST

```bash
# Testar parser de texto
curl -X POST http://localhost:5000/test/text \
  -H "Content-Type: application/json" \
  -d '{"text": "ALERTA DE RECOMENDAÇÃO DE COMPRA\nCódigo da Opção: BBCD194\nPreço de Entrada: 0,65\nTipo de Opção: CAL\nAlvo: 1,20\nStop: 0,30"}'

# Verificar saúde do bot
curl http://localhost:5000/health
```

---

## 🔄 Fluxo de Operação

```
WhatsApp (grupo de sinais)
        │
        ▼
   Green-API (webhook POST)
        │
        ▼
   webhook_handler.py
    ├── Filtra: apenas grupo alvo
    ├── Identifica: texto ou imagem
    │
    ├── [TEXTO] → parser_texto.py
    │              └── Regex → SignalDict
    │
    └── [IMAGEM] → parser_imagem_ocr.py
                   ├── Download
                   ├── Pré-processar (OpenCV)
                   ├── EasyOCR
                   └── Regex → SignalDict
                       │
                       ▼
                mt5_executor.py
                ├── Verificar conexão MT5
                ├── Adicionar símbolo ao Market Watch
                ├── Obter tick (ask/bid)
                ├── Verificar risco (opcional)
                └── ORDER_TYPE_BUY / SELL
                       │
                       ▼
             Confirmação → chat privado do bot
```

---

## ⚠️ Segurança

- **Nunca commite o `.env`** no Git (já está no `.gitignore`).
- O bot **não envia mensagens para o grupo** — apenas para o chat privado.
- Por padrão, o bot **bloqueia** se detectar conta REAL em modo DEMO.
- Para operar ao vivo, altere `TRADING_MODE=REAL` no `.env` após testes extensivos.

---

## 📋 Variáveis de Ambiente Completas

Consulte o arquivo [`.env.example`](.env.example) para a lista completa.

---

## 🐛 Troubleshooting

| Problema | Solução |
|----------|---------|
| `MT5 initialize() failed` | Verifique se o MT5 está aberto e logado |
| `Símbolo não encontrado` | Adicione a opção manualmente no Market Watch primeiro |
| `Verde-API não entrega webhook` | Verifique se `WEBHOOK_URL` é acessível publicamente |
| `OCR retorna texto errado` | Melhore o contraste da imagem ou ajuste os parâmetros de pré-processamento |
| `EasyOCR lento` | Use `gpu=True` no `_get_reader()` se tiver GPU NVIDIA com CUDA |
