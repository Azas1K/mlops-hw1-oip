#!/usr/bin/env bash
# Создаёт публичный репозиторий на GitHub и пушит эту папку. Запускать из этой папки.
#
#   ./setup_repo.sh [имя-репозитория]
#
# Скрипт НИЧЕГО не удаляет: если git-репозиторий или репозиторий на GitHub уже есть,
# он останавливается и говорит, что делать. Токены не читает и не сохраняет —
# авторизация целиком на стороне `gh auth login`.
set -euo pipefail

REPO="${1:-mlops-hw1-oip}"
BRANCH="main"
cd "$(dirname "$0")"

die() { printf '\n[стоп] %s\n' "$1" >&2; exit 1; }
say() { printf '\n== %s\n' "$1"; }

# ---------- 0. проверки окружения ----------
say "Проверяю окружение"

command -v git >/dev/null 2>&1 || die "нет git. Установи: xcode-select --install"
command -v gh  >/dev/null 2>&1 || die "нет GitHub CLI. Установи: brew install gh"

if ! gh auth status >/dev/null 2>&1; then
  die "GitHub CLI не авторизован.
      Выполни сам (скрипт этого не делает):  gh auth login
      Нужны права (scopes): repo, read:org, workflow"
fi

OWNER="$(gh api user --jq .login)" || die "не удалось получить логин через gh api user"
echo "   gh авторизован как: $OWNER"
echo "   репозиторий будет:  $OWNER/$REPO"
echo "   образ будет:        ghcr.io/$(echo "$OWNER" | tr '[:upper:]' '[:lower:]')/$REPO"

[ -f Dockerfile ] || die "в текущей папке нет Dockerfile — запусти скрипт из папки mlops-hw1"
[ -f .github/workflows/ci-cd.yml ] || die "нет .github/workflows/ci-cd.yml — без него CI не запустится"

if [ -e .git ]; then
  die "здесь уже есть .git — скрипт не трогает существующий репозиторий.
      Либо запушь вручную, либо убери .git сам и запусти снова."
fi

GIT_NAME="$(git config --get user.name || true)"
GIT_EMAIL="$(git config --get user.email || true)"
if [ -z "$GIT_NAME" ] || [ -z "$GIT_EMAIL" ]; then
  die "в git не настроены имя и почта — коммит не создастся.
      Выполни один раз:
        git config --global user.name  \"Gleb Kruglikov\"
        git config --global user.email \"<почта, привязанная к GitHub>\"
      и запусти скрипт снова."
fi
echo "   git identity:       $GIT_NAME <$GIT_EMAIL>"

if gh repo view "$OWNER/$REPO" >/dev/null 2>&1; then
  die "репозиторий $OWNER/$REPO уже существует.
      Выбери другое имя:  ./setup_repo.sh другое-имя
      (и не забудь поменять имя в README.md, SUBMISSION.md и COMPLIANCE.md)"
fi

# ---------- 1. локальный репозиторий ----------
say "Создаю локальный git-репозиторий"
git init -q -b "$BRANCH"
git add -A

echo "   файлов в первом коммите: $(git diff --cached --name-only | wc -l | tr -d ' ')"
if git diff --cached --name-only | grep -qE '(^|/)(\.venv|venv|__pycache__|\.onnx$)'; then
  die "в индекс попало что-то лишнее (venv / __pycache__ / .onnx) — проверь .gitignore"
fi

git commit -q -m "MNIST inference service (KServe Open Inference Protocol v2: REST + gRPC)

- модель onnxmodelzoo/mnist-12, зафиксирована по ревизии HF и sha256
- REST :8080 и gRPC :8081, строгие схемы OIP, 4xx на любой некорректный вход
- многостадийный Dockerfile, только разрешённые зависимости
- CI/CD: тесты, сборка, SBOM, смоук, фаззинг, публикация в GHCR

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"

echo "   коммит создан: $(git rev-parse --short HEAD)"

# ---------- 2. публичный репозиторий на GitHub + push ----------
say "Создаю ПУБЛИЧНЫЙ репозиторий на GitHub и пушу"
gh repo create "$OWNER/$REPO" \
  --public \
  --source . \
  --remote origin \
  --description "MNIST inference service behind KServe Open Inference Protocol v2 (REST + gRPC), published to GHCR by CI" \
  --push

say "Готово"
cat <<TXT
Репозиторий:  https://github.com/$OWNER/$REPO
Actions:      https://github.com/$OWNER/$REPO/actions

Дальше (по порядку):
  1. Дождись зелёного workflow "CI/CD" на вкладке Actions (первый прогон ~5-10 минут).
  2. ВРУЧНУЮ сделай пакет публичным — через CLI нельзя, нужен отдельный PAT:
       https://github.com/users/$OWNER/packages/container/$REPO/settings
       -> Danger Zone -> Change visibility -> Public
  3. Проверь, что образ тянется анонимно:
       docker logout ghcr.io
       docker pull ghcr.io/$(echo "$OWNER" | tr '[:upper:]' '[:lower:]')/$REPO:latest
  4. Заполни ссылки и размер образа в SUBMISSION.md.
TXT
