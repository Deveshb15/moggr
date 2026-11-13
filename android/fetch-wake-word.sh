#!/bin/sh
# Downloads the on-device "Zoro" wake word engine (sherpa-onnx) and its English keyword model.
# They're too large for git; run once before building.
set -eu
cd "$(dirname "$0")"
V=2.0.1
M=sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01
AAR_SHA=a8d09d1d32f3eb8520482c6d3d43fae674681c5b050385967c70a3c2c9bf0ee7
KWS_SHA=f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a
mkdir -p app/libs app/src/main/assets/kws
[ -s app/libs/sherpa-onnx-$V.aar ] || curl -fsSL -o app/libs/sherpa-onnx-$V.aar \
  https://github.com/k2-fsa/sherpa-onnx/releases/download/v$V/sherpa-onnx-$V.aar
echo "$AAR_SHA  app/libs/sherpa-onnx-$V.aar" | shasum -a 256 -c -
# fp32 encoder/joiner: the int8 ones are less accurate, and the model is only 3.3M parameters (marker lives outside assets)
if [ ! -e app/libs/.kws-fp32 ]; then
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/m.tar.bz2" https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/$M.tar.bz2
  echo "$KWS_SHA  $tmp/m.tar.bz2" | shasum -a 256 -c -
  tar xjf "$tmp/m.tar.bz2" -C "$tmp"
  cp "$tmp/$M/encoder-epoch-12-avg-2-chunk-16-left-64.onnx" app/src/main/assets/kws/encoder.onnx
  cp "$tmp/$M/decoder-epoch-12-avg-2-chunk-16-left-64.onnx" app/src/main/assets/kws/decoder.onnx
  cp "$tmp/$M/joiner-epoch-12-avg-2-chunk-16-left-64.onnx" app/src/main/assets/kws/joiner.onnx
  cp "$tmp/$M/tokens.txt" app/src/main/assets/kws/tokens.txt
  rm -rf "$tmp"
  touch app/libs/.kws-fp32
fi
echo "wake word engine ready"
