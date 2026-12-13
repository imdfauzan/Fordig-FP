#!/usr/bin/env bash
set -euo pipefail

# Fedora Linux setup script for Fordig-FP (does not modify Ubuntu's setup.sh)

echo "=== [1/4] Installing forensic & build dependencies via dnf ==="
sudo dnf install -y \
  git python3 python3-devel python3-pip \
  gcc gcc-c++ make redhat-rpm-config \
  sleuthkit sleuthkit-devel testdisk \
  ntfs-3g dosfstools exfatprogs mtools parted util-linux \
  perl-Image-ExifTool

echo "=== [2/4] Setting up Python virtual environment (.venv) ==="
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip setuptools wheel

echo "=== [3/4] Installing Python packages ==="
if ! pip install -r requirements.txt; then
  echo "[WARN] pip install pytsk3 failed; attempting Fedora package python3-pytsk3 fallback..."
  sudo dnf install -y python3-pytsk3 python3-pytest || true
  deactivate || true
  rm -rf .venv
  python3 -m venv --system-site-packages .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install pytest || true
fi

echo "=== [4/4] Verifying pytsk3, Sleuth Kit, and PhotoRec ==="
python -c "import pytsk3; print('pytsk3 OK, TSK version:', pytsk3.TSK_VERSION_STR)"
for tool in mmls fsstat fls icat blkls mactime photorec exiftool mcopy; do
  printf "  %-10s: " "$tool"
  which "$tool" 2>/dev/null || echo "NOT FOUND"
done

echo "=== Fedora setup complete! Activate with: source .venv/bin/activate ==="
