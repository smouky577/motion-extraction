package com.motionextraction.app

import android.content.ContentResolver
import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import java.util.concurrent.atomic.AtomicBoolean

private val cleaned = AtomicBoolean(false)

/**
 * Deletes hidden ".pending-…" files left when the app was killed while saving. They cannot be played.
 * Runs once per app start, before anything is saved, so it never touches a file that is being written.
 */
fun removeUnfinishedFiles(context: Context) {
    if (Build.VERSION.SDK_INT < 29 || !cleaned.compareAndSet(false, true)) return
    for (collection in listOf(
        MediaStore.Video.Media.EXTERNAL_CONTENT_URI,
        MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
    )) {
        try {
            for (file in unfinished(context, collection)) context.contentResolver.delete(file, null, null)
        } catch (_: Exception) {
        }
    }
}

private fun unfinished(context: Context, collection: Uri): List<Uri> {
    val columns = arrayOf(MediaStore.MediaColumns._ID)
    val where = "${MediaStore.MediaColumns.IS_PENDING} = 1 AND ${MediaStore.MediaColumns.OWNER_PACKAGE_NAME} = ?"
    val own = arrayOf(context.packageName)
    val cursor = if (Build.VERSION.SDK_INT >= 30) {
        val query = Bundle().apply {
            putString(ContentResolver.QUERY_ARG_SQL_SELECTION, where)
            putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, own)
            putInt(MediaStore.QUERY_ARG_MATCH_PENDING, MediaStore.MATCH_ONLY)
        }
        context.contentResolver.query(collection, columns, query, null)
    } else {
        @Suppress("DEPRECATION")
        context.contentResolver.query(MediaStore.setIncludePending(collection), columns, where, own, null)
    }
    return cursor?.use {
        buildList { while (it.moveToNext()) add(ContentUris.withAppendedId(collection, it.getLong(0))) }
    }.orEmpty()
}
