from pydantic import BaseModel


class ProcessedData(BaseModel):
    resume_text: str
    job_text: str
