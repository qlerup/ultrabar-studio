FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && rm -rf /var/lib/apt/lists/*
WORKDIR /pkg/opt/ultrabar-studio
COPY workspace/requirements.txt .
RUN python3 -m venv /tmp/build && /tmp/build/bin/pip install --no-cache-dir --no-compile --target vendor -r requirements.txt
COPY workspace/*.py ./
COPY workspace/static ./static
COPY workspace/assets ./assets
COPY LICENSE /pkg/usr/share/doc/ultrabar-studio/copyright
COPY workspace/linux/launcher /pkg/usr/bin/ultrabar-studio
COPY workspace/linux/ultrabar-studio.desktop /pkg/usr/share/applications/ultrabar-studio.desktop
COPY workspace/linux/control /pkg/DEBIAN/control
RUN sed -i 's/WINDOWS APP/LINUX APP/;s/Close keeps Studio running.<br>Use the tray icon to reopen or exit./Closing this window exits Studio./;s/Start with Windows/Start at login/;s/Open Studio automatically when you sign in to Windows./Automatic startup is unavailable in this preview./' static/index.html && sed -i 's/Available in the installed Windows app./Automatic startup is unavailable in this Linux preview./' static/app.js
RUN set -eu; version=$(python3 -c 'from updates import VERSION; print(VERSION)'); sed -i "s/@VERSION@/$version/" /pkg/DEBIAN/control; chmod 755 /pkg/usr/bin/ultrabar-studio /pkg/DEBIAN; chmod 644 /pkg/DEBIAN/control /pkg/usr/share/applications/ultrabar-studio.desktop; install -Dm644 assets/studio.png /pkg/usr/share/pixmaps/ultrabar-studio.png; mkdir /out; dpkg-deb --root-owner-group -Zxz -z2 --build /pkg "/out/ultrabar-studio_${version}_amd64.deb"
FROM scratch
COPY --from=build /out/ /
