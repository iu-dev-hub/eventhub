"""BR-2.7: Events-owned cancellation service.

Does not mutate tickets, reservations, payments or seats. Actual cancellation
requires the events.status CHECK constraint to include 'cancelled'.
"""

import sqlite3

from app.events import services

_CANCELLATION_PERMISSION = (
    "Etkinliği iptal etmek için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
)


def cancel_event(db, event_id, organizer_id):
    """Cancel a published event without deleting any related records.

    Returns (success, event_or_none, errors). Unauthorized operations raise
    EventPermissionError, matching publish_event. An old schema safely rejects
    cancellation, reporting that migration is needed.
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return False, None, ["Geçersiz etkinlik kimliği."]

    if not services.is_approved_organizer(organizer_id, db):
        raise services.EventPermissionError(_CANCELLATION_PERMISSION)

    try:
        event = services.get_event(db, event_id)
        if event is None:
            return False, None, ["Etkinlik bulunamadı."]

        if event["organizer_id"] != organizer_id:
            raise services.EventPermissionError(_CANCELLATION_PERMISSION)

        if event["status"] == "cancelled":
            return False, None, ["Etkinlik zaten iptal edilmiş."]
        if event["status"] != "published":
            return False, None, ["Yalnızca yayınlanmış etkinlikler iptal edilebilir."]

        # Important: SQL only updates Events-owned fields, never sells/refunds tickets.
        cursor = db.execute(
            "UPDATE events SET status = 'cancelled' "
            "WHERE id = ? AND organizer_id = ? AND status = 'published'",
            (event_id, organizer_id),
        )
        if cursor.rowcount != 1:
            db.rollback()
            return False, None, ["Etkinliğin durumu değişti; işlemi yeniden deneyin."]

        db.commit()
        return True, services.get_event(db, event_id), []

    except sqlite3.IntegrityError:
        db.rollback()
        return (
            False,
            None,
            [
                "Veritabanı şeması 'cancelled' durumunu desteklemiyor; "
                "Events durum geçişi uygulanmalıdır."
            ],
        )
    except sqlite3.Error:
        db.rollback()
        return False, None, ["Etkinlik iptal edilirken veritabanı hatası oluştu."]
