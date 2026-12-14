#!/bin/sh
# Минимальный образ Ubuntu может не содержать даже Python.
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo 'Нужен Python 3.11+. Для Ubuntu 24.04 выполните sudo apt update && sudo apt install python3'
    echo 'Остальные зависимости пока не проверены. Повторите эту команду после установки Python.'
    exit 1
fi
exec python3 -B "$(dirname "$0")/doctor.py" "$@"
