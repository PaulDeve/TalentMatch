import httpx

BASE_URL = "http://127.0.0.1:8000/api"
ADMIN_EMAIL = "admin@matchinguniversitario.edu"
ADMIN_PASSWORD = "Matching2026!"

CAREERS = [
    ("UNAP-SIS", "Ingeniería de Sistemas (DEMO UNAP Puno)"),
    ("UNAP-CIV", "Ingeniería Civil (DEMO UNAP Puno)"),
    ("UNAP-IND", "Ingeniería Industrial (DEMO UNAP Puno)"),
    ("UNAP-AMB", "Ingeniería Ambiental (DEMO UNAP Puno)"),
    ("UNAP-ELE", "Ingeniería Electrónica (DEMO UNAP Puno)"),
    ("UNAP-MIN", "Ingeniería de Minas (DEMO UNAP Puno)"),
    ("UNAP-MEC", "Ingeniería Mecánica (DEMO UNAP Puno)"),
]

COMPETENCY_SEED = [
    ("UNAP-PY", "Python", "technical"),
    ("UNAP-SQL", "SQL", "technical"),
    ("UNAP-DA", "Análisis de datos", "technical"),
    ("UNAP-CAD", "Diseño CAD", "technical"),
    ("UNAP-SEG", "Seguridad industrial", "technical"),
    ("UNAP-GEO", "Geomática", "technical"),
    ("UNAP-ELEC", "Circuitos eléctricos", "technical"),
    ("UNAP-MEC", "Mecánica aplicada", "technical"),
    ("UNAP-AMB", "Impacto ambiental", "technical"),
    ("UNAP-GES", "Gestión de proyectos", "professional"),
    ("UNAP-COM", "Comunicación", "professional"),
    ("UNAP-EQ", "Trabajo en equipo", "professional"),
]

COMPANIES = [
    ("Electro Puno S.A.A.", "Energía", "Practicante de electrónica"),
    ("Servicio de Agua Potable y Alcantarillado de Puno S.A.", "Servicios públicos", "Asistente de ingeniería sanitaria"),
    ("Grupo Gloria S.A.", "Industria alimentaria", "Analista de procesos industriales"),
    ("Claro Perú S.A.C.", "Telecomunicaciones", "Practicante de redes y sistemas"),
    ("Caja Arequipa", "Servicios financieros", "Analista de procesos y servicios"),
]

STUDENT_NAMES = [
    ("Valeria", "Mamani"),
    ("José", "Quispe"),
    ("María", "Apaza"),
    ("Luis", "Condori"),
    ("Camila", "Huanca"),
]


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


def main():
    client = httpx.Client(base_url=BASE_URL, timeout=30)
    login = client.post("/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    login.raise_for_status()
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    careers = {}
    for code, name in CAREERS:
        existing = client.get("/careers", params={"search": code, "active_only": False, "limit": 100}, headers=headers)
        existing.raise_for_status()
        match = next((item for item in existing.json()["items"] if item["code"] == code), None)
        careers[code] = match or post(client, headers, "/careers", {
            "code": code,
            "name": name,
            "faculty": "Facultad de Ingeniería (DEMO)",
            "professional_school": name,
            "description": "Carrera ficticia de demostración para la simulación universitaria en Puno.",
        })

    competencies = {}
    for code, name, category in COMPETENCY_SEED:
        existing = client.get("/competencies", params={"search": code, "active_only": False, "limit": 100}, headers=headers)
        existing.raise_for_status()
        match = next((item for item in existing.json()["items"] if item["code"] == code), None)
        competencies[code] = match or post(client, headers, "/competencies", {
            "code": code,
            "name": name,
            "category": category,
            "description": "Competencia utilizada exclusivamente en la demostración UNAP Puno.",
        })

    students = []
    career_skills = {
        "UNAP-SIS": ["UNAP-PY", "UNAP-SQL", "UNAP-DA"],
        "UNAP-CIV": ["UNAP-CAD", "UNAP-SEG", "UNAP-GES"],
        "UNAP-IND": ["UNAP-GES", "UNAP-DA", "UNAP-SEG"],
        "UNAP-AMB": ["UNAP-AMB", "UNAP-GEO", "UNAP-GES"],
        "UNAP-ELE": ["UNAP-ELEC", "UNAP-MEC", "UNAP-DA"],
        "UNAP-MIN": ["UNAP-GEO", "UNAP-SEG", "UNAP-CAD"],
        "UNAP-MEC": ["UNAP-MEC", "UNAP-CAD", "UNAP-SEG"],
    }

    for career_index, (career_code, career_name) in enumerate(CAREERS):
        for student_index, (first_name, last_name) in enumerate(STUDENT_NAMES, start=1):
            student_code = f"UNAP-{career_code.split('-')[-1]}-{student_index:02d}"
            existing = client.get("/students", params={"search": student_code, "limit": 100}, headers=headers)
            existing.raise_for_status()
            student = next((item for item in existing.json()["items"] if item["code"] == student_code), None)
            if student is None:
                student = post(client, headers, "/students", {
                    "code": student_code,
                    "career_id": careers[career_code]["id"],
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": f"{student_code.lower()}@demo.unap.edu.pe",
                    "semester": 7 + ((career_index + student_index) % 3),
                    "academic_status": "active",
                    "credits_approved": 120 + student_index * 8,
                    "availability_hours_per_week": 20,
                    "preferred_modality": "presencial",
                })
            elif student["first_name"] != first_name or student["last_name"].endswith("DEMO"):
                student = patch(client, headers, f"/students/{student['id']}", {
                    "first_name": first_name,
                    "last_name": last_name,
                })

            for skill_offset, skill_code in enumerate(career_skills[career_code]):
                score = 72 + ((career_index * 5 + student_index * 3 + skill_offset * 4) % 24)
                assessments = client.get(
                    f"/students/{student['id']}/competencies",
                    headers=headers,
                ).json()
                assessment = next(
                    (item for item in assessments if item["competency_id"] == competencies[skill_code]["id"]),
                    None,
                )
                if assessment is None:
                    assessment = post(client, headers, f"/students/{student['id']}/competencies", {
                        "competency_id": competencies[skill_code]["id"],
                        "score": score,
                        "source": "Proyecto académico DEMO UNAP Puno",
                        "assessed_at": "2026-12-11",
                        "evidence_type": "proyecto",
                        "evidence_description": "Evidencia ficticia creada para la simulación académica.",
                        "evidence_uri": None,
                    })
                    post(
                        client,
                        headers,
                        f"/students/{student['id']}/competencies/{assessment['id']}/review",
                        {"score": score, "validation_status": "verified"},
                    )

            students.append(student)

    companies = []
    old_company_names = [
        "Demo Andes Tecnología Puno",
        "Demo Altiplano Construcciones",
        "Demo Industrial Titicaca",
        "Demo Ambiental Puno",
        "Demo Energía Kuntur Puno",
    ]
    for index, (name, sector, _title) in enumerate(COMPANIES, start=1):
        existing = client.get("/companies", params={"search": name, "active_only": False, "limit": 100}, headers=headers)
        existing.raise_for_status()
        company = next((item for item in existing.json()["items"] if item["commercial_name"] == name), None)
        if company is None and index <= len(old_company_names):
            old_existing = client.get(
                "/companies",
                params={"search": old_company_names[index - 1], "active_only": False, "limit": 100},
                headers=headers,
            )
            old_existing.raise_for_status()
            company = next(
                (
                    item
                    for item in old_existing.json()["items"]
                    if item["commercial_name"] == old_company_names[index - 1]
                ),
                None,
            )
            if company is not None:
                company = patch(client, headers, f"/companies/{company['id']}", {
                    "commercial_name": name,
                    "legal_name": name,
                    "sector": sector,
                    "address": "Puno",
                    "city": "Puno",
                    "description": "Organización real presentada en una simulación académica de UNAP Puno. Vacante y contacto de demostración.",
                })
        if company is None:
            company = post(client, headers, "/companies", {
                "commercial_name": name,
                "legal_name": name,
                "sector": sector,
                "address": "Puno",
                "city": "Puno",
                "contact_name": "Coordinación de prácticas de demostración",
                "description": "Organización real presentada en una simulación académica de UNAP Puno. Vacante y contacto de demostración.",
            })
        companies.append(company)

    vacancy_specs = [
        (
            "Practicante de Desarrollo de Sistemas",
            "Tecnología",
            ["UNAP-SIS", "UNAP-ELE", "UNAP-IND"],
            [("UNAP-PY", 70, 40, True), ("UNAP-SQL", 65, 35, True), ("UNAP-COM", 60, 25, False)],
        ),
        (
            "Asistente de Residente de Obra",
            "Construcción civil",
            ["UNAP-CIV"],
            [("UNAP-CAD", 70, 35, True), ("UNAP-SEG", 65, 35, True), ("UNAP-GES", 60, 30, False)],
        ),
        (
            "Analista Junior de Procesos",
            "Ingeniería industrial",
            ["UNAP-IND", "UNAP-SIS", "UNAP-MEC"],
            [("UNAP-DA", 70, 35, True), ("UNAP-GES", 65, 35, True), ("UNAP-EQ", 60, 30, False)],
        ),
        (
            "Asistente Ambiental",
            "Gestión ambiental",
            ["UNAP-AMB", "UNAP-CIV", "UNAP-MIN"],
            [("UNAP-AMB", 70, 40, True), ("UNAP-GEO", 65, 35, True), ("UNAP-COM", 60, 25, False)],
        ),
        (
            "Practicante de Electrónica y Energía",
            "Electrotecnia",
            ["UNAP-ELE", "UNAP-MEC", "UNAP-MIN"],
            [("UNAP-ELEC", 70, 40, True), ("UNAP-MEC", 65, 35, True), ("UNAP-SEG", 60, 25, False)],
        ),
    ]

    vacancies = []
    for index, (title, area, career_codes, skill_requirements) in enumerate(vacancy_specs):
        existing = client.get("/vacancies", params={"search": title, "limit": 100}, headers=headers)
        existing.raise_for_status()
        vacancy = next((item for item in existing.json()["items"] if item["title"] == title), None)
        if vacancy is None:
            vacancy = post(client, headers, "/vacancies", {
                "company_id": companies[index]["id"],
                "title": title,
                "professional_area": area,
                "description": f"Vacante ficticia de prácticas preprofesionales en Puno. DEMOSTRACIÓN.",
                "capacity": 2,
                "career_ids": [careers[code]["id"] for code in career_codes],
                "minimum_semester": 6,
                "minimum_average": None,
                "experience_required": False,
                "modality": "presencial",
                "schedule": None,
                "duration_weeks": 12,
                "available_from": "2026-12-11",
                "available_until": "2027-03-31",
                "competencies": [
                    {
                        "competency_id": competencies[code]["id"],
                        "minimum_score": minimum,
                        "weight_percent": weight,
                        "is_mandatory": mandatory,
                        "alternative_group": None,
                    }
                    for code, minimum, weight, mandatory in skill_requirements
                ],
                "requirements": [],
            })
        if vacancy["status"] != "open":
            vacancy = patch(client, headers, f"/vacancies/{vacancy['id']}", {"status": "open"})
        vacancies.append(vacancy)

    existing_calls = client.get(
        "/calls",
        params={"search": "Convocatoria DEMO UNAP Puno 2027-I", "limit": 100},
        headers=headers,
    )
    existing_calls.raise_for_status()
    call = next(
        (item for item in existing_calls.json()["items"] if item["name"] == "Convocatoria DEMO UNAP Puno 2027-I"),
        None,
    )
    if call is None:
        call = post(client, headers, "/calls", {
            "name": "Convocatoria DEMO UNAP Puno 2027-I",
            "academic_period": "2027-I",
            "opens_on": "2026-12-11",
            "closes_on": "2027-03-31",
            "description": "Simulación ficticia de prácticas profesionales para carreras de ingeniería de la UNAP en Puno.",
            "student_ids": [item["id"] for item in students],
            "vacancy_ids": [item["id"] for item in vacancies],
        })
    if call["status"] == "draft":
        call = patch(client, headers, f"/calls/{call['id']}", {"status": "open"})

    matching_runs = []
    existing_matching = client.get(
        f"/calls/{call['id']}/matching-runs",
        params={"limit": 100},
        headers=headers,
    )
    existing_matching.raise_for_status()
    matching_runs_by_vacancy = {
        item["vacancy_id"]: item
        for item in existing_matching.json()["items"]
    }

    if call["status"] in {"open", "evaluation"}:
        for vacancy in vacancies:
            response = post(
                client,
                headers,
                f"/calls/{call['id']}/matching",
                {"vacancy_id": vacancy["id"]},
            )
            matching_runs.append(response)
            matching_runs_by_vacancy[vacancy["id"]] = response
    else:
        matching_runs = [
            matching_runs_by_vacancy[item["id"]]
            for item in vacancies
            if item["id"] in matching_runs_by_vacancy
        ]

    existing_optimization = client.get(
        f"/calls/{call['id']}/optimization-runs",
        params={"limit": 100},
        headers=headers,
    )
    existing_optimization.raise_for_status()
    existing_optimization_rows = existing_optimization.json()["items"]

    if existing_optimization_rows:
        optimization = existing_optimization_rows[0]
        optimization = client.get(
            f"/optimization-runs/{optimization['run_id']}",
            headers=headers,
        ).json()
    elif matching_runs:
        optimization = post(client, headers, f"/calls/{call['id']}/optimization-runs", {
            "matching_run_ids": [item["run_id"] for item in matching_runs],
            "method": "lexicographic",
            "coverage_weight": 0.5,
            "compatibility_weight": 0.5,
            "time_limit_seconds": 30,
        })
    else:
        optimization = None

    print({
        "careers": len(careers),
        "students": len(students),
        "companies": len(companies),
        "vacancies": len(vacancies),
        "call_id": call["id"],
        "matching_runs": [
            {
                "vacancy_id": item["vacancy_id"],
                "run_id": item["run_id"],
                "eligible": item.get("eligible_count", item.get("eligible")),
            }
            for item in matching_runs
        ],
        "optimization": None if optimization is None else {
            "run_id": optimization["run_id"],
            "status": optimization["status"],
            "coverage": optimization.get("coverage_objective"),
            "compatibility": optimization.get("compatibility_objective"),
            "assignments": len(optimization["assignments"]) if "assignments" in optimization else None,
        },
    })


if __name__ == "__main__":
    main()
