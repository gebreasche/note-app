package com.gebreasche.noteapp

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class Note(
    val id: String,
    val title: String,
    val body: String,
    val pinned: Boolean = false,
    val updatedAt: Long = System.currentTimeMillis(),
)

/** Stores notes as a JSON file in the app's private storage. */
class NoteStore(context: Context) {
    private val file = File(context.filesDir, "notes.json")

    fun load(): List<Note> {
        if (!file.exists()) return emptyList()
        return try {
            val arr = JSONArray(file.readText())
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                Note(
                    id = o.getString("id"),
                    title = o.optString("title"),
                    body = o.optString("body"),
                    pinned = o.optBoolean("pinned"),
                    updatedAt = o.optLong("updatedAt"),
                )
            }
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun save(notes: List<Note>) {
        val arr = JSONArray()
        notes.forEach {
            arr.put(
                JSONObject()
                    .put("id", it.id)
                    .put("title", it.title)
                    .put("body", it.body)
                    .put("pinned", it.pinned)
                    .put("updatedAt", it.updatedAt)
            )
        }
        val tmp = File(file.parentFile, "notes.json.tmp")
        tmp.writeText(arr.toString())
        if (!tmp.renameTo(file)) {
            file.writeText(arr.toString())
            tmp.delete()
        }
    }
}
