plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// Le « cerveau » est le code Python du casque (dossier fonctionnel) : on le
// copie ici à chaque construction, sans jamais le modifier dans l'application.
copy {
    from("../../fonctionnel") {
        include("geo.py", "itineraire.py", "suivi.py", "guidage.py", "osm.py",
                "position.py", "commandes.py", "cartes.py", "parcours.py")
    }
    into("python-commun")
}
copy {
    from("../../fonctionnel/categories_osm.json")
    into("src/main/assets")
}

android {
    namespace = "bj.smartguide"
    compileSdk = 35
    defaultConfig {
        applicationId = "bj.smartguide"
        minSdk = 24
        targetSdk = 34
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "0.1.$versionCode"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig { version = "3.11" }
    sourceSets { getByName("main") { srcDir("python-commun") } }
}
