#!/usr/bin/env bash
# Download every font the renderer expects into ./fonts/.
# All fonts are SIL OFL 1.1 — free to use and redistribute, but this script
# pulls them from upstream so the repo itself stays small.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FONTS_DIR="${SCRIPT_DIR}/../fonts"
mkdir -p "$FONTS_DIR"

fetch() {
    local url="$1" dest="$2"
    if [[ -f "$FONTS_DIR/$dest" ]]; then
        echo "  skip  $dest (already present)"
        return
    fi
    echo "  pull  $dest"
    curl -sfL -o "$FONTS_DIR/$dest" "$url"
}

echo "fonts → $FONTS_DIR"

# Work Sans — upstream (github.com/weiweihuanghuang/Work-Sans) ships static TTFs
WS_BASE="https://github.com/weiweihuanghuang/Work-Sans/raw/master/fonts/ttf"
fetch "$WS_BASE/WorkSans-Black.ttf"     WorkSans-Black.ttf
fetch "$WS_BASE/WorkSans-ExtraBold.ttf" WorkSans-ExtraBold.ttf

# JetBrains Mono — upstream ships static TTFs
JBM_BASE="https://github.com/JetBrains/JetBrainsMono/raw/master/fonts/ttf"
fetch "$JBM_BASE/JetBrainsMono-Bold.ttf"    JetBrainsMono-Bold.ttf
fetch "$JBM_BASE/JetBrainsMono-Regular.ttf" JetBrainsMono-Regular.ttf

# Noto Serif / Sans JP — upstream filename is NotoSerifCJKjp-*.otf,
# but the renderer looks for NotoSerifJP-*.otf, so we rename on the fly.
NOTO_SERIF="https://github.com/notofonts/noto-cjk/raw/main/Serif/OTF/Japanese"
NOTO_SANS="https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/Japanese"
fetch "$NOTO_SERIF/NotoSerifCJKjp-Black.otf" NotoSerifJP-Black.otf
fetch "$NOTO_SERIF/NotoSerifCJKjp-Bold.otf"  NotoSerifJP-Bold.otf
fetch "$NOTO_SANS/NotoSansCJKjp-Bold.otf"    NotoSansJP-Bold.otf
fetch "$NOTO_SANS/NotoSansCJKjp-Regular.otf" NotoSansJP-Regular.otf

echo "done. fonts installed to $FONTS_DIR"
