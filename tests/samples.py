"""Sample structured resumes shared by several test files."""

from app.schemas.resume import ResumeEntry, ResumeSection, StructuredResume


def english_resume() -> StructuredResume:
    return StructuredResume(
        name="Sara Ahmed",
        headline="Data Analyst",
        contact=["sara@example.com", "Jeddah"],
        sections=[
            ResumeSection(
                heading="Summary", kind="paragraph",
                text="Analyst who builds reports. Enjoys working with data."
            ),
            ResumeSection(heading="Experience", kind="entries", entries=[
                ResumeEntry(
                    title="Data Analyst", organization="XYZ Company",
                    location="Riyadh", dates="2022 – Present",
                    bullets=[
                        "Built dashboards in Power BI – résumé “quote”",
                        "Wrote SQL queries to clean and join customer data",
                    ]
                ),
            ]),
            ResumeSection(heading="Skills", kind="list",
                          items=["Excel", "Python", "SQL", "Power BI"]),
        ]
    )


def arabic_resume() -> StructuredResume:
    return StructuredResume(
        name="سارة أحمد",
        contact=["sara@example.com"],
        sections=[
            ResumeSection(heading="الخبرات", kind="entries", entries=[
                ResumeEntry(
                    title="محللة بيانات", organization="شركة الأفق",
                    dates="2022 – الآن",
                    bullets=["بناء لوحات بيانات باستخدام Power BI لفريق المبيعات"]
                ),
            ]),
            ResumeSection(heading="المهارات", kind="list",
                          items=["تحليل البيانات", "SQL"]),
        ]
    )
