"""BR-1.1 / TG-216: Yönetici oluşturma CLI temel davranış testleri."""

from app import create_app
from app.accounts.services import register_user, verify_password
from app.core.db import get_db


def test_create_admin_uses_scrypt_hides_password_and_preserves_users(app):
    with app.app_context():
        register_user("existing@example.com", "Existing123")
        before = dict(get_db().execute("SELECT * FROM users").fetchone())

    password = "Terminal123"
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
