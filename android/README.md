
## Wake word ("Hey Zoro")
On-device keyword spotting with sherpa-onnx (`WakeWordService`). Run `./fetch-wake-word.sh` once before building; it downloads the AAR and the GigaSpeech KWS model into gitignored paths. The phrase lives in `app/src/main/assets/kws/keywords.txt` as BPE tokens (`▁HE Y ▁ Z OR O`). A bare "Zoro" fired on zero/sorry/sorrow/Zorba in tests, so the two-word phrase is used. The model was trained on US-English podcasts, so accents it hasn't heard may need a lower threshold (`#`) or a higher boost (`:`).
