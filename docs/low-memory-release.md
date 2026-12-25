# SVT-AV1 low-memory release on the Mac mini

This builds the SVT-AV1 branch with the optional `--low-memory-release 1` switch and runs a 4K all-intra test. The switch releases coefficient-buffer pages after entropy coding. It should lower peak RSS by about 81 MiB and cost about 2 to 4% wall time. With the switch off, the encoder matches the accepted build.

Tested on the Linux x86-64 runner up to build and encode (with `-DCOMPILE_C_ONLY=ON` because that runner has no `nasm`). Not yet run on macOS. The macOS-only parts are `brew install`, the native arm64 build without `-DCOMPILE_C_ONLY=ON`, and the `/usr/bin/time -l` output format.

## Copy this block

The block makes its own 120-frame 4K moving test clip (the same fixture used for the measured numbers). You can replace it with your own 4K clip; keep 120 frames and the same all-intra flags.

1. installs the build tools (macOS),
2. clones this branch and the pinned SVT-AV1 source,
3. applies the accepted change and the low-memory release switch,
4. builds `./svt-bin/SvtAv1EncApp`,
5. makes a 120-frame 4K all-intra moving test clip (the measurement fixture),
6. encodes it once with the switch off and once with the switch on,
7. prints peak RSS for both encodes,
8. checks that the two IVF files are byte-identical.

```bash
set -euo pipefail

# 1. Build tools (macOS). Skip if cmake, nasm and ffmpeg are installed.
brew install cmake nasm ffmpeg

# 2. Get this branch and the pinned SVT-AV1 source.
git clone --branch fcve/svt-av1-intra-memory https://github.com/lordwilsonDev/fcve.git fcve-svt
cd fcve-svt
git clone https://github.com/AOMediaCodec/SVT-AV1.git svt
git -C svt checkout 997cac9ccb55ca91e763019df61d89e5981a490e

# 3. Apply the accepted change and the runtime option.
python3 .github/scripts/svt-av1-intra-coeff/apply_low_memory_option.py svt

# 4. Configure and build (macOS arm64, native).
cmake -S svt -B svt-build -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_SHARED_LIBS=OFF -DBUILD_APPS=ON -DBUILD_TESTING=OFF \
  -DCMAKE_OUTPUT_DIRECTORY="$PWD/svt-bin"
cmake --build svt-build --parallel 8
./svt-bin/SvtAv1EncApp --help | grep low-memory-release

# 5. Make a 120-frame 4K all-intra moving test clip (the measurement fixture).
ffmpeg -y -f lavfi -i "testsrc2=size=3840x2160:rate=24" \
  -frames:v 120 -pix_fmt yuv420p 4k-120.y4m

# 6. Encode with the switch off and on. Watch peak RSS for each.
/usr/bin/time -l ./svt-bin/SvtAv1EncApp -i 4k-120.y4m -b 4k-off.ivf \
  --preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1 2> 4k-off.time
/usr/bin/time -l ./svt-bin/SvtAv1EncApp -i 4k-120.y4m -b 4k-on.ivf \
  --preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1 --low-memory-release 1 2> 4k-on.time

# 7. Print peak RSS. macOS /usr/bin/time -l reports bytes; divide by 1,048,576 for MiB.
for f in 4k-off.time 4k-on.time; do
  awk -v f="$f" '/maximum resident set size/ {printf "%s: %.1f MiB peak RSS\n", f, $1/1048576}' "$f"
done

# 8. One command to confirm the output is byte-identical.
cmp -s 4k-off.ivf 4k-on.ivf && echo "byte-identical" || echo "DIFFERENT"
```

Example plain encode command with the option on:

```bash
./svt-bin/SvtAv1EncApp -i 4k-120.y4m -b 4k-on.ivf \
  --preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1 --low-memory-release 1
```

## What to watch and expect

- Read **peak RSS** from `/usr/bin/time -l` in the line `maximum resident set size`. On macOS that value is in bytes. Divide by `1048576` to get MiB. Activity Monitor's Memory column shows live memory, not the peak.
- With the accepted build, the 4K 120-frame fixture peaks around 256 MiB on Linux. With `--low-memory-release 1`, it peaks around 175 MiB, about **81 MiB lower** (80.6 to 82.1 MiB across runs). Absolute numbers on macOS may differ because of the allocator.
- Wall time is about **2 to 4% slower** with the switch on. User CPU stays about the same; system CPU rises because freed pages are faulted back in on the next frame.
- The cap: on ARM64 the accepted build fails the 260 MiB swap-off cap 0/3, and the switch-on build passes 3/3. On x86-64 the switch-on build passes 3/3.
- The switch is off by default. Output bytes and decoded frames are the same with the switch on or off.
- To use your own 4K still image, make a 120-frame clip first: `ffmpeg -y -loop 1 -i your-4k.jpg -frames:v 120 -r 24 -pix_fmt yuv420p 4k-120.y4m`. A near-static image can show a smaller peak drop than the moving test pattern, because fewer coefficient pages become resident; the moving test pattern is what produced the 81 MiB figure.
- On Linux without `nasm`, add `-DCOMPILE_C_ONLY=ON` to the `cmake` configure line. Do not add it on macOS when `nasm` is installed.

More detail: [option report](../reports/svt-av1-intra-low-memory-option-51744701923/README.md) and [closing report](../reports/svt-av1-intra-memory-closeout/README.md).
