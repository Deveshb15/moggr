import java.util.Properties

plugins {
    id("com.android.application") // AGP 9 compiles Kotlin itself; no separate Kotlin plugin
}

// Your moggr domain: `moggr.host=moggr.example.com` in android/local.properties (gitignored) or -Pmoggr.host=...
val moggrHost = (findProperty("moggr.host") as String?)
    ?: Properties().apply { rootProject.file("local.properties").takeIf { it.exists() }?.reader()?.use { load(it) } }
        .getProperty("moggr.host")
    ?: error("Set moggr.host=<your domain> in android/local.properties")
// a bare host name: no scheme, path or port, since Bridge.kt trusts exactly https://<host>/
check(Regex("[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+").matches(moggrHost)) { "moggr.host must be a bare domain like moggr.example.com, not \"$moggrHost\"" }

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
        buildConfigField("String", "MOGGR_HOST", "\"$moggrHost\"")
    }

    buildFeatures { buildConfig = true }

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
