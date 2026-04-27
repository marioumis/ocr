class OcrProcessingException(Exception):
    def __init__(self, message: str, detail: str = None):
        self.message = message
        self.detail  = detail
        super().__init__(message)

class FileConversionException(Exception):
    def __init__(self, message: str):
        super().__init__(message)

class LayoutDetectionException(Exception):
    def __init__(self, message: str):
        super().__init__(message)