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
}

dependencies {
    implementation(files("libs/sherpa-onnx-2.0.1.aar")) // on-device "Zoro" wake word; fetch with ./fetch-wake-word.sh
    testImplementation("junit:junit:4.13.2")
}
