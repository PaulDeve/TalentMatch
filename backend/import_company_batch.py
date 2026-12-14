import argparse
import csv
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.calls import Call
from app.models.catalog import Career, Competency
from app.models.enums import (
    AcademicStatus,
    CallStatus,
    CompetencyCategory,
    UserRole,
    ValidationStatus,
    VacancyStatus,
)
from app.models.identity import Role, User
from app.models.optimization import AuditLog
from app.models.participation import (
    Company,
    CompanyUser,
    Student,
    Vacancy,
    VacancyCompetency,
    VacancyRequirement,
)
from app.security.passwords import hash_password
from import_student_batch import normalize_text, read_import_batch

EXPECTED_COUNTS = {
    "empresas": 10,
    "cuentas_empresas": 10,
    "vacantes": 10,
    "vacantes_carreras": 46,
    "requisitos": 40,
    "competencias_vacantes": 50,
    "convocatorias": 1,
    "convocatoria_estudiantes": 50,
    "convocatoria_vacantes": 10,
}
REQUIRED_COLUMNS = {
    "empresas": {
        "codigo_empresa",
        "razon_social",
        "nombre_comercial",
        "sector",
        "ciudad",
        "direccion",
        "correo_institucional",
        "telefono",
        "sitio_web",
        "nombre_contacto",
    },
    "cuentas_empresas": {
        "codigo_empresa",
        "correo_acceso",
        "nombre_contacto",
        "usuario",
    },
    "vacantes": {
        "codigo_vacante",
        "codigo_empresa",
        "titulo",
        "area",
        "descripcion",
        "cupos",
        "semestre_minimo",
        "promedio_minimo",
        "modalidad",
        "horario",
        "duracion",
        "fecha_inicio",
        "fecha_fin",
        "estado",
    },
    "vacantes_carreras": {"codigo_vacante", "carrera"},
    "requisitos": {
        "codigo_requisito",
        "codigo_vacante",
        "requisito",
        "obligatorio",
    },
    "competencias_vacantes": {
        "codigo_competencia",
        "codigo_vacante",
        "competencia",
        "nivel_esperado",
        "puntaje_minimo",
        "peso_porcentual",
        "obligatoria",
        "grupo_alternativo",
    },
    "convocatorias": {
        "codigo_convocatoria",
        "nombre",
        "periodo",
        "fecha_publicacion",
        "fecha_inicio_postulacion",
        "fecha_cierre_postulacion",
        "fecha_inicio_practicas",
        "fecha_fin_practicas",
        "estado",
        "descripcion",
    },
    "convocatoria_estudiantes": {"codigo_convocatoria", "codigo_estudiante"},
    "convocatoria_vacantes": {"codigo_convocatoria", "codigo_vacante"},
}
ACCOUNT_COLUMNS = {
    "codigo_empresa",
    "correo_acceso",
    "nombre_contacto",
    "usuario",
}
EMAIL_ADAPTER = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class CompanyBatch:
    companies: list[dict[str, object]]
    accounts: list[dict[str, object]]
    vacancies: list[dict[str, object]]
    vacancy_careers: list[dict[str, object]]
    requirements: list[dict[str, object]]
    vacancy_competencies: list[dict[str, object]]
    call: dict[str, object]
    call_student_codes: set[str]
    call_vacancy_codes: set[str]
    regular_student_codes: set[str]


def _read_sheet(workbook, name: str) -> list[dict[str, object]]:
    if name not in workbook.sheetnames:
        raise ValueError(f"Falta la hoja requerida: {name}.")
    rows = workbook[name].iter_rows(values_only=True)
    try:
        headers = [str(value or "").strip() for value in next(rows)]
    except StopIteration as exc:
        raise ValueError(f"La hoja {name} está vacía.") from exc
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
            if header and (name != "cuentas_empresas" or header in ACCOUNT_COLUMNS)
        }
        if any(value is not None and str(value).strip() for value in record.values()):
            record["_row_number"] = row_number
            records.append(record)
    return records


def _text(record: dict[str, object], field: str, sheet: str) -> str:
    value = str(record.get(field) or "").strip()
    if not value:
        raise ValueError(
            f"Falta {field} en la hoja {sheet}, fila {record.get('_row_number')}."
        )
    return value


def _decimal(value: object, field: str, row_number: object) -> Decimal:
    raw = str(value or "").strip().replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", raw)
    if match is None:
        raise ValueError(f"{field} debe ser numérico (fila {row_number}).")
    try:
        return Decimal(match.group())
    except InvalidOperation as exc:
        raise ValueError(f"{field} debe ser numérico (fila {row_number}).") from exc


def _whole_number(value: object, field: str, row_number: object) -> int:
    result = _decimal(value, field, row_number)
    if not result.is_finite() or result != result.to_integral_value() or result < 0:
        raise ValueError(f"{field} debe ser un entero no negativo (fila {row_number}).")
    return int(result)


def _boolean(value: object, field: str, row_number: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = normalize_text(value)
    if normalized in {"1", "1.0", "true", "si", "yes", "obligatorio", "obligatoria"}:
        return True
    if normalized in {"0", "0.0", "false", "no", "opcional"}:
        return False
    raise ValueError(f"{field} debe indicar sí o no (fila {row_number}).")


def _date(value: object, field: str, row_number: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise ValueError(f"{field} debe tener formato AAAA-MM-DD (fila {row_number}).") from exc


def _duration_weeks(value: object, row_number: object) -> int:
    normalized = normalize_text(value)
    match = re.search(r"(\d+)\s*mes", normalized)
    if match:
        return int(match.group(1)) * 4
    match = re.search(r"(\d+)\s*sem", normalized)
    if match:
        return int(match.group(1))
    raise ValueError(
        f"Duración no reconocida en la fila {row_number}; indique meses o semanas."
    )


def _minimum_average(value: object, row_number: object) -> Decimal | None:
    if value is None or not str(value).strip():
        return None
    score = _decimal(value, "Promedio mínimo", row_number)
    if score < 0 or score > 20:
        raise ValueError(
            f"El promedio mínimo debe estar en la escala de 0 a 20 (fila {row_number})."
        )
    return score * Decimal("5")


def _normalize_account_rows(accounts: list[dict[str, object]]) -> None:
    for account in accounts:
        email = _text(account, "correo_acceso", "cuentas_empresas")
        try:
            account["correo_acceso"] = str(EMAIL_ADAPTER.validate_python(email)).lower()
        except ValueError as exc:
            raise ValueError(
                f"Correo inválido en la hoja cuentas_empresas, fila {account['_row_number']}."
            ) from exc
        username = _text(account, "usuario", "cuentas_empresas").lower()
        if re.fullmatch(r"[a-z0-9._-]{3,64}", username) is None:
            raise ValueError(
                f"Usuario inválido en la hoja cuentas_empresas, fila {account['_row_number']}."
            )
        account["usuario"] = username
        _text(account, "nombre_contacto", "cuentas_empresas")
        if len(email) > 254:
            raise ValueError(
                f"Correo demasiado largo en la fila {account['_row_number']}."
            )

    emails = [str(row["correo_acceso"]) for row in accounts]
    usernames = [str(row["usuario"]) for row in accounts]
    if len(set(emails)) != len(emails) or len(set(usernames)) != len(usernames):
        raise ValueError("Hay correos o usuarios duplicados en las cuentas de empresa.")


def read_company_batch(path: Path, students_path: Path) -> CompanyBatch:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        data = {
            name: _read_sheet(workbook, name)
            for name in REQUIRED_COLUMNS
        }
    finally:
        workbook.close()

    for name, expected in EXPECTED_COUNTS.items():
        actual = len(data[name])
        if actual != expected:
            raise ValueError(f"Se esperaban {expected} filas en {name}; se encontraron {actual}.")

    companies = data["empresas"]
    accounts = data["cuentas_empresas"]
    vacancies = data["vacantes"]
    company_codes = [_text(row, "codigo_empresa", "empresas") for row in companies]
    account_codes = [_text(row, "codigo_empresa", "cuentas_empresas") for row in accounts]
    vacancy_codes = [_text(row, "codigo_vacante", "vacantes") for row in vacancies]
    if len(set(company_codes)) != len(company_codes) or len(set(vacancy_codes)) != len(vacancy_codes):
        raise ValueError("Hay códigos de empresa o vacante duplicados.")
    if set(company_codes) != set(account_codes):
        raise ValueError("Las cuentas no coinciden con los códigos de empresa.")
    if len(set(account_codes)) != len(account_codes):
        raise ValueError("Hay más de una cuenta para una empresa.")
    company_code_set = set(company_codes)
    vacancy_code_set = set(vacancy_codes)
    _normalize_account_rows(accounts)

    for company in companies:
        for field in ("razon_social", "nombre_comercial", "sector", "ciudad", "direccion", "nombre_contacto"):
            _text(company, field, "empresas")
        if (
            len(str(company["razon_social"])) > 220
            or len(str(company["nombre_comercial"])) > 180
            or len(str(company["sector"])) > 120
            or len(str(company["ciudad"])) > 120
            or len(str(company["direccion"])) > 255
            or len(str(company["nombre_contacto"])) > 160
            or len(str(company.get("telefono") or "")) > 32
        ):
            raise ValueError(f"Datos de empresa demasiado largos en la fila {company['_row_number']}.")
        if company.get("correo_institucional"):
            try:
                company["correo_institucional"] = str(
                    EMAIL_ADAPTER.validate_python(str(company["correo_institucional"]).strip())
                ).lower()
            except ValueError as exc:
                raise ValueError(
                    f"Correo institucional inválido en la fila {company['_row_number']}."
                ) from exc

    for account in accounts:
        if str(account["codigo_empresa"]).strip() not in company_code_set:
            raise ValueError(
                f"Cuenta sin empresa en la fila {account['_row_number']}."
            )

    career_links_by_vacancy: dict[str, set[str]] = {}
    for row in data["vacantes_carreras"]:
        vacancy_code = _text(row, "codigo_vacante", "vacantes_carreras")
        career = _text(row, "carrera", "vacantes_carreras")
        if vacancy_code not in vacancy_code_set:
            raise ValueError(f"Carrera asociada a una vacante inexistente (fila {row['_row_number']}).")
        careers = career_links_by_vacancy.setdefault(vacancy_code, set())
        normalized_career = normalize_text(career)
        if normalized_career in careers:
            raise ValueError(f"Carrera repetida para una vacante (fila {row['_row_number']}).")
        careers.add(normalized_career)

    requirements_by_vacancy: dict[str, list[dict[str, object]]] = {}
    requirement_codes = set()
    for row in data["requisitos"]:
        code = _text(row, "codigo_requisito", "requisitos")
        vacancy_code = _text(row, "codigo_vacante", "requisitos")
        _text(row, "requisito", "requisitos")
        _boolean(row.get("obligatorio"), "Obligatorio", row["_row_number"])
        if code in requirement_codes:
            raise ValueError(f"Código de requisito duplicado en la fila {row['_row_number']}.")
        if vacancy_code not in vacancy_code_set:
            raise ValueError(f"Requisito asociado a una vacante inexistente (fila {row['_row_number']}).")
        requirement_codes.add(code)
        requirements_by_vacancy.setdefault(vacancy_code, []).append(row)

    competencies_by_vacancy: dict[str, list[dict[str, object]]] = {}
    competency_keys = set()
    weight_totals: dict[str, Decimal] = {}
    for row in data["competencias_vacantes"]:
        vacancy_code = _text(row, "codigo_vacante", "competencias_vacantes")
        name = _text(row, "competencia", "competencias_vacantes")
        if len(name) > 120 or len(str(row["grupo_alternativo"] or "")) > 64:
            raise ValueError(
                f"Datos de competencia demasiado largos en la fila {row['_row_number']}."
            )
        _text(row, "nivel_esperado", "competencias_vacantes")
        score = _decimal(row.get("puntaje_minimo"), "Puntaje mínimo", row["_row_number"])
        weight = _decimal(row.get("peso_porcentual"), "Peso", row["_row_number"])
        if vacancy_code not in vacancy_code_set:
            raise ValueError(
                f"Competencia asociada a una vacante inexistente (fila {row['_row_number']})."
            )
        if score < 0 or score > 100 or weight < 0 or weight > 100:
            raise ValueError(f"Puntaje o peso fuera de rango (fila {row['_row_number']}).")
        _boolean(row.get("obligatoria"), "Obligatoria", row["_row_number"])
        key = (vacancy_code, normalize_text(name))
        if key in competency_keys:
            raise ValueError(f"Competencia repetida en una vacante (fila {row['_row_number']}).")
        competency_keys.add(key)
        competencies_by_vacancy.setdefault(vacancy_code, []).append(row)
        weight_totals[vacancy_code] = weight_totals.get(vacancy_code, Decimal("0")) + weight

    if set(career_links_by_vacancy) != vacancy_code_set:
        raise ValueError("Cada vacante debe incluir al menos una carrera.")
    if set(weight_totals) != vacancy_code_set or any(
        total != Decimal("100") for total in weight_totals.values()
    ):
        raise ValueError("Los pesos de competencias de cada vacante deben sumar 100.")

    company_by_code = {str(row["codigo_empresa"]).strip(): row for row in companies}
    for vacancy in vacancies:
        row_number = vacancy["_row_number"]
        vacancy_code = _text(vacancy, "codigo_vacante", "vacantes")
        company_code = _text(vacancy, "codigo_empresa", "vacantes")
        if company_code not in company_by_code:
            raise ValueError(f"Vacante asociada a una empresa inexistente (fila {row_number}).")
        for field in ("titulo", "area", "descripcion", "modalidad", "horario", "duracion", "estado"):
            _text(vacancy, field, "vacantes")
        if (
            len(str(vacancy["titulo"])) > 180
            or len(str(vacancy["area"])) > 120
            or len(str(vacancy["horario"])) > 160
        ):
            raise ValueError(f"Datos de vacante demasiado largos en la fila {row_number}.")
        if normalize_text(vacancy["estado"]) != "abierta":
            raise ValueError(f"La vacante no está marcada como abierta (fila {row_number}).")
        if not career_links_by_vacancy.get(vacancy_code):
            raise ValueError(f"La vacante no tiene carreras elegibles (fila {row_number}).")
        capacity = _whole_number(vacancy.get("cupos"), "Cupos", row_number)
        if capacity < 1:
            raise ValueError(f"Los cupos deben ser mayores que cero (fila {row_number}).")
        semester = _whole_number(vacancy.get("semestre_minimo"), "Semestre mínimo", row_number)
        if semester < 1:
            raise ValueError(f"Semestre mínimo inválido (fila {row_number}).")
        if normalize_text(vacancy["modalidad"]) not in {"presencial", "hibrida", "remota"}:
            raise ValueError(f"Modalidad no reconocida (fila {row_number}).")
        vacancy["_capacity"] = capacity
        vacancy["_minimum_semester"] = semester
        vacancy["_minimum_average"] = _minimum_average(
            vacancy.get("promedio_minimo"), row_number
        )
        vacancy["_duration_weeks"] = _duration_weeks(vacancy["duracion"], row_number)
        vacancy["_available_from"] = _date(vacancy["fecha_inicio"], "Fecha de inicio", row_number)
        vacancy["_available_until"] = _date(vacancy["fecha_fin"], "Fecha de fin", row_number)
        if vacancy["_available_until"] < vacancy["_available_from"]:
            raise ValueError(f"El rango de fechas de la vacante es inválido (fila {row_number}).")

    call_rows = data["convocatorias"]
    call = call_rows[0]
    for field in (
        "codigo_convocatoria",
        "nombre",
        "periodo",
        "fecha_cierre_postulacion",
        "fecha_inicio_practicas",
        "fecha_fin_practicas",
        "descripcion",
    ):
        _text(call, field, "convocatorias")
    if len(str(call["nombre"])) > 160 or len(str(call["periodo"])) > 32:
        raise ValueError("El nombre o periodo de la convocatoria excede el límite permitido.")
    call_close = _date(
        call["fecha_cierre_postulacion"], "Fecha de cierre", call["_row_number"]
    )
    if call_close < date.today():
        raise ValueError("La fecha de cierre de la convocatoria ya pasó.")
    call["_opens_on"] = date.today()
    call["_closes_on"] = call_close
    call["_practice_start"] = _date(
        call["fecha_inicio_practicas"], "Inicio de prácticas", call["_row_number"]
    )
    call["_practice_end"] = _date(
        call["fecha_fin_practicas"], "Fin de prácticas", call["_row_number"]
    )
    if call["_practice_end"] < call["_practice_start"]:
        raise ValueError("El rango de prácticas de la convocatoria es inválido.")

    call_student_codes = {
        _text(row, "codigo_estudiante", "convocatoria_estudiantes")
        for row in data["convocatoria_estudiantes"]
    }
    call_vacancy_codes = {
        _text(row, "codigo_vacante", "convocatoria_vacantes")
        for row in data["convocatoria_vacantes"]
    }
    student_batch = read_import_batch(students_path)
    student_codes = {str(row["codigo"]).strip() for row in student_batch.profiles}
    if call_student_codes != student_codes:
        raise ValueError("Los estudiantes de la convocatoria no coinciden con el Excel de estudiantes.")
    if call_student_codes & student_batch.regular_codes != student_batch.regular_codes:
        raise ValueError("La convocatoria no incluye a todos los estudiantes Regular.")
    if call_vacancy_codes != vacancy_code_set:
        raise ValueError("Las vacantes incluidas en la convocatoria no coinciden con la hoja vacantes.")

    return CompanyBatch(
        companies=companies,
        accounts=accounts,
        vacancies=vacancies,
        vacancy_careers=data["vacantes_carreras"],
        requirements=data["requisitos"],
        vacancy_competencies=data["competencias_vacantes"],
        call=call,
        call_student_codes=call_student_codes,
        call_vacancy_codes=call_vacancy_codes,
        regular_student_codes=student_batch.regular_codes,
    )


def _competency_code(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normalize_text(name)).strip("-")
    return f"VAC-{slug[:44]}"


def _modality(value: object) -> str:
    return {
        "presencial": "onsite",
        "hibrida": "hybrid",
        "remota": "remote",
    }[normalize_text(value)]


def _write_credentials(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    with temporary.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["correo", "usuario", "contrasena_inicial"])
        writer.writerows(rows)
    return temporary


def import_company_batch(
    batch: CompanyBatch,
    source_name: str,
    credentials_path: Path,
) -> dict[str, int]:
    project_root = Path(__file__).resolve().parents[1]
    try:
        credentials_path.resolve().relative_to(project_root)
    except ValueError:
        pass
    else:
        raise ValueError("Guarde el archivo de credenciales fuera del repositorio.")
    if credentials_path.exists():
        raise FileExistsError("El archivo de credenciales ya existe; elija otra ruta.")

    company_by_code = {
        str(row["codigo_empresa"]).strip(): row for row in batch.companies
    }
    account_by_code = {
        str(row["codigo_empresa"]).strip(): row for row in batch.accounts
    }
    vacancy_by_code = {
        str(row["codigo_vacante"]).strip(): row for row in batch.vacancies
    }

    with SessionLocal() as db:
        temporary_credentials = None
        committed = False
        try:
            role = db.scalar(select(Role).where(Role.name == UserRole.COMPANY))
            if role is None:
                raise RuntimeError("Falta el rol empresa; aplique las migraciones.")

            regular_students = list(
                db.scalars(
                    select(Student)
                    .where(
                        Student.code.in_(batch.regular_student_codes),
                        Student.academic_status == AcademicStatus.ACTIVE,
                    )
                    .order_by(Student.code)
                )
            )
            if len(regular_students) != len(batch.regular_student_codes):
                raise RuntimeError(
                    "Importe primero todos los perfiles Regular del registro de estudiantes."
                )
            if any(student.user_id is None for student in regular_students):
                raise RuntimeError(
                    "Todos los estudiantes incluidos deben tener una cuenta de portal vinculada."
                )

            careers = {
                normalize_text(career.name): career
                for career in db.scalars(select(Career).where(Career.is_active.is_(True)))
            }
            careers_by_vacancy: dict[str, list[Career]] = {}
            for link in batch.vacancy_careers:
                vacancy_code = str(link["codigo_vacante"]).strip()
                career = careers.get(normalize_text(link["carrera"]))
                if career is None:
                    raise RuntimeError(
                        f"La carrera de la vacante {vacancy_code} no existe o está inactiva."
                    )
                careers_by_vacancy.setdefault(vacancy_code, []).append(career)

            company_names = [
                str(row["nombre_comercial"]).strip() for row in batch.companies
            ]
            login_emails = [
                str(row["correo_acceso"]).strip() for row in batch.accounts
            ]
            usernames = [str(row["usuario"]).strip() for row in batch.accounts]
            conflicts = {
                "empresas": db.scalar(
                    select(Company.id)
                    .where(Company.commercial_name.in_(company_names))
                    .limit(1)
                ),
                "correos": db.scalar(
                    select(User.id).where(User.email.in_(login_emails)).limit(1)
                ),
                "usuarios": db.scalar(
                    select(User.id).where(User.username.in_(usernames)).limit(1)
                ),
                "convocatoria": db.scalar(
                    select(Call.id)
                    .where(
                        Call.name == str(batch.call["nombre"]).strip(),
                        Call.academic_period == str(batch.call["periodo"]).strip(),
                    )
                    .limit(1)
                ),
            }
            existing = [name for name, value in conflicts.items() if value is not None]
            if existing:
                raise RuntimeError(
                    "Ya existen registros para estos elementos: "
                    + ", ".join(existing)
                    + "; no se importó nada."
                )

            catalog = {
                normalize_text(item.name): item
                for item in db.scalars(select(Competency))
            }
            competencies_by_name = {}
            competency_names = {
                normalize_text(str(row["competencia"])): str(row["competencia"]).strip()
                for row in batch.vacancy_competencies
            }
            for normalized_name, name in competency_names.items():
                competency = catalog.get(normalized_name)
                if competency is None:
                    code = _competency_code(name)
                    if db.scalar(
                        select(Competency.id)
                        .where(Competency.code == code)
                        .limit(1)
                    ) is not None:
                        raise RuntimeError(
                            f"El código de catálogo para {name!r} ya está ocupado."
                        )
                    professional_terms = (
                        "comunicacion",
                        "trabajo en equipo",
                        "liderazgo",
                        "colaboracion",
                    )
                    category = (
                        CompetencyCategory.PROFESSIONAL
                        if any(term in normalized_name for term in professional_terms)
                        else CompetencyCategory.TECHNICAL
                    )
                    competency = Competency(
                        code=code,
                        name=name,
                        category=category,
                        description="Competencia del catálogo de vacantes.",
                    )
                    db.add(competency)
                elif not competency.is_active:
                    raise RuntimeError(f"La competencia {name!r} está inactiva.")
                competencies_by_name[normalized_name] = competency
            db.flush()

            credentials = []
            companies_by_code = {}
            for code, company_data in company_by_code.items():
                account = account_by_code[code]
                password = secrets.token_urlsafe(18)
                email = str(account["correo_acceso"]).strip()
                username = str(account["usuario"]).strip()
                website = str(company_data.get("sitio_web") or "").strip()
                company = Company(
                    commercial_name=str(company_data["nombre_comercial"]).strip(),
                    legal_name=str(company_data["razon_social"]).strip(),
                    sector=str(company_data["sector"]).strip(),
                    address=str(company_data["direccion"]).strip() or None,
                    city=str(company_data["ciudad"]).strip() or None,
                    institutional_email=(
                        str(company_data["correo_institucional"]).strip().lower()
                        if company_data.get("correo_institucional")
                        else None
                    ),
                    phone=str(company_data.get("telefono") or "").strip() or None,
                    contact_name=str(company_data["nombre_contacto"]).strip(),
                    description=f"Sitio web: {website}" if website else None,
                )
                user = User(
                    username=username,
                    email=email,
                    password_hash=hash_password(password),
                    display_name=str(account["nombre_contacto"]).strip(),
                    roles=[role],
                )
                db.add_all([company, user])
                db.flush()
                db.add(
                    CompanyUser(
                        company_id=company.id,
                        user_id=user.id,
                        is_company_admin=True,
                    )
                )
                companies_by_code[code] = company
                credentials.append((email, username, password))
                db.add(
                    AuditLog(
                        action="company.imported",
                        entity_type="company",
                        entity_id=str(company.id),
                        details={"source": source_name},
                    )
                )
                db.add(
                    AuditLog(
                        action="user.imported",
                        entity_type="user",
                        entity_id=str(user.id),
                        details={"source": source_name, "role": UserRole.COMPANY.value},
                    )
                )

            vacancies_by_code = {}
            for code, row in vacancy_by_code.items():
                company_code = str(row["codigo_empresa"]).strip()
                vacancy = Vacancy(
                    company_id=companies_by_code[company_code].id,
                    title=str(row["titulo"]).strip(),
                    professional_area=str(row["area"]).strip(),
                    description=str(row["descripcion"]).strip(),
                    capacity=int(row["_capacity"]),
                    minimum_semester=int(row["_minimum_semester"]),
                    minimum_average=row["_minimum_average"],
                    experience_required=False,
                    modality=_modality(row["modalidad"]),
                    schedule=str(row["horario"]).strip() or None,
                    duration_weeks=int(row["_duration_weeks"]),
                    available_from=row["_available_from"],
                    available_until=row["_available_until"],
                    status=VacancyStatus.OPEN,
                    careers=careers_by_vacancy[code],
                )
                db.add(vacancy)
                db.flush()
                vacancies_by_code[code] = vacancy
                db.add(
                    AuditLog(
                        action="vacancy.imported",
                        entity_type="vacancy",
                        entity_id=str(vacancy.id),
                        details={"source": source_name},
                    )
                )

            for row in batch.requirements:
                vacancy_code = str(row["codigo_vacante"]).strip()
                db.add(
                    VacancyRequirement(
                        vacancy_id=vacancies_by_code[vacancy_code].id,
                        requirement_type="general",
                        description=str(row["requisito"]).strip(),
                        is_mandatory=_boolean(
                            row["obligatorio"], "Obligatorio", row["_row_number"]
                        ),
                    )
                )

            for row in batch.vacancy_competencies:
                vacancy_code = str(row["codigo_vacante"]).strip()
                competency_name = normalize_text(str(row["competencia"]))
                weight_percent = _decimal(
                    row["peso_porcentual"], "Peso", row["_row_number"]
                )
                db.add(
                    VacancyCompetency(
                        vacancy_id=vacancies_by_code[vacancy_code].id,
                        competency_id=competencies_by_name[competency_name].id,
                        minimum_score=_decimal(
                            row["puntaje_minimo"], "Puntaje mínimo", row["_row_number"]
                        ),
                        weight=weight_percent / Decimal("100"),
                        is_mandatory=_boolean(
                            row["obligatoria"], "Obligatoria", row["_row_number"]
                        ),
                        alternative_group=(
                            str(row["grupo_alternativo"]).strip()
                            if row.get("grupo_alternativo")
                            else None
                        ),
                    )
                )

            call_description = str(batch.call["descripcion"]).strip()
            practice_dates = (
                f" Periodo de prácticas: {batch.call['_practice_start'].isoformat()} "
                f"a {batch.call['_practice_end'].isoformat()}."
            )
            call_description = f"{call_description}{practice_dates}"
            if len(call_description) > 1000:
                raise ValueError("La descripción de la convocatoria supera 1000 caracteres.")
            call = Call(
                name=str(batch.call["nombre"]).strip(),
                academic_period=str(batch.call["periodo"]).strip(),
                opens_on=batch.call["_opens_on"],
                closes_on=batch.call["_closes_on"],
                description=call_description,
                status=CallStatus.OPEN,
                students=regular_students,
                vacancies=list(vacancies_by_code.values()),
            )
            db.add(call)
            db.flush()
            db.add(
                AuditLog(
                    action="call.imported",
                    entity_type="call",
                    entity_id=str(call.id),
                    details={"source": source_name, "status": CallStatus.OPEN.value},
                )
            )

            if credentials_path.exists():
                raise FileExistsError(
                    "El archivo de credenciales apareció durante la importación; no se guardó."
                )
            temporary_credentials = _write_credentials(credentials_path, credentials)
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
                "companies": len(companies_by_code),
                "accounts": len(credentials),
                "vacancies": len(vacancies_by_code),
                "requirements": len(batch.requirements),
                "competencies": len(batch.vacancy_competencies),
                "students": len(regular_students),
            }
        except Exception:
            if not committed:
                db.rollback()
                if temporary_credentials is not None and temporary_credentials.exists():
                    temporary_credentials.unlink()
            raise


def main() -> None:
    default_students = (
        Path(__file__).resolve().parents[1] / "Registro_50_estudiantes_UNA_Puno.xlsx"
    )
    parser = argparse.ArgumentParser(
        description="Importa empresas, cuentas, vacantes y abre su convocatoria."
    )
    parser.add_argument("--file", required=True, type=Path, help="Excel de empresas y vacantes.")
    parser.add_argument(
        "--students-file",
        type=Path,
        default=default_students,
        help="Excel de estudiantes usado para seleccionar los perfiles Regular.",
    )
    parser.add_argument(
        "--credentials-out",
        type=Path,
        help="Ruta fuera del repositorio para las contraseñas iniciales.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida los archivos sin conectarse a la base ni crear registros.",
    )
    args = parser.parse_args()

    batch = read_company_batch(args.file, args.students_file)
    if args.dry_run:
        print(
            f"Archivos válidos: {len(batch.companies)} empresas, "
            f"{len(batch.accounts)} cuentas, {len(batch.vacancies)} vacantes, "
            f"{len(batch.requirements)} requisitos y "
            f"{len(batch.vacancy_competencies)} competencias; "
            f"la convocatoria incluiría {len(batch.regular_student_codes)} estudiantes "
            f"y abriría {batch.call['_opens_on']}."
        )
        return
    if args.credentials_out is None:
        parser.error("--credentials-out es obligatorio al importar.")

    result = import_company_batch(batch, args.file.name, args.credentials_out)
    print(
        f"Importación completada: {result['companies']} empresas, "
        f"{result['accounts']} cuentas, {result['vacancies']} vacantes, "
        f"{result['requirements']} requisitos y {result['competencies']} competencias. "
        f"Convocatoria abierta para {result['students']} estudiantes."
    )
    print(f"Guarda el archivo de credenciales en un lugar seguro: {args.credentials_out}")


if __name__ == "__main__":
    main()
