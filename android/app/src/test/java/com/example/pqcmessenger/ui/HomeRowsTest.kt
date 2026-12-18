package com.example.pqcmessenger.ui

import org.junit.Assert.*
import org.junit.Test

class HomeRowsTest {
    private val local = HomeRow("Mahalliy suhbat", "Mahalliy", "",
        HomeKind.LOCAL, HomeTarget.Local("same-id"))
    private val peer = HomeRow("Jasur", "Kontakt", "ABCD1234",
        HomeKind.CONTACT, HomeTarget.Peer("same-id", "local", "peer", 3, true))
    private val blocked = HomeRow("Bloklangan", "Bloklangan", "FF0088",
        HomeKind.CONTACT, HomeTarget.Peer("other", "local", "peer2", 4, false))
    private val rows = listOf(peer, blocked, local)

    @Test fun allKeepsDistinctTargetsAndOrder() {
        assertEquals(rows, filterHomeRows(rows, HomeFilter.ALL, ""))
        assertTrue(peer.target is HomeTarget.Peer)
        assertTrue(local.target is HomeTarget.Local)
    }

    @Test fun contactFilterDoesNotHideBlockedContact() {
        val result = filterHomeRows(rows, HomeFilter.CONTACTS, "")
        assertEquals(listOf(peer, blocked), result)
        assertFalse((result[1].target as HomeTarget.Peer).active)
    }

    @Test fun localFilterDoesNotReturnContacts() {
        assertEquals(listOf(local), filterHomeRows(rows, HomeFilter.LOCAL, ""))
    }

    @Test fun searchTrimsAndIgnoresCase() {
        assertEquals(listOf(peer), filterHomeRows(rows, HomeFilter.ALL, "  jAsUr "))
        assertEquals(listOf(peer), filterHomeRows(rows, HomeFilter.ALL, "abcd1234"))
    }

    @Test fun searchRespectsSelectedFilter() {
        assertTrue(filterHomeRows(rows, HomeFilter.LOCAL, "jasur").isEmpty())
        assertTrue(filterHomeRows(rows, HomeFilter.ALL, "missing").isEmpty())
    }
}
