#!/bin/bash
# Parte de usuario (sem root): servico systemd --user e comando `away`. Reversivel: ./install-user.sh remove
set -e
D=$(cd "$(dirname "$0")" && pwd); U=$HOME/.config/systemd/user; B=$HOME/.local/bin
sd() { [ -n "$AA_NO_SYSTEMD" ] || systemctl --user "$@"; }
case "${1:-install}" in
install)
  mkdir -p "$U" "$B"
  sed "s|%h/adaptive-away|$D|" "$D/away-daemon.service" > "$U/away-daemon.service"
  ln -sf "$D/away-ctl" "$B/away"
  sd daemon-reload; sd enable --now away-daemon
  echo "instalado. Teste: away status   (se 'away' nao for achado, ponha $B no PATH)";;
remove)
  sd disable --now away-daemon 2>/dev/null || true
  rm -f "$U/away-daemon.service" "$B/away"; sd daemon-reload
  echo "removido";;
*) echo "uso: $0 [install|remove]"; exit 1;;
esac
