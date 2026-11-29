#!/usr/bin/env bash
# Prepara e publica o repositório no GitHub COM HISTÓRICO NOVO (sem os commits antigos).
# Motivo: o histórico atual contém db.sqlite3 (com o hash de senha de um usuário). Reescrever o
# histórico é mais arriscado do que recomeçar limpo.
#
# Uso:  bash scripts/publicar_github.sh  nome-do-repo   [public|private]
set -euo pipefail
REPO="${1:?informe o nome do repositório}"; VIS="${2:-private}"

echo "1/4  Verificando arquivos que NÃO podem ir ao GitHub..."
proibidos=$(find . -path ./node_modules -prune -o -path ./frontend/node_modules -prune -o -path ./venv -prune -o -path ./.git -prune -o \
  -type f \( -name '.env' -o -name '.env.prod' -o -name '*.sqlite3' -o -name '*.pem' -o -name '*.key' \) -print || true)
if [ -n "$proibidos" ]; then
  echo "   Estes arquivos são ignorados pelo .gitignore (ok), mas confirme que não são necessários no repositório:"; echo "$proibidos"
fi

echo "2/4  Recomeçando o histórico..."
rm -rf .git
git init -q -b main
git add -A
# Trava final: nada sensível entrou no índice
if git ls-files | grep -E '(^|/)(\.env|\.env\.prod|[^/]*\.sqlite3|[^/]*\.pem|[^/]*\.key)$|node_modules/|__pycache__/'; then
  echo "ERRO: arquivos sensíveis ou gerados no índice (listados acima). Abortando."; exit 1
fi
git commit -q -m "Sistema de urnas: versão inicial pública"

echo "3/4  Criando o repositório ($VIS) e enviando..."
command -v gh >/dev/null || { echo "Instale o GitHub CLI (https://cli.github.com) e rode 'gh auth login'."; exit 1; }
gh repo create "$REPO" "--$VIS" --source=. --push

echo "4/4  Pronto. Próximos passos no GitHub (Settings):"
echo "   - Branches: proteger 'main' (exigir CI verde)."
echo "   - Code security: ativar Secret scanning, Push protection e Dependabot alerts."
echo "   - Environments: criar 'staging' e 'production' (exigir aprovação em production)."
