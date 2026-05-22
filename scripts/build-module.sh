#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOT'
Usage:
  scripts/build-module.sh --kernel-dir <path> --cross-prefix <path/prefix-> [options]

Required:
  --kernel-dir <path>        Linux kernel source/build tree (example: /home/alex/linux-5.19)
  --cross-prefix <prefix>    Cross-compiler prefix (example: /home/alex/arm-tx7-linux-gnueabihf/bin/arm-tx7-linux-gnueabihf-)

Options:
  --module <name>            Module to build: usb | pcie | all (default: all)
  --arch <arch>              Kernel ARCH (default: arm)
  -h, --help                 Show this help
EOT
}

die() {
  echo "ERROR: $*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

KERNEL_DIR=""
CROSS_PREFIX=""
MODULE_NAME="all"
ARCH_NAME="arm"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --kernel-dir)
      KERNEL_DIR="${2:-}"
      shift 2
      ;;
    --cross-prefix)
      CROSS_PREFIX="${2:-}"
      shift 2
      ;;
    --module)
      MODULE_NAME="${2:-}"
      shift 2
      ;;
    --arch)
      ARCH_NAME="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
done

[[ -n "$KERNEL_DIR" ]] || die "--kernel-dir is required"
[[ -n "$CROSS_PREFIX" ]] || die "--cross-prefix is required"
[[ -d "$KERNEL_DIR" ]] || die "Kernel directory not found: $KERNEL_DIR"
[[ "$MODULE_NAME" == "usb" || "$MODULE_NAME" == "pcie" || "$MODULE_NAME" == "all" ]] || die "--module must be usb, pcie, or all"

require_cmd make
[[ -x "${CROSS_PREFIX}gcc" ]] || die "Cross compiler not found: ${CROSS_PREFIX}gcc"

USB_DIR="$REPO_ROOT/kdriver/linux/usb"
PCIE_DIR="$REPO_ROOT/kdriver/linux/pcie"
INCLUDE_DIR="$REPO_ROOT/kdriver/include"

[[ -d "$USB_DIR" ]] || die "USB module directory not found: $USB_DIR"
[[ -d "$PCIE_DIR" ]] || die "PCIe module directory not found: $PCIE_DIR"
[[ -d "$INCLUDE_DIR" ]] || die "Include directory not found: $INCLUDE_DIR"

build_module() {
  local mod_dir="$1"
  local mod_name="$2"

  echo "==> Building module: $mod_name"
  make -C "$KERNEL_DIR" \
    M="$mod_dir" \
    ARCH="$ARCH_NAME" \
    CROSS_COMPILE="$CROSS_PREFIX" \
    CONFIG_FTRACE_MCOUNT_USE_CC= \
    EXTRA_CFLAGS="-I$INCLUDE_DIR" \
    modules
}

echo "==> Repo root:       $REPO_ROOT"
echo "==> Kernel directory: $KERNEL_DIR"
echo "==> Cross prefix:    $CROSS_PREFIX"
echo "==> Module target:   $MODULE_NAME"
echo "==> ARCH:            $ARCH_NAME"

echo "==> Running kernel prepare/modules_prepare"
make -C "$KERNEL_DIR" \
  ARCH="$ARCH_NAME" \
  CROSS_COMPILE="$CROSS_PREFIX" \
  olddefconfig prepare modules_prepare

case "$MODULE_NAME" in
  usb)
    build_module "$USB_DIR" "usb"
    ;;
  pcie)
    build_module "$PCIE_DIR" "pcie"
    ;;
  all)
    build_module "$USB_DIR" "usb"
    build_module "$PCIE_DIR" "pcie"
    ;;
esac

echo "==> Build completed"
