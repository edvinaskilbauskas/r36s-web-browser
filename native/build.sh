#!/bin/bash
#
# Builds the native helpers and the script environment into app/:
#
#   app/js/dom.bin            the DOM and browser APIs, bundled and compiled
#   app/js/jshost-ARCH        runs a page's JavaScript (QuickJS-ng)
#   app/render/pagehost-ARCH  lays out and paints pages (litehtml, FreeType)
#   app/unpack/unpackhost-ARCH  reads 7z and RAR files (libarchive, liblzma)
#
# Usage: native/build.sh [ARCH...]      default: aarch64 (the console) and x86_64 (your PC)
#
# Needs git, curl, npm, and python3 with pip (or uv). Everything is pinned, and
# downloads go to build/, which can be deleted at any time.
#
set -euo pipefail

QUICKJS=v0.19.0
QUICKJS_SHA=755a7a2f1c432402e31d7b7e903be09ce30d73a3be6ed4c9f219e1c0621946c7
FREETYPE=VER-2-13-3
FREETYPE_SHA=bc5c898e4756d373e0d991bab053036c5eb2aa7c0d5c67e8662ddc6da40c4103
BROTLI=1.1.0
BROTLI_SHA=e720a6ca29428b803f4ad165371771f5398faba397edf6778837a18599ea13ff
LITEHTML=d0b271ac52e619d462342562d96e2a7919172126
LIBARCHIVE=3.8.12
LIBARCHIVE_SHA=6f7a14d9988277aa115ef9b6c83a4aaae8e0ff0aa5861ed1e743dbd81f4d7454
XZ=5.8.5
XZ_SHA=7393bd41ebac79c9817547f27b599a55db5574978f5902453f5a9e6665fec789
ZIGLANG=0.17.1                  # the C and C++ compiler, for both CPUs
GLIBC=2.28                      # oldest system the helpers have to run on

SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$SRC/../app"
WORK="$SRC/../build"
ARCHS=("$@")
[ $# -gt 0 ] || ARCHS=(aarch64 x86_64)
JOBS="$(getconf _NPROCESSORS_ONLN)"

mkdir -p "$WORK" "$APP/js" "$APP/render" "$APP/unpack"
WORK="$(cd "$WORK" && pwd)"
cd "$WORK"

fetch() {                       # URL SHA256 FILE
  [ -f "$3" ] || { curl -fsSL "$1" -o "$3.part"; mv "$3.part" "$3"; }
  echo "$2  $3" | sha256sum -c --quiet
}

echo "== tools and sources"
if [ ! -d ziglang ]; then
  if command -v uv > /dev/null; then uv pip install -q --target ziglang "ziglang==$ZIGLANG"
  else python3 -m pip install -q --target ziglang "ziglang==$ZIGLANG"; fi
fi
ZIG="$WORK/ziglang/ziglang/zig"
if [ ! -d quickjs ]; then
  fetch "https://github.com/quickjs-ng/quickjs/releases/download/$QUICKJS/quickjs-amalgam.zip" "$QUICKJS_SHA" quickjs.zip
  python3 -m zipfile -e quickjs.zip quickjs
fi
# With the flag v, "&&" and a lone "-" or "/" are only forbidden within [ ]. This version refuses them everywhere.
sed -i -e 's/if (s->unicode_sets && p\[1\] == c) {/if (s->unicode_sets \&\& inclass \&\& p[1] == c) {/' \
  -e '/^ *if (s->unicode_sets) {$/{N;s/if (s->unicode_sets) {\(\n *\/\* invalid characters in unicode sets\)/if (s->unicode_sets \&\& inclass) {\1/}' quickjs/quickjs-amalgam.c
[ "$(grep -c 'if (s->unicode_sets && inclass\( && p\[1\] == c\)\?) {' quickjs/quickjs-amalgam.c)" = 2 ]
if [ ! -d "freetype-$FREETYPE" ]; then
  fetch "https://github.com/freetype/freetype/archive/refs/tags/$FREETYPE.tar.gz" "$FREETYPE_SHA" freetype.tar.gz
  tar xzf freetype.tar.gz
fi
if [ ! -d "brotli-$BROTLI" ]; then      # what WOFF2 fonts are packed with
  fetch "https://github.com/google/brotli/archive/refs/tags/v$BROTLI.tar.gz" "$BROTLI_SHA" brotli.tar.gz
  tar xzf brotli.tar.gz
fi
if [ ! -d "libarchive-$LIBARCHIVE" ]; then
  fetch "https://github.com/libarchive/libarchive/releases/download/v$LIBARCHIVE/libarchive-$LIBARCHIVE.tar.gz" "$LIBARCHIVE_SHA" libarchive.tar.gz
  tar xzf libarchive.tar.gz
fi
if [ ! -d "xz-$XZ" ]; then
  fetch "https://github.com/tukaani-project/xz/releases/download/v$XZ/xz-$XZ.tar.gz" "$XZ_SHA" xz.tar.gz
  tar xzf xz.tar.gz
fi
if ! cmp -s "$SRC/pagehost/litehtml.patch" litehtml.applied; then
  rm -rf litehtml.new && git init -q litehtml.new
  git -C litehtml.new fetch -q --depth 1 https://github.com/litehtml/litehtml.git "$LITEHTML"
  git -C litehtml.new checkout -q FETCH_HEAD
  git -C litehtml.new apply "$SRC/pagehost/litehtml.patch"
  rm -rf litehtml && mv litehtml.new litehtml
  cp "$SRC/pagehost/litehtml.patch" litehtml.applied
fi

echo "== dom.js"
mkdir -p dom
cp "$SRC/jshost/package.json" "$SRC/jshost/package-lock.json" dom/
(cd dom && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error > /dev/null)
# Lists that change along with the page, templates, components, who is told about changes: see the patch.
(cd dom/node_modules/linkedom && git init -q && git apply "$SRC/jshost/linkedom.patch")
# Stands in for linkedom's optional native module. It must work: linkedom calls
# it for every <canvas>, and an exception there would lose the whole page.
echo "module.exports = { createCanvas: (width, height) => ({ width, height, getContext: () => null, toDataURL: () => 'data:,' }) };" > dom/no-canvas.js
(cd dom && NODE_PATH="$WORK/dom/node_modules" node node_modules/esbuild/bin/esbuild "$SRC/jshost/dom.js" \
  --bundle --minify-whitespace --minify-syntax --format=iife --target=es2022 --alias:canvas=./no-canvas.js \
  --alias:linkedom-symbols=./node_modules/linkedom/esm/shared/symbols.js --alias:html-tokenizer=./node_modules/htmlparser2/dist/esm/Tokenizer.js --alias:css-pseudos=./node_modules/css-select/dist/pseudo-selectors/pseudos.js \
  --legal-comments=eof --log-level=warning --outfile="$WORK/dom.js")

# The console loads it compiled. Any CPU can do that, so use this one.
"$ZIG" cc -O1 -g0 -fno-sanitize=undefined -DNDEBUG -D_GNU_SOURCE -Iquickjs -o jshost-here "$SRC/jshost/host.c" quickjs/quickjs-amalgam.c -lm -lpthread
./jshost-here --compile dom.js "$APP/js/dom.bin"

# Only the parts of FreeType that TrueType and OpenType files need.
mkdir -p conf/freetype/config
cat > conf/freetype/config/ftmodule.h <<'H'
FT_USE_MODULE( FT_Module_Class, autofit_module_class )
FT_USE_MODULE( FT_Driver_ClassRec, tt_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, cff_driver_class )
FT_USE_MODULE( FT_Module_Class, psaux_module_class )
FT_USE_MODULE( FT_Module_Class, psnames_module_class )
FT_USE_MODULE( FT_Module_Class, pshinter_module_class )
FT_USE_MODULE( FT_Module_Class, sfnt_module_class )
FT_USE_MODULE( FT_Renderer_Class, ft_smooth_renderer_class )
H

export ZIG WORK SINGLE="$SRC/pagehost/single.h" LH="$WORK/litehtml" FT="$WORK/freetype-$FREETYPE" BR="$WORK/brotli-$BROTLI/c"
export UNPACK="$SRC/unpackhost" LA="$WORK/libarchive-$LIBARCHIVE/libarchive" LZ="$WORK/xz-$XZ/src"
for ARCH in "${ARCHS[@]}"; do
  case "$ARCH" in
    aarch64) CPU=cortex_a35 ;;
    x86_64) CPU=x86_64_v2 ;;
    *) echo "unknown CPU: $ARCH (use aarch64 or x86_64)" >&2; exit 1 ;;
  esac
  export FLAGS="-target $ARCH-linux-gnu.$GLIBC -mcpu=$CPU -O2 -g0 -fno-sanitize=undefined -DNDEBUG"
  echo "== jshost-$ARCH"
  # shellcheck disable=SC2086     # FLAGS is a list
  "$ZIG" cc $FLAGS -s -D_GNU_SOURCE -Iquickjs -o "$APP/js/jshost-$ARCH" "$SRC/jshost/host.c" quickjs/quickjs-amalgam.c -lm -lpthread

  echo "== pagehost-$ARCH"
  export OUT="$WORK/obj-$ARCH" SPLIT="-ffunction-sections -fdata-sections"
  rm -rf "$OUT" && mkdir -p "$OUT"
  # shellcheck disable=SC2016     # expanded by the inner shells
  {
    printf '%s\0' "$LH"/src/gumbo/src/*.c | xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" cc $FLAGS $SPLIT -I"$LH/src/gumbo/include" -I"$LH/src/gumbo/src" -c "$1" -o "$OUT/g_$(basename "$1").o"' _ {}
    printf '%s\0' "$FT"/src/{base/{ftsystem,ftinit,ftdebug,ftbase,ftbbox,ftglyph,ftbitmap,ftsynth,ftmm},truetype/truetype,cff/cff,sfnt/sfnt,psnames/psnames,pshinter/pshinter,smooth/smooth,autofit/autofit,psaux/psaux,gzip/ftgzip}.c |
      xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" cc $FLAGS $SPLIT -DFT2_BUILD_LIBRARY -DFT_CONFIG_OPTION_USE_BROTLI -I"$BR/include" -I"$WORK/conf" -I"$FT/include" -c "$1" -o "$OUT/f_$(basename "$1").o"' _ {}
    printf '%s\0' "$BR"/{common,dec}/*.c | xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" cc $FLAGS $SPLIT -I"$BR/include" -c "$1" -o "$OUT/b_$(basename "$1").o"' _ {}
    printf '%s\0' "$LH"/src/*.cpp | xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" c++ $FLAGS $SPLIT -std=c++17 -include "$SINGLE" -I"$LH/include" -I"$LH/include/litehtml" -I"$LH/src/gumbo/src" -c "$1" -o "$OUT/l_$(basename "$1").o"' _ {}
  }
  # shellcheck disable=SC2086
  "$ZIG" c++ $FLAGS -s -std=c++17 -include "$SINGLE" -Wall -Wextra -Wno-unused-parameter \
    -isystem "$LH/include" -isystem "$LH/include/litehtml" -isystem "$LH/containers/cairo/nanosvg" -isystem "$FT/include" \
    -Wl,--gc-sections -o "$APP/render/pagehost-$ARCH" "$SRC/pagehost/pagehost.cpp" "$OUT"/*.o

  echo "== unpackhost-$ARCH"
  export OUT="$WORK/unpack-$ARCH"
  rm -rf "$OUT" && mkdir -p "$OUT"
  # Reading only, and of the formats just 7z and RAR; the linker drops what is left over.
  # shellcheck disable=SC2016
  {
    printf '%s\0' "$LA"/archive_{acl,blake2s_ref,blake2sp_ref,check_magic,crc32,cryptor,digest,entry,entry_sparse,entry_stat,entry_strmode,entry_xattr,hmac,options,pack_dev,ppmd7,ppmd8,random,rb,read,read_add_passphrase,read_open_fd,read_set_options,read_support_filter_none,read_support_format_7zip,read_support_format_rar,read_support_format_rar5,string,string_sprintf,time,util,virtual}.c |
      xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" cc $FLAGS $SPLIT -DHAVE_CONFIG_H -include "$UNPACK/config.h" -I"$UNPACK" -I"$LA" -DLZMA_API_STATIC -I"$LZ/liblzma/api" -c "$1" -o "$OUT/a_$(basename "$1").o"' _ {}
    printf '%s\0' "$LZ"/liblzma/{lzma/{lzma_decoder,lzma2_decoder,lzma_encoder_presets},lz/lz_decoder,delta/delta_{common,decoder},simple/{arm,arm64,armthumb,ia64,powerpc,sparc,x86,simple_coder,simple_decoder},common/{common,filter_common,filter_decoder,vli_decoder},check/{check,crc32_fast}}.c |
      xargs -0 -P "$JOBS" -I{} sh -c \
      '"$ZIG" cc $FLAGS $SPLIT -DHAVE_CONFIG_H -include "$UNPACK/config.h" -I"$UNPACK" -DLZMA_API_STATIC -I"$LZ/common" -I"$LZ/liblzma/api" -I"$LZ/liblzma/common" -I"$LZ/liblzma/check" -I"$LZ/liblzma/lz" -I"$LZ/liblzma/lzma" -I"$LZ/liblzma/rangecoder" -I"$LZ/liblzma/delta" -I"$LZ/liblzma/simple" -c "$1" -o "$OUT/x_$(basename "$1").o"' _ {}
  }
  # shellcheck disable=SC2086
  "$ZIG" cc $FLAGS -s -D_GNU_SOURCE -Wall -Wextra -I"$LA" -Wl,--gc-sections -o "$APP/unpack/unpackhost-$ARCH" "$UNPACK/host.c" "$OUT"/*.o
done
ls -l "$APP"/js/{dom.bin,jshost-*} "$APP"/render/pagehost-* "$APP"/unpack/unpackhost-*
