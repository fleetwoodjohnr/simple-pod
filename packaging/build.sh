#!/usr/bin/env bash
# Build Simple Pod's Linux installers into dist/: .rpm, .deb, Arch .pkg.tar.zst and AppImage, for
# x86_64 and aarch64 (Raspberry Pi and other 64-bit ARM). Each carries its own Python, Piper and two
# voices, so it works offline on any distro with glibc 2.28 or newer.
#   packaging/build.sh            both CPUs
#   packaging/build.sh x86_64     one
# Needs uv, podman (each format is built with its own distro's tools in a container), mksquashfs, unzip,
# ImageMagick, and the AppImage runtime electron-builder caches for the other Simple apps. Electron, for
# the desktop window, comes from electron-builder's cache or Electron's release page, checked either way.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(sed -nE 's/^VERSION = "(.*)"/\1/p' simplepod.py)
PYTHON=3.12.16  # onnxruntime has wheels for CPython 3.11 to 3.14
DEPS="piper-tts==1.9.0 onnxruntime==1.32.0"
VOICES="en_US-ljspeech-medium en_US-joe-medium"
RUNTIMES=${APPIMAGE_RUNTIMES:-$HOME/.cache/electron-builder/appimage/appimage-12.0.1}
ELECTRON=45.3.4  # same major version as Simple Cell

SUMMARY="Offline two-voice podcast maker"
DESC="Turns a two-speaker transcript into a podcast with Piper text-to-speech, offline. Use it in this computer's browser, or from a phone on the same Wi-Fi."
URL=https://github.com/fleetwoodjohnr/simple-pod
MAINTAINER="Simple Pod <fleetwoodjohnr@gmail.com>"
export UV_PYTHON_INSTALL_BIN=0  # never put these Pythons on the PATH
run() { podman run --rm -v "$PWD/build:/build:Z" -v "$PWD/dist:/dist:Z" "$@"; }

mkdir -p build dist
uv python install --no-bin --install-dir build/python "cpython-$PYTHON-linux-$(uname -m)-gnu" >/dev/null
HOSTPY=build/python/cpython-$PYTHON-linux-$(uname -m)-gnu/bin/python3
for v in $VOICES; do
  [ -f "voices/$v.onnx" ] || .venv/bin/python -m piper_tts.download_voices --data-dir voices "$v"
done

for ARCH in ${*:-x86_64 aarch64}; do
  case $ARCH in
    # RT names the AppImage runtime and Electron build; the checksums are from Electron's SHASUMS256.txt.
    x86_64) DEB=amd64 RT=x64 ESHA=696689916f56fc12dd3085527351751ff0845c37eda45df420fc0d7aecc841f3 ;;
    aarch64) DEB=arm64 RT=arm64 ESHA=619d0431bc7653acb10af4f803538322b8665926daf0938b87e6139ffb004b9d ;;
    *) echo "Unknown CPU: $ARCH (use x86_64 or aarch64)" >&2; exit 1 ;;
  esac
  echo "== $ARCH"
  B=build/$ARCH S=build/$ARCH/stage
  APP=$S/opt/simple-pod
  rm -rf "$B"
  mkdir -p "$APP/voices" "$S/usr/bin" "$S/usr/lib/systemd/user" "$S/usr/share/applications" \
    "$S/usr/share/icons/hicolor/scalable/apps"

  # Python, minus what a server never uses, plus Piper. Wheels are fetched for the target CPU.
  uv python install --no-bin --install-dir build/python "cpython-$PYTHON-linux-$ARCH-gnu" >/dev/null
  cp -a "build/python/cpython-$PYTHON-linux-$ARCH-gnu" "$APP/python"
  (cd "$APP/python" && rm -rf include share bin/{2to3,idle3,pip,pydoc3}* bin/python3*-config \
    lib/{libtcl,libtk,tcl,tk,itcl}* lib/python3.12/{idlelib,tkinter,turtledemo,ensurepip,lib2to3} \
    lib/python3.12/lib-dynload/_tkinter* lib/python3.12/site-packages/pip*)
  uv pip install --quiet --python "$HOSTPY" --target "$APP/python/lib/python3.12/site-packages" \
    --python-platform "$ARCH-manylinux_2_28" --python-version 3.12 --only-binary :all: --compile-bytecode $DEPS
  rm -rf "$APP/python/lib/python3.12/site-packages/bin"  # console scripts pointing at the build machine

  cp simplepod.py LICENSE "$APP/"
  cp -r web "$APP/web"
  install -m 755 packaging/simple-pod "$APP/simple-pod"
  for v in $VOICES; do cp "voices/$v.onnx" "voices/$v.onnx.json" "$APP/voices/"; done

  # The desktop window: Electron showing Simple Pod's page; see desktop/main.js.
  ZIP=$(ls "$HOME"/.cache/electron/*/electron-v$ELECTRON-linux-$RT.zip build/electron/electron-v$ELECTRON-linux-$RT.zip \
    2>/dev/null | head -1 || true)
  if [ -z "$ZIP" ]; then
    ZIP=build/electron/electron-v$ELECTRON-linux-$RT.zip
    mkdir -p build/electron
    curl -fsSL -o "$ZIP" "https://github.com/electron/electron/releases/download/v$ELECTRON/electron-v$ELECTRON-linux-$RT.zip"
  fi
  echo "$ESHA  $ZIP" | sha256sum -c --quiet
  W=$APP/electron
  unzip -q "$ZIP" -d "$W"
  mv "$W/electron" "$W/simple-pod"
  rm -f "$W/resources/default_app.asar"
  find "$W/locales" -name '*.pak' ! -name en-US.pak -delete
  mkdir "$W/resources/app"
  cp desktop/main.js desktop/preload.js desktop/package.json "$W/resources/app/"
  magick -background none -density 384 web/icon.svg -resize 256x256 "$W/resources/app/icon.png"
  chmod 4755 "$W/chrome-sandbox"  # owned by root in the packages: Chromium's setuid sandbox helper
  # Recommended, not required: without them (a headless server) Simple Pod opens in the browser.
  DEB_GUI=", libgtk-3-0, libnss3, libxss1, libxtst6, libatspi2.0-0, libgbm1, libasound2t64 | libasound2"
  RPM_GUI=$'\nRecommends: (gtk3 or libgtk-3-0)\nRecommends: (nss or mozilla-nss)\nRecommends: (libXScrnSaver or libXss1)\nRecommends: (libXtst or libXtst6)\nRecommends: at-spi2-core\nRecommends: (mesa-libgbm or libgbm1)\nRecommends: (alsa-lib or libasound2)'
  ARCH_GUI=$'\noptdepend = gtk3: the desktop window\noptdepend = nss: the desktop window\noptdepend = libxss: the desktop window\noptdepend = libxtst: the desktop window\noptdepend = alsa-lib: the desktop window'
  ln -s /opt/simple-pod/simple-pod "$S/usr/bin/simple-pod"
  cp web/icon.svg "$S/usr/share/icons/hicolor/scalable/apps/simple-pod.svg"
  cat > "$S/usr/share/applications/simple-pod.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Simple Pod
GenericName=Podcast Maker
Comment=$SUMMARY
Exec=simple-pod
Icon=simple-pod
Terminal=false
Categories=AudioVideo;Audio;
Keywords=podcast;text to speech;tts;transcript;
StartupWMClass=simple-pod
EOF
  cat > "$S/usr/lib/systemd/user/simple-pod.service" <<EOF
[Unit]
Description=Simple Pod podcast generator

[Service]
ExecStart=/opt/simple-pod/simple-pod serve
Restart=on-failure

[Install]
WantedBy=default.target
EOF

  # One tree per format (hard links, so no extra space), each saying which release download it
  # updates from: Settings offers that file when a new version is out.
  tree() { cp -al "$S" "$B/$1" && printf '%s\n' "$2" > "$B/$1/opt/simple-pod/packaged"; }

  tree deb "_$DEB.deb"
  mkdir "$B/deb/DEBIAN"
  cat > "$B/deb/DEBIAN/control" <<EOF
Package: simple-pod
Version: $VERSION-1
Architecture: $DEB
Maintainer: $MAINTAINER
Installed-Size: $(du -sk --exclude=DEBIAN "$B/deb" | cut -f1)
Depends: openssl, ca-certificates, openssh-client
Recommends: ffmpeg, avahi-utils, xdg-utils$DEB_GUI
Section: sound
Priority: optional
Homepage: $URL
Description: $SUMMARY
 $DESC
EOF
  run docker.io/library/debian:12 dpkg-deb --root-owner-group -Zxz --build "/$B/deb" "/dist/simple-pod_$VERSION-1_$DEB.deb"

  tree rpm ".$ARCH.rpm"
  cat > "$B/simple-pod.spec" <<EOF
Name: simple-pod
Version: $VERSION
Release: 1
Summary: $SUMMARY
License: MIT
URL: $URL
# Python, Piper and the voices are bundled: rpm mustn't derive requirements or provides from them.
AutoReqProv: no
Requires: openssl
Requires: ca-certificates
# ssh-keygen checks the signature on an update's checksums.
Requires: (openssh-clients or openssh)
Recommends: /usr/bin/ffmpeg
Recommends: (avahi-tools or avahi-utils)
Recommends: xdg-utils$RPM_GUI
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none

%description
$DESC

%install
cp -a /$B/rpm/. %{buildroot}/

%files
%defattr(-,root,root,-)
/opt/simple-pod
/usr/bin/simple-pod
/usr/lib/systemd/user/simple-pod.service
/usr/share/applications/simple-pod.desktop
/usr/share/icons/hicolor/scalable/apps/simple-pod.svg
EOF
  run registry.fedoraproject.org/fedora:45 sh -c "dnf -q install -y rpm-build >/dev/null 2>&1 && rpmbuild -bb --quiet \
    --target $ARCH --define '_rpmdir /dist' --define '_binary_payload w19T8.zstdio' \
    --define '_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm' /$B/simple-pod.spec"

  tree arch "-$ARCH.pkg.tar.zst"
  cat > "$B/arch/.PKGINFO" <<EOF
pkgname = simple-pod
pkgbase = simple-pod
pkgver = $VERSION-1
pkgdesc = $SUMMARY
url = $URL
builddate = $(date +%s)
packager = $MAINTAINER
size = $(du -sb "$B/arch" | cut -f1)
arch = $ARCH
license = MIT
depend = openssl
depend = ca-certificates
depend = openssh
optdepend = ffmpeg: MP3 output (WAV without it)
optdepend = avahi: the simple-pod.local address
optdepend = xdg-utils: open the browser from the app menu$ARCH_GUI
EOF
  run -w "/$B/arch" docker.io/library/archlinux:latest sh -c "export LANG=C;
    bsdtar --no-xattrs --no-acls --no-fflags -czf .MTREE --format=mtree --options='!all,use-set,type,uid,gid,mode,time,size,md5,sha256,link' .PKGINFO opt usr &&
    bsdtar --no-xattrs --no-acls --no-fflags -cf - .MTREE .PKGINFO opt usr | zstd -q -T0 -19 > /dist/simple-pod-$VERSION-1-$ARCH.pkg.tar.zst"

  if [ -f "$RUNTIMES/runtime-$RT" ]; then
    D=$B/AppDir
    cp -al "$APP" "$D"
    rm -f "$D/electron/chrome-sandbox"  # setuid can't work from an AppImage; the launcher handles it
    printf '%s\n' "-$ARCH.AppImage" > "$D/packaged"
    ln -s simple-pod "$D/AppRun"
    cp "$S/usr/share/applications/simple-pod.desktop" "$D/"
    cp web/icon.svg "$D/simple-pod.svg"
    ln -s simple-pod.svg "$D/.DirIcon"
    mksquashfs "$D" "$B/AppDir.squashfs" -root-owned -no-xattrs -noappend -comp gzip -quiet
    cat "$RUNTIMES/runtime-$RT" "$B/AppDir.squashfs" > "dist/Simple-Pod-$VERSION-$ARCH.AppImage"
    chmod 755 "dist/Simple-Pod-$VERSION-$ARCH.AppImage"
  else
    echo "Skipping the AppImage: no runtime at $RUNTIMES/runtime-$RT (set APPIMAGE_RUNTIMES)." >&2
  fi
done

(cd dist && rm -f "SHA256SUMS-$VERSION" "SHA256SUMS-$VERSION.sig" && sha256sum -- *"$VERSION"* > "SHA256SUMS-$VERSION")
# Installed copies install an update only if the release key signed its checksums (see fetch_package).
KEY=.release-keys/simple-pod-release
if [ -f "$KEY" ]; then
  ssh-keygen -q -Y sign -f "$KEY" -n simple-pod-release "dist/SHA256SUMS-$VERSION"
  ssh-keygen -Y verify -f release-signers -I simple-pod-release -n simple-pod-release \
    -s "dist/SHA256SUMS-$VERSION.sig" < "dist/SHA256SUMS-$VERSION" >/dev/null
else
  echo "No release key at $KEY: SHA256SUMS-$VERSION is unsigned, so installed copies won't install this build." >&2
fi
ls -lh dist
