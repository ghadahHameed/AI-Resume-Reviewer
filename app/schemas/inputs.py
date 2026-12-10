from enum import Enum
from pydantic import BaseModel


class ResumeType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"


class JobType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    PDF = "pdf"
    DOCX = "docx"
    URL = "url"


class ResumeInput(BaseModel):
    file_type: ResumeType
    content: bytes


class JobInput(BaseModel):
    job_type: JobType
    content: bytes | str


class AnalysisInput(BaseModel):
    resume: ResumeInput
    job: JobInput