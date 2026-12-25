plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.bypass.app"
    compileSdk = 34
    ndkVersion = "26.1.10909125"

    defaultConfig {
        applicationId = "com.bypass.app"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "1.0.0"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") }
    }

    externalNativeBuild {
        ndkBuild { path = file("src/main/jni/Android.mk") }
    }

    buildTypes {
        release {
            isMinifyEnabled = false   // İMZASIZ release: signingConfig bilerek tanımlı değil
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig { version = "3.12" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    testImplementation("junit:junit:4.13.2")
}

// Python çekirdeğini depo kökünden Chaquopy'nin varsayılan kaynak dizinine kopyala (tek kod tabanı)
val syncPython = tasks.register<Sync>("syncPython") {
    from("../../") { include("bypass.py", "bypass_mobile.py", "i18n.py") }
    from("../../platforms") { include("*.py"); into("platforms") }
    into("src/main/python")
}
tasks.named("preBuild") { dependsOn(syncPython) }
