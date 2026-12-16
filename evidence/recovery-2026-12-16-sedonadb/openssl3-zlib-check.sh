#!/bin/bash
set -euo pipefail
umask 077
d=$(cd "$(dirname "$0")" && pwd -P)
base="$d/../sedonadb-treatments-2026-12-15/source-baseline"
absl="$d/native-s2-build/prefix"
work="$d/source-build-openssl3-zlib"
ssl=/home/zshan011/anaconda3
mkdir "$work"
start=$(date +%s)
grep -Eq '^# *define OPENSSL_VERSION_MAJOR +3([[:space:]]|$)' "$ssl/include/openssl/opensslv.h"
for lib in libcrypto.a libssl.a; do test -s "$ssl/lib/$lib"; done
cat > "$work/openssl.cmake" <<CMAKE
set(OPENSSL_ROOT_DIR "$ssl" CACHE PATH "Measured build dependency" FORCE)
set(OPENSSL_INCLUDE_DIR "$ssl/include" CACHE PATH "OpenSSL 3 headers" FORCE)
set(OPENSSL_CRYPTO_LIBRARY "$ssl/lib/libcrypto.a" CACHE FILEPATH "OpenSSL 3 static crypto" FORCE)
set(OPENSSL_SSL_LIBRARY "$ssl/lib/libssl.a" CACHE FILEPATH "OpenSSL 3 static ssl" FORCE)
set(ZLIB_LIBRARY_RELEASE "/usr/lib64/libz.so" CACHE FILEPATH "Host zlib for static OpenSSL" FORCE)
set(ZLIB_INCLUDE_DIR "/usr/include" CACHE PATH "Host zlib headers" FORCE)
set(OPENSSL_USE_STATIC_LIBS TRUE CACHE BOOL "Static OpenSSL" FORCE)
CMAKE
# Check the exact headers and archives can be linked into a loadable extension.
cat > "$work/check.cc" <<'CPP'
#include <openssl/opensslv.h>
#include <openssl/ssl.h>
extern "C" int compatible() {
    SSL_CTX* ctx = SSL_CTX_new(TLS_method());
    int result=ctx && OPENSSL_VERSION_MAJOR==3 && OPENSSL_version_major()==3;
    if(ctx) SSL_CTX_free(ctx);
    return result;
}
CPP
/usr/bin/g++ -fPIC -shared -I"$ssl/include" "$work/check.cc" "$ssl/lib/libssl.a" "$ssl/lib/libcrypto.a" -ldl -pthread -o "$work/check.so"
/home/zshan011/apps/aideal/venv/bin/python -c 'import ctypes,sys; assert ctypes.CDLL(sys.argv[1]).compatible()==1' "$work/check.so"
sha256sum "$work/openssl.cmake" "$ssl/include/openssl/opensslv.h" "$ssl/lib/libcrypto.a" "$ssl/lib/libssl.a" > "$work/dependency-hashes.txt"
cmake -S "$base/c/sedona-s2geography" -B "$work/build" -G Ninja -DCMAKE_C_COMPILER=/usr/bin/gcc -DCMAKE_CXX_COMPILER=/usr/bin/g++ -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$absl" -DCMAKE_TOOLCHAIN_FILE="$work/openssl.cmake"
nice -n 10 cmake --build "$work/build" --parallel 3 --target s2geography_c linker_flags
test -s "$work/build/s2geography/libs2geography_c.a"
test -s "$work/build/linker_flags.txt"
printf '{"elapsed_seconds":%d,"s2_c_api_compiled":true,"openssl3_static_extension_loaded":true}\n' "$(( $(date +%s)-start ))" > "$work/READY.tmp"
mv "$work/READY.tmp" "$work/READY.json"
