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
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_21
        targetCompatibility = JavaVersion.VERSION_21
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
