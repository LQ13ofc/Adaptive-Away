#!/bin/bash
# Gera adaptive-away-VERSAO.tar.gz com os arquivos rastreados pelo git (sem testes de CI nem lixo local). Uso: ./make-release.sh 1.0.0
set -e; cd "$(dirname "$0")"; V=${1:?uso: ./make-release.sh VERSAO}
git diff --quiet && git diff --cached --quiet || { echo "ha mudancas nao commitadas"; exit 1; }
git archive --format=tar.gz --prefix="adaptive-away-$V/" -o "adaptive-away-$V.tar.gz" HEAD
echo "gerado: adaptive-away-$V.tar.gz"; sha256sum "adaptive-away-$V.tar.gz"
