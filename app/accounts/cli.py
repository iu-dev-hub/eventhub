"""BR-1.1 / TG-216: Terminal üzerinden güvenli yönetici hesabı oluşturma."""

import click
from flask.cli import with_appcontext

from app.accounts.services import register_user


@click.command("create-admin")
@click.option("--email", prompt="E-posta", help="Yeni yöneticinin e-posta adresi.")
@with_appcontext
def create_admin_command(email):
    """E-posta ve gizli parola girdisiyle yönetici hesabı oluşturur."""
    password = click.prompt(
        "Parola", hide_input=True, confirmation_prompt="Parolayı tekrar girin"
    )
    try:
        user = register_user(email, password, role="admin")
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Yönetici hesabı oluşturuldu. E-posta: {user['email']}")
