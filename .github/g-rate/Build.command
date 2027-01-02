#!/bin/bash
# Local-only build in a fresh directory; no sudo or login agent.
set -euo pipefail
cd -- "$(dirname -- "$0")"
case "$#" in 0) task=--run ;; 1) task="$1";; *) exit 2;; esac
case "$task" in --run|--probe|--check) ;; *) exit 2;; esac
if [[ "$task" != --check && "$(/usr/bin/uname -m)" != arm64 ]]; then
  echo '请在装有 G1 或 G 版的平板上运行。'; exit 1
fi
/usr/bin/xcrun --sdk macosx --find clang >/dev/null
build=$(/usr/bin/mktemp -d "$PWD/RateBuild.XXXXXXXX")
app="$build/ShengRate.app"
mkdir -p "$app/Contents/MacOS"
cp Info.plist "$app/Contents/Info.plist"
/usr/bin/plutil -lint "$app/Contents/Info.plist"
/usr/bin/xcrun --sdk macosx clang -Wall -Wextra -Werror -std=c11 -O2 PolicyTests.c -o "$build/PolicyTests"
"$build/PolicyTests"
/usr/bin/xcrun --sdk macosx clang -mmacosx-version-min=13.0 -arch arm64 -fobjc-arc -Wall -Werror \
    -Wno-deprecated-declarations -O2 ShengRate.m -framework AppKit -framework Foundation \
    -framework CoreGraphics -framework IOKit -o "$app/Contents/MacOS/ShengRate"
/usr/bin/codesign --force --sign - --timestamp=none "$app"
/usr/bin/codesign --verify --strict --verbose=2 "$app"
/usr/bin/lipo "$app/Contents/MacOS/ShengRate" -verify_arch arm64
echo "已构建 $app"
case "$task" in
  --check)
    /usr/bin/xcrun --sdk macosx clang -mmacosx-version-min=13.0 -fobjc-arc -Wall -Werror \
        -Wno-deprecated-declarations -O2 ShengRate.m -framework AppKit -framework Foundation \
        -framework CoreGraphics -framework IOKit -o "$build/MenuCheck"
    "$build/MenuCheck" --check-menu
    exit 0 ;;
  --probe) exec "$app/Contents/MacOS/ShengRate" --probe ;;
  --run) /usr/bin/open "$app" ;;
esac
