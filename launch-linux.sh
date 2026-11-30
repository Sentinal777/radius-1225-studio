#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Python 3 is required. On Ubuntu: sudo apt install python3 python3-tk python3-serial' >&2
    exit 1
fi
if ! python3 -c 'import tkinter' >/dev/null 2>&1; then
    printf '%s\n' 'Tkinter is missing. On Ubuntu: sudo apt install python3-tk python3-serial' >&2
    exit 1
fi
exec python3 radius_studio.py
