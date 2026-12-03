"""BR-1.1 / TG-216, TG-217: Yönetici CLI davranışı ve girdi doğrulamaları."""

import pytest

from app import create_app
from app.accounts.services import register_user, verify_password
from app.core.db import get_db


@pytest.mark.parametrize(
    "password",
    ["A1234567", "A1234567890123456789", "Terminal123"],
    ids=["8-characters", "20-characters", "typical-password"],
)
def test_create_admin_uses_scrypt_hides_password_and_preserves_users(app, password):
    with app.app_context():
        register_user("existing@example.com", "Existing123")
        before = dict(get_db().execute("SELECT * FROM users").fetchone())

    result = app.test_cli_runner().invoke(
        args=["create-admin", "--email", "cli-admin@example.com"],
        input=f"{password}\n{password}\n",
    )
    assert result.exit_code == 0, result.output
    assert "cli-admin@example.com" in result.output
    assert password not in result.output
    assert "Parolayı tekrar girin" in result.output
    with app.app_context():
        db = get_db()
        existing = dict(db.execute("SELECT * FROM users WHERE id=?", (before["id"],)).fetchone())
        assert existing == before
        admin = db.execute("SELECT * FROM users WHERE email='cli-admin@example.com'").fetchone()
        assert admin["role"] == "admin"
        assert admin["password_hash"].startswith("scrypt:")
        assert verify_password(password, admin["password_hash"])
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2


def test_create_admin_accepts_interactive_email_and_password(app):
    result = app.test_cli_runner().invoke(
        args=["create-admin"],
        input="interactive@example.com\nTerminal123\nTerminal123\n",
    )
    assert result.exit_code == 0, result.output
    assert "E-posta" in result.output
    assert "Terminal123" not in result.output
    with app.app_context():
        row = get_db().execute("SELECT email, role FROM users").fetchone()
        assert tuple(row) == ("interactive@example.com", "admin")


def test_create_admin_aborted_prompt_does_not_create_user(app):
    result = app.test_cli_runner().invoke(
        args=["create-admin", "--email", "aborted@example.com"], input=""
    )
    assert result.exit_code != 0
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_cli_is_registered_per_app_without_creating_accounts(app):
    second_app = create_app({"TESTING": True, "DATABASE": app.config["DATABASE"]})
    for application in (app, second_app):
        result = application.test_cli_runner().invoke(args=["create-admin", "--help"])
        assert result.exit_code == 0
        with application.app_context():
            assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


@pytest.mark.parametrize(
    "email,password,message",
    [
        ("admin@example.com", "Admin12", "Şifre 8 ile 20 karakter arasında olmalıdır."),
        ("admin@example.com", "A" + "1" * 20, "Şifre 8 ile 20 karakter arasında olmalıdır."),
        ("admin@example.com", "12345678", "Şifre en az bir harf ve en az bir rakam içermelidir."),
        ("admin@example.com", "Password", "Şifre en az bir harf ve en az bir rakam içermelidir."),
        ("not-email", "Terminal123", "Geçersiz e-posta formatı."),
        ("missing@domain", "Terminal123", "Geçersiz e-posta formatı."),
        ("@example.com", "Terminal123", "Geçersiz e-posta formatı."),
        ("user@domain..com", "Terminal123", "Geçersiz e-posta formatı."),
    ],
    ids=[
        "7-characters",
        "21-characters",
        "no-letter",
        "no-digit",
        "missing-at",
        "missing-domain-extension",
        "missing-local-part",
        "consecutive-dots",
    ],
)
def test_create_admin_rejects_invalid_input_without_inserting_user(app, email, password, message):
    result = app.test_cli_runner().invoke(
        args=["create-admin", "--email", email], input=f"{password}\n{password}\n"
    )
    assert result.exit_code == 1
    assert message in result.output
    assert "Yönetici hesabı oluşturuldu" not in result.output
    assert password not in result.output
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


@pytest.mark.parametrize("role", ["admin", "participant", "organizer"])
@pytest.mark.parametrize(
    "duplicate_email",
    [
        "existing@example.com",
        "EXISTING@EXAMPLE.COM",
        "  Existing@Example.com  ",
    ],
    ids=["exact-match", "case-variant", "case-and-surrounding-spaces"],
)
def test_create_admin_rejects_existing_email_without_modifying_account(app, role, duplicate_email):
    runner = app.test_cli_runner()
    if role == "admin":
        initial = runner.invoke(
            args=["create-admin", "--email", "existing@example.com"],
            input="Existing123\nExisting123\n",
        )
        assert initial.exit_code == 0, initial.output
    else:
        with app.app_context():
            register_user("existing@example.com", "Existing123", role=role)
    with app.app_context():
        before = [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")]

    result = runner.invoke(
        args=["create-admin", "--email", duplicate_email], input="Different123\nDifferent123\n"
    )
    assert result.exit_code == 1
    assert "Bu e-posta adresi zaten kayıtlı." in result.output
    assert "Yönetici hesabı oluşturuldu" not in result.output
    assert "Different123" not in result.output
    with app.app_context():
        after = [dict(row) for row in get_db().execute("SELECT * FROM users ORDER BY id")]
        assert after == before
