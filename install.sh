#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
INSTALL_ROOT="${DARWIN_INSTALL_DIR:-${HOME}/.local/share/darwin}"
BIN_DIR="${DARWIN_BIN_DIR:-${HOME}/.local/bin}"
CONFIG_DIR="${DARWIN_CONFIG_DIR:-${HOME}/.config/darwin}"
VENV_DIR="${INSTALL_ROOT}/.venv"

umask 077

ask_yes_no() {
  local prompt="$1" default="${2:-n}" answer
  read -r -p "${prompt} [y/N]: " answer || true
  answer="${answer:-$default}"
  [[ "$answer" =~ ^[Yy]$ ]]
}

echo "Darwin kurulum sihirbazı"
echo "------------------------"

if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
  echo "Hata: ${PYTHON_BIN} bulunamadı. Python 3.11 veya daha yeni bir sürüm kurun." >&2
  exit 1
fi

"${PYTHON_BIN}" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Hata: Darwin Python 3.11 veya daha yeni bir sürüm gerektirir.")
PY

mkdir -p "${INSTALL_ROOT}" "${BIN_DIR}" "${CONFIG_DIR}"

ENV_FILE="${CONFIG_DIR}/.env"
if [[ -e "${ENV_FILE}" ]] && ! ask_yes_no "Mevcut global ayarlar yeniden yapılandırılsın mı?" "y"; then
  echo "Mevcut ayarlar korunacak."
  CONFIGURE_ENV=0
else
  CONFIGURE_ENV=1
fi

if [[ "${CONFIGURE_ENV}" == "1" ]]; then
  echo
  echo "Sağlayıcı seçin:"
  echo "  1) Google Gemini"
  echo "  2) OpenAI uyumlu / yerel sunucu"
  read -r -p "Seçiminiz [1]: " provider_choice || true
  provider_choice="${provider_choice:-1}"
  if [[ "$provider_choice" != "1" && "$provider_choice" != "2" ]]; then
    echo "Geçersiz seçim; Google Gemini kullanılacak."
    provider_choice="1"
  fi

  provider="gemini"
  api_key=""
  base_url=""
  if [[ "$provider_choice" == "1" ]]; then
    echo "Gemini API anahtarınız ekranda gösterilmeyecek."
    read -r -s -p "GEMINI_API_KEY: " api_key || true
    echo
  else
    provider="openai-compatible"
    read -r -p "Sunucu adresi [http://localhost:11434/v1]: " base_url || true
    base_url="${base_url:-http://localhost:11434/v1}"
    read -r -s -p "API anahtarı (yerel sunucuda boş bırakabilirsiniz): " api_key || true
    echo
  fi

  if ask_yes_no "Terminal komutlarını sandbox içinde çalıştır?" "y"; then
    terminal_sandbox=1
  else
    terminal_sandbox=0
  fi
  if ask_yes_no "Dosya yazma ve komutlarda her seferinde onay iste?" "y"; then
    permission_mode="ask"
  else
    permission_mode="read-only"
  fi
  if ask_yes_no "Browser-use desteğini kur?" "n"; then
    install_browser=1
    echo "Domain allowlist güvenlik sınırıdır; en az bir domain önerilir."
    read -r -p "İzin verilen domainler (virgülle ayırın): " browser_domains || true
  else
    install_browser=0
    browser_domains=""
  fi

  env_tmp="${ENV_FILE}.tmp.$$"
  {
    echo "# Darwin global configuration; keep this file private."
    echo "DARWIN_PROVIDER=${provider}"
    if [[ "$provider" == "gemini" ]]; then
      printf 'GEMINI_API_KEY=%s\n' "$api_key"
    else
      printf 'DARWIN_PROVIDER_API_KEY=%s\n' "$api_key"
      printf 'DARWIN_PROVIDER_BASE_URL=%s\n' "$base_url"
    fi
    echo "DARWIN_TERMINAL_SANDBOX=${terminal_sandbox}"
    echo "DARWIN_PERMISSION_MODE=${permission_mode}"
    if [[ "$install_browser" == "1" ]]; then
      echo "DARWIN_BROWSER_USE=1"
      printf 'DARWIN_BROWSER_ALLOWED_DOMAINS=%s\n' "$browser_domains"
    else
      echo "DARWIN_BROWSER_USE=0"
    fi
  } > "${env_tmp}"
  chmod 600 "${env_tmp}"
  mv -f "${env_tmp}" "${ENV_FILE}"
else
  install_browser="${DARWIN_INSTALL_BROWSER:-0}"
fi

if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  echo "Darwin sanal ortamı oluşturuluyor..."
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
fi

# A previous interrupted install can leave the interpreter present while pip
# is missing. Repair that state before attempting package installation.
if ! "${VENV_DIR}/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "Sanal ortam pip ile onarılıyor..."
  if ! "${VENV_DIR}/bin/python" -m ensurepip --upgrade >/dev/null 2>&1 || \
     ! "${VENV_DIR}/bin/python" -m pip --version >/dev/null 2>&1; then
    echo "Sanal ortam yeniden oluşturuluyor..."
    rm -rf -- "${VENV_DIR}"
    "${PYTHON_BIN}" -m venv "${VENV_DIR}"
  fi
fi

echo "Darwin kuruluyor..."
if [[ "${install_browser:-0}" == "1" ]]; then
  "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check -e "${PROJECT_ROOT}[browser,web]"
  if command -v uvx >/dev/null 2>&1; then
    UVX_BIN="$(command -v uvx)"
  elif [[ -x "${VENV_DIR}/bin/uvx" ]]; then
    UVX_BIN="${VENV_DIR}/bin/uvx"
  else
    echo "Browser-use Chromium kurulumu için uv hazırlanıyor..."
    "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check uv
    UVX_BIN="${VENV_DIR}/bin/uvx"
  fi
  if [[ -x "${UVX_BIN}" ]] || command -v "${UVX_BIN}" >/dev/null 2>&1; then
    "${UVX_BIN}" playwright install chromium --no-shell
  else
    echo "Uyarı: uvx bulunamadı; Chromium otomatik kurulamadı." >&2
  fi
else
  "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check -e "${PROJECT_ROOT}[web]"
fi

cat > "${BIN_DIR}/darwin" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/darwin" "\$@"
EOF
chmod 755 "${BIN_DIR}/darwin"

if [[ ! -e "${CONFIG_DIR}/.env.example" ]]; then
  cat > "${CONFIG_DIR}/.env.example" <<'EOF'
# Copy this file to .env and add your key. Never commit .env.
GEMINI_API_KEY=
# DARWIN_MODEL=gemini-...
# DARWIN_PERMISSION_MODE=ask
# DARWIN_TERMINAL_SANDBOX=1
EOF
fi
chmod 600 "${CONFIG_DIR}/.env.example"

echo
echo "Darwin kuruldu."
echo "Global ayar dosyası: ${ENV_FILE}"
echo "Komut: ${BIN_DIR}/darwin"
if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
  echo "PATH'e eklemek için: export PATH=\"${BIN_DIR}:\$PATH\""
fi
echo "İlk kullanım: ${BIN_DIR}/darwin"
