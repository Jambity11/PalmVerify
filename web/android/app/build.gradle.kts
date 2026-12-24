plugins {
    id("com.android.application") version "9.0.1"
}

android {
    namespace = "org.palmverify.android"
    compileSdk = 36

    defaultConfig {
        applicationId = "org.palmverify.android"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.activity:activity:1.10.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
