#!/bin/bash
cd "$(dirname "$0")" || exit 1
for py in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"; do
  if [[ -x "$py" ]] && "$py" -c 'import tkinter' 2>/dev/null; then
    "$py" viewer.py "$@" && exit 0
  fi
done
echo 'Could not start the viewer. See errors above or install Python 3 with Tkinter from python.org.'
read -r -p 'Press Return to close.'
