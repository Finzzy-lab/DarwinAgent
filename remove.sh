#!/usr/bin/env bash
set -euo pipefail

# Removes only artifacts created by install.sh. The source tree is never used
# as a deletion target and is intentionally left untouched.
INSTALL_ROOT="${DARWIN_INSTALL_DIR:-${HOME}/.local/share/darwin}"
BIN_DIR="${DARWIN_BIN_DIR:-${HOME}/.local/bin}"
CONFIG_DIR="${DARWIN_CONFIG_DIR:-${HOME}/.config/darwin}"
DARWIN_BIN="${BIN_DIR}/darwin"

safe_path() {
  local path="$1"
  [[ -n "$path" && "$path" != "/" && "$path" != "$HOME" ]]
}

for path in "$INSTALL_ROOT" "$DARWIN_BIN" "$CONFIG_DIR"; do
  if ! safe_path "$path"; then
    echo "Hata: güvenli olmayan silme yolu: $path" >&2
    exit 1
  fi
done

echo "Darwin kurulumunu kaldırma"
echo
echo "Silinecek kurulum yolları:"
echo "  - ${INSTALL_ROOT}  (sanal ortam ve kurulu paket)"
echo "  - ${DARWIN_BIN}    (terminal komutu)"
echo "  - ${CONFIG_DIR}    (global .env ve ayarlar)"
echo
echo "Kaynak kodu ve proje klasörleri silinmeyecek."
read -r -p "Devam etmek için REMOVE yazın: " confirmation
if [[ "$confirmation" != "REMOVE" ]]; then
  echo "İptal edildi."
  exit 0
fi

rm -rf -- "$INSTALL_ROOT"
rm -f -- "$DARWIN_BIN"
rm -rf -- "$CONFIG_DIR"

echo
echo "Darwin kurulumu kaldırıldı."
echo "Kaynak kodu korunuyor: $(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
