#!/bin/bash
# Double-click to send new changes from this folder to the website.
cd "$(dirname "$0")" || exit 1
echo "Sending your planner to GitHub..."
if find . -path ./.git -prune -o \( -iname "*private*" -o -iname "*backup*" \) -print | grep -q .; then
  echo "STOP: a private file is inside this folder. Move it out first. Nothing was sent."
  read -r -p "Press Enter to close."; exit 1
fi
git add -A
git diff --cached --quiet || git commit -m "Update planner $(date +%F)"
if git pull --rebase && git push; then
  echo; echo "DONE. Wait 2 minutes, then open the planner again:"; echo "https://codebyankita.github.io/my-2027-planner/"
else
  echo; echo "It did not work. Take a screenshot of this window and show it to Claude."
fi
read -r -p "Press Enter to close."
