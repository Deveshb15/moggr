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
# The owner-trained wake model (OwnerWake) runs on onnxruntime-android's Java API, whose JNI glue asks for the
# runtime's 1.28.0 symbols; the app's only runtime is sherpa's 1.28.2 (same C API 28), so relabel what it asks for.
ORT=1.28.0
ORT_SHA=f351a0638696f54b35184290dbc001d66daae17281ad0b548d2c70347d53b8a9
JNI=app/src/main/jniLibs/arm64-v8a/libonnxruntime4j_jni.so
if [ ! -s $JNI ]; then
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/ort.aar" https://repo1.maven.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/$ORT/onnxruntime-android-$ORT.aar
  echo "$ORT_SHA  $tmp/ort.aar" | shasum -a 256 -c -
  unzip -q -o "$tmp/ort.aar" jni/arm64-v8a/libonnxruntime4j_jni.so -d "$tmp"
  mkdir -p "$(dirname $JNI)"
  python3 patch-ort-jni.py "$tmp/jni/arm64-v8a/libonnxruntime4j_jni.so" $JNI VERS_1.28.0 VERS_1.28.2
  rm -rf "$tmp"
fi
echo "wake word engine ready"
