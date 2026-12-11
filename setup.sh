#!/usr/bin/env bash
set -euo pipefail

echo "=== [1/4] Updating apt and installing forensic & build dependencies ==="
sudo apt update
sudo apt install -y \
  openssh-server git python3-venv python3-pip \
  build-essential python3-dev libtsk-dev sleuthkit testdisk ewf-tools \
  ntfs-3g dosfstools exfatprogs libimage-exiftool-perl \
  parted util-linux

echo "=== [2/4] Setting up Python virtual environment (.venv) ==="
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip setuptools wheel

echo "=== [3/4] Installing Python packages ==="
if ! pip install -r requirements.txt; then
  echo "[WARN] pip install pytsk3 failed, falling back to apt python3-pytsk3..."
  sudo apt install -y python3-pytsk3 python3-pytest
  deactivate || true
  rm -rf .venv
  python3 -m venv --system-site-packages .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install pytest || true
fi

echo "=== [4/4] Verifying pytsk3 and Sleuth Kit tools ==="
python -c "import pytsk3; print('pytsk3 OK, TSK version:', pytsk3.TSK_VERSION_STR)"
which mmls fsstat fls icat mactime photorec exiftool || true

echo "=== Setup complete! Activate with: source .venv/bin/activate ==="
