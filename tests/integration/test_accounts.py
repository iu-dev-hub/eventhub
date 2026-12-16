"""Integration tests for User Registration endpoint and services (TG-8, TG-10, TG-11).

Tests full request-response lifecycle with Flask test client and isolated SQLite database.
"""

import re

import pytest

from app.accounts.services import (
    DuplicateEmailError,
    is_email_registered,
    register_user,
    verify_password,
)
from app.core.db import get_db


def test_accounts_index(client):
    """Hesaplar modülü ana sayfası durum 200 dönmelidir."""
    response = client.get("/accounts/")
    assert response.status_code == 200
    data = response.get_json()
    assert data["module"] == "accounts"


def test_accounts_index_html(client):
    """HTML Accept başlığı ile çağrıldığında şablon render edilmelidir."""
    response = client.get("/accounts/", headers={"Accept": "text/html"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Hesap Yönetimi" in html
    assert "EventHub" in html


@pytest.mark.parametrize(
    ("signed_in", "expected_links"),
    [
        (
            False,
            [
                ("/accounts/login", "Giriş Yap"),
                ("/accounts/register", "Kayıt Ol"),
                ("/accounts/forgot-password", "Şifremi Unuttum"),
            ],
        ),
        (
            True,
            [
                ("/accounts/profile", "Profilim"),
                ("/accounts/settings", "Ayarlar"),
                ("/accounts/change-password", "Şifre Değiştir"),
            ],
        ),
    ],
)
def test_accounts_index_shows_navigation_for_session(client, signed_in, expected_links):
    """TG-166: Hesap ana sayfası oturuma uygun form bağlantılarını göstermelidir."""
    if signed_in:
        credentials = {"email": "account-home@example.com", "password": "Password123"}
        registration = client.post(
            "/accounts/register", json={**credentials, "terms_accepted": True}
        )
        assert registration.status_code == 201
        assert client.post("/accounts/login", json=credentials).status_code == 200

    headers = {"Accept": "text/html"}
    response = client.get("/accounts/", headers=headers)
    assert response.status_code == 200
    links = re.findall(
        r'<a\b[^>]*\bhref="(/accounts/[^"]+)"[^>]*>\s*([^<]+?)\s*</a>',
        response.get_data(as_text=True),
    )
    assert links == expected_links
    for path, _ in links:
        destination = client.get(path, headers=headers)
        assert destination.status_code == 200
        assert destination.mimetype == "text/html"


def test_register_user_success(client, app):
    """TG-8: Geçerli e-posta ve parola ile kayıt 201 Created dönmelidir."""
    payload = {
        "email": "yusuf@example.com",
        "password": "SecurePassword123",
        "role": "participant",
    }
    response = client.post("/accounts/register", json=payload)

    assert response.status_code == 201
    json_data = response.get_json()
    assert "user" in json_data
    assert json_data["user"]["email"] == "yusuf@example.com"
    assert json_data["user"]["role"] == "participant"
    assert "id" in json_data["user"]

    # Veritabanında kaydın var olduğunu doğrula
    with app.app_context():
        assert is_email_registered("yusuf@example.com") is True


def test_register_user_form_data(client, app):
    """Form verisi (application/x-www-form-urlencoded) ile kayıt desteklenmelidir."""
    form_data = {
        "email": "formuser@example.com",
        "password": "SecurePassword123",
    }
    response = client.post("/accounts/register", data=form_data)
    assert response.status_code == 201
    assert response.get_json()["user"]["email"] == "formuser@example.com"


def test_register_duplicate_email_returns_409(client):
    """TG-8, BR-1.2: Aynı e-posta ile ikinci kayıt 409 Conflict dönmelidir."""
    payload = {
        "email": "duplicate@example.com",
        "password": "Password123",
    }
    # İlk kayıt başarılı
    first_res = client.post("/accounts/register", json=payload)
    assert first_res.status_code == 201

    # Aynı e-posta ile tekrar kayıt (büyük/küçük harf duyarsız kontrol)
    second_payload = {
        "email": "DUPLICATE@example.com",
        "password": "AnotherPassword456",
    }
    second_res = client.post("/accounts/register", json=second_payload)

    assert second_res.status_code == 409
    error_data = second_res.get_json()
    assert "zaten kayıtlı" in error_data["error"]


def test_register_missing_fields_returns_400(client):
    """E-posta veya parola eksik ya da boş olduğunda 400 Bad Request dönmelidir."""
    # Boş e-posta
    res1 = client.post("/accounts/register", json={"email": "", "password": "123"})
    assert res1.status_code == 400
    assert "zorunludur" in res1.get_json()["error"]

    # Eksik parola
    res2 = client.post("/accounts/register", json={"email": "valid@example.com"})
    assert res2.status_code == 400
    assert "zorunludur" in res2.get_json()["error"]

    # Tamamen boş istek
    res3 = client.post("/accounts/register", json={})
    assert res3.status_code == 400


def test_password_not_stored_as_plaintext(client, app):
    """TG-10: Veritabanında gerçek parola asla düz metin olarak saklanmamalıdır."""
    raw_password = "SuperSecretPass1"
    email = "security_check@example.com"

    response = client.post(
        "/accounts/register",
        json={"email": email, "password": raw_password},
    )
    assert response.status_code == 201

    with app.app_context():
        db = get_db()
        row = db.execute("SELECT password_hash FROM users WHERE email = ?", (email,)).fetchone()

        assert row is not None
        stored_hash = row["password_hash"]

        # Düz metin parolanın veritabanında bulunmadığını kesinleştir
        assert raw_password not in stored_hash
        assert stored_hash.startswith("scrypt:")

        # scrypt hash doğrulaması başarılı olmalı
        assert verify_password(raw_password, stored_hash) is True
        assert verify_password("WrongPassword1", stored_hash) is False


def test_register_user_service_directly_handles_duplicate(app):
    """Servis seviyesinde DuplicateEmailError fırlatılmalıdır."""
    with app.app_context():
        register_user("service_test@example.com", "Password123")

        with pytest.raises(DuplicateEmailError, match="Bu e-posta adresi zaten kayıtlı"):
            register_user("service_test@example.com", "AnotherPassword456")


def test_register_invalid_role_returns_400(client):
    """Geçersiz rol gönderildiğinde 400 Bad Request dönmelidir."""
    payload = {
        "email": "invalid_role@example.com",
        "password": "Password123",
        "role": "hacker",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    assert "Geçersiz hesap türü" in response.get_json()["error"]


# ==============================================================================
# TG-9, BR-1.2 & BR-1.3: HTTP Uç Noktası Validasyon Entegrasyon Testleri
# ==============================================================================


@pytest.mark.parametrize(
    "bad_email",
    [
        "notanemail",
        "@nodomain.com",
        "user@nodomain",
        "user@domain..com",
        "user@.com",
    ],
)
def test_register_invalid_email_format_returns_400(client, bad_email):
    """TG-9, BR-1.2: Geçersiz e-posta formatı 400 Bad Request dönmelidir."""
    payload = {
        "email": bad_email,
        "password": "ValidPassword123",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    data = response.get_json()
    assert "Geçersiz e-posta formatı" in data["error"]


def test_register_password_too_short_returns_400(client):
    """TG-9, BR-1.3: 8 karakterden kısa parola 400 Bad Request dönmelidir."""
    payload = {
        "email": "shortpass@example.com",
        "password": "Pass1",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    assert "8 ile 20 karakter arasında" in response.get_json()["error"]


def test_register_password_too_long_returns_400(client):
    """TG-9, BR-1.3: 20 karakterden uzun parola 400 Bad Request dönmelidir."""
    payload = {
        "email": "longpass@example.com",
        "password": "PasswordWithMoreThan20Chars1234",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    assert "8 ile 20 karakter arasında" in response.get_json()["error"]


def test_register_password_missing_digit_returns_400(client):
    """TG-9, BR-1.3: Rakam içermeyen parola 400 Bad Request dönmelidir."""
    payload = {
        "email": "nodigit@example.com",
        "password": "PasswordWithoutDigit",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    assert "en az bir harf ve en az bir rakam" in response.get_json()["error"]


def test_register_password_missing_letter_returns_400(client):
    """TG-9, BR-1.3: Harf içermeyen parola 400 Bad Request dönmelidir."""
    payload = {
        "email": "noletter@example.com",
        "password": "1234567890123",
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 400
    assert "en az bir harf ve en az bir rakam" in response.get_json()["error"]


def test_register_boundary_passwords_succeed(client):
    """TG-9, BR-1.3: 8 ve 20 karakter tam sınır parolalar başarıyla 201 dönmelidir."""
    # 8 karakter tam alt sınır
    res8 = client.post(
        "/accounts/register",
        json={"email": "bound8@example.com", "password": "Password1"},
    )
    assert res8.status_code == 201

    # 20 karakter tam üst sınır
    res20 = client.post(
        "/accounts/register",
        json={"email": "bound20@example.com", "password": "A123456789012345678b"},
    )
    assert res20.status_code == 201


# ==============================================================================
# TG-50, TG-51: Giriş (Login), Çıkış (Logout) ve Session Entegrasyon Testleri
# ==============================================================================


def test_login_success_creates_session_and_200(client, app):
    """TG-50, TG-51: Başarılı giriş 200 dönmeli ve oturum (session) oluşturmalıdır."""
    # 1. Kullanıcı kaydı yap
    client.post(
        "/accounts/register",
        json={"email": "loginuser@example.com", "password": "Password123", "role": "participant"},
    )

    # 2. Giriş yap
    response = client.post(
        "/accounts/login",
        json={"email": "loginuser@example.com", "password": "Password123"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["message"] == "Giriş başarılı."
    assert data["user"]["email"] == "loginuser@example.com"
    assert "id" in data["user"]

    # 3. Session /me endpoint'i ile doğrulanmalı
    me_resp = client.get("/accounts/me")
    assert me_resp.status_code == 200
    me_data = me_resp.get_json()
    assert me_data["user"]["email"] == "loginuser@example.com"


def test_login_form_data_support(client, app):
    """TG-50: Form verisi (application/x-www-form-urlencoded) ile giriş desteklenmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "formlogin@example.com", "password": "Password123"},
    )

    response = client.post(
        "/accounts/login",
        data={"email": "formlogin@example.com", "password": "Password123"},
    )

    assert response.status_code == 200
    assert response.get_json()["user"]["email"] == "formlogin@example.com"


def test_login_invalid_password_returns_401(client, app):
    """TG-50: Hatalı şifre girildiğinde 401 Unauthorized dönmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "authfail@example.com", "password": "Password123"},
    )

    response = client.post(
        "/accounts/login",
        json={"email": "authfail@example.com", "password": "WrongPassword1"},
    )

    assert response.status_code == 401
    assert "Geçersiz e-posta veya şifre" in response.get_json()["error"]


def test_login_nonexistent_email_returns_401(client, app):
    """TG-50: Sistemde olmayan e-posta ile giriş denemesi 401 Unauthorized dönmelidir."""
    response = client.post(
        "/accounts/login",
        json={"email": "unknown@example.com", "password": "Password123"},
    )

    assert response.status_code == 401
    assert "Geçersiz e-posta veya şifre" in response.get_json()["error"]


def test_login_missing_fields_returns_400(client):
    """TG-50: E-posta veya şifre eksik olduğunda 400 Bad Request dönmelidir."""
    res1 = client.post("/accounts/login", json={"email": ""})
    assert res1.status_code == 400

    res2 = client.post("/accounts/login", json={"email": "user@example.com", "password": ""})
    assert res2.status_code == 400


def test_logout_clears_session(client, app):
    """TG-51: Logout endpoint'i oturumu sonlandırmalı ve /me 401 dönmelidir."""
    # 1. Kayıt ve giriş
    client.post(
        "/accounts/register",
        json={"email": "logoutuser@example.com", "password": "Password123"},
    )
    client.post(
        "/accounts/login",
        json={"email": "logoutuser@example.com", "password": "Password123"},
    )

    # Oturumun aktif olduğunu teyit et
    assert client.get("/accounts/me").status_code == 200

    # 2. Çıkış yap (logout)
    logout_resp = client.post("/accounts/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.get_json()["message"] == "Oturum başarıyla kapatıldı."

    # 3. Oturum kapandıktan sonra /me çağrısı 401 dönmeli
    assert client.get("/accounts/me").status_code == 401


@pytest.mark.parametrize(
    ("accept", "payload_type", "expected_status"),
    [
        ("text/html", "data", 303),
        ("text/html", "json", 303),
        ("application/json", "json", 200),
        ("application/json", "data", 200),
        (None, "data", 200),
        ("*/*", "data", 200),
        ("", "data", 200),
        ("text/html;q=0.9,application/json;q=0.5", "data", 303),
        ("text/html;q=0.5,application/json;q=0.9", "data", 200),
        ("text/html,application/json", "data", 200),
        ("text/html;q=0,application/json;q=1", "data", 200),
        ("text/html;q=0,application/json;q=0", "data", 200),
        ("application/xml", "data", 200),
    ],
)
def test_logout_negotiates_response_and_clears_entire_session(
    client, accept, payload_type, expected_status
):
    """TG-301: Accept yanıtı belirler; gövde türünden bağımsız olarak oturum temizlenir."""
    with client.session_transaction() as sess:
        sess.update(
            user_id=123,
            user_email="logout@example.com",
            user_role="participant",
            user_name="Logout Test",
            csrf_token="logout-test-token",
        )
        sess.permanent = True

    headers = {} if accept is None else {"Accept": accept}
    response = client.post("/accounts/logout", headers=headers, **{payload_type: {}})

    assert response.status_code == expected_status
    if expected_status == 303:
        assert response.headers["Location"] == "/accounts/login"
        destination = client.get(response.headers["Location"])
        assert destination.status_code == 200
        assert destination.mimetype == "text/html"
        assert 'action="/accounts/login"' in destination.get_data(as_text=True)
    else:
        assert response.mimetype == "application/json"
        assert response.get_json() == {"message": "Oturum başarıyla kapatıldı."}
        assert "Location" not in response.headers

    with client.session_transaction() as sess:
        assert dict(sess) == {}
    assert client.get("/accounts/me").status_code == 401


def test_logout_get_preserves_session(client):
    """TG-301: GET yalnızca onay ekranını sunar; oturumdaki bilgileri korur."""
    expected_session = {"user_id": 123, "user_role": "participant", "csrf_token": "keep-token"}
    with client.session_transaction() as sess:
        sess.update(expected_session)

    response = client.get("/accounts/logout", headers={"Accept": "text/html"})

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert 'action="/accounts/logout"' in response.get_data(as_text=True)
    with client.session_transaction() as sess:
        assert dict(sess) == expected_session


@pytest.mark.parametrize(
    ("accept", "expected_status"), [("text/html", 303), ("application/json", 200)]
)
def test_logout_without_session_is_repeatable(client, accept, expected_status):
    """TG-301: Oturumsuz ve yinelenen POST güvenle aynı yanıtı döndürür."""
    for _ in range(2):
        response = client.post("/accounts/logout", headers={"Accept": accept})
        assert response.status_code == expected_status
        if expected_status == 303:
            assert response.headers["Location"] == "/accounts/login"
        else:
            assert response.get_json() == {"message": "Oturum başarıyla kapatıldı."}
        with client.session_transaction() as sess:
            assert dict(sess) == {}
        assert client.get("/accounts/me").status_code == 401

    if expected_status == 303:
        followed = client.post(
            "/accounts/logout", headers={"Accept": accept}, follow_redirects=True
        )
        assert [response.status_code for response in followed.history] == [303]
        assert followed.request.path == "/accounts/login"
        assert followed.request.method == "GET"
        assert followed.status_code == 200
        assert followed.mimetype == "text/html"


def test_me_without_session_returns_401(client):
    """TG-51: Giriş yapılmadan /accounts/me çağrıldığında 401 dönmelidir."""
    response = client.get("/accounts/me")
    assert response.status_code == 401
    assert "Oturum açılmamış" in response.get_json()["error"]


def test_me_with_deleted_user_in_session_clears_session_and_returns_401(client, app):
    """TG-51: Session'daki user_id veritabanında yoksa session temizlenmeli ve 401 dönmelidir."""
    with client.session_transaction() as sess:
        sess["user_id"] = 99999

    response = client.get("/accounts/me")
    assert response.status_code == 401
    assert "Kullanıcı bulunamadı" in response.get_json()["error"]


# ==============================================================================
# TG-52: Hatalı Giriş ve 401 Unauthorized Hata Kontrolleri Entegrasyon Testleri
# ==============================================================================


def test_login_user_enumeration_prevention_identical_response(client, app):
    """TG-52: Var olmayan kullanıcı ile yanlış şifre denemesi aynı 401 yanıtını dönmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "existinguser@example.com", "password": "Password123"},
    )

    # 1. Var olan kullanıcıya yanlış şifre
    res1 = client.post(
        "/accounts/login",
        json={"email": "existinguser@example.com", "password": "WrongPassword123"},
    )
    # 2. Var olmayan kullanıcı
    res2 = client.post(
        "/accounts/login",
        json={"email": "nonexistinguser@example.com", "password": "AnyPassword123"},
    )

    assert res1.status_code == 401
    assert res2.status_code == 401
    assert res1.get_json() == res2.get_json()
    assert res1.get_json()["error"] == "Geçersiz e-posta veya şifre."


@pytest.mark.parametrize("whitespace_pass", ["   ", "\t", "  \n  "])
def test_login_whitespace_only_password_returns_400(client, whitespace_pass):
    """TG-52: Sadece boşluklardan oluşan şifreler 400 Bad Request dönmelidir."""
    response = client.post(
        "/accounts/login",
        json={"email": "user@example.com", "password": whitespace_pass},
    )
    assert response.status_code == 400
    assert "E-posta ve şifre zorunludur" in response.get_json()["error"]


def test_login_sql_injection_attempt_returns_401(client, app):
    """TG-52: SQL injection payload'u ile giriş denemesi 401 Unauthorized ile reddedilmelidir."""
    response = client.post(
        "/accounts/login",
        json={"email": "' OR 1=1 --", "password": "' OR '1'='1"},
    )
    assert response.status_code == 401
    assert "Geçersiz e-posta veya şifre" in response.get_json()["error"]


def test_login_trimmed_whitespace_email_success(client, app):
    """TG-52: E-posta başındaki/sonundaki boşluklar temizlenerek giriş başarılı olmalıdır."""
    client.post(
        "/accounts/register",
        json={"email": "trimuser@example.com", "password": "Password123"},
    )

    response = client.post(
        "/accounts/login",
        json={"email": "   trimuser@example.com   ", "password": "Password123"},
    )
    assert response.status_code == 200
    assert response.get_json()["user"]["email"] == "trimuser@example.com"


# ==============================================================================
# TG-53: 5 Hatalı Girişte Brute-Force Güvenlik Kilidi Entegrasyon Testleri
# ==============================================================================


def test_login_brute_force_lockout_after_5_failed_attempts(client, app):
    """TG-53: 5 kez ardışık hatalı şifre girildiğinde hesap
    429 Too Many Requests ile kilitlenmelidir.
    """
    from app.accounts.security import lockout_tracker

    lockout_tracker.clear_all()

    email = "victim@example.com"
    client.post(
        "/accounts/register",
        json={"email": email, "password": "CorrectPassword1"},
    )

    # 1 - 4. denemeler: 401 dönmeli, kalan deneme sayısı bildirilmeli
    for attempt in range(1, 5):
        resp = client.post(
            "/accounts/login",
            json={"email": email, "password": "WrongPassword!"},
        )
        assert resp.status_code == 401
        data = resp.get_json()
        assert data["remaining_attempts"] == (5 - attempt)
        assert "Geçersiz e-posta veya şifre" in data["error"]

    # 5. deneme: 429 Too Many Requests ile kilitlenmeli
    resp5 = client.post(
        "/accounts/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert resp5.status_code == 429
    data5 = resp5.get_json()
    assert "geçici olarak kilitlendi" in data5["error"]
    assert data5["remaining_seconds"] > 0

    # 6. deneme (doğru şifre girilse bile kilitli kalmalı)
    resp6 = client.post(
        "/accounts/login",
        json={"email": email, "password": "CorrectPassword1"},
    )
    assert resp6.status_code == 429
    assert "geçici olarak kilitlendi" in resp6.get_json()["error"]


def test_login_successful_login_resets_failed_attempts(client, app):
    """TG-53: Hatalı denemelerin ardından başarılı giriş yapılırsa sayaç sıfırlanmalıdır."""
    from app.accounts.security import lockout_tracker

    lockout_tracker.clear_all()

    email = "resetflow@example.com"
    client.post(
        "/accounts/register",
        json={"email": email, "password": "CorrectPassword1"},
    )

    # 3 kez hatalı deneme
    for _ in range(3):
        res = client.post(
            "/accounts/login",
            json={"email": email, "password": "WrongPassword!"},
        )
        assert res.status_code == 401

    # Başarılı giriş -> sayacı sıfırlar
    success_resp = client.post(
        "/accounts/login",
        json={"email": email, "password": "CorrectPassword1"},
    )
    assert success_resp.status_code == 200

    # Tekrar hatalı girildiğinde kilitlenmemeli, sıfırdan 4 kalan deneme vermeli
    again_fail = client.post(
        "/accounts/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert again_fail.status_code == 401
    assert again_fail.get_json()["remaining_attempts"] == 4


# ==============================================================================
# TG-54: @login_required ve @role_required Entegrasyon Testleri
# ==============================================================================


def test_admin_status_without_login_returns_401(client):
    """TG-54: Giriş yapılmadan admin endpoint'ine erişildiğinde 401 dönmelidir."""
    response = client.get("/accounts/admin/status")
    assert response.status_code == 401
    assert "Oturum açılmamış" in response.get_json()["error"]


def test_admin_status_with_participant_role_returns_403(client, app):
    """TG-54: Katılımcı rolündeki kullanıcı admin endpoint'ine
    eriştiğinde 403 Forbidden dönmelidir.
    """
    # Katılımcı olarak kaydol ve giriş yap
    client.post(
        "/accounts/register",
        json={"email": "participant@example.com", "password": "Password123", "role": "participant"},
    )
    client.post(
        "/accounts/login",
        json={"email": "participant@example.com", "password": "Password123"},
    )

    response = client.get("/accounts/admin/status")
    assert response.status_code == 403
    assert "yetkiniz bulunmamaktadır" in response.get_json()["error"]


def test_admin_status_with_admin_role_returns_200(client, app):
    """TG-54: Admin rolündeki kullanıcı admin endpoint'ine eriştiğinde 200 OK dönmelidir."""
    # Mevcut admin hesabını güvenilir test hazırlığında oluştur.
    with app.app_context():
        register_user("superadmin@example.com", "Password123", role="admin")
    client.post(
        "/accounts/login",
        json={"email": "superadmin@example.com", "password": "Password123"},
    )

    response = client.get("/accounts/admin/status")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"
    assert "onaylandı" in response.get_json()["message"]


# ==============================================================================
# Sprint 3 Integration Tests (TG-68 through TG-82)
# ==============================================================================


def test_register_with_first_and_last_name(client):
    """TG-68: Ad, soyad ve sözleşme onayı ile kayıt 201 Created dönmelidir."""
    payload = {
        "first_name": "Deniz",
        "last_name": "Aydın",
        "email": "deniz.aydin@example.com",
        "password": "SecurePassword123",
        "terms_accepted": True,
    }
    response = client.post("/accounts/register", json=payload)
    assert response.status_code == 201
    user = response.get_json()["user"]
    assert user["first_name"] == "Deniz"
    assert user["last_name"] == "Aydın"
    assert user["email"] == "deniz.aydin@example.com"


def test_register_empty_name_returns_400(client):
    """TG-68: Ad veya soyad boş girildiğinde 400 Bad Request dönmelidir."""
    payload = {
        "first_name": "   ",
        "last_name": "Aydın",
        "email": "emptyname@example.com",
        "password": "SecurePassword123",
        "terms_accepted": True,
    }
    res1 = client.post("/accounts/register", json=payload)
    assert res1.status_code == 400
    assert "Ad alanı zorunludur" in res1.get_json()["error"]

    payload["first_name"] = "Deniz"
    payload["last_name"] = "  "
    res2 = client.post("/accounts/register", json=payload)
    assert res2.status_code == 400
    assert "Soyad alanı zorunludur" in res2.get_json()["error"]


def test_register_missing_terms_returns_400(client):
    """TG-68: Kullanım Koşulları reddedildiğinde 400 dönmelidir."""
    payload = {
        "first_name": "Deniz",
        "last_name": "Aydın",
        "email": "termsno@example.com",
        "password": "SecurePassword123",
        "terms_accepted": False,
    }
    res = client.post("/accounts/register", json=payload)
    assert res.status_code == 400
    assert "Kullanım Koşulları" in res.get_json()["error"]


def test_auth_screens_render_templates(client):
    """TG-69, TG-70: Giriş ve Kayıt GET istekleri HTML şablonlarını render etmelidir."""
    res_login = client.get("/accounts/login")
    assert res_login.status_code == 200
    assert "Tekrar Hoş Geldiniz!" in res_login.get_data(as_text=True)

    res_reg = client.get("/accounts/register")
    assert res_reg.status_code == 200
    assert "Hemen kayıt olun!" in res_reg.get_data(as_text=True)


@pytest.mark.parametrize(
    ("page", "label", "target", "signed_in", "link_count"),
    [
        ("/login", "Hesaplara Dön", "/accounts/", False, 1),
        ("/register", "Hesaplara Dön", "/accounts/", False, 1),
        ("/forgot-password", "Giriş Ekranına Dön", "/accounts/login", False, 1),
        ("/reset-password/demo-token", "Giriş Ekranına Dön", "/accounts/login", False, 1),
        ("/change-password", "Panele Geri Dön", "/accounts/dashboard", True, 1),
        ("/settings", "İptal", "/accounts/", True, 2),
        ("/profile", "İptal", "/accounts/", True, 1),
    ],
)
def test_account_form_navigation(client, page, label, target, signed_in, link_count):
    """TG-165: Geri dönüş ve iptal bağlantıları GET ile erişilebilir olmalıdır."""
    if signed_in:
        credentials = {"email": "navigation@example.com", "password": "Password123"}
        registration = client.post(
            "/accounts/register", json={**credentials, "terms_accepted": True}
        )
        assert registration.status_code == 201
        assert client.post("/accounts/login", json=credentials).status_code == 200

    headers = {"Accept": "text/html"}
    response = client.get(f"/accounts{page}", headers=headers)
    assert response.status_code == 200

    links = re.findall(
        rf'<a\s+href="([^"]+)"[^>]*>\s*{re.escape(label)}\s*</a>',
        response.get_data(as_text=True),
    )
    assert links == [target] * link_count

    destination = client.get(target, headers=headers)
    assert destination.status_code == 200
    assert destination.mimetype == "text/html"


def test_logout_confirm_and_post_flow(client):
    """TG-69, TG-75: Logout GET onay şablonu sunmalı, POST oturumu temizlemelidir."""
    # Giriş yap
    client.post(
        "/accounts/register",
        json={"email": "logoutuser@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "logoutuser@example.com", "password": "Password123"},
    )

    # GET isteği onay sayfasını açmalı
    res_get = client.get("/accounts/logout")
    assert res_get.status_code == 200
    assert "Çıkış yapmak istediğinizden emin misiniz?" in res_get.get_data(as_text=True)

    # POST isteği oturumu sonlandırmalı
    res_post = client.post("/accounts/logout")
    assert res_post.status_code == 200

    # Oturum kapalı olduğu için /me 401 dönmeli
    res_me = client.get("/accounts/me")
    assert res_me.status_code == 401


def test_dashboard_flow(client):
    """TG-71: Dashboard oturum gerektirir ve HTML/JSON yanıtlarını destekler."""
    # Oturumsuz istek 401 dönmeli
    res_unauth = client.get("/accounts/dashboard")
    assert res_unauth.status_code == 401

    # Giriş yap
    client.post(
        "/accounts/register",
        json={
            "first_name": "Ceren",
            "last_name": "Yılmaz",
            "email": "ceren@example.com",
            "password": "Password123",
            "terms_accepted": True,
        },
    )
    client.post(
        "/accounts/login",
        json={"email": "ceren@example.com", "password": "Password123"},
    )

    # HTML yanıtı
    res_html = client.get("/accounts/dashboard", headers={"Accept": "text/html"})
    assert res_html.status_code == 200
    html_text = res_html.get_data(as_text=True)
    assert "Tekrar Hoş Geldiniz, Ceren!" in html_text
    assert "Bu ekran geçici bir izleme ekranıdır" in html_text

    # JSON yanıtı
    res_json = client.get("/accounts/dashboard", headers={"Accept": "application/json"})
    assert res_json.status_code == 200
    assert res_json.get_json()["user"]["first_name"] == "Ceren"


def test_guest_screen_renders(client):
    """TG-77: Misafir kullanıcı sayfası 200 OK ve özellik kartlarını sunmalıdır."""
    res = client.get("/accounts/guest")
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "Misafir Kullanıcı" in content
    assert "Giriş Gerekli" in content


def test_profile_and_edit_flow(client):
    """TG-72, TG-73: Profil görüntüleme ve ad/soyad güncelleme akışı."""
    client.post(
        "/accounts/register",
        json={
            "first_name": "Ali",
            "last_name": "Veli",
            "email": "aliveli@example.com",
            "password": "Password123",
            "terms_accepted": True,
        },
    )
    client.post(
        "/accounts/login",
        json={"email": "aliveli@example.com", "password": "Password123"},
    )

    # Profil sayfası
    res_prof = client.get("/accounts/profile")
    assert res_prof.status_code == 200
    assert "Ali Veli" in res_prof.get_data(as_text=True)

    # Profil güncelleme
    res_edit = client.post(
        "/accounts/profile/edit",
        json={"first_name": "Ali Can", "last_name": "Kaya"},
    )
    assert res_edit.status_code == 200
    assert res_edit.get_json()["user"]["first_name"] == "Ali Can"
    assert res_edit.get_json()["user"]["last_name"] == "Kaya"

    # Boş ad veya soyad reddedilmeli
    res_bad = client.post(
        "/accounts/profile/edit",
        json={"first_name": "", "last_name": "Kaya"},
    )
    assert res_bad.status_code == 400


@pytest.mark.parametrize(
    ("role", "role_label", "is_student", "student_number"),
    [
        ("participant", "Katılımcı", True, "120501099"),
        ("participant", "Katılımcı", True, None),
        ("organizer", "Organizatör", False, None),
        ("admin", "Yönetici", False, None),
    ],
)
def test_profile_displays_account_details(
    client, app, role, role_label, is_student, student_number
):
    """TG-167: Profil, hesap bilgilerini ve kayıtlı öğrenci beyanını gösterir."""
    credentials = {"email": "deniz.kaya@example.com", "password": "Password123"}
    payload = {
        **credentials,
        "terms_accepted": True,
        "first_name": "Deniz",
        "last_name": "Kaya",
        "role": role,
        "is_student": is_student,
        "student_number": student_number,
    }
    if role == "admin":
        with app.app_context():
            register_user(**payload)
    else:
        assert client.post("/accounts/register", json=payload).status_code == 201
    assert client.post("/accounts/login", json=credentials).status_code == 200

    response = client.get("/accounts/profile", headers={"Accept": "text/html"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<h1>Deniz Kaya</h1>" in html
    assert f"<p>{credentials['email']}</p>" in html
    assert f'value="{role_label}"' in html
    assert "<dt>Öğrenci statüsü</dt>" in html
    assert ('class="student-badge">Öğrenci Hesabı<' in html) == is_student
    assert ("Kayıt beyanı" in html) == is_student
    assert ("Öğrenci beyanı yok" in html) == (not is_student)
    assert ("Öğrenci no." in html) == (student_number is not None)
    if student_number is not None:
        assert f"Öğrenci no. {student_number}" in html


def test_profile_requires_login_for_html_requests(client):
    """TG-167: Misafirin profil isteği mevcut 401 yanıtını alır."""
    response = client.get("/accounts/profile", headers={"Accept": "text/html"})
    assert response.status_code == 401
    assert response.get_json() == {"error": "Oturum açılmamış."}


def test_settings_and_change_password_endpoint(client):
    """TG-74, TG-75: Ayarlar sayfası ve şifre değiştirme uç noktası."""
    client.post(
        "/accounts/register",
        json={
            "first_name": "Murat",
            "last_name": "Demir",
            "email": "murat@example.com",
            "password": "OldPassword123",
            "terms_accepted": True,
        },
    )
    client.post(
        "/accounts/login",
        json={"email": "murat@example.com", "password": "OldPassword123"},
    )

    # Ayarlar sayfası GET
    res_settings = client.get("/accounts/settings")
    assert res_settings.status_code == 200
    assert "Hesap Ayarları" in res_settings.get_data(as_text=True)

    # Şifre değiştirme POST
    res_cp = client.post(
        "/accounts/change-password",
        json={"current_password": "OldPassword123", "new_password": "NewSecurePass456"},
    )
    assert res_cp.status_code == 200

    # Hatalı mevcut şifre ile deneme
    res_cp_fail = client.post(
        "/accounts/change-password",
        json={"current_password": "WrongPassword999", "new_password": "NewSecurePass456"},
    )
    assert res_cp_fail.status_code == 400


def test_forgot_password_and_reset_flow(client):
    """TG-76: Şifremi unuttum token üretimi ve şifre sıfırlama akışı."""
    client.post(
        "/accounts/register",
        json={
            "first_name": "Selin",
            "last_name": "Oz",
            "email": "selin@example.com",
            "password": "InitialPass123",
            "terms_accepted": True,
        },
    )

    # GET şablonu
    res_get = client.get("/accounts/forgot-password")
    assert res_get.status_code == 200
    assert "Şifrenizi mi unuttunuz?" in res_get.get_data(as_text=True)

    # POST token isteği
    res_post = client.post("/accounts/forgot-password", json={"email": "selin@example.com"})
    assert res_post.status_code == 200
    data = res_post.get_json()
    assert "reset_token" in data
    token = data["reset_token"]

    # Sıfırlama sayfası GET
    res_reset_get = client.get(f"/accounts/reset-password/{token}")
    assert res_reset_get.status_code == 200
    assert "Yeni Şifre Belirleyin" in res_reset_get.get_data(as_text=True)

    # Yeni şifre belirleme POST
    res_reset_post = client.post(
        f"/accounts/reset-password/{token}",
        json={"new_password": "NewSelinPass123"},
    )
    assert res_reset_post.status_code == 200

    # Yeni şifreyle giriş başarılı olmalı
    res_login = client.post(
        "/accounts/login",
        json={"email": "selin@example.com", "password": "NewSelinPass123"},
    )
    assert res_login.status_code == 200


def test_student_status_in_registration_and_me(client):
    """TG-78: Öğrenci statüsü kayıt ve profil çıktısında yer almalıdır."""
    payload = {
        "first_name": "Bora",
        "last_name": "Can",
        "email": "bora.ogrenci@iu.edu.tr",
        "password": "Password123",
        "is_student": True,
        "student_number": "120501099",
        "terms_accepted": True,
    }
    client.post("/accounts/register", json=payload)
    client.post(
        "/accounts/login",
        json={"email": "bora.ogrenci@iu.edu.tr", "password": "Password123"},
    )

    res_me = client.get("/accounts/me")
    assert res_me.status_code == 200
    user_me = res_me.get_json()["user"]
    assert user_me["is_student"] is True
    assert user_me["student_number"] == "120501099"


def test_legal_pages_render_successfully(client):
    """TG-79: Kullanım Koşulları, Gizlilik ve KVKK sayfaları 200 dönmelidir."""
    res_terms = client.get("/accounts/terms")
    assert res_terms.status_code == 200
    assert "Kullanım Koşulları" in res_terms.get_data(as_text=True)
    assert "DEMO TASLAĞI" in res_terms.get_data(as_text=True)

    res_priv = client.get("/accounts/privacy")
    assert res_priv.status_code == 200
    assert "Gizlilik Politikası" in res_priv.get_data(as_text=True)

    res_kvkk = client.get("/accounts/kvkk")
    assert res_kvkk.status_code == 200
    assert "KVKK Aydınlatma Metni" in res_kvkk.get_data(as_text=True)


def test_preferences_endpoint(client):
    """TG-81: Bildirim tercihleri güncelleme uç noktası."""
    client.post(
        "/accounts/register",
        json={"email": "preftest@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "preftest@example.com", "password": "Password123"},
    )

    res = client.post("/accounts/preferences", json={"notify_email": False})
    assert res.status_code == 200

    res_me = client.get("/accounts/me")
    assert res_me.get_json()["user"]["notify_email"] is False


def test_database_schema_idempotency(app):
    """TG-82: Şema birden fazla kez çalıştırıldığında veriler korunmalıdır."""
    from app.accounts.services import is_email_registered, register_user
    from app.core.db import init_db

    with app.app_context():
        # Kullanıcı kaydet
        register_user(
            email="persist@example.com",
            password="Password123",
            first_name="Persist",
            last_name="User",
            terms_accepted=True,
        )
        assert is_email_registered("persist@example.com") is True

        # Şemayı tekrar çalıştır (init_db)
        init_db()

        # Kullanıcı veritabanında hala mevcut olmalı (DROP TABLE yapılmadı)
        assert is_email_registered("persist@example.com") is True


def test_login_remember_me_sets_permanent_session(client):
    """TG-69: Beni Hatırla seçildiğinde kalıcı session aktif olmalıdır."""
    client.post(
        "/accounts/register",
        json={"email": "remember@example.com", "password": "Password123", "terms_accepted": True},
    )

    res = client.post(
        "/accounts/login",
        json={"email": "remember@example.com", "password": "Password123", "remember_me": True},
    )
    assert res.status_code == 200
    with client.session_transaction() as sess:
        assert sess.permanent is True


def test_session_user_deleted_returns_401(client, app):
    """TG-71, TG-72, TG-74: Aktif session varken kullanıcı DB'den silinirse 401 dönmeli."""
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
        sess["user_email"] = "deleteduser@example.com"
        sess["user_role"] = "participant"

    res_dash = client.get("/accounts/dashboard")
    assert res_dash.status_code == 401
    assert "Kullanıcı bulunamadı" in res_dash.get_json()["error"]

    with client.session_transaction() as sess:
        sess["user_id"] = 99999
        sess["user_email"] = "deleteduser@example.com"
        sess["user_role"] = "participant"

    res_prof = client.get("/accounts/profile")
    assert res_prof.status_code == 401
    assert "Kullanıcı bulunamadı" in res_prof.get_json()["error"]

    with client.session_transaction() as sess:
        sess["user_id"] = 99999
        sess["user_email"] = "deleteduser@example.com"
        sess["user_role"] = "participant"

    res_set = client.get("/accounts/settings")
    assert res_set.status_code == 401
    assert "Kullanıcı bulunamadı" in res_set.get_json()["error"]


def test_profile_edit_value_error_returns_400(client, monkeypatch):
    """TG-73: update_user_profile servisi ValueError fırlatırsa 400 dönmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "prof_err@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "prof_err@example.com", "password": "Password123"},
    )

    def mock_update_fail(*args, **kwargs):
        raise ValueError("Servis seviyesi profil güncelleme hatası")

    monkeypatch.setattr("app.accounts.routes.update_user_profile", mock_update_fail)

    res = client.post("/accounts/profile/edit", json={"first_name": "Ali", "last_name": "Veli"})
    assert res.status_code == 400
    assert "Servis seviyesi profil güncelleme hatası" in res.get_json()["error"]


def test_routes_json_negotiation(client):
    """TG-71, TG-72, TG-74, TG-77: JSON Accept başlığı gönderildiğinde JSON dönmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "jsonreq@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "jsonreq@example.com", "password": "Password123"},
    )

    # Guest JSON
    res_guest = client.get("/accounts/guest", headers={"Accept": "application/json"})
    assert res_guest.status_code == 200
    assert res_guest.get_json()["status"] == "guest"

    # Dashboard JSON
    res_dash = client.get("/accounts/dashboard", headers={"Accept": "application/json"})
    assert res_dash.status_code == 200
    assert "user" in res_dash.get_json()

    # Profile JSON
    res_prof = client.get("/accounts/profile", headers={"Accept": "application/json"})
    assert res_prof.status_code == 200
    assert res_prof.get_json()["user"]["email"] == "jsonreq@example.com"

    # Settings JSON
    res_set = client.get("/accounts/settings", headers={"Accept": "application/json"})
    assert res_set.status_code == 200
    assert "settings" in res_set.get_json()


def test_profile_edit_validations_and_privilege_escalation_protection(client):
    """TG-73: Profil düzenlemede soyad zorunludur ve rol yetkisiz yükseltilemez."""
    client.post(
        "/accounts/register",
        json={"email": "privcheck@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "privcheck@example.com", "password": "Password123"},
    )

    # Boş soyad ile düzenleme -> 400
    res_bad = client.post("/accounts/profile/edit", json={"first_name": "Ahmet", "last_name": ""})
    assert res_bad.status_code == 400
    assert "Soyad alanı zorunludur" in res_bad.get_json()["error"]

    # Rolü admin yapma girişimi (Privilege Escalation atağı)
    res_attack = client.post(
        "/accounts/profile/edit",
        json={"first_name": "Hacker", "last_name": "User", "role": "admin"},
    )
    assert res_attack.status_code == 200

    # Kullanıcının rolü hala 'participant' kalmalı
    res_me = client.get("/accounts/me")
    assert res_me.get_json()["user"]["role"] == "participant"


def test_change_password_routes_and_negative_cases(client):
    """TG-75: Şifre değiştirme GET formu, eksik alanlar ve eski şifreyle giriş engeli."""
    client.post(
        "/accounts/register",
        json={
            "email": "chgroute@example.com",
            "password": "InitialPass123",
            "terms_accepted": True,
        },
    )
    client.post(
        "/accounts/login",
        json={"email": "chgroute@example.com", "password": "InitialPass123"},
    )

    # GET şablonu
    res_get = client.get("/accounts/change-password")
    assert res_get.status_code == 200
    assert "Şifre Değiştir" in res_get.get_data(as_text=True)

    # Eksik alanlar -> 400
    res_miss = client.post("/accounts/change-password", json={"current_password": "InitialPass123"})
    assert res_miss.status_code == 400
    assert "Mevcut şifre ve yeni şifre zorunludur" in res_miss.get_json()["error"]

    # Hatalı mevcut şifre -> 400
    res_wrong = client.post(
        "/accounts/change-password",
        json={"current_password": "WrongPass123", "new_password": "BrandNewPass123"},
    )
    assert res_wrong.status_code == 400
    assert "Mevcut şifreniz hatalı" in res_wrong.get_json()["error"]

    # Başarılı şifre değişimi
    res_ok = client.post(
        "/accounts/change-password",
        json={"current_password": "InitialPass123", "new_password": "BrandNewPass123"},
    )
    assert res_ok.status_code == 200

    # Eski şifre ile giriş artık 401 vermelidir
    res_old_login = client.post(
        "/accounts/login",
        json={"email": "chgroute@example.com", "password": "InitialPass123"},
    )
    assert res_old_login.status_code == 401


def test_forgot_password_and_reset_password_negative_cases(client):
    """TG-76: Şifremi unuttum boş e-posta ve var olmayan e-posta kontrolleri."""
    # Boş e-posta -> 400
    res_empty = client.post("/accounts/forgot-password", json={"email": "   "})
    assert res_empty.status_code == 400
    assert "E-posta adresi zorunludur" in res_empty.get_json()["error"]

    # Var olmayan e-posta -> 200 (User Enumeration engeli: token dönmez)
    res_ghost = client.post("/accounts/forgot-password", json={"email": "ghostuser@example.com"})
    assert res_ghost.status_code == 200
    assert "reset_token" not in res_ghost.get_json()

    # Reset password eksik yeni şifre -> 400
    res_miss_pass = client.post("/accounts/reset-password/sometoken", json={})
    assert res_miss_pass.status_code == 400
    assert "Yeni şifre zorunludur" in res_miss_pass.get_json()["error"]

    # Reset password geçersiz token -> 400
    res_bad_token = client.post(
        "/accounts/reset-password/invalid_token_123", json={"new_password": "NewPassword123"}
    )
    assert res_bad_token.status_code == 400
    assert "Geçersiz veya süresi dolmuş" in res_bad_token.get_json()["error"]


def test_preferences_invalid_error_handling(client, monkeypatch):
    """TG-81: Tercih güncelleme esnasında ValueError fırlatılırsa 400 dönmelidir."""
    client.post(
        "/accounts/register",
        json={"email": "pref_err@example.com", "password": "Password123", "terms_accepted": True},
    )
    client.post(
        "/accounts/login",
        json={"email": "pref_err@example.com", "password": "Password123"},
    )

    def mock_update_fail(*args, **kwargs):
        raise ValueError("Simüle edilen hata")

    monkeypatch.setattr("app.accounts.routes.update_notification_preferences", mock_update_fail)
    res = client.post("/accounts/preferences", json={"notify_email": True})
    assert res.status_code == 400
    assert "Simüle edilen hata" in res.get_json()["error"]


@pytest.mark.parametrize("payload_type", ["json", "data"])
def test_registration_cannot_self_approve_organizer(client, app, payload_type):
    """TG-178: İstemcinin onay alanı kayıt sırasında yetki veremez."""
    credentials = {"email": "new-organizer@example.com", "password": "Password123"}
    response = client.post(
        "/accounts/register",
        **{payload_type: {**credentials, "role": "organizer", "organizer_approved": 1}},
    )
    assert response.status_code == 201
    user_id = response.get_json()["user"]["id"]
    with app.app_context():
        from app.accounts.services import is_approved_organizer

        db = get_db()
        row = db.execute("SELECT organizer_approved FROM users WHERE id = ?", (user_id,)).fetchone()
        assert row["organizer_approved"] == 0
        assert is_approved_organizer(user_id) is False
    assert client.post("/accounts/login", json=credentials).status_code == 200
    assert client.get("/events/create").status_code == 403
    response = client.post(
        "/accounts/profile/edit",
        json={"first_name": "Deniz", "last_name": "Kaya", "organizer_approved": 1},
    )
    assert response.status_code == 200
    with app.app_context():
        assert is_approved_organizer(user_id) is False
        get_db().execute("UPDATE users SET organizer_approved = 1 WHERE id = ?", (user_id,))
        get_db().commit()
        assert is_approved_organizer(user_id) is True
    assert client.get("/events/create").status_code == 200


def test_init_db_migrates_users_without_losing_related_data(app):
    """TG-178: init-db mevcut kullanıcıyı ve etkinliğini koruyarak sütunu ekler."""
    from app.core.db import init_db

    with app.app_context():
        db = get_db()
        db.execute("ALTER TABLE users DROP COLUMN organizer_approved")
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, is_student, student_number) "
            "VALUES (42, 'existing@example.com', 'original-hash', 'organizer', 1, '123')"
        )
        db.execute("INSERT INTO venues VALUES (1, 'Salon', 'Adres', 100)")
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, organizer_id) VALUES (1, 'Etkinlik', 'Eğitim', 1, "
            "'2027-01-01T10:00', '2027-01-01T12:00', 50, 42)"
        )
        db.commit()
        user_before = dict(db.execute("SELECT * FROM users").fetchone())
        event_before = dict(db.execute("SELECT * FROM events").fetchone())
        init_db()
        init_db()
        after = dict(db.execute("SELECT * FROM users").fetchone())
        assert after.pop("organizer_approved") == 0
        assert after == user_before
        assert dict(db.execute("SELECT * FROM events").fetchone()) == event_before
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        db.execute("UPDATE users SET organizer_approved = 1 WHERE id = 42")
        db.commit()
        init_db()
        assert db.execute("SELECT organizer_approved FROM users").fetchone()[0] == 1


@pytest.fixture
def organizer_approval_data(app):
    from app.accounts.services import hash_password

    with app.app_context():
        db = get_db()
        password_hash = hash_password("Password123")
        db.executemany(
            "INSERT INTO users (id, first_name, last_name, email, password_hash, role, "
            "organizer_approved) VALUES (?, 'Deniz', 'Kaya', ?, ?, ?, ?)",
            [
                (1, "admin@example.com", password_hash, "admin", 0),
                (2, "pending@example.com", password_hash, "organizer", 0),
                (3, "participant@example.com", password_hash, "participant", 0),
                (4, "approved@example.com", password_hash, "organizer", 1),
            ],
        )
        db.execute("INSERT INTO venues VALUES (1, 'Salon', 'Adres', 100)")
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, organizer_id) VALUES (1, 'Etkinlik', 'Eğitim', 1, "
            "'2027-01-01T10:00', '2027-01-01T12:00', 50, 2)"
        )
        db.commit()


@pytest.fixture
def organizer_admin_client(client, organizer_approval_data):
    response = client.post(
        "/accounts/login", json={"email": "admin@example.com", "password": "Password123"}
    )
    assert response.status_code == 200
    return client


def organizer_form_token(client):
    response = client.get("/accounts/admin/organizers")
    assert response.status_code == 200
    return re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))[1]


def test_admin_lists_pending_and_approved_organizers_separately(organizer_admin_client):
    response = organizer_admin_client.get("/accounts/admin/organizers")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "pending@example.com" in html
    assert "Deniz Kaya" in html
    pending = html.split('id="pending-organizers"', 1)[1].split("</section>", 1)[0]
    approved = html.split('id="approved-organizers"', 1)[1].split("</section>", 1)[0]
    assert "pending@example.com" in pending and "approved@example.com" not in pending
    assert "approved@example.com" in approved and "pending@example.com" not in approved
    assert 'action="/accounts/admin/organizers/4/revoke"' in approved
    assert "/revoke" not in pending
    assert "/approve" not in approved
    assert "participant@example.com" not in html
    assert "admin@example.com" not in html
    assert 'action="/accounts/admin/organizers/2/approve"' in html
    assert 'method="post"' in html
    home = organizer_admin_client.get("/accounts/", headers={"Accept": "text/html"})
    assert 'href="/accounts/admin/organizers"' in home.get_data(as_text=True)


def test_admin_lists_have_separate_empty_states(organizer_admin_client, app):
    for approval, message in [
        (0, "Onaylı organizatör bulunmuyor."),
        (1, "Onay bekleyen organizatör bulunmuyor."),
    ]:
        with app.app_context():
            db = get_db()
            db.execute("UPDATE users SET organizer_approved=? WHERE role='organizer'", (approval,))
            db.commit()
        html = organizer_admin_client.get("/accounts/admin/organizers").get_data(as_text=True)
        assert message in html


def test_approved_organizer_moves_between_admin_lists(organizer_admin_client):
    token = organizer_form_token(organizer_admin_client)
    response = organizer_admin_client.post(
        "/accounts/admin/organizers/2/approve", data={"csrf_token": token}, follow_redirects=True
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    pending = html.split('id="pending-organizers"', 1)[1].split("</section>", 1)[0]
    approved = html.split('id="approved-organizers"', 1)[1].split("</section>", 1)[0]
    assert "pending@example.com" not in pending
    assert "pending@example.com" in approved


@pytest.mark.parametrize(
    "role,user_id,status", [(None, None, 401), ("organizer", 2, 403), ("participant", 3, 403)]
)
@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/accounts/admin/organizers"),
        ("post", "/accounts/admin/organizers/2/approve"),
        ("post", "/accounts/admin/organizers/4/revoke"),
    ],
)
def test_approval_routes_require_admin(
    client, organizer_approval_data, role, user_id, status, method, path
):
    if role:
        with client.session_transaction() as session:
            session["user_id"] = user_id
            session["user_role"] = role
    response = getattr(client, method)(path)
    assert response.status_code == status


def test_admin_approval_preserves_other_user_and_event_data(organizer_admin_client, app):
    with app.app_context():
        users_before = [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")]
        events_before = [dict(row) for row in get_db().execute("SELECT * FROM events")]
    token = organizer_form_token(organizer_admin_client)
    for _ in range(2):
        response = organizer_admin_client.post(
            "/accounts/admin/organizers/2/approve", data={"csrf_token": token}
        )
        assert response.status_code == 303
        assert response.headers["Location"] == "/accounts/admin/organizers"
    with app.app_context():
        users_before[1]["organizer_approved"] = 1
        users_after = [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")]
        assert users_after == users_before
        assert [dict(row) for row in get_db().execute("SELECT * FROM events")] == events_before
        assert not get_db().execute("PRAGMA foreign_key_check").fetchall()
    html = organizer_admin_client.get("/accounts/admin/organizers").get_data(as_text=True)
    assert "Onay bekleyen organizatör bulunmuyor." in html


@pytest.mark.parametrize("token", [None, "wrong-token", "geçersiz"])
@pytest.mark.parametrize("action,user_id,approval", [("approve", 2, 0), ("revoke", 4, 1)])
def test_approval_rejects_bad_csrf(organizer_admin_client, app, token, action, user_id, approval):
    organizer_form_token(organizer_admin_client)
    response = organizer_admin_client.post(
        f"/accounts/admin/organizers/{user_id}/{action}",
        data={} if token is None else {"csrf_token": token},
    )
    assert response.status_code == 403
    with app.app_context():
        row = (
            get_db()
            .execute("SELECT organizer_approved FROM users WHERE id=?", (user_id,))
            .fetchone()
        )
        assert row[0] == approval


@pytest.mark.parametrize("action,user_id", [("approve", 2), ("revoke", 4)])
def test_approval_rejects_token_from_another_session(organizer_admin_client, app, action, user_id):
    token = organizer_form_token(organizer_admin_client)
    other = app.test_client()
    assert (
        other.post(
            "/accounts/login", json={"email": "admin@example.com", "password": "Password123"}
        ).status_code
        == 200
    )
    organizer_form_token(other)
    assert (
        other.post(
            f"/accounts/admin/organizers/{user_id}/{action}", data={"csrf_token": token}
        ).status_code
        == 403
    )


@pytest.mark.parametrize("action,user_id,approval", [("approve", 2, 0), ("revoke", 4, 1)])
def test_approval_get_cannot_change_status(organizer_admin_client, app, action, user_id, approval):
    response = organizer_admin_client.get(f"/accounts/admin/organizers/{user_id}/{action}")
    assert response.status_code == 405
    with app.app_context():
        row = (
            get_db()
            .execute("SELECT organizer_approved FROM users WHERE id=?", (user_id,))
            .fetchone()
        )
        assert row[0] == approval


@pytest.mark.parametrize("role", ["organizer", "participant", None])
@pytest.mark.parametrize("action,user_id,approval", [("approve", 2, 0), ("revoke", 4, 1)])
def test_stale_admin_session_is_denied(
    organizer_admin_client, app, role, action, user_id, approval
):
    token = organizer_form_token(organizer_admin_client)
    with app.app_context():
        db = get_db()
        if role is None:
            db.execute("DELETE FROM users WHERE id=1")
        else:
            db.execute("UPDATE users SET role=? WHERE id=1", (role,))
        db.commit()
    expected = 401 if role is None else 403
    assert (
        organizer_admin_client.post(
            f"/accounts/admin/organizers/{user_id}/{action}", data={"csrf_token": token}
        ).status_code
        == expected
    )
    assert organizer_admin_client.get("/accounts/admin/organizers").status_code == expected
    with app.app_context():
        row = (
            get_db()
            .execute("SELECT organizer_approved FROM users WHERE id=?", (user_id,))
            .fetchone()
        )
        assert row[0] == approval


@pytest.mark.parametrize("user_id", [1, 3, 999, 2**63])
@pytest.mark.parametrize("action", ["approve", "revoke"])
def test_approval_rejects_non_organizer_targets(organizer_admin_client, user_id, action):
    token = organizer_form_token(organizer_admin_client)
    assert (
        organizer_admin_client.post(
            f"/accounts/admin/organizers/{user_id}/{action}", data={"csrf_token": token}
        ).status_code
        == 404
    )


@pytest.mark.parametrize("payload_type", ["json", "data"])
def test_public_registration_cannot_create_admin(client, app, payload_type):
    payload = {"email": "attack@example.com", "password": "Password123", "role": "admin"}
    response = client.post(
        "/accounts/register",
        **{payload_type: payload},
    )
    assert response.status_code == 403
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_failed_approval_rolls_back_changes(organizer_admin_client, app, monkeypatch):
    import sqlite3

    def fail_after_update(user_id, admin_id):
        get_db().execute("UPDATE users SET organizer_approved=1 WHERE id=?", (user_id,))
        raise sqlite3.OperationalError("Simulated database failure")

    token = organizer_form_token(organizer_admin_client)
    monkeypatch.setattr("app.accounts.routes.approve_organizer", fail_after_update)
    response = organizer_admin_client.post(
        "/accounts/admin/organizers/2/approve", data={"csrf_token": token}
    )
    assert response.status_code == 503
    with app.app_context():
        row = get_db().execute("SELECT organizer_approved FROM users WHERE id=2").fetchone()
        assert row[0] == 0


@pytest.mark.parametrize("error,status", [("permission", 403), ("lookup", 404), ("database", 503)])
def test_failed_revoke_rolls_back_changes(organizer_admin_client, app, monkeypatch, error, status):
    import sqlite3

    error_class = {
        "permission": PermissionError,
        "lookup": LookupError,
        "database": sqlite3.OperationalError,
    }[error]

    def fail_after_update(user_id, admin_id):
        get_db().execute("UPDATE users SET organizer_approved=0 WHERE id=?", (user_id,))
        raise error_class("Simulated revocation failure")

    token = organizer_form_token(organizer_admin_client)
    monkeypatch.setattr("app.accounts.routes.revoke_organizer", fail_after_update)
    response = organizer_admin_client.post(
        "/accounts/admin/organizers/4/revoke", data={"csrf_token": token}
    )
    assert response.status_code == status
    with app.app_context():
        row = get_db().execute("SELECT organizer_approved FROM users WHERE id=4").fetchone()
        assert row[0] == 1


def test_revoke_already_pending_organizer_is_safe(organizer_admin_client, app):
    token = organizer_form_token(organizer_admin_client)
    with app.app_context():
        before = [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")]
    response = organizer_admin_client.post(
        "/accounts/admin/organizers/2/revoke", data={"csrf_token": token}, follow_redirects=True
    )
    assert response.status_code == 200
    assert len(response.history) == 1 and response.history[0].status_code == 303
    assert "Organizatör zaten onaysız." in response.get_data(as_text=True)
    with app.app_context():
        assert [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")] == before


def test_revoke_workflow_updates_open_session_and_preserves_events(organizer_admin_client, app):
    from app.accounts.services import is_approved_organizer

    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, status, organizer_id) VALUES (?, ?, 'Konser', 1, ?, ?, 50, ?, 4)",
            [
                (2, "Mevcut yayın", "2027-01-02T10:00", "2027-01-02T12:00", "published"),
                (3, "Bekleyen taslak", "2027-01-03T10:00", "2027-01-03T12:00", "draft"),
            ],
        )
        db.commit()
        users_before = [dict(row) for row in db.execute("SELECT * FROM users ORDER BY id")]
        events_before = [dict(row) for row in db.execute("SELECT * FROM events ORDER BY id")]
    organizer = app.test_client()
    assert (
        organizer.post(
            "/accounts/login", json={"email": "approved@example.com", "password": "Password123"}
        ).status_code
        == 200
    )
    for page in ("profile", "dashboard"):
        assert "<strong>Onaylandı</strong>" in organizer.get(f"/accounts/{page}").get_data(
            as_text=True
        )

    token = organizer_form_token(organizer_admin_client)
    for _ in range(2):
        response = organizer_admin_client.post(
            "/accounts/admin/organizers/4/revoke", data={"csrf_token": token}
        )
        assert response.status_code == 303
        assert response.headers["Location"] == "/accounts/admin/organizers"
    html = organizer_admin_client.get("/accounts/admin/organizers").get_data(as_text=True)
    pending = html.split('id="pending-organizers"', 1)[1].split("</section>", 1)[0]
    approved = html.split('id="approved-organizers"', 1)[1].split("</section>", 1)[0]
    assert "approved@example.com" in pending and "approved@example.com" not in approved
    assert 'action="/accounts/admin/organizers/4/approve"' in pending
    assert "/revoke" not in pending
    with app.app_context():
        db = get_db()
        users_before[3]["organizer_approved"] = 0
        assert [dict(row) for row in db.execute("SELECT * FROM users ORDER BY id")] == users_before
        events_after = [dict(row) for row in db.execute("SELECT * FROM events ORDER BY id")]
        assert events_after == events_before
        assert is_approved_organizer(4, db) is False
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    for page in ("profile", "dashboard"):
        response = organizer.get(f"/accounts/{page}")
        assert response.status_code == 200
        assert "<strong>Onay Bekliyor</strong>" in response.get_data(as_text=True)

    form = {
        "title": "Yeni taslak",
        "category": "Konser",
        "venue_id": "1",
        "start_time": "2027-01-04T10:00",
        "end_time": "2027-01-04T12:00",
        "capacity": "50",
        "price": "0",
    }
    assert organizer.get("/events/create").status_code == 403
    assert organizer.post("/events/create", data=form).status_code == 403
    permission_message = (
        "Etkinliği yayınlamak için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
    )
    denied = organizer.post("/events/3/publish", headers={"Accept": "application/json"})
    assert denied.status_code == 403
    assert denied.get_json()["error"] == permission_message
    denied = organizer.post("/events/3/publish", headers={"Accept": "text/html"})
    assert denied.status_code == 302
    assert denied.headers["Location"] == "/events/"
    landing = organizer.get(denied.headers["Location"])
    assert landing.status_code == 200
    assert f'role="alert">{permission_message}</p>' in landing.get_data(as_text=True)
    assert app.test_client().get("/events/2").status_code == 200
    with app.app_context():
        assert [
            dict(row) for row in get_db().execute("SELECT * FROM events ORDER BY id")
        ] == events_before

    restored = organizer_admin_client.post(
        "/accounts/admin/organizers/4/approve", data={"csrf_token": token}
    )
    assert restored.status_code == 303
    for page in ("profile", "dashboard"):
        assert "<strong>Onaylandı</strong>" in organizer.get(f"/accounts/{page}").get_data(
            as_text=True
        )
    assert organizer.get("/events/create").status_code == 200
    assert organizer.post("/events/create", data=form).status_code == 302
    assert (
        organizer.post("/events/3/publish", headers={"Accept": "application/json"}).status_code
        == 200
    )
    with app.app_context():
        db = get_db()
        assert is_approved_organizer(4, db) is True
        users_before[3]["organizer_approved"] = 1
        assert [dict(row) for row in db.execute("SELECT * FROM users ORDER BY id")] == users_before
        assert dict(db.execute("SELECT * FROM events WHERE id=2").fetchone()) == events_before[1]
        assert db.execute("SELECT status FROM events WHERE id=3").fetchone()[0] == "published"
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == len(events_before) + 1


@pytest.mark.parametrize("page", ["profile", "dashboard"])
@pytest.mark.parametrize(
    "role,approval",
    [
        ("organizer", 0),
        ("organizer", 1),
        ("participant", 0),
        ("participant", 1),
        ("admin", 0),
        ("admin", 1),
    ],
)
def test_organizer_status_uses_current_database_user(client, app, page, role, approval):
    """TG-180: İki ekran da göstergeyi güncel kayıtlı role ve onaya göre gösterir."""
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, first_name, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'Deniz', 'deniz@example.com', 'hash', ?, ?)",
            (role, approval),
        )
        db.commit()
    with client.session_transaction() as session:
        session["user_id"] = 1
        # Oturumdaki kasıtlı eski rol ve onay değerleri gösterimi belirlememeli.
        session["user_role"] = "participant" if role == "organizer" else "organizer"
        session["organizer_approved"] = not bool(approval)
    response = client.get(f"/accounts/{page}", headers={"Accept": "text/html"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert ("Organizatör onayı" in html) == (role == "organizer")
    assert ("<strong>Onay Bekliyor</strong>" in html) == (role == "organizer" and approval == 0)
    assert ("<strong>Onaylandı</strong>" in html) == (role == "organizer" and approval == 1)


@pytest.mark.parametrize("page", ["profile", "dashboard"])
def test_organizer_status_refreshes_without_login(client, app, page):
    with app.app_context():
        user = register_user("pending@example.com", "Password123", role="organizer")
    assert (
        client.post(
            "/accounts/login", json={"email": "pending@example.com", "password": "Password123"}
        ).status_code
        == 200
    )
    assert "Onay Bekliyor" in client.get(f"/accounts/{page}").get_data(as_text=True)
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET organizer_approved=1 WHERE id=?", (user["id"],))
        db.commit()
    html = client.get(f"/accounts/{page}").get_data(as_text=True)
    assert "<strong>Onaylandı</strong>" in html
    assert "Onay Bekliyor" not in html


@pytest.mark.parametrize("page", ["profile", "dashboard"])
def test_organizer_status_pages_require_login(client, page):
    response = client.get(f"/accounts/{page}", headers={"Accept": "text/html"})
    assert response.status_code == 401
    assert response.get_json() == {"error": "Oturum açılmamış."}


def test_approval_field_json_compatibility(client):
    credentials = {"email": "json-approval@example.com", "password": "Password123"}
    registered = client.post("/accounts/register", json={**credentials, "role": "organizer"})
    assert registered.status_code == 201
    assert "organizer_approved" not in registered.get_json()["user"]
    logged_in = client.post("/accounts/login", json=credentials)
    assert logged_in.status_code == 200
    assert "organizer_approved" not in logged_in.get_json()["user"]
    assert "organizer_approved" not in client.get("/accounts/me").get_json()["user"]
    for page in ("profile", "dashboard", "settings"):
        response = client.get(f"/accounts/{page}", headers={"Accept": "application/json"})
        assert response.status_code == 200
        user = response.get_json()["user"]
        assert user["email"] == credentials["email"]
        assert "organizer_approved" not in user
        assert "password_hash" not in user
    edited = client.post(
        "/accounts/profile/edit", json={"first_name": "Deniz", "last_name": "Kaya"}
    )
    assert edited.status_code == 200
    assert "organizer_approved" not in edited.get_json()["user"]


def test_profile_update_cannot_modify_any_organizer_approval(client, app):
    """TG-180: İstemcinin hedef kimliği ve onay alanı güncelleme yetkisi veremez."""
    credentials = {"email": "owner@example.com", "password": "Password123"}
    owner = client.post("/accounts/register", json={**credentials, "role": "organizer"})
    assert owner.status_code == 201
    owner_id = owner.get_json()["user"]["id"]
    with app.app_context():
        other = register_user("other@example.com", "Password123", role="organizer")
    assert client.post("/accounts/login", json=credentials).status_code == 200
    response = client.post(
        "/accounts/profile/edit",
        json={
            "first_name": "Deniz",
            "last_name": "Kaya",
            "organizer_approved": 1,
            "user_id": other["id"],
            "id": other["id"],
            "role": "admin",
        },
    )
    assert response.status_code == 200
    with app.app_context():
        rows = (
            get_db()
            .execute("SELECT id, first_name, role, organizer_approved FROM users ORDER BY id")
            .fetchall()
        )
        assert [row["id"] for row in rows] == [owner_id, other["id"]]
        assert [row["organizer_approved"] for row in rows] == [0, 0]
        assert [row["role"] for row in rows] == ["organizer", "organizer"]
        assert rows[0]["first_name"] == "Deniz"
        assert rows[1]["first_name"] == ""


def test_admin_approval_refreshes_existing_organizer_session(organizer_admin_client, app):
    """TG-180: Gerçek admin POST'u açık organizatör oturumunun iki ekranına yansır."""
    organizer = app.test_client()
    assert (
        organizer.post(
            "/accounts/login", json={"email": "pending@example.com", "password": "Password123"}
        ).status_code
        == 200
    )
    pages = ("/accounts/profile", "/accounts/dashboard")
    for page in pages:
        assert "<strong>Onay Bekliyor</strong>" in organizer.get(page).get_data(as_text=True)
    token = organizer_form_token(organizer_admin_client)
    response = organizer_admin_client.post(
        "/accounts/admin/organizers/2/approve", data={"csrf_token": token}
    )
    assert response.status_code == 303
    for page in pages:
        html = organizer.get(page).get_data(as_text=True)
        assert "<strong>Onaylandı</strong>" in html
        assert "Onay Bekliyor" not in html
        data = organizer.get(page, headers={"Accept": "application/json"}).get_json()
        assert "organizer_approved" not in data["user"]
    with organizer.session_transaction() as session:
        assert session["user_id"] == 2
