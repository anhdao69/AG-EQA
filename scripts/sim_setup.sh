#!/bin/bash
# Install, start and stop CARLA-Air for the AG-EQA scripts.
#
#   bash scripts/sim_setup.sh install   download CARLA-Air v0.1.7 (6.8 GB, 18 GB unpacked)
#                                       and make a Python 3.10 environment
#   bash scripts/sim_setup.sh start     start the simulator with no window and load Town03
#   bash scripts/sim_setup.sh status    say whether it is running
#   bash scripts/sim_setup.sh stop      stop it
#
# Everything goes into $AGEQA_SIM_DIR (default: ~/ag-eqa-sim).
# Set AGEQA_GPU to choose the graphics card (default 0).
# Needs: an NVIDIA GPU with Vulkan, curl, unzip, and uv (https://docs.astral.sh/uv/).
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SIM="${AGEQA_SIM_DIR:-$HOME/ag-eqa-sim}"
GPU="${AGEQA_GPU:-0}"
APP="$SIM/CarlaAir-v0.1.7"
BIN="$APP/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping"
PY="$SIM/venv/bin/python"
URL="https://huggingface.co/tianlezeng/CarlaAIr-v0.1.7/resolve/main/CarlaAir-v0.1.7.zip"
MODULE_URL="https://raw.githubusercontent.com/louiszengCN/CarlaAir/main/env_setup/carla_python_module.tar.gz"

running() { pgrep -x "CarlaUE4-Linux-" > /dev/null; }   # process names are cut to 15 letters

case "$1" in
install)
    mkdir -p "$SIM" && cd "$SIM"
    if [ ! -x "$BIN" ]; then
        echo "Downloading CARLA-Air (6.8 GB) ..."
        curl -L -C - -o CarlaAir-v0.1.7.zip "$URL"
        echo "Unpacking (18 GB) ..."
        unzip -q -o CarlaAir-v0.1.7.zip -d .
        chmod +x "$BIN"
    fi
    if [ ! -x "$PY" ]; then
        uv venv -q --python 3.10 venv
    fi
    # CARLA-Air has its own carla module (Python 3.10 only); the one on PyPI does not match.
    # Use the copy from the CARLA-Air GitHub repository: the one inside the zip needs
    # system Boost libraries and fails to import without them.
    SITE="$("$PY" -c 'import site; print(site.getsitepackages()[0])')"
    MODULE="${AGEQA_CARLA_MODULE:-$SIM/carla_python_module.tar.gz}"
    [ -f "$MODULE" ] || curl -L -o "$MODULE" "$MODULE_URL"
    rm -rf "$SITE/carla" "$SITE/carla.libs"
    tar xzf "$MODULE" -C "$SITE"
    uv pip install -q --python "$PY" numpy Pillow setuptools wheel msgpack-rpc-python
    uv pip install -q --python "$PY" --no-build-isolation airsim
    # AirSim reads its settings from this fixed place.
    mkdir -p "$HOME/Documents/AirSim"
    [ -f "$HOME/Documents/AirSim/settings.json" ] || cp "$APP/AirSimConfig/settings.json" "$HOME/Documents/AirSim/settings.json"
    "$PY" -c "import carla, airsim, numpy, PIL; print('Python environment ready:', '$PY')"
    ;;
start)
    [ -x "$BIN" ] || { echo "Not installed. Run: bash scripts/sim_setup.sh install"; exit 1; }
    if running; then echo "Already running."; else
        export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json
        cd "$APP"
        nohup "$BIN" CarlaUE4 -RenderOffScreen -ResX=1280 -ResY=720 -carla-rpc-port=2000 \
            -quality-level=Epic -TexturePoolSize=2048 -unattended -nosound -graphicsadapter="$GPU" \
            > "$SIM/sim.log" 2>&1 &
        echo "Starting CARLA-Air on GPU $GPU (log: $SIM/sim.log) ..."
        for _ in $(seq 1 90); do ss -tln 2>/dev/null | grep -q ":2000 " && break; sleep 2; done
        ss -tln | grep -q ":2000 " || { echo "The simulator did not open port 2000. See $SIM/sim.log"; exit 1; }
        sleep 5
    fi
    # The map named on the command line is ignored by this build, so load it through the API.
    cd "$HERE/scripts" && "$PY" -c "
from sim_lib import connect
client, world = connect('Town03')
print('CARLA-Air is ready, map:', world.get_map().name)" 2>&1 | grep -v WARNING
    ;;
status)
    if running; then echo "running"; else echo "stopped"; fi
    ;;
stop)
    pkill -x "CarlaUE4-Linux-" && echo "Stopped." || echo "Was not running."
    ;;
*)
    sed -n '2,12p' "$0"; exit 1
    ;;
esac
