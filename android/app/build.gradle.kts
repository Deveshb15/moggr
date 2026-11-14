plugins {
    id("com.android.application") // AGP 9 compiles Kotlin itself; no separate Kotlin plugin
}

android {
    namespace = "dev.moggr.launcher"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.moggr.launcher"
        minSdk = 31 // Moto g40 fusion runs Android 12
        targetSdk = 36
        versionCode = 1
        versionName = "0.1"
        ndk { abiFilters += "arm64-v8a" } // the Moto is arm64; keeps the wake-word libs small
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_21
        targetCompatibility = JavaVersion.VERSION_21
    }

    // One ONNX Runtime: sherpa-onnx's 1.28.2. onnxruntime-android (1.28.0) brings its own, dropped here, and Java glue
    // that fetch-wake-word.sh relabels to 1.28.2 into src/main/jniLibs; the app's own copy wins over the dependency's.
    packaging { jniLibs { pickFirsts += listOf("**/libonnxruntime.so", "**/libonnxruntime4j_jni.so") } }
}

dependencies {
    implementation(files("libs/sherpa-onnx-2.0.1.aar")) // on-device "Zoro" wake word; fetch with ./fetch-wake-word.sh
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.28.0") // the owner-trained wake model (OwnerWake)
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.microsoft.onnxruntime:onnxruntime:1.28.0") // desktop natives for OwnerWakeTest
}
