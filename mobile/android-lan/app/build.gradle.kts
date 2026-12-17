plugins { id("com.android.application") }
android {
    sourceSets.getByName("main").java.srcDir(rootProject.file("../../shared/pqcm/src/main/java"))
    sourceSets.getByName("main").java.srcDir(rootProject.file("../../shared/transport/src/main/java"))
    sourceSets.getByName("main").java.srcDir(rootProject.file("../../shared/qr/src/main/java"))
    namespace = "com.example.pqcmessenger.lan"
    compileSdk = 34
    defaultConfig {
        applicationId = "com.example.pqcmessenger.lan3"
        minSdk = 24
        targetSdk = 34
        versionCode = 3
        versionName = "0.3"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_1_8
        targetCompatibility = JavaVersion.VERSION_1_8
    }
}
dependencies {
    implementation("com.squareup.okhttp3:okhttp:3.14.9")
    implementation("com.google.zxing:core:3.4.1")
}
