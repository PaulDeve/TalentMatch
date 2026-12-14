import re
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.participation import Student

BASE_URL = "http://127.0.0.1:8000/api"
ADMIN_EMAIL = "admin@matchinguniversitario.edu"
ADMIN_PASSWORD = "Matching2026!"
REGISTRY_PATH = Path(__file__).resolve().parent.parent / "registro_500_estudiantes_ingenieria_una_puno.md"

CAREER_CODES = {
    "Ingeniería Agronómica": "UNA-AGRON",
    "Ingeniería Estadística e Informática": "UNA-EST-INF",
    "Ingeniería de Sistemas": "UNA-SIS",
    "Ingeniería Civil": "UNA-CIV",
    "Ingeniería Electrónica": "UNA-ELE",
    "Ingeniería Mecánica Eléctrica": "UNA-MEC-ELE",
    "Ingeniería Agrícola": "UNA-AGR",
    "Ingeniería Agroindustrial": "UNA-AGROIND",
    "Ingeniería Geológica": "UNA-GEO",
    "Ingeniería Metalúrgica": "UNA-MET",
    "Ingeniería Química": "UNA-QUIM",
    "Ingeniería Económica": "UNA-ECO",
    "Ingeniería Topográfica y Agrimensura": "UNA-TOP-AGR",
    "Ingeniería de Minas": "UNA-MIN",
}


def post(client, headers, path, payload):
    response = client.post(path, json=payload, headers=headers)
    if response.status_code not in (200, 201):
        raise RuntimeError(f"{path}: {response.status_code} {response.text}")
    return response.json()


def patch(client, headers, path, payload):
    response = client.patch(path, json=payload, headers=headers)
    if response.status_code not in (200, 201):
        raise RuntimeError(f"{path}: {response.status_code} {response.text}")
    return response.json()


def parse_registry():
    rows = []
    pattern = re.compile(
        r"^\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*(UNA-[^|]+)\s*\|\s*(.+?)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+(?:\.\d+)?)\s*\|\s*(Regular|En observación)\s*\|\s*$",
        re.MULTILINE,
    )
    text = REGISTRY_PATH.read_text(encoding="utf-8")
    for match in pattern.finditer(text):
        _, full_name, code, career, year, cycle, credits, average, situation = match.groups()
        name_parts = full_name.strip().split()
        if len(name_parts) < 2:
            raise ValueError(f"Nombre inválido: {full_name}")
        rows.append({
            "code": code.strip(),
            "first_name": name_parts[0],
            "last_name": " ".join(name_parts[1:]),
            "career": career.strip(),
            "year": int(year),
            "cycle": int(cycle),
            "credits": int(credits),
            "average": Decimal(average),
            "situation": situation.strip(),
        })
    if len(rows) != 500:
        raise ValueError(f"Se esperaban 500 registros, se encontraron {len(rows)}.")
    if len({row["code"] for row in rows}) != 500:
        raise ValueError("Hay códigos de estudiante duplicados.")
    unknown = set(row["career"] for row in rows) - set(CAREER_CODES)
    if unknown:
        raise ValueError(f"Carreras no configuradas: {sorted(unknown)}")
    return rows


def main():
    rows = parse_registry()
    client = httpx.Client(base_url=BASE_URL, timeout=60)
    login = client.post("/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    login.raise_for_status()
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    careers = {}
    existing_careers = client.get(
        "/careers",
        params={"active_only": "false", "limit": 100},
        headers=headers,
    )
    existing_careers.raise_for_status()
    by_name = {item["name"]: item for item in existing_careers.json()["items"]}

    for career_name, career_code in CAREER_CODES.items():
        career = by_name.get(career_name)
        if career is None:
            career = post(client, headers, "/careers", {
                "code": career_code,
                "name": career_name,
                "faculty": "Facultad de Ingeniería",
                "professional_school": career_name,
                "description": "Carrera cargada desde el registro académico simulado UNA Puno.",
            })
        careers[career_name] = career

    imported = []
    updated = 0
    created = 0
    for row in rows:
        existing = client.get(
            "/students",
            params={"search": row["code"], "limit": 100},
            headers=headers,
        )
        existing.raise_for_status()
        student = next(
            (item for item in existing.json()["items"] if item["code"] == row["code"]),
            None,
        )
        if student is None:
            student = post(client, headers, "/students", {
                "code": row["code"],
                "career_id": careers[row["career"]]["id"],
                "first_name": row["first_name"],
                "last_name": row["last_name"],
                "semester": row["cycle"],
                "academic_status": "active",
                "credits_approved": row["credits"],
                "availability_hours_per_week": None,
                "preferred_modality": None,
            })
            created += 1
        else:
            student = patch(client, headers, f"/students/{student['id']}", {
                "career_id": careers[row["career"]]["id"],
                "first_name": row["first_name"],
                "last_name": row["last_name"],
                "semester": row["cycle"],
                "academic_status": "active",
                "credits_approved": row["credits"],
            })
            updated += 1
        imported.append((student["id"], row))

    with SessionLocal() as db:
        for student_id, row in imported:
            student = db.get(Student, student_id)
            if student is None:
                continue
            student.weighted_average = row["average"]
            student.is_eligible = row["situation"] == "Regular"
        db.commit()

    existing_calls = client.get(
        "/calls",
        params={"search": "Convocatoria DEMO Registro 500 UNA Puno 2027-I", "limit": 100},
        headers=headers,
    )
    existing_calls.raise_for_status()
    call = next(
        (
            item
            for item in existing_calls.json()["items"]
            if item["name"] == "Convocatoria DEMO Registro 500 UNA Puno 2027-I"
        ),
        None,
    )

    vacancies = client.get(
        "/vacancies",
        params={"status": "open", "limit": 100},
        headers=headers,
    )
    vacancies.raise_for_status()
    vacancy_ids = [
        item["id"]
        for item in vacancies.json()["items"]
        if item["title"] in {
            "Practicante de Desarrollo de Sistemas",
            "Asistente de Residente de Obra",
            "Analista Junior de Procesos",
            "Asistente Ambiental",
            "Practicante de Electrónica y Energía",
        }
    ]

    student_ids = [student_id for student_id, _ in imported]
    if call is None:
        call = post(client, headers, "/calls", {
            "name": "Convocatoria DEMO Registro 500 UNA Puno 2027-I",
            "academic_period": "2027-I",
            "opens_on": "2026-12-11",
            "closes_on": "2027-03-31",
            "description": "Simulación con 500 registros académicos ficticios de ingeniería de la UNAP Puno.",
            "student_ids": student_ids,
            "vacancy_ids": vacancy_ids,
        })
    if call["status"] == "draft":
        call = patch(client, headers, f"/calls/{call['id']}", {"status": "open"})

    print({
        "parsed": len(rows),
        "careers": len(careers),
        "students_created": created,
        "students_updated": updated,
        "call_id": call["id"],
        "vacancy_ids": vacancy_ids,
        "matching_scores_not_generated": "The registry has no competency evidence; matching must be calculated explicitly.",
    })


if __name__ == "__main__":
    main()
