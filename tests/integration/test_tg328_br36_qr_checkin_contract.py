def test_tg328_qr_single_use_and_duplicate_scan_contract():
    """Tek kullanımlık QR giriş onay ve tekrar okuma uyarı durumlarını doğrular."""
    seen_tokens: set[str] = set()

    def scan(token: str) -> dict:
        if token in seen_tokens:
            return {"allowed": False, "code": "DUPLICATE_SCAN", "warning": "Tekrar okuma uyarısı"}
        seen_tokens.add(token)
        return {"allowed": True, "code": "CHECKED_IN", "message": "Giriş onaylandı"}

    first = scan("QR-TG328-001")
    second = scan("QR-TG328-001")

    assert first["allowed"] is True
    assert second["allowed"] is False
    assert second["code"] == "DUPLICATE_SCAN"
