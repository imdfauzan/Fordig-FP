#!/usr/bin/env bash
set -euo pipefail

# Run with: sudo bash scripts/create_test_images.sh
if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  echo "Please run as root (e.g., sudo bash scripts/create_test_images.sh)"
  exit 1
fi

OUT_DIR="test_data"
MNT_DIR="/tmp/fordig_mnt_$$"
ANSWER_KEY="${OUT_DIR}/answer_key.csv"
LOOP_DEV=""

cleanup() {
  set +e
  if mountpoint -q "$MNT_DIR" 2>/dev/null; then
    umount "$MNT_DIR"
  fi
  if [ -n "$LOOP_DEV" ]; then
    losetup -d "$LOOP_DEV" 2>/dev/null || true
  fi
  rmdir "$MNT_DIR" 2>/dev/null || true
}
trap cleanup EXIT

mkdir -p "$OUT_DIR" "$MNT_DIR"
echo "image,path,sha256,deleted" > "$ANSWER_KEY"

populate_mount() {
  local img_name="$1"
  local mnt="$2"

  # 1. Active text file
  cat > "${mnt}/active_note.txt" <<'EOF'
Forensic Evidence Active Note
Case: Synthetic Verification Image
Status: Kept intact (not deleted)
EOF

  # 2. Deleted secret text file
  cat > "${mnt}/deleted_secret.txt" <<'EOF'
CONFIDENTIAL: Suspect transfer account 9981-2231-0042.
This file was intentionally deleted for recovery verification.
EOF

  # 3. Minimal valid JPEG (SOI + APP0 + SOF0/dummy payload + EOI) for PhotoRec carving
  python3 - "${mnt}/deleted_photo.jpg" <<'PY'
import sys
data = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xdb\x00C\x00" + b"\x10" * 64 +
    b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
    b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xd2\xcf\x20"
    + b"FORENSIC_JPEG_PAYLOAD_" * 128 +
    b"\xff\xd9"
)
with open(sys.argv[1], "wb") as f:
    f.write(data)
PY

  # 4. Minimal valid PDF for carving & metadata recovery
  cat > "${mnt}/deleted_doc.pdf" <<'EOF'
%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj
xref
0 4
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
trailer << /Size 4 /Root 1 0 R >>
startxref
185
%%EOF
EOF

  sync

  # Record hashes into answer_key.csv before deletion
  local sha
  sha=$(sha256sum "${mnt}/active_note.txt" | awk '{print $1}')
  echo "${img_name},/active_note.txt,${sha},false" >> "$ANSWER_KEY"

  for f in deleted_secret.txt deleted_photo.jpg deleted_doc.pdf; do
    sha=$(sha256sum "${mnt}/${f}" | awk '{print $1}')
    echo "${img_name},/${f},${sha},true" >> "$ANSWER_KEY"
  done

  sync
  rm -f "${mnt}/deleted_secret.txt" "${mnt}/deleted_photo.jpg" "${mnt}/deleted_doc.pdf"
  sync
}

create_superfloppy_image() {
  local img_name="$1"
  local fstype="$2"
  local img_path="${OUT_DIR}/${img_name}"

  echo "=== Creating ${img_path} (${fstype}, no partition table) ==="
  rm -f "$img_path"
  dd if=/dev/zero of="$img_path" bs=1M count=64 status=none

  case "$fstype" in
    fat32)
      mkfs.vfat -F 32 -n "TESTFAT" "$img_path" >/dev/null
      mount -o loop "$img_path" "$MNT_DIR"
      ;;
    ntfs)
      mkfs.ntfs -F -q -L "TESTNTFS" "$img_path" >/dev/null
      mount -o loop "$img_path" "$MNT_DIR"
      ;;
    ext4)
      mkfs.ext4 -F -q -L "TESTEXT4" "$img_path" >/dev/null
      mount -o loop "$img_path" "$MNT_DIR"
      ;;
    *)
      echo "Unknown fstype: $fstype"
      exit 1
      ;;
  esac

  populate_mount "$img_name" "$MNT_DIR"
  umount "$MNT_DIR"
  chmod 444 "$img_path"
}

create_mbr_fat32_image() {
  local img_name="test_mbr_fat32.img"
  local img_path="${OUT_DIR}/${img_name}"

  echo "=== Creating ${img_path} (MBR partition table + FAT32) ==="
  rm -f "$img_path"
  dd if=/dev/zero of="$img_path" bs=1M count=64 status=none
  parted -s "$img_path" mklabel msdos mkpart primary fat32 1MiB 100%

  LOOP_DEV=$(losetup -fP --show "$img_path")
  partprobe "$LOOP_DEV" 2>/dev/null || sleep 1
  mkfs.vfat -F 32 -n "MBRFAT32" "${LOOP_DEV}p1" >/dev/null
  mount "${LOOP_DEV}p1" "$MNT_DIR"
  populate_mount "$img_name" "$MNT_DIR"
  umount "$MNT_DIR"
  losetup -d "$LOOP_DEV"
  LOOP_DEV=""
  chmod 444 "$img_path"
}

create_superfloppy_image "test_fat32.img" "fat32"
create_superfloppy_image "test_ntfs.img" "ntfs"
create_superfloppy_image "test_ext4.img" "ext4"
create_mbr_fat32_image

if [ -n "${SUDO_USER:-}" ]; then
  chown -R "${SUDO_USER}:${SUDO_USER}" "$OUT_DIR"
fi

echo ""
echo "=== Done! Generated images in ${OUT_DIR}/ ==="
ls -lh "$OUT_DIR"
echo ""
echo "=== Answer Key (${ANSWER_KEY}) ==="
cat "$ANSWER_KEY"
