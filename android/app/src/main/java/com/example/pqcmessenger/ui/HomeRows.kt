package com.example.pqcmessenger.ui

internal enum class HomeKind { CONTACT, LOCAL }
internal enum class HomeFilter { ALL, CONTACTS, LOCAL }

internal sealed class HomeTarget {
    class Local(val id: String) : HomeTarget()
    class Peer(
        val id: String,
        val local: String,
        val identity: String,
        val revision: Long,
        val active: Boolean
    ) : HomeTarget()
}

/** UI metadata only: deliberately no message bodies, keys or relay credentials. */
internal class HomeRow(
    val title: String,
    val subtitle: String,
    val searchId: String,
    val kind: HomeKind,
    val target: HomeTarget
) {
    fun matches(query: String): Boolean {
        val needle = query.trim()
        return needle.isEmpty() || title.contains(needle, ignoreCase = true) ||
            searchId.contains(needle, ignoreCase = true)
    }
}

internal fun filterHomeRows(
    rows: List<HomeRow>, filter: HomeFilter, query: String
): List<HomeRow> = rows.filter {
    val kindMatches = when (filter) {
        HomeFilter.ALL -> true
        HomeFilter.CONTACTS -> it.kind == HomeKind.CONTACT
        HomeFilter.LOCAL -> it.kind == HomeKind.LOCAL
    }
    kindMatches && it.matches(query)
}
