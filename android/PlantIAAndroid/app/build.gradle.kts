import java.net.URI

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
}

val stagingOrigin = providers.gradleProperty("planetStagingOrigin").orElse("https://staging.invalid/").get()
val stagingUri = URI(stagingOrigin)
require(stagingUri.scheme == "https" && stagingUri.host != null && stagingUri.userInfo == null &&
    stagingUri.rawQuery == null && stagingUri.rawFragment == null && stagingUri.path in listOf("", "/")) {
    "planetStagingOrigin must be an HTTPS origin"
}

// Store builds point to production. The origin and the upload key come from
// Gradle properties or the environment, never from the repository.
fun setting(name: String, env: String) = providers.gradleProperty(name).orElse(providers.environmentVariable(env))
val productionOrigin = setting("planetProductionOrigin", "PLANET_PRODUCTION_ORIGIN").orElse("https://production.invalid/").get()
val productionUri = URI(productionOrigin)
require(productionUri.scheme == "https" && productionUri.host != null && productionUri.userInfo == null &&
    productionUri.rawQuery == null && productionUri.rawFragment == null && productionUri.path in listOf("", "/")) {
    "planetProductionOrigin must be an HTTPS origin"
}
val uploadStore = setting("planetUploadStoreFile", "PLANET_UPLOAD_STORE_FILE").orNull

android {
    namespace = "com.plantia"
    compileSdk = 36

    defaultConfig {
        // Store identifier, permanent after the first Google Play upload. The Kotlin
        // namespace stays com.plantia: changing it would move every class for no gain.
        applicationId = "br.com.planetia"
        minSdk = 29   // Android 10+
        // Google Play requires API 36 for new apps and updates since 2026-08-31.
        targetSdk = 36
        versionCode = setting("planetVersionCode", "PLANET_VERSION_CODE").orElse("1").get().toInt()
        versionName = setting("planetVersionName", "PLANET_VERSION_NAME").orElse("0.1.0").get()

        buildConfigField("String", "DEFAULT_BASE_URL", "\"${stagingOrigin.trimEnd('/')}/\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (uploadStore != null) {
            create("upload") {
                storeFile = file(uploadStore)
                storePassword = setting("planetUploadStorePassword", "PLANET_UPLOAD_STORE_PASSWORD").get()
                keyAlias = setting("planetUploadKeyAlias", "PLANET_UPLOAD_KEY_ALIAS").get()
                keyPassword = setting("planetUploadKeyPassword", "PLANET_UPLOAD_KEY_PASSWORD").get()
            }
        }
    }

    buildTypes {
        debug { applicationIdSuffix = ".staging" }
        release {
            buildConfigField("String", "DEFAULT_BASE_URL", "\"${productionOrigin.trimEnd('/')}/\"")
            if (uploadStore != null) signingConfig = signingConfigs.getByName("upload")
        }
    }

    buildFeatures {
        buildConfig = true
        compose = true
    }

    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.15"
    }

    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.credentials:credentials:1.3.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.3.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.core.splashscreen)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)

    implementation(platform(libs.androidx.compose.bom))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation(libs.retrofit)
    implementation(libs.retrofit.moshi)
    implementation(libs.okhttp)
    implementation(libs.okhttp.logging)
    implementation(libs.moshi)
    implementation(libs.moshi.kotlin)

    implementation(libs.camerax.core)
    implementation(libs.camerax.camera2)
    implementation(libs.camerax.lifecycle)
    implementation(libs.camerax.view)

    implementation(libs.coil.compose)
    implementation(libs.androidx.work.runtime.ktx)
}

// A store build must never ship with the placeholder origin.
tasks.matching { it.name.contains("Release") && (it.name.startsWith("assemble") || it.name.startsWith("bundle")) }
    .configureEach {
        doFirst {
            require(productionUri.host != "production.invalid") {
                "Set -PplanetProductionOrigin=https://YOUR_DOMAIN/ (or PLANET_PRODUCTION_ORIGIN) for release builds"
            }
        }
    }
