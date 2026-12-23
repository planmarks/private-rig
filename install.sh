#!/bin/bash
# Installs or updates Local AI on Ubuntu, Debian and Linux Mint. Safe to run again.
# On Windows, use install-windows.cmd instead.
#   sudo bash install.sh         page opens on this computer only
#   sudo bash install.sh --lan   page also opens from other devices at home
#   sudo bash install.sh --kicad also installs KiCad 10 for Engineering (about 1.5 GB)
#   sudo bash install.sh --cad   also installs OpenSCAD, for Engineering's 3D models (about 30 MB)
#   sudo bash install.sh --firmware[=esp32,stm32,pico,avr]
#                                also installs PlatformIO, the tools and debuggers of those chip families (all four: about 5 GB),
#                                and lets Engineering use USB serial ports and debug probes
#   sudo bash install.sh --images also installs the image helper for Engineering's Art tab: stable-diffusion.cpp
#                                (Vulkan), Z-Image Turbo, 4-bit (about 6.7 GB) and SD-Turbo (about 2 GB)
#   sudo bash install.sh --shapes also installs TripoSR, for 3D models made from a picture (about 3.5 GB)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

[ "$(id -u)" = 0 ] || { echo "Run: sudo bash install.sh"; exit 1; }
PERSON="${SUDO_USER:-}"
[ -n "$PERSON" ] && [ "$PERSON" != root ] || { echo "Run this with sudo from your normal account."; exit 1; }
HOST=127.0.0.1
KICAD=
CAD=
FW=
IMAGES=
SHAPES=
for a in "$@"; do
  case "$a" in
    --lan) HOST=0.0.0.0 ;;
    --kicad) KICAD=1 ;;
    --cad) CAD=1 ;;
    --firmware) FW=esp32,stm32,pico,avr ;;
    --images) IMAGES=1 ;;
    --shapes) SHAPES=1 ;;
    --firmware=*) FW="${a#--firmware=}"
      echo "$FW" | grep -qE '^(esp32|stm32|pico|avr)(,(esp32|stm32|pico|avr))*$' || { echo "Chip families: esp32, stm32, pico, avr"; exit 1; } ;;
    *) echo "Unknown option: $a"; exit 1 ;;
  esac
done

WSL=
grep -qi microsoft /proc/version && WSL=1
if ! command -v apt-get >/dev/null || [ ! -d /run/systemd/system ]; then
  echo "This installer needs Ubuntu, Debian or Linux Mint with systemd."; exit 1
fi
case "$(uname -m)" in
  x86_64|aarch64) ;;
  *) echo "This processor type is not supported: $(uname -m)"; exit 1 ;;
esac
if [ "$WSL" ]; then
  [ "$HOST" = 127.0.0.1 ] || { echo "--lan does not work on Windows yet."; exit 1; }
  # your Windows disks must not be open to the AI
  if [ -n "$(ls -A /mnt/c 2>/dev/null)" ]; then
    echo "Stopped: this Linux can see your Windows files. Use install-windows.cmd, which makes a closed-off one."; exit 1
  fi
fi
FIRST=
# the mark stays until the end, so an interrupted first setup continues next time
MARK=/opt/local-ai/.first-setup
if [ -e "$MARK" ] || [ ! -f /var/lib/local-ai/auth.json ]; then FIRST=1; fi
yes_to() { local a; read -r -p "$1 [Y/n] " a || a=n; case "$a" in [Nn]*) return 1 ;; esac; }

echo "1. Installing system packages"
apt-get update -q
apt-get install -y -q python3 python3-venv curl git acl zstd fonts-crosextra-carlito
apt-get install -y -q ieee-data || echo "   Note: ieee-data did not install, so the home network check cannot name the makers of network cards."
if [ "$KICAD" ] && ! { command -v kicad-cli >/dev/null && kicad-cli version 2>/dev/null | grep -qE '^(9|1[0-9])\.'; }; then
  # KiCad for Engineering, from the KiCad team's own package source; the 3D models (several GB) are left out
  if grep -qiE '^ID(_LIKE)?=.*(ubuntu|linuxmint)' /etc/os-release; then
    apt-get install -y -q software-properties-common
    add-apt-repository -y ppa:kicad/kicad-10.0-releases
    apt-get update -q
  fi
  apt-get install -y -q --no-install-recommends kicad kicad-symbols kicad-footprints kicad-templates python3
  kicad-cli version >/dev/null || { echo "KiCad did not install. Engineering works without it; try again later."; }
fi
if [ "$CAD" ] && ! command -v openscad >/dev/null; then
  # OpenSCAD turns the AI's code into STL files; Ubuntu's own package
  apt-get install -y -q --no-install-recommends openscad || echo "OpenSCAD did not install. Engineering works without it; try again later."
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed."; exit 1; }

echo "   Checking this computer"
python3 app/hardware.py
read -r MODEL NEED < <(python3 app/hardware.py --model)
if [ "$FIRST" ] && [ "$(df --output=avail -BG / | tail -1 | tr -dc 0-9)" -lt "$NEED" ]; then
  echo "Not enough free disk space. At least $NEED GB is needed."; exit 1
fi

echo "2. Creating the AI user and folders"
getent group aiworkspace >/dev/null || groupadd aiworkspace
id aiagent >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin -G aiworkspace aiagent
usermod -aG aiworkspace aiagent
usermod -aG aiworkspace "$PERSON"
# private files have their own user, which the web-reading program is not part of
getent group aiprivate >/dev/null || groupadd --system aiprivate
id aiprivate >/dev/null 2>&1 || useradd --system -g aiprivate --home-dir /nonexistent --shell /usr/sbin/nologin aiprivate
# the Incognito check helper: internet, no files. Its own folder keeps GHunt's Google sign-in.
id aicheck >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/local-ai-check --shell /usr/sbin/nologin aicheck
# the home network check: the home network, no internet and no files
id ailan >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin ailan
# Engineering: its projects and the Library to read, no private files and no internet
id aieng >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin aieng
id aiimg >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/local-ai-images --shell /usr/sbin/nologin aiimg
W=/srv/ai-workspace
for d in "" digests research; do
  install -d -o "$PERSON" -g aiworkspace -m 2770 "$W/$d"
done
K="$W/knowledge"
for d in "$K" "$K"/{inbox,me,documents,essays,notes,topics,portfolio,business,work,projects} "$W/invoices"; do
  # no links here: root must not be led to change other folders
  [ ! -L "$d" ] || { echo "Stopped: $d is a link. Replace it with a normal folder."; exit 1; }
  install -d -o "$PERSON" -g aiprivate -m 2770 "$d"
done
setfacl -m u:aiprivate:--x "$W"
# files made in Obsidian or in My Space, now or later, can be opened from both
for d in "$K" "$W/invoices"; do
  chgrp -R -h aiprivate "$d"
  setfacl -R -P -x g:aiworkspace,d:g:aiworkspace "$d" || true  # only older installs have it
  setfacl -R -P -m "u:$PERSON:rwX,g:aiprivate:rwX,o::-" "$d"
  find "$d" -type d -exec setfacl -m "d:u:$PERSON:rwX,d:g:aiprivate:rwX,d:o::-" {} +
done
install -d -o root -g aiworkspace -m 2775 /srv/ai-library
E="$W/engineering"
[ ! -L "$E" ] || { echo "Stopped: $E is a link. Replace it with a normal folder."; exit 1; }
install -d -o "$PERSON" -g aieng -m 2770 "$E"
# the shared datasheet shelf: copy PDFs in, or add them on the Datasheets page
[ ! -L "$E/Datasheets" ] || { echo "Stopped: $E/Datasheets is a link. Replace it with a normal folder."; exit 1; }
install -d -o "$PERSON" -g aieng -m 2770 "$E/Datasheets"
# the shared libraries for parts not in KiCad's own: imported, from LCSC, drawn by the AI, or copied in
[ ! -L "$E/Libraries" ] || { echo "Stopped: $E/Libraries is a link. Replace it with a normal folder."; exit 1; }
install -d -o "$PERSON" -g aieng -m 2770 "$E/Libraries"
setfacl -m u:aieng:--x "$W"
setfacl -R -P -m "u:$PERSON:rwX,g:aieng:rwX,o::-" "$E"
find "$E" -type d -exec setfacl -m "d:u:$PERSON:rwX,d:g:aieng:rwX,d:o::-" {} +
# Engineering and My Space read the Library, now and what is added later. They cannot change it
setfacl -R -P -m u:aieng:rX,u:aiprivate:rX /srv/ai-library
find /srv/ai-library -type d -exec setfacl -m d:u:aieng:rX,d:u:aiprivate:rX {} +

echo "3. Installing the program"
D=/opt/local-ai
install -d -m 0755 "$D"
[ -z "$FIRST" ] || touch "$MARK"
rm -rf "$D/app" "$D/web" "$D/assets" "$D/private" "$D/engineering"
cp -r app private engineering web assets requirements.txt "$D/"
[ -x "$D/venv/bin/pip" ] || python3 -m venv "$D/venv"
"$D/venv/bin/pip" install -q --disable-pip-version-check -r "$D/requirements.txt"
# reading answers aloud (Kokoro). Its package asks for Python up to 3.13, but it is plain Python and the parts it uses
# have newer builds, so a newer Python is allowed. If it still fails, everything else works without it.
"$D/venv/bin/pip" install -q --disable-pip-version-check --ignore-requires-python kokoro-onnx==0.6.1   || echo "Note: reading answers aloud could not be installed. Everything else works."
# the lighter voice, Piper (GPL-3.0). One build serves every Python from 3.9 on; its voices download when first chosen.
"$D/venv/bin/pip" install -q --disable-pip-version-check piper-tts==1.9.2 || echo "Note: the Piper voices could not be installed. Kokoro still reads answers aloud."
# road routes for My Maps (Valhalla). It needs Python 3.12 or newer; without it the maps work, only road routes do not.
"$D/venv/bin/pip" install -q --disable-pip-version-check pyvalhalla==3.9.3 || echo "Note: road routes for My Maps could not be installed (Python 3.12 or newer is needed). Maps, places and areas work."
# free OSINT programs for Incognito, each in its own folder so their parts do not clash
osint() {  # folder, then what pip installs
  local t=$1; shift
  [ -x "$D/osint/$t/bin/pip" ] || python3 -m venv "$D/osint/$t"
  "$D/osint/$t/bin/pip" install -q --disable-pip-version-check --no-warn-conflicts "$@"
}
osint sherlock sherlock-project==0.16.2 || echo "   Note: Sherlock could not be installed. Incognito works without it; run this again later."
osint maigret maigret==0.6.7 || echo "   Note: Maigret could not be installed. Incognito works without it; run this again later."
# GHunt without its own list of parts, then our list: the same, but with a newer Pillow that does not need building
{ osint ghunt --no-deps ghunt==2.3.4 && osint ghunt -r system/ghunt-requirements.txt; } ||
  echo "   Note: GHunt could not be installed. Incognito works without it; run this again later."
osint user-scanner user-scanner==1.5.2.7 || echo "   Note: user-scanner could not be installed. Incognito works without it; run this again later."
# exactly this version of theHarvester (4.11.1), from its own project page; it is not on PyPI. It needs Python 3.12 or newer
osint theHarvester "https://github.com/laramies/theHarvester/archive/fd832dee7936458a4f6e2029bf37ba6797228676.tar.gz" ||
  echo "   Note: theHarvester could not be installed. The company check works without it; run this again later."
# SpiderFoot (its master branch of 05/11/2023) does not run on new Pythons, so it gets a Python 3.11 of its own
spiderfoot() {
  local V=0f815a203afebf05c98b605dba5cf0475a0ee5fd-1 F="$D/osint/spiderfoot" T UV
  [ "$(cat "$F/version" 2>/dev/null)" != "$V" ] || return 0
  T="$(mktemp -d)" && rm -rf "$F" && mkdir -p "$F/app" &&
    git init -q "$T/sf" && git -C "$T/sf" fetch -q --depth 1 https://github.com/smicallef/spiderfoot "${V%-1}" && git -C "$T/sf" archive "${V%-1}" | tar -x -C "$F/app" &&
    python3 -m venv "$T/uv" && "$T/uv/bin/pip" install -q --disable-pip-version-check --no-cache-dir uv==0.14.0 || { rm -rf "$T"; return 1; }
  UV="$T/uv/bin/uv --no-config --no-cache --quiet"
  UV_PYTHON_INSTALL_DIR="$F/python" $UV python install --no-bin 3.11 && UV_PYTHON_INSTALL_DIR="$F/python" $UV venv --managed-python --python 3.11 "$F/venv" &&
    $UV pip install --python "$F/venv/bin/python" -r system/spiderfoot-requirements.txt &&
    (cd "$F/app" && HOME="$T" SPIDERFOOT_DATA="$T" SPIDERFOOT_CACHE="$T/cache" SPIDERFOOT_LOGS="$T/logs" "$F/venv/bin/python" sf.py -V >/dev/null) || { rm -rf "$T"; return 1; }
  rm -rf "$T"
  echo "$V" > "$F/version"
}
spiderfoot || { rm -rf "$D/osint/spiderfoot"; echo "   Note: SpiderFoot could not be installed. The company check works without it; run this again later."; }
python3 app/hardware.py --json > "$D/hardware.json"
"$D/venv/bin/python" -m compileall -q "$D/app" "$D/private" "$D/engineering"
chown -R root:root "$D"
chmod -R u=rwX,go=rX "$D"
rm -f /usr/local/bin/local-ai-wikipedia  # replaced by the Options page

echo "4. Setting the password"
install -d -o aiagent -g aiagent -m 0700 /var/lib/local-ai
if [ ! -f /var/lib/local-ai/auth.json ]; then
  until (cd "$D" && runuser -u aiagent -- "$D/venv/bin/python" -m app.auth); do echo "Try again."; done
fi

install -d -o aiprivate -g aiprivate -m 0700 /var/lib/local-private
if [ ! -f /var/lib/local-private/auth.json ]; then
  echo "My Space holds your private files. Choose a DIFFERENT password from the AI page."
  until (cd "$D" && runuser -u aiprivate -- env LOCALAI_STATE=/var/lib/local-private "$D/venv/bin/python" -m app.auth My Space); do echo "Try again."; done
fi

install -d -o aieng -g aieng -m 0700 /var/lib/local-engineering
if [ ! -f /var/lib/local-engineering/auth.json ] && [ -f /var/lib/local-private/auth.json ]; then
  # Engineering opens with the My Space password (only its salted fingerprint is copied)
  install -o aieng -g aieng -m 0600 /var/lib/local-private/auth.json /var/lib/local-engineering/auth.json
fi

if [ -f interests-saved.yaml ] && [ ! -s "$W/digests/interests.yaml" ]; then
  install -o aiagent -g aiworkspace -m 0660 interests-saved.yaml "$W/digests/interests.yaml"
fi
rm -f interests-saved.yaml
if [ "$FIRST" ]; then
  as_ai() { (cd "$D" && umask 0007 && runuser -u aiagent -- "$D/venv/bin/python" -m app.setup "$@"); }
  [ -f "$W/digests/interests.yaml" ] || as_ai place || echo "   Skipped. You can set your place in Options."
  if ! command -v ollama >/dev/null; then
    echo "The AI models run in Ollama, a free program from ollama.com."
    if yes_to "Download and install Ollama now?"; then
      T="$(mktemp)"
      curl -fsSL https://ollama.com/install.sh -o "$T" && sh "$T" || echo "   Ollama did not install. See https://ollama.com/download"
      rm -f "$T"
    fi
  fi
  if command -v ollama >/dev/null; then
    systemctl start ollama 2>/dev/null || true
    for _ in $(seq 20); do curl -fs -o /dev/null http://127.0.0.1:11434/ && break; sleep 1; done
    if [ ! -f /var/lib/local-ai/settings.json ] && yes_to "Download the suggested AI model $MODEL now?"; then
      if ollama pull "$MODEL"; then as_ai model "$MODEL"; else echo "   The download failed. Try again in Options."; fi
    fi
  fi
fi

rm -f "$MARK"

if [ "$FW" ]; then
  echo "   Installing PlatformIO for firmware ($FW); the first time this downloads a lot"
  [ -x "$D/pio/bin/pio" ] || python3 -m venv "$D/pio"
  "$D/pio/bin/pip" install -q --disable-pip-version-check platformio==6.1.18
  PIOCORE=/var/lib/local-engineering/platformio
  install -d -o aieng -g aieng -m 0700 "$PIOCORE"
  as_eng() { runuser -u aieng -- env HOME=/var/lib/local-engineering PLATFORMIO_CORE_DIR="$PIOCORE" \
    PLATFORMIO_SETTING_ENABLE_TELEMETRY=no "$D/pio/bin/pio" "$@"; }
  # one small build per board kind fetches its compiler, framework and upload tools (Engineering itself is offline)
  for fam in ${FW//,/ }; do
    case "$fam" in
      esp32) SETS="espressif32:esp32dev:arduino espressif32:esp32-s3-devkitc-1:arduino espressif32:esp32-c3-devkitm-1:arduino espressif32:esp32dev:espidf"
             TOOLS="platformio/tool-esptoolpy" ;;
      stm32) SETS="ststm32:bluepill_f103c8:arduino ststm32:blackpill_f411ce:arduino"
             TOOLS="platformio/tool-openocd platformio/tool-stm32duino platformio/tool-dfuutil" ;;
      pico)  SETS="raspberrypi:pico:arduino"; TOOLS="platformio/tool-rp2040tools platformio/tool-openocd-rp2040" ;;
      avr)   SETS="atmelavr:uno:arduino"; TOOLS="platformio/tool-avrdude" ;;
    esac
    for s in $SETS; do
      IFS=: read -r P B F <<< "$s"
      T="$(mktemp -d)"; mkdir -p "$T/src"
      printf '[env:x]\nplatform = %s\nboard = %s\nframework = %s\n' "$P" "$B" "$F" > "$T/platformio.ini"
      if [ "$F" = espidf ]; then
        printf '#include <stdio.h>\nvoid app_main(void) { printf("ok\\n"); }\n' > "$T/src/main.c"
      else
        printf '#include <Arduino.h>\nvoid setup() {}\nvoid loop() {}\n' > "$T/src/main.cpp"
      fi
      chown -R aieng:aieng "$T"
      echo "   $B ($F)"
      as_eng run -d "$T" >/dev/null 2>&1 || echo "   The tools for $B did not install; try again later."
      # a debug build with the board's probe fetches its GDB and OpenOCD too
      case "$B" in
        esp32dev) DT=esp-prog ;; esp32-s3-devkitc-1|esp32-c3-devkitm-1) DT=esp-builtin ;;
        bluepill_f103c8|blackpill_f411ce) DT=stlink ;; pico) DT=cmsis-dap ;; *) DT= ;;
      esac
      if [ "$DT" ]; then
        printf 'debug_tool = %s\n' "$DT" >> "$T/platformio.ini"
        as_eng run -d "$T" -t __debug >/dev/null 2>&1 || echo "   The debugging tools for $B did not install; try again later."
      fi
      rm -rf "$T"
    done
    for t in $TOOLS; do as_eng pkg install -g -t "$t" >/dev/null 2>&1 || echo "   $t did not install."; done
  done
  # USB: the boards' and probes' device rules from PlatformIO, and a service setting that lets Engineering use only
  # USB serial ports and USB devices (no other hardware)
  RULES="$("$D/pio/bin/python" -c 'import os, platformio; print(os.path.join(os.path.dirname(platformio.__file__), "assets", "system", "99-platformio-udev.rules"))')"
  if [ -f "$RULES" ]; then install -m 0644 "$RULES" /etc/udev/rules.d/99-platformio-udev.rules; udevadm control --reload-rules || true; udevadm trigger || true; fi
  getent group plugdev >/dev/null || groupadd -r plugdev
  install -d /etc/systemd/system/local-engineering.service.d
  cat > /etc/systemd/system/local-engineering.service.d/firmware.conf <<'CONF'
[Service]
# Firmware: USB serial ports (boards) and USB devices (ST-Link and other probes) only
PrivateDevices=no
DevicePolicy=closed
DeviceAllow=char-ttyUSB rw
DeviceAllow=char-ttyACM rw
DeviceAllow=char-usb_device rw
SupplementaryGroups=dialout plugdev
# compilers start many small programs
TasksMax=256
CONF
fi

# a model file, checked against its published SHA-256: get_model name url sha256
get_model() {
  local f="$MODELS_DIR/$1"
  [ -f "$f.ok" ] && [ -f "$f" ] && return 0
  echo "   $1"
  curl -fL --retry 3 -C - -o "$f.part" "$2" || { echo "$1 did not download; run the installer again to go on."; exit 1; }
  echo "$3  $f.part" | sha256sum -c --quiet || { rm -f "$f.part"; echo "$1 did not match its checksum; run the installer again."; exit 1; }
  mv "$f.part" "$f"; touch "$f.ok"; chmod 0644 "$f"
}
if [ "$IMAGES" ]; then
  echo "   Installing the image helper (stable-diffusion.cpp, Z-Image Turbo and SD-Turbo); about 8.7 GB the first time"
  MODELS_DIR="$D/sd/models"
  [ "$(uname -m)" = x86_64 ] || { echo "The image model is only set up here for x86_64 computers."; exit 1; }
  apt-get install -y -q unzip libvulkan1 vulkan-tools >/dev/null
  SDTAG=master-1278-f5917dd
  SDZIP=sd-master-f5917dd-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip
  SDSUM=428d3af2dd36176cfc1201e48bbeda56a3cf86f67bf5a2b02e23abfa270a8974
  install -d -m 0755 "$D/sd" "$D/sd/models"
  if [ "$(cat "$D/sd/version" 2>/dev/null)" != "$SDTAG" ]; then
    T="$(mktemp -d)"
    curl -fsSL --retry 3 -o "$T/sd.zip" "https://github.com/leejet/stable-diffusion.cpp/releases/download/$SDTAG/$SDZIP"
    echo "$SDSUM  $T/sd.zip" | sha256sum -c --quiet || { echo "The stable-diffusion.cpp download did not match its checksum."; exit 1; }
    unzip -q "$T/sd.zip" -d "$T/x"
    BIN="$(find "$T/x" -type f -name sd-cli | head -1)"
    [ "$BIN" ] || { echo "sd-cli was not in the stable-diffusion.cpp download."; exit 1; }
    find "$D/sd" -maxdepth 1 -type f ! -name version -delete
    cp -a "$(dirname "$BIN")"/. "$D/sd/"
    chmod 0755 "$D/sd/sd-cli"
    echo "$SDTAG" > "$D/sd/version"
    rm -rf "$T"
  fi
  get_model z_image_turbo-Q4_K.gguf https://huggingface.co/leejet/Z-Image-Turbo-GGUF/resolve/main/z_image_turbo-Q4_K.gguf \
    14b375ab4f226bc5378f68f37e899ef3c2242b8541e61e2bc1aff40976086fbd
  get_model ae.safetensors https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors \
    afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38
  get_model Qwen3-4B-Instruct-2507-Q4_K_M.gguf https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
    3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597
  get_model sd_turbo-f16-q8_0.gguf https://huggingface.co/Green-Sky/SD-Turbo-GGUF/resolve/19a31586d02d64a73b4419bc193b3ecfaf38e1f0/sd_turbo-f16-q8_0.gguf \
    d50be7655f0a554cf8041c145d88b210bd5f3c545423119dee62ae08cae51580
fi

if [ "$SHAPES" ]; then
  echo "   Installing TripoSR for 3D models from pictures; about 3.5 GB the first time"
  [ "$(uname -m)" = x86_64 ] || { echo "TripoSR is only set up here for x86_64 computers."; exit 1; }
  apt-get install -y -q git python3-venv >/dev/null
  MODELS_DIR="$D/shapes/models"
  install -d -m 0755 "$D/shapes" "$MODELS_DIR"
  SHAPEV=1
  if [ "$(cat "$D/shapes/version" 2>/dev/null)" != "$SHAPEV" ]; then
    rm -rf "$D/shapes/TripoSR" "$D/shapes/venv"
    # exactly this version of the code: git checks it against the number
    git init -q "$D/shapes/TripoSR"
    git -C "$D/shapes/TripoSR" fetch -q --depth 1 https://github.com/VAST-AI-Research/TripoSR 107cefdc244c39106fa830359024f6a2f1c78871
    git -C "$D/shapes/TripoSR" -c advice.detachedHead=false checkout -q 107cefdc244c39106fa830359024f6a2f1c78871
    # its own Python 3.12, apart from Ubuntu's: TripoSR's packages do not exist for the newest Python versions
    rm -rf "$D/shapes/uv" "$D/shapes/python"
    python3 -m venv "$D/shapes/uv"
    "$D/shapes/uv/bin/pip" install -q --disable-pip-version-check --no-cache-dir uv==0.14.0
    UV="$D/shapes/uv/bin/uv --no-config --no-cache --quiet"
    export UV_PYTHON_INSTALL_DIR="$D/shapes/python"
    $UV python install --no-bin 3.12
    $UV venv --managed-python --python 3.12 "$D/shapes/venv"
    # on the processor: small graphics cards do not have the 6 GB it wants
    $UV pip install --python "$D/shapes/venv/bin/python" --extra-index-url https://download.pytorch.org/whl/cpu \
      --index-strategy unsafe-best-match -r system/triposr-requirements.txt
    "$D/shapes/venv/bin/python" -c "import torch, transformers, onnxruntime, skimage, trimesh, omegaconf, einops" \
      || { echo "TripoSR's packages are installed but do not start. Send this output."; exit 1; }
    chmod -R go+rX "$D/shapes"
    echo "$SHAPEV" > "$D/shapes/version"
  fi
  get_model model.ckpt https://huggingface.co/stabilityai/TripoSR/resolve/5b521936b01fbe1890f6f9baed0254ab6351c04a/model.ckpt \
    429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee
  get_model silueta.onnx https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx \
    75da6c8d2f8096ec743d071951be73b4a8bc7b3e51d9a6625d63644f90ffeedb
  curl -fsSL --retry 3 -o "$MODELS_DIR/config.yaml" https://huggingface.co/stabilityai/TripoSR/resolve/5b521936b01fbe1890f6f9baed0254ab6351c04a/config.yaml
  chmod 0644 "$MODELS_DIR/config.yaml"
fi
if [ "$IMAGES$SHAPES" ]; then getent group render >/dev/null || groupadd -r render; fi

echo "5. Starting the services"
# a key so that only My Space can use the online check helper
install -d -o root -g root -m 0700 /etc/local-ai
if [ ! -s /etc/local-ai/check.key ]; then (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d " 
" > /etc/local-ai/check.key); fi
chmod 0600 /etc/local-ai/check.key
# and one so that only My Space can use the home network check
if [ ! -s /etc/local-ai/lan.key ]; then (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d " \n" > /etc/local-ai/lan.key); fi
chmod 0600 /etc/local-ai/lan.key
# and one so that only Engineering can ask My Space for passages
if [ ! -s /etc/local-ai/engineering.key ]; then (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d " \n" > /etc/local-ai/engineering.key); fi
chmod 0600 /etc/local-ai/engineering.key
# and one so that only Engineering can ask the image helper for pictures
if [ ! -s /etc/local-ai/images.key ]; then (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d " \n" > /etc/local-ai/images.key); fi
chmod 0600 /etc/local-ai/images.key
# and two for the desktop notifier in your own session: one for Chat, one for My Space, so Chat cannot use the second
install -d -o root -g root -m 0755 /etc/local-ai-notify
for k in chat space; do
  f="/etc/local-ai-notify/$k.key"
  if [ ! -s "$f" ]; then (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d " \n" > "$f"); fi
  chown "$PERSON:" "$f"; chmod 0400 "$f"
done
sed "s/@HOST@/$HOST/" system/local-ai.service > /etc/systemd/system/local-ai.service
install -m 0755 system/local-ai-home /usr/local/sbin/local-ai-home  # lets My Space reach Home Assistant, see the README
cp system/local-private.service system/local-engineering.service system/local-ai-check.service system/local-ai-lan.service system/local-ai-gpu.service system/local-ai-stop.service system/local-ai-stop.path /etc/systemd/system/
# an empty file that Chat, My Space and Engineering lock in turn, so one AI task runs at a time. Root owns it and nobody
# can write it, so nothing private can pass from one program to another through it.
echo "f /run/local-ai.lock 0444 root root -" > /etc/tmpfiles.d/local-ai.conf
systemd-tmpfiles --create /etc/tmpfiles.d/local-ai.conf
# when the memory runs out, the system stops the AI model rather than your browser
if systemctl cat ollama.service >/dev/null 2>&1; then
  install -d /etc/systemd/system/ollama.service.d
  printf '[Service]\nOOMScoreAdjust=800\n' > /etc/systemd/system/ollama.service.d/local-ai.conf
  OLLAMA_NEW=1
fi
rm -f /var/lib/local-ai/stop-request
systemctl daemon-reload
if [ "${OLLAMA_NEW:-}" ] && [ "$(systemctl show -p OOMScoreAdjust --value ollama)" = 800 ] && systemctl is-active -q ollama \
   && [ "$(cat "/proc/$(systemctl show -p MainPID --value ollama)/oom_score_adj" 2>/dev/null)" != 800 ]; then systemctl restart ollama; fi
systemctl enable -q local-ai local-private local-engineering local-ai-check local-ai-lan local-ai-gpu local-ai-stop.path
systemctl restart local-ai local-private local-engineering local-ai-check local-ai-lan local-ai-gpu local-ai-stop.path
if [ -x "$D/sd/sd-cli" ] || [ -d "$D/shapes/venv" ]; then  # the image helper, once installed with --images or --shapes
  cp system/local-ai-images.service /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable -q local-ai-images
  systemctl restart local-ai-images
fi
if [ -z "$WSL" ]; then  # Ubuntu notifications, also with the browser closed
  command -v notify-send >/dev/null || apt-get install -y -q libnotify-bin >/dev/null || echo "Note: libnotify-bin did not install, so there are no desktop notifications."
  install -m 0644 system/local-ai-notify.service /etc/systemd/user/
  systemctl --global enable -q local-ai-notify
  systemctl --user -M "$PERSON@" daemon-reload 2>/dev/null && systemctl --user -M "$PERSON@" restart local-ai-notify 2>/dev/null \
    || echo "Desktop notifications start the next time you sign in."
fi
if [ "$HOST" = 0.0.0.0 ] && command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  echo "Your firewall is on. To let home devices in, run this with your own network range:"
  echo "  sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp"
fi

for s in local-ai:8080 local-private:8081 local-ai-check:8082 local-engineering:8083 local-ai-lan:8085; do
  OK=
  for _ in $(seq 20); do
    curl -s -o /dev/null "http://127.0.0.1:${s#*:}/" && OK=1 && break
    sleep 1
  done
  [ "$OK" ] || { echo "${s%:*} did not start. Send this output:"; journalctl -u "${s%:*}" -n 30 --no-pager; exit 1; }
done

echo "6. Checking that private files are closed off"
if systemd-run -q --wait --pipe -p User=aiagent -p Group=aiworkspace ls "$K" >/dev/null 2>&1; then
  echo "PROBLEM: the web-reading program can see your private files. Stopping My Space."; systemctl disable -q --now local-private; exit 1
fi
net() { systemd-run -q --wait --pipe -p User=aiprivate "$@" curl -s -m 8 -o /dev/null http://1.1.1.1/ >/dev/null 2>&1; }
if ! net; then
  echo "   Note: there is no internet now, so the internet block could not be checked. Run this again later."
elif net -p IPAddressDeny=any -p IPAddressAllow=127.0.0.1; then
  echo "PROBLEM: the internet block does not work on this computer. Stopping My Space."; systemctl disable -q --now local-private; exit 1
fi
if systemd-run -q --wait --pipe -p User=aieng ls "$K" >/dev/null 2>&1; then
  echo "PROBLEM: Engineering can see your private files. Stopping it."; systemctl disable -q --now local-engineering; exit 1
fi
echo "   Good: the web-reading program and Engineering cannot see your private files."

echo
echo "Done. Open http://localhost:8080 on this computer."
echo "My Space: http://localhost:8081 (only on this computer)"
echo "Engineering: http://localhost:8083 (only on this computer; the My Space password opens it)"
if [ "$HOST" = 0.0.0.0 ]; then echo "From another home device: http://$(hostname -I | awk '{print $1}'):8080"; fi
command -v ollama >/dev/null || echo "Ollama is missing. Install it before using the AI."
[ "$WSL" ] || echo "Log out of Ubuntu and back in once, so you can open the files the AI saves."
