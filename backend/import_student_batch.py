import argparse
import csv
import re
import secrets
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.catalog import Career, Competency
from app.models.enums import AcademicStatus, CompetencyCategory, UserRole, ValidationStatus
from app.models.identity import Role, User
from app.models.optimization import AuditLog
from app.models.participation import Student, StudentCompetency, StudentEvidence
from app.security.passwords import hash_password

EXPECTED_COUNTS = {"cuentas": 50, "perfiles": 50, "competencias": 200}
SCORE_BY_LEVEL = {
    "basico": Decimal("60"),
    "intermedio": Decimal("80"),
}
VALIDATION_STATUS_BY_LABEL = {
    "aprobada": ValidationStatus.VERIFIED,
    "pendiente": ValidationStatus.PENDING,
    "observada": ValidationStatus.REJECTED,
}
ACADEMIC_STATUSES = {"regular", "egresado", "observado"}
MODALITY_BY_LABEL = {
    "presencial": "onsite",
    "hibrida": "hybrid",
    "remota": "remote",
}
REQUIRED_COLUMNS = {
    "cuentas": {"codigo", "correo_acceso", "nombre_visible", "usuario"},
    "perfiles": {
        "codigo",
        "nombres",
        "apellidos",
        "carrera",
        "semestre",
        "creditos_validados",
        "promedio_validado",
        "estado_academico",
        "resumen",
        "horas_disponibles",
        "modalidad",
    },
    "competencias": {
        "codigo_estudiante",
        "competencia",
        "nivel",
        "tipo_evidencia",
        "descripcion",
        "enlace",
        "estado_revision",
    },
}
EMAIL_ADAPTER = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class ImportBatch:
    accounts: list[dict[str, object]]
    profiles: list[dict[str, object]]
    competencies: list[dict[str, object]]
    regular_codes: set[str]


def normalize_text(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def average_to_system_score(value: object) -> Decimal:
    try:
        average = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("El promedio debe ser numérico.") from exc
    if average < 0 or average > 20:
        raise ValueError("El promedio debe estar en la escala de 0 a 20.")
    return average * Decimal("5")


def competency_score(level: object) -> Decimal:
    normalized = normalize_text(level)
    if normalized not in SCORE_BY_LEVEL:
        raise ValueError(f"Nivel de competencia no reconocido: {level!s}.")
    return SCORE_BY_LEVEL[normalized]


def _read_sheet(workbook, name: str) -> list[dict[str, object]]:
    if name not in workbook.sheetnames:
        raise ValueError(f"Falta la hoja requerida: {name}.")
    rows = workbook[name].iter_rows(values_only=True)
    try:
        raw_headers = next(rows)
    except StopIteration as exc:
        raise ValueError(f"La hoja {name} está vacía.") from exc
    headers = [str(value or "").strip() for value in raw_headers]
    if len(headers) != len(set(headers)):
        raise ValueError(f"La hoja {name} tiene encabezados duplicados.")
    missing = REQUIRED_COLUMNS[name] - set(headers)
    if missing:
        raise ValueError(f"Faltan columnas en {name}: {', '.join(sorted(missing))}.")

    records = []
    for row_number, values in enumerate(rows, start=2):
        record = {
            header: values[index] if index < len(values) else None
            for index, header in enumerate(headers)
            if header
        }
        if not any(value is not None and str(value).strip() for value in record.values()):
            continue
        record["_row_number"] = row_number
        records.append(record)
    return records


def _required_text(record: dict[str, object], field: str, sheet: str) -> str:
    value = str(record.get(field) or "").strip()
    if not value:
        raise ValueError(
            f"Falta {field} en la hoja {sheet}, fila {record.get('_row_number')}."
        )
    return value


def _integer(value: object, field: str, row_number: object) -> int:
    try:
        numeric = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} debe ser entero (fila {row_number}).") from exc
    if not numeric.is_finite() or numeric != numeric.to_integral_value():
        raise ValueError(f"{field} debe ser entero (fila {row_number}).")
    result = int(numeric)
    if result < 0:
        raise ValueError(f"{field} no puede ser negativo (fila {row_number}).")
    return result


def _availability(value: object, row_number: object) -> Decimal:
    match = re.search(r"\d+(?:[.,]\d+)?", str(value or ""))
    if match is None:
        raise ValueError(f"Horas disponibles inválidas (fila {row_number}).")
    hours = Decimal(match.group().replace(",", "."))
    if hours < 0 or hours > 168:
        raise ValueError(f"Horas disponibles fuera de rango (fila {row_number}).")
    return hours


def read_import_batch(path: Path) -> ImportBatch:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        accounts = _read_sheet(workbook, "cuentas")
        profiles = _read_sheet(workbook, "perfiles")
        competencies = _read_sheet(workbook, "competencias")
    finally:
        workbook.close()

    for name, records in (
        ("cuentas", accounts),
        ("perfiles", profiles),
        ("competencias", competencies),
    ):
        if len(records) != EXPECTED_COUNTS[name]:
            raise ValueError(
                f"Se esperaban {EXPECTED_COUNTS[name]} filas en {name}; "
                f"se encontraron {len(records)}."
            )

    account_codes = [_required_text(row, "codigo", "cuentas") for row in accounts]
    profile_codes = [_required_text(row, "codigo", "perfiles") for row in profiles]
    if len(account_codes) != len(set(account_codes)) or len(profile_codes) != len(set(profile_codes)):
        raise ValueError("Hay códigos de estudiante duplicados.")
    if set(account_codes) != set(profile_codes):
        raise ValueError("Los códigos de cuentas y perfiles no coinciden.")

    for account in accounts:
        email = _required_text(account, "correo_acceso", "cuentas")
        try:
            account["correo_acceso"] = str(EMAIL_ADAPTER.validate_python(email)).lower()
        except ValueError as exc:
            raise ValueError(
                f"Correo inválido en la hoja cuentas, fila {account['_row_number']}."
            ) from exc
        username = _required_text(account, "usuario", "cuentas").lower()
        if re.fullmatch(r"[a-z0-9._-]{3,64}", username) is None:
            raise ValueError(
                f"Usuario inválido en la hoja cuentas, fila {account['_row_number']}."
            )
        account["usuario"] = username
        display_name = _required_text(account, "nombre_visible", "cuentas")
        if len(email) > 254 or len(display_name) > 160:
            raise ValueError(
                f"Correo o nombre visible demasiado largo en la fila {account['_row_number']}."
            )

    emails = [str(row["correo_acceso"]) for row in accounts]
    usernames = [str(row["usuario"]) for row in accounts]
    if len(emails) != len(set(emails)) or len(usernames) != len(set(usernames)):
        raise ValueError("Hay correos o nombres de usuario duplicados.")

    profile_by_code = {str(row["codigo"]).strip(): row for row in profiles}
    regular_codes = set()
    for profile in profiles:
        code = str(profile["codigo"]).strip()
        if len(code) > 48:
            raise ValueError(f"Código demasiado largo en la fila {profile['_row_number']}.")
        status = normalize_text(_required_text(profile, "estado_academico", "perfiles"))
        if status not in ACADEMIC_STATUSES:
            raise ValueError(
                f"Estado académico no reconocido en la fila {profile['_row_number']}."
            )
        if status == "regular":
            regular_codes.add(code)
        first_name = _required_text(profile, "nombres", "perfiles")
        last_name = _required_text(profile, "apellidos", "perfiles")
        career = _required_text(profile, "carrera", "perfiles")
        if len(first_name) > 100 or len(last_name) > 120 or len(career) > 160:
            raise ValueError(f"Datos de perfil demasiado largos en la fila {profile['_row_number']}.")
        semester = _integer(profile.get("semestre"), "Semestre", profile["_row_number"])
        if semester < 1:
            raise ValueError(f"Semestre inválido en la fila {profile['_row_number']}.")
        _integer(profile.get("creditos_validados"), "Créditos", profile["_row_number"])
        average_to_system_score(profile.get("promedio_validado"))
        _availability(profile.get("horas_disponibles"), profile["_row_number"])
        modality = normalize_text(_required_text(profile, "modalidad", "perfiles"))
        if modality not in MODALITY_BY_LABEL:
            raise ValueError(f"Modalidad no reconocida en la fila {profile['_row_number']}.")
        summary = str(profile.get("resumen") or "").strip()
        if len(summary) > 4000:
            raise ValueError(f"Resumen demasiado largo en la fila {profile['_row_number']}.")

    if len(regular_codes) != 29:
        raise ValueError(f"Se esperaban 29 perfiles Regular; se encontraron {len(regular_codes)}.")

    competency_keys = set()
    for competency in competencies:
        student_code = _required_text(competency, "codigo_estudiante", "competencias")
        if student_code not in profile_by_code:
            raise ValueError(
                f"Código de estudiante sin perfil en la fila {competency['_row_number']}."
            )
        name = _required_text(competency, "competencia", "competencias")
        if len(name) > 120:
            raise ValueError(
                f"Nombre de competencia demasiado largo en la fila {competency['_row_number']}."
            )
        level = _required_text(competency, "nivel", "competencias")
        competency_score(level)
        status = normalize_text(
            _required_text(competency, "estado_revision", "competencias")
        )
        if status not in VALIDATION_STATUS_BY_LABEL:
            raise ValueError(
                f"Estado de revisión no reconocido en la fila {competency['_row_number']}."
            )
        _required_text(competency, "tipo_evidencia", "competencias")
        evidence_type = _required_text(competency, "tipo_evidencia", "competencias")
        if len(evidence_type) > 64:
            raise ValueError(
                f"Tipo de evidencia demasiado largo en la fila {competency['_row_number']}."
            )
        description = _required_text(competency, "descripcion", "competencias")
        if len(f"{description} Nivel registrado: {level}.") > 4000:
            raise ValueError(
                f"Descripción de evidencia demasiado larga en la fila {competency['_row_number']}."
            )
        uri = str(competency.get("enlace") or "").strip()
        if len(uri) > 1024:
            raise ValueError(
                f"Enlace de evidencia demasiado largo en la fila {competency['_row_number']}."
            )
        key = (student_code, normalize_text(name))
        if key in competency_keys:
            raise ValueError("Hay competencias duplicadas para un mismo estudiante.")
        competency_keys.add(key)

    return ImportBatch(
        accounts=accounts,
        profiles=profiles,
        competencies=competencies,
        regular_codes=regular_codes,
    )


def _competency_code(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normalize_text(name)).strip("-")
    return f"COMP-{slug[:43]}"


def _write_credentials(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    with temporary.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["correo", "usuario", "contrasena_inicial"])
        writer.writerows(rows)
    return temporary


def import_batch(batch: ImportBatch, source_name: str, credentials_path: Path) -> dict[str, int]:
    project_root = Path(__file__).resolve().parents[1]
    resolved_credentials_path = credentials_path.resolve()
    try:
        resolved_credentials_path.relative_to(project_root)
    except ValueError:
        pass
    else:
        raise ValueError("Guarde el archivo de credenciales fuera del repositorio.")

    if credentials_path.exists():
        raise FileExistsError("El archivo de credenciales ya existe; elija otra ruta.")

    account_by_code = {str(row["codigo"]).strip(): row for row in batch.accounts}
    profile_by_code = {str(row["codigo"]).strip(): row for row in batch.profiles}
    accounts = [account_by_code[code] for code in sorted(batch.regular_codes)]

    with SessionLocal() as db:
        temporary_credentials = None
        committed = False
        try:
            role = db.scalar(select(Role).where(Role.name == UserRole.STUDENT))
            if role is None:
                raise RuntimeError("Falta el rol estudiante; aplique las migraciones.")

            careers = {
                normalize_text(career.name): career
                for career in db.scalars(select(Career).where(Career.is_active.is_(True)))
            }
            missing_careers = {
                normalize_text(str(profile_by_code[code]["carrera"]))
                for code in batch.regular_codes
            } - set(careers)
            if missing_careers:
                raise RuntimeError(
                    "Hay carreras activas sin coincidencia en el catálogo: "
                    + ", ".join(sorted(missing_careers))
                )

            emails = [str(row["correo_acceso"]) for row in accounts]
            usernames = [str(row["usuario"]) for row in accounts]
            codes = list(batch.regular_codes)
            conflicts = {
                "correos": db.scalar(select(User.id).where(User.email.in_(emails)).limit(1)),
                "usuarios": db.scalar(select(User.id).where(User.username.in_(usernames)).limit(1)),
                "códigos": db.scalar(select(Student.id).where(Student.code.in_(codes)).limit(1)),
            }
            existing = [field for field, value in conflicts.items() if value is not None]
            if existing:
                raise RuntimeError(
                    "Ya existen registros para estos " + ", ".join(existing) + "; no se importó nada."
                )

            competency_names = {
                normalize_text(str(row["competencia"])): str(row["competencia"]).strip()
                for row in batch.competencies
                if str(row["codigo_estudiante"]).strip() in batch.regular_codes
            }
            catalog = {
                normalize_text(item.name): item
                for item in db.scalars(select(Competency))
            }
            competencies_by_name = {}
            for normalized_name, name in competency_names.items():
                competency = catalog.get(normalized_name)
                if competency is None:
                    code = _competency_code(name)
                    code_conflict = db.scalar(
                        select(Competency.id).where(Competency.code == code).limit(1)
                    )
                    if code_conflict is not None:
                        raise RuntimeError(
                            f"El código generado para la competencia {name!r} ya está ocupado."
                        )
                    category = (
                        CompetencyCategory.PROFESSIONAL
                        if normalized_name == "comunicacion y trabajo en equipo"
                        else CompetencyCategory.TECHNICAL
                    )
                    competency = Competency(
                        code=code,
                        name=name,
                        category=category,
                        description="Competencia del catálogo académico.",
                    )
                    db.add(competency)
                elif not competency.is_active:
                    raise RuntimeError(
                        f"La competencia {name!r} existe, pero está inactiva."
                    )
                competencies_by_name[normalized_name] = competency
            db.flush()

            password_rows = []
            users_by_code = {}
            for account in accounts:
                password = secrets.token_urlsafe(18)
                email = str(account["correo_acceso"])
                username = str(account["usuario"])
                user = User(
                    username=username,
                    email=email,
                    password_hash=hash_password(password),
                    display_name=str(account["nombre_visible"]).strip(),
                    roles=[role],
                )
                db.add(user)
                db.flush()
                code = str(account["codigo"]).strip()
                users_by_code[code] = user
                password_rows.append((email, username, password))
                db.add(
                    AuditLog(
                        action="user.imported",
                        entity_type="user",
                        entity_id=str(user.id),
                        details={"source": source_name},
                    )
                )

            students_by_code = {}
            for code in batch.regular_codes:
                profile = profile_by_code[code]
                account = account_by_code[code]
                email = str(account["correo_acceso"])
                modality = MODALITY_BY_LABEL[
                    normalize_text(str(profile["modalidad"]))
                ]
                student = Student(
                    user_id=users_by_code[code].id,
                    career_id=careers[normalize_text(str(profile["carrera"]))].id,
                    code=code,
                    first_name=str(profile["nombres"]).strip(),
                    last_name=str(profile["apellidos"]).strip(),
                    email=email,
                    professional_summary=str(profile.get("resumen") or "").strip() or None,
                    semester=int(profile["semestre"]),
                    academic_status=AcademicStatus.ACTIVE,
                    weighted_average=average_to_system_score(profile["promedio_validado"]),
                    credits_approved=int(profile["creditos_validados"]),
                    is_eligible=True,
                    availability_hours_per_week=_availability(
                        profile["horas_disponibles"], profile["_row_number"]
                    ),
                    preferred_modality=modality,
                )
                db.add(student)
                db.flush()
                students_by_code[code] = student
                db.add(
                    AuditLog(
                        action="student.imported",
                        entity_type="student",
                        entity_id=str(student.id),
                        details={"source": source_name},
                    )
                )

            imported_competencies = 0
            for row in batch.competencies:
                code = str(row["codigo_estudiante"]).strip()
                if code not in batch.regular_codes:
                    continue
                name = normalize_text(str(row["competencia"]))
                level = str(row["nivel"]).strip()
                validation_status = VALIDATION_STATUS_BY_LABEL[
                    normalize_text(str(row["estado_revision"]))
                ]
                description = (
                    f"{str(row['descripcion']).strip()} Nivel registrado: {level}."
                )
                assessment = StudentCompetency(
                    student_id=students_by_code[code].id,
                    competency_id=competencies_by_name[name].id,
                    score=competency_score(level),
                    source="Equivalencia operativa por nivel",
                    validation_status=validation_status,
                )
                db.add(assessment)
                db.flush()
                db.add(
                    StudentEvidence(
                        student_competency_id=assessment.id,
                        evidence_type=str(row["tipo_evidencia"]).strip(),
                        description=description,
                        uri=str(row.get("enlace") or "").strip() or None,
                        validation_status=validation_status,
                    )
                )
                db.add(
                    AuditLog(
                        action="student_competency.imported",
                        entity_type="student_competency",
                        entity_id=str(assessment.id),
                        details={"source": source_name},
                    )
                )
                imported_competencies += 1

            if credentials_path.exists():
                raise FileExistsError(
                    "El archivo de credenciales apareció durante la importación; no se guardó."
                )
            temporary_credentials = _write_credentials(credentials_path, password_rows)
            db.commit()
            committed = True
            try:
                temporary_credentials.replace(credentials_path)
            except OSError as exc:
                raise RuntimeError(
                    "La importación se guardó, pero no se pudo mover el archivo de credenciales. "
                    f"Las credenciales temporales están en {temporary_credentials}."
                ) from exc
            return {
                "accounts": len(password_rows),
                "students": len(students_by_code),
                "competencies": imported_competencies,
            }
        except Exception:
            if not committed:
                db.rollback()
                if temporary_credentials is not None and temporary_credentials.exists():
                    temporary_credentials.unlink()
            raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Importa cuentas, perfiles y competencias desde el registro Excel."
    )
    parser.add_argument("--file", required=True, type=Path, help="Ruta del archivo Excel.")
    parser.add_argument(
        "--credentials-out",
        type=Path,
        help="Ruta fuera del repositorio para guardar contraseñas iniciales.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida el Excel sin conectarse a la base ni crear cuentas.",
    )
    args = parser.parse_args()

    batch = read_import_batch(args.file)
    competency_count = sum(
        1
        for row in batch.competencies
        if str(row["codigo_estudiante"]).strip() in batch.regular_codes
    )
    if args.dry_run:
        print(
            f"Excel válido: {len(batch.accounts)} cuentas, "
            f"{len(batch.profiles)} perfiles y {len(batch.competencies)} competencias; "
            f"se importarían {len(batch.regular_codes)} perfiles Regular y "
            f"{competency_count} competencias. No se modificó la base."
        )
        return
    if args.credentials_out is None:
        parser.error("--credentials-out es obligatorio al importar.")

    result = import_batch(batch, args.file.name, args.credentials_out)
    print(
        f"Importación completada: {result['accounts']} cuentas, "
        f"{result['students']} perfiles y {result['competencies']} competencias."
    )
    print(f"Guarda el archivo de credenciales en un lugar seguro: {args.credentials_out}")


if __name__ == "__main__":
    main()
