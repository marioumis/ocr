from service.file_service     import FileService
from service.layout_service   import LayoutService
from service.document_service import DocumentService
from exception.ocr_exception  import OcrProcessingException


class OcrService:

    def __init__(self):
        self.file_service     = FileService()
        self.layout_service   = LayoutService()
        self.document_service = DocumentService()

    def process(self, file_bytes: bytes, filename: str, fields: list) -> tuple:
        try:
            pil_pages      = self.file_service.to_pil_pages(file_bytes, filename)
            pages_elements = []

            for pil_img in pil_pages:
                elements = self.layout_service.extract_structure(pil_img)
                elements = self.layout_service.inject_placeholders(elements, fields)
                pages_elements.append(elements)

            matched = any(
                self._has_field(elem)
                for page in pages_elements
                for elem in page
            )

            return self.document_service.build_docx(pages_elements), matched

        except Exception as e:
            raise OcrProcessingException(
                message="OCR pipeline failed",
                detail=str(e)
            )

    def _has_field(self, elem: dict) -> bool:
        if elem["type"] == "text":
            return any(w.get("is_field") for w in elem["words"])
        if elem["type"] == "text_columns":
            return any(w.get("is_field") for col in elem["columns"] for w in col)
        if elem["type"] == "table":
            return any(c.get("is_field") for row in elem["rows"] for c in row)
        return False
