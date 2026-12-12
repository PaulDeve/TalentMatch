import argparse
from getpass import getpass

from fastapi import HTTPException
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.enums import UserRole
from app.models.identity import Role, User
from app.schemas.auth import UserCreateRequest
from app.services.users import create_user


def create_initial_admin() -> None:
    email = input("Correo del administrador: ").strip()
    display_name = input("Nombre visible: ").strip()
    password = getpass("Contraseña (mínimo 12 caracteres): ")
    confirmation = getpass("Confirme la contraseña: ")
    if password != confirmation:
        raise SystemExit("Las contraseñas no coinciden.")

    try:
        payload = UserCreateRequest(
            email=email,
            password=password,
            display_name=display_name,
            roles=[UserRole.ADMIN],
        )
    except ValueError as exc:
        raise SystemExit(f"Datos inválidos: {exc}") from exc

    with SessionLocal() as db:
        admin_role = db.scalar(
            select(Role.id).where(Role.name == UserRole.ADMIN).with_for_update()
        )
        if admin_role is None:
            raise SystemExit("El catálogo de roles no existe. Ejecute primero: python -m alembic upgrade head")
        existing_admin = db.scalar(
            select(User.id).join(User.roles).where(Role.name == UserRole.ADMIN).limit(1)
        )
        if existing_admin is not None:
            raise SystemExit("Ya existe un administrador. Use la gestión autenticada de usuarios.")
        try:
            user = create_user(db, payload, actor=None)
        except HTTPException as exc:
            raise SystemExit(f"No se pudo crear el administrador: {exc.detail}") from exc

    print(f"Administrador creado: {user.email} (id={user.id}).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Comandos de administración de Matching Universitario.")
    parser.add_argument("command", choices=["create-admin"])
    args = parser.parse_args()
    if args.command == "create-admin":
        create_initial_admin()


if __name__ == "__main__":
    main()
