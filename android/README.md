# moggr launcher (Android)

A home-screen app that shows your moggr deck full screen and listens for "Hey Zoro" on the phone.

## Build
1. `echo "moggr.host=your.domain" >> local.properties` (gitignored; the build stops until it is set).
2. `./fetch-wake-word.sh` once, for the wake-word engine and model.
3. `./gradlew installDebug` with the phone on adb, then make moggr the home app and pair it (see [deploy/README.md](../deploy/README.md), step 5).

An optional second wake model trained on the owner's voice (`OwnerWake`) loads from `app/src/main/assets/owner-kws/` when present; without it, only the keyword model runs.


## Wake word ("Hey Zoro")
On-device keyword spotting with sherpa-onnx (`WakeWordService`). Run `./fetch-wake-word.sh` once before building; it downloads the AAR and the GigaSpeech KWS model into gitignored paths. The phrase lives in `app/src/main/assets/kws/keywords.txt` as BPE tokens (`▁HE Y ▁ Z OR O`). A bare "Zoro" fired on zero/sorry/sorrow/Zorba in tests, so the two-word phrase is used. The model was trained on US-English podcasts, so accents it hasn't heard may need a lower threshold (`#`) or a higher boost (`:`).
