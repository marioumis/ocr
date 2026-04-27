from pydantic import BaseModel
from typing import List

class FieldMapping(BaseModel):
    word:        str   # original word to find in the document
    replacement: str   # becomes {{replacement}} in the docx

class OcrProcessRequest(BaseModel):
    fields: List[FieldMapping]