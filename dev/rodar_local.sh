#!/usr/bin/env bash
# dev/rodar_local.sh - Roda o console de teste do Web Pilot no seu computador (Linux), com o navegador local:
# o site vê a sua internet direto, sem túnel nem proxy. A primeira vez instala tudo em .venv (uns 400 MB com o
# navegador); as seguintes só sobem.
#
#   bash dev/rodar_local.sh        # depois abra http://127.0.0.1:8791
#
# Porta do console: CONSOLE_PORT (padrão 8791, para não colidir com o encaminhamento da 8790).
# Ctrl+C para tudo.
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${CONSOLE_PORT:-8791}"
BROWSER_PORT="${BROWSER_PORT:-3999}"

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  echo "Falta o Python 3.10 ou mais novo. Instale com: sudo apt install python3" >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "Criando o ambiente em .venv ..."
  if ! python3 -m venv .venv; then
    rm -rf .venv
    echo "Não deu para criar o ambiente. Instale com: sudo apt install python3-venv  (e rode de novo)" >&2
    exit 1
  fi
fi

if ! .venv/bin/python -c 'import playwright, fastmcp, starlette, uvicorn' 2>/dev/null; then
  echo "Instalando as dependências (alguns minutos na primeira vez) ..."
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements-dev.txt
fi

echo "Conferindo o navegador ..."
.venv/bin/playwright install chromium >/dev/null
if ! .venv/bin/python - <<'EOF' 2>/dev/null
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        await (await p.chromium.launch()).close()
asyncio.run(main())
EOF
then
  echo "O navegador não abre: faltam bibliotecas do sistema. Instale com:" >&2
  echo "  sudo $(pwd)/.venv/bin/playwright install-deps chromium" >&2
  echo "e rode este script de novo." >&2
  exit 1
fi

.venv/bin/playwright run-server --port "$BROWSER_PORT" --host 127.0.0.1 >/dev/null 2>&1 &
BROWSER_PID=$!
trap 'kill "$BROWSER_PID" 2>/dev/null || true' EXIT
sleep 2

echo
echo "Pronto. Abra http://127.0.0.1:$PORT no seu navegador (Ctrl+C aqui para parar)."
echo "Deixe Proxy da Empresa e Senha do Proxy vazios: o acesso já sai pela sua internet."
CONSOLE_PORT="$PORT" BROWSER_WS_ENDPOINT="ws://127.0.0.1:$BROWSER_PORT/" .venv/bin/python dev/console.py
