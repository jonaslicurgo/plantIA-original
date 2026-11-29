package com.plantia.api

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal object SessionStorage {
    private const val ALIAS = "planet_ia_session_v1"
    private const val ENTRY = "sealed_session"
    private const val MAX_AGE = 7L * 24 * 60 * 60 * 1000

    private fun key(create: Boolean): SecretKey? {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        if (!create) return null
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
            generateKey()
        }
    }

    fun read(context: Context): Pair<String, AccountSession>? {
        val prefs = context.getSharedPreferences(ALIAS, Context.MODE_PRIVATE)
        val raw = prefs.getString(ENTRY, null) ?: return null
        return runCatching {
            val secret = checkNotNull(key(false))
            val encrypted = Base64.decode(raw, Base64.NO_WRAP)
            require(encrypted.size > 12)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, secret, GCMParameterSpec(128, encrypted.copyOfRange(0, 12)))
            val obj = JSONObject(cipher.doFinal(encrypted.copyOfRange(12, encrypted.size)).toString(Charsets.UTF_8))
            require(obj.getLong("expires") > System.currentTimeMillis())
            obj.getString("url") to AccountSession(obj.getString("token"), obj.getInt("account"))
        }.getOrElse {
            prefs.edit().remove(ENTRY).apply()
            null
        }
    }

    fun write(context: Context, url: String, session: AccountSession?) {
        val prefs = context.getSharedPreferences(ALIAS, Context.MODE_PRIVATE)
        if (session == null) {
            prefs.edit().remove(ENTRY).commit()
            return
        }
        runCatching {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, checkNotNull(key(true)))
            val json = JSONObject().put("url", url).put("token", session.access_token)
                .put("account", session.account_id).put("expires", System.currentTimeMillis() + MAX_AGE)
            Base64.encodeToString(cipher.iv + cipher.doFinal(json.toString().toByteArray()), Base64.NO_WRAP)
        }.onSuccess { prefs.edit().putString(ENTRY, it).apply() }
            .onFailure { prefs.edit().remove(ENTRY).apply() }
    }
}
