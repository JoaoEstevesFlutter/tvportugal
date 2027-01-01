# Flathub Submission Checklist (Linux Mint Software Manager)

Linux Mint's Software Manager displays Flatpak applications published on **Flathub**. This project is already structured to follow Flathub's technical, licensing, metadata, and sandbox guidelines.

## What Is Already Compliant

- **Active runtime**: Targets `org.gnome.Platform` / `org.gnome.Sdk` branch `'50'`
- **Build system**: Standard `meson` build installing to `/app`, zero network access during build, no precompiled blobs
- **English default UI & metadata**: Required by Flathub, with full Portuguese (`pt`) translation via `gettext` (`po/pt.po`)
- **Minimal sandbox permissions (`finish-args`)**:
  - `--share=ipc`
  - `--socket=fallback-x11`
  - `--socket=wayland`
  - `--device=dri`
  - `--socket=pulseaudio`
  - `--share=network`
  - No broad `--filesystem=home` or `--talk-name=org.freedesktop.Flatpak` permissions
- **Self-contained media playback**: Uses GStreamer from `org.gnome.Platform` (does not shell out to missing host binaries inside Flatpak)
- **License**: Full GPL-3.0 text in `LICENSE`, installed to `/app/share/licenses/<app-id>/LICENSE`, matching `<project_license>GPL-3.0-or-later</project_license>`
- **AppStream MetaInfo**:
  - Located at `/app/share/metainfo/<app-id>.metainfo.xml`
  - Uses `type="desktop-application"`
  - `<metadata_license>CC0-1.0</metadata_license>`
  - `<content_rating type="oars-1.1" />`
  - `<developer id="...">`
  - `<branding>`, `<launchable>`, `<releases>`, `<categories>`, `<keywords>`
- **Desktop file**: Validated with `desktop-file-validate`, uses matching reverse-DNS `Icon=` and `StartupWMClass=`
- **Icons**: Scalable SVG (`128x128` viewBox) and symbolic SVG installed in `hicolor`

## Steps Required Before Opening Your Flathub PR

1. **Claim a verified reverse-DNS App ID**  
   Flathub requires your App ID to match a domain you control or your GitHub account (`io.github.<your-username>.tvportugal`). Run:
   ```bash
   chmod +x scripts/set-app-id.sh
   ./scripts/set-app-id.sh <your-github-username> <your-repo-name>
   ```
   Also update the developer name in `data/<app-id>.metainfo.xml` and `authors` in `tv_portugal/main.py`.

2. **Push to GitHub and tag a release**  
   ```bash
   git init
   git add .
   git commit -m "Initial release v1.0.0"
   git remote add origin https://github.com/<your-github-username>/<your-repo-name>.git
   git push -u origin main
   git tag v1.0.0
   git push origin v1.0.0
   git rev-parse v1.0.0
   ```

3. **Capture & add screenshots (required by Flathub)**  
   Take at least 1 windowed screenshot (include window frame/shadow, avoid empty states) showing TV Portugal playing a channel. Commit it to `data/screenshots/main-window.png`, tag the release, and uncomment the `<screenshots>` section in `data/<app-id>.metainfo.xml` pointing to the pinned **tag or commit SHA** (never `main`/`master`):
   ```xml
   <screenshots>
     <screenshot type="default">
       <caption>TV Portugal playing a live Portuguese channel</caption>
       <image>https://raw.githubusercontent.com/<user>/<repo>/v1.0.0/data/screenshots/main-window.png</image>
     </screenshot>
   </screenshots>
   ```

4. **Update the Flathub manifest source**  
   In `flatpak/<app-id>.yml`, replace `url`, `tag`, and `commit` with your real GitHub repository URL and the exact commit SHA from `git rev-parse v1.0.0`.

5. **Run Flathub's official linter locally**  
   ```bash
   flatpak install --user -y flathub org.flatpak.Builder
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest flatpak/<app-id>.yml
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder appstream data/<app-id>.metainfo.xml
   ```
   After building with `flatpak-builder --repo=repo .flatpak-build flatpak/<app-id>.yml`:
   ```bash
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
   ```
   Fix any reported errors or warnings.

6. **Submit to Flathub**  
   - Fork `https://github.com/flathub/flathub`
   - Create a branch named after your App ID (`io.github.<user>.tvportugal`) from `new-pr`
   - Add `<app-id>.yml` to the root of the fork
   - Open a pull request against `flathub/flathub` (`new-pr` branch)
   - Flathub CI builds your app automatically and reviewers verify permissions, metadata, and screenshots.
   - Once merged, TV Portugal appears in Flathub and automatically becomes available inside the **Linux Mint Software Manager**.

## Legal Note for Reviewers

`https://m3upt.com/iptv` is an open, community-maintained playlist that links exclusively to publicly accessible, free-to-air Portuguese broadcasts (RTP, SIC, TVI, news, radio, and public beach cameras). Mention this clearly in your Flathub PR description to speed up review.
