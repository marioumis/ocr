from PIL import Image
from pdf2image import convert_from_bytes
from exception.ocr_exception import FileConversionException
import numpy as np
import io

class FileService:

    def to_pil_pages(self, file_bytes: bytes, filename: str) -> list:
        try:
            if filename.lower().endswith(".pdf"):
                return convert_from_bytes(file_bytes, dpi=150)
            else:
                return [Image.open(io.BytesIO(file_bytes)).convert("RGB")]
        except Exception as e:
            raise FileConversionException(
                f"Could not convert file '{filename}' to image: {str(e)}"
            )