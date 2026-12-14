package com.experience.updater.download

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.MediaStore
import com.experience.updater.logic.RecoveryPaths
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/** No microSD card the updater can write to. */
class NoSdCardException : IOException(NO_SD_CARD) {
    companion object {
        const val NO_SD_CARD =
            "A microSD card is required. This phone's recovery can't read the internal storage (it is encrypted), " +
                "so updates are saved to the microSD card. Insert a card with enough free space (about 1.5 GB) and try again."
    }
}

/** A finished, verified download. [androidPath] is its path in Android (for root and the recovery path). */
data class Saved(val id: String, val displayName: String, val androidPath: String) {
    /** Folder on the card as the recovery's file picker shows it ("Download/ExperienceUpdates"). */
    val folder: String get() = RecoveryPaths.folderOnCard(androidPath) ?: androidPath.substringBeforeLast('/')
    val recoveryPath: String get() = RecoveryPaths.recoveryPath(androidPath)
}

/** Where a download is written: a MediaStore Downloads item on the card, or a file in the app's folder on the card. */
interface SaveTarget {
    /** Persistable id: "ms:<content uri>" or "file:<path>". */
    val id: String
    fun length(): Long
    fun openAppend(): OutputStream
    fun openRead(): InputStream
    fun reset()
    fun exists(): Boolean
    fun delete()

    /** Makes the finished file visible under its final name and returns where it is. */
    fun finish(): Saved
}

/**
 * The microSD card. Updates go to MediaStore Downloads on the card's volume, into
 * Download/ExperienceUpdates/ (no storage permission needed for an app's own downloads); if
 * MediaStore refuses, into the app's own folder on the card (getExternalFilesDirs()[1..]). Both
 * are on the card, which the recovery reads as /external_sd. Without a card: [NoSdCardException].
 */
object Storage {
    data class SdVolume(val mediaStoreName: String, val directory: File)

    /** The mounted removable volume MediaStore knows, or null. */
    fun sdVolume(context: Context): SdVolume? {
        val sm = context.getSystemService(StorageManager::class.java) ?: return null
        val names = runCatching { MediaStore.getExternalVolumeNames(context) }.getOrDefault(emptySet())
        return sm.storageVolumes.asSequence()
            .filter { it.isRemovable && !it.isPrimary && it.state == Environment.MEDIA_MOUNTED }
            .mapNotNull { v ->
                val name = v.mediaStoreVolumeName ?: return@mapNotNull null
                val dir = v.directory ?: return@mapNotNull null
                if (name != MediaStore.VOLUME_EXTERNAL_PRIMARY && name in names) SdVolume(name, dir) else null
            }
            .firstOrNull()
    }

    /** The app's own folder on the card, or null when there is no writable card. */
    fun appSdDir(context: Context): File? = context.getExternalFilesDirs(null).asSequence()
        .drop(1) // [0] is the primary (internal) storage
        .filterNotNull()
        .filter { runCatching { Environment.isExternalStorageRemovable(it) && Environment.getExternalStorageState(it) == Environment.MEDIA_MOUNTED }.getOrDefault(false) }
        .map { File(it, RecoveryPaths.APP_FOLDER) }
        .firstOrNull { it.mkdirs() || it.isDirectory }

    fun hasSdCard(context: Context): Boolean = sdVolume(context) != null || appSdDir(context) != null

    /** A new, empty target for [fileName] on the card. */
    fun create(context: Context, fileName: String): SaveTarget {
        sdVolume(context)?.let { vol ->
            runCatching { MediaStoreTarget.create(context, vol, fileName) }.getOrNull()?.let { return it }
        }
        val dir = appSdDir(context) ?: throw NoSdCardException()
        return FileTarget(File(dir, fileName)).also { it.reset() }
    }

    /** Re-opens a target saved by [SaveTarget.id], or null when it is gone. */
    fun restore(context: Context, id: String): SaveTarget? {
        val t: SaveTarget = when {
            id.startsWith("ms:") -> MediaStoreTarget(context, Uri.parse(id.removePrefix("ms:")), sdVolume(context)?.directory)
            id.startsWith("file:") -> FileTarget(File(id.removePrefix("file:")))
            else -> return null
        }
        return t.takeIf { runCatching { it.exists() }.getOrDefault(false) }
    }
}

private class MediaStoreTarget(context: Context, val uri: Uri, private val volumeDir: File?) : SaveTarget {
    private val cr = context.applicationContext.contentResolver
    override val id: String get() = "ms:$uri"

    override fun length(): Long = cr.openFileDescriptor(uri, "r")?.use { it.statSize } ?: throw IOException("can't open the download")
    override fun openAppend(): OutputStream = cr.openOutputStream(uri, "wa") ?: throw IOException("can't write the download")
    override fun openRead(): InputStream = cr.openInputStream(uri) ?: throw IOException("can't read the download")
    override fun reset() { cr.openOutputStream(uri, "wt")?.close() }
    override fun delete() { runCatching { cr.delete(uri, null, null) } }

    override fun exists(): Boolean {
        val args = android.os.Bundle().apply { putInt(MediaStore.QUERY_ARG_MATCH_PENDING, MediaStore.MATCH_INCLUDE) }
        return cr.query(uri, arrayOf(MediaStore.MediaColumns._ID), args, null)?.use { it.moveToFirst() } ?: false
    }

    override fun finish(): Saved {
        cr.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
        @Suppress("DEPRECATION")
        val cols = arrayOf(MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.RELATIVE_PATH, MediaStore.MediaColumns.DATA)
        cr.query(uri, cols, null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val name = c.getString(0) ?: throw IOException("the download has no name")
                val rel = c.getString(1) ?: (RecoveryPaths.DOWNLOAD_FOLDER + "/")
                val data = c.getString(2)
                val path = data?.takeIf { it.startsWith("/") } ?: File(volumeDir ?: throw IOException("the microSD card was removed"), rel + name).path
                return Saved(id, name, path)
            }
        }
        throw IOException("the download disappeared from the microSD card")
    }

    companion object {
        fun create(context: Context, vol: Storage.SdVolume, fileName: String): MediaStoreTarget {
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, fileName)
                put(MediaStore.MediaColumns.MIME_TYPE, "application/zip")
                put(MediaStore.MediaColumns.RELATIVE_PATH, RecoveryPaths.DOWNLOAD_FOLDER + "/")
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = context.contentResolver.insert(MediaStore.Downloads.getContentUri(vol.mediaStoreName), values)
                ?: throw IOException("MediaStore refused to create the download on the microSD card")
            return MediaStoreTarget(context, uri, vol.directory)
        }
    }
}

/** A file in the app's folder on the card, written as <name>.part and renamed when verified. */
private class FileTarget(val file: File) : SaveTarget {
    private val part = File(file.path + ".part")
    private val current: File get() = if (part.isFile || !file.isFile) part else file
    override val id: String get() = "file:${file.path}"
    override fun length(): Long = current.length()
    override fun openAppend(): OutputStream = FileOutputStream(part.also { if (!it.isFile && file.isFile) file.renameTo(it) }, true)
    override fun openRead(): InputStream = current.inputStream()
    override fun reset() { file.parentFile?.mkdirs(); file.delete(); FileOutputStream(part, false).close() }
    override fun exists(): Boolean = part.isFile || file.isFile
    override fun delete() { part.delete(); file.delete() }
    override fun finish(): Saved {
        if (part.isFile) {
            file.delete()
            if (!part.renameTo(file)) throw IOException("couldn't rename ${part.name}")
        }
        return Saved(id, file.name, file.path)
    }
}
