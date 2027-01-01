#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <github-username> <repo-name>"
    echo "Example: $0 joaosilva tv-portugal"
    exit 1
fi

GH_USER="$1"
GH_USER_LOWER="${GH_USER,,}"
REPO_NAME="$2"
OLD_ID="io.github.tvportugal.tvportugal"
OLD_DEV="io.github.tvportugal"
NEW_ID="io.github.${GH_USER_LOWER}.tvportugal"
NEW_DEV="io.github.${GH_USER_LOWER}"

cd "$(dirname "$0")/.."

echo "Updating App ID: ${OLD_ID} -> ${NEW_ID}"

# Rename files containing OLD_ID
for f in \
    "data/${OLD_ID}.desktop" \
    "data/${OLD_ID}.metainfo.xml" \
    "data/icons/hicolor/scalable/apps/${OLD_ID}.svg" \
    "data/icons/hicolor/symbolic/apps/${OLD_ID}-symbolic.svg" \
    "flatpak/${OLD_ID}.yml" \
    "flatpak/${OLD_ID}.local.yml"; do
    if [ -e "$f" ]; then
        new_f="${f//$OLD_ID/$NEW_ID}"
        mv "$f" "$new_f"
    fi
done

# Replace references in project files
grep -rl --exclude-dir=.git --exclude-dir=.flatpak-build --exclude=set-app-id.sh "$OLD_ID" . | while read -r file; do
    sed -i "s/${OLD_ID}/${NEW_ID}/g" "$file"
done

sed -i "s/${OLD_DEV}/${NEW_DEV}/g" "data/${NEW_ID}.metainfo.xml"
sed -i "s|https://github.com/tvportugal/tv-portugal|https://github.com/${GH_USER}/${REPO_NAME}|g" \
    "data/${NEW_ID}.metainfo.xml" "po/pt.po"
sed -i "s|https://github.com/USERNAME/tv-portugal|https://github.com/${GH_USER}/${REPO_NAME}|g" \
    "flatpak/${NEW_ID}.yml" "data/${NEW_ID}.metainfo.xml"

echo "Done! Next steps:"
echo "  1. Review changes with: git diff"
echo "  2. Update developer name & authors in metainfo.xml and tv_portugal/main.py"
echo "  3. Follow FLATHUB_SUBMISSION.md"
