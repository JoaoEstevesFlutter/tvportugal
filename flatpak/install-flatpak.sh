#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

MANIFEST="flatpak/io.github.joaoestevesflutter.tvportugal.local.yml"
BUILD_DIR=".flatpak-build"

echo "==> Checking Flathub remote and GNOME 50 runtime..."
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo

if ! command -v flatpak-builder >/dev/null 2>&1; then
    echo "Installing org.flatpak.Builder from Flathub..."
    flatpak install --user -y flathub org.flatpak.Builder org.gnome.Platform//50 org.gnome.Sdk//50
    BUILDER=(
        flatpak run
        --env="FLATPAK_USER_DIR=${HOME}/.local/share/flatpak"
        --filesystem="${HOME}/.local/share/flatpak"
        --command=flatpak-builder
        org.flatpak.Builder
    )
else
    flatpak install --user -y flathub org.gnome.Platform//50 org.gnome.Sdk//50
    BUILDER=(flatpak-builder)
fi

echo "==> Building and installing TV Portugal (user Flatpak)..."
"${BUILDER[@]}" --user --install --force-clean --disable-rofiles-fuse "$BUILD_DIR" "$MANIFEST"

echo "==> Done! You can launch TV Portugal from the Linux Mint menu or run:"
echo "    flatpak run io.github.joaoestevesflutter.tvportugal"
