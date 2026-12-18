plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.kapt")
    id("com.chaquo.python")
}

android {
    sourceSets.getByName("main").java.srcDir(rootProject.file("../shared/pqcm/src/main/java"))
    sourceSets.getByName("main").java.srcDir(rootProject.file("../shared/transport/src/main/java"))
    sourceSets.getByName("main").java.srcDir(rootProject.file("../shared/qr/src/main/java"))
    namespace = "com.example.pqcmessenger"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.example.pqcmessenger.idchat"
        if (providers.gradleProperty("pqcPilot").orNull == "true") {
            applicationId = "com.example.pqcmessenger.idchat.pilot"
        }
        minSdk = 24
        targetSdk = 34
        versionCode = 5
        versionName = "1.3.1"
        testApplicationId = "com.example.pqcmessenger.idchat.test"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        ndk {
            abiFilters.addAll(listOf("armeabi-v7a", "arm64-v8a", "x86", "x86_64"))
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_1_8
        targetCompatibility = JavaVersion.VERSION_1_8
    }
    kotlinOptions {
        jvmTarget = "1.8"
    }
}


dependencies {
    implementation("com.google.zxing:core:3.4.1")
    implementation("com.squareup.okhttp3:okhttp:3.14.9")
    implementation("org.bouncycastle:bcprov-jdk18on:1.83")
    implementation(libs.androidx.activity.ktx)
    implementation(libs.androidx.appcompat)
    implementation(libs.androidx.constraintlayout)
    implementation(libs.androidx.core.ktx)
    implementation(libs.material)
    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    kapt(libs.androidx.room.compiler)
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
}
