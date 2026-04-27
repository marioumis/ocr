from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import JSONResponse, StreamingResponse
from service.ocr_service  import OcrService
from dto.ocr_response     import OcrErrorResponse
from exception.ocr_exception import OcrProcessingException
import json
import io

router     = APIRouter(prefix="/ocr", tags=["OCR"])
ocr_service = OcrService()

@router.post("/process")
async def process_document(
    file:   UploadFile = File(...),
    fields: str        = Form(...)
):
    try:
        field_list = json.loads(fields)
    except json.JSONDecodeError:
        return JSONResponse(
            status_code=400,
            content=OcrErrorResponse(
                error="Invalid fields format",
                detail='Expected a JSON array like [{"word": "...", "replacement": "..."}]'
            ).dict()
        )

    try:
        file_bytes = await file.read()
        docx_bytes, matched = ocr_service.process(file_bytes, file.filename, field_list)

        if not matched:
            return JSONResponse(
                status_code=200,
                content=OcrErrorResponse(
                    error="No matching words found",
                    detail="The document was processed but none of the provided words were found in it."
                ).dict()
            )

        return StreamingResponse(
            io.BytesIO(docx_bytes),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": "attachment; filename=output.docx"}
        )

    except OcrProcessingException as e:
        return JSONResponse(
            status_code=500,
            content=OcrErrorResponse(error=e.message, detail=e.detail).dict()
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content=OcrErrorResponse(error=str(e)).dict()
        )