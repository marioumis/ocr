from pydantic import BaseModel
from typing import List

class OcrProcessResponse(BaseModel):
    docxBase64: str
    fields: List[str]

class OcrErrorResponse(BaseModel):
    error: str
    detail: str = None