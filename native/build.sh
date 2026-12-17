#!/usr/bin/env bash
# Builds native/libadvisor.so from cubiomes + the advisor wrapper.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CUB="$HERE/../vendor/cubiomes"
if [ ! -d "$CUB" ]; then
  git clone --depth 1 https://github.com/Cubitect/cubiomes.git "$CUB"
fi
SRCS=(noise biomes layers biomenoise generator finders util quadbase)
gcc -O3 -fPIC -fwrapv -shared -Wall -Wno-unused-function \
  -I"$CUB" \
  $(printf "$CUB/%s.c " "${SRCS[@]}") \
  "$HERE/advisor.c" \
  -o "$HERE/libadvisor.so" -lm -pthread
echo "built $HERE/libadvisor.so"
