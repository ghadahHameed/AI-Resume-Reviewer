"""A resume organized into sections, so it can be laid out properly.

The same model is what Gemini fills in, what the API returns for the
preview, and what the client sends back to /generate-resume.
"""

from typing import Literal

from pydantic import BaseModel, Field


class ResumeEntry(BaseModel):
    """One job, degree, project, etc."""

    title: str = Field(
        default="",
        description="Job title, degree or project name, copied exactly"
    )
    organization: str = Field(
        default="",
        description="Company, university or client, copied exactly"
    )
    location: str = Field(default="", description="Copied exactly")
    dates: str = Field(default="", description="Copied exactly")
    bullets: list[str] = Field(
        default_factory=list,
        description="Each bullet as one complete sentence, copied exactly"
    )


class ResumeSection(BaseModel):

    heading: str = Field(description="The section heading, copied exactly")

    kind: Literal["paragraph", "list", "entries"] = Field(
        description=(
            "paragraph: free text such as a summary; "
            "list: short items such as skills or languages; "
            "entries: jobs, education, projects and similar"
        )
    )

    text: str = Field(default="", description="For paragraph sections")
    items: list[str] = Field(default_factory=list,
                             description="For list sections")
    entries: list[ResumeEntry] = Field(default_factory=list,
                                       description="For entries sections")


class StructuredResume(BaseModel):

    name: str = Field(description="The candidate's full name")
    headline: str = Field(
        default="",
        description="A title under the name, only if the resume has one"
    )
    contact: list[str] = Field(
        default_factory=list,
        description="Email, phone, city, links: one item each"
    )
    sections: list[ResumeSection] = Field(default_factory=list)
