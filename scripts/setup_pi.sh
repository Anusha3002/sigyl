#!/usr/bin/env bash
# Sets up the Python environment for Sigyl on a Raspberry Pi and checks the camera.
# NOT TESTED ON A PI YET: written from the Mac script plus a check that the Pi builds of the libraries exist.
# Needs 64-bit Raspberry Pi OS (uname -m must say aarch64) and a USB webcam.
# Usage:  bash scripts/setup_pi.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(uname -m)" != "aarch64" ]; then
  echo "This needs 64-bit Raspberry Pi OS: 'uname -m' should say aarch64 but says $(uname -m)."
  echo "Re-flash the SD card with the 64-bit image in Raspberry Pi Imager."
  exit 1
fi

PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  echo "python3 was not found. Install it with:  sudo apt install python3 python3-venv"
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)'; then
  echo "Found $($PY --version). MediaPipe has Raspberry Pi builds for Python 3.11 to 3.13 only."
  exit 1
fi

echo "Using $($PY --version) at $PY"
if ! "$PY" -m venv .venv; then
  echo "Could not create the environment. Try:  sudo apt install python3-venv   and run this again."
  exit 1
fi
source .venv/bin/activate
python -m pip install --upgrade pip
# Deliberately not the exact versions in requirements.txt: those are the Mac's, and numpy 2.5.4 has no Python 3.11 build.
python -m pip install mediapipe numpy pyyaml pytest  # mediapipe brings OpenCV with it

echo
echo "Downloading the MediaPipe hand landmarker model (about 8 MB)..."
mkdir -p models
if [ ! -f models/hand_landmarker.task ]; then
  curl -L --fail -o models/hand_landmarker.task \
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
fi

echo
echo "Installed versions:"
python -m pip freeze | grep -iE '^(opencv-contrib-python|opencv-python|numpy|mediapipe|pyyaml|pytest)==' | tee requirements.pi.txt
echo
echo "Running the environment and camera check. The Pi lists many /dev/video devices;"
echo "the webcam is usually not index 0, so set camera_index in config.yaml to the one that works."
python -m tracking.check_env
echo
echo "Done. Next time, activate the environment with:  source .venv/bin/activate"
