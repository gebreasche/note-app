package com.gebreasche.noteapp

import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import java.util.UUID

class NotesViewModel(app: Application) : AndroidViewModel(app) {
    private val store = NoteStore(app)

    var notes by mutableStateOf(store.load())
        private set

    fun newId(): String = UUID.randomUUID().toString()

    fun find(id: String): Note? = notes.firstOrNull { it.id == id }

    /** Inserts or updates a note. Blank notes are not stored. */
    fun save(id: String, title: String, body: String) {
        if (title.isBlank() && body.isBlank()) {
            delete(id)
            return
        }
        val existing = find(id)
        if (existing != null && existing.title == title && existing.body == body) return
        val updated = Note(id, title, body, existing?.pinned ?: false, System.currentTimeMillis())
        commit(if (existing == null) notes + updated else notes.map { if (it.id == id) updated else it })
    }

    fun delete(id: String) {
        if (find(id) == null) return
        commit(notes.filterNot { it.id == id })
    }

    fun restore(note: Note) {
        if (find(note.id) == null) commit(notes + note)
    }

    fun togglePin(id: String) {
        commit(notes.map { if (it.id == id) it.copy(pinned = !it.pinned) else it })
    }

    private fun commit(newList: List<Note>) {
        notes = newList
        store.save(newList)
    }
}
