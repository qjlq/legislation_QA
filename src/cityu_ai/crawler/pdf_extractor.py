from dataclasses import dataclass
from typing import Optional, Tuple
import pdfplumber
from io import BytesIO


@dataclass(frozen=True)
class PDFExtractionResult:
    content: str
    extraction_tier: str = "pdf"
    page_count: int = 0
    metadata: dict = None
    diagnostic_notes: Tuple[str, ...] = ()
    
    def __post_init__(self):
        if self.metadata is None:
            object.__setattr__(self, 'metadata', {})


def extract_pdf_content(pdf_bytes: bytes) -> PDFExtractionResult:
    diagnostic_notes = []
    content_parts = []
    metadata = {}
    page_count = 0
    
    try:
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            page_count = len(pdf.pages)
            
            if pdf.metadata:
                metadata = dict(pdf.metadata)
            

            for i, page in enumerate(pdf.pages, 1):
                try:
                    text = page.extract_text()
                    if text and text.strip():
                        # 将页眉和内容合并为一个字符串
                        page_content = f"# Page {i}\n{text.strip()}"
                        content_parts.append(page_content)
                except Exception as e:
                    diagnostic_notes.append(f"Page {i} extraction error: {e}")
                    continue
            
    except Exception as e:
        # MAKE SURE pdf have R format
        if e.__class__.__name__ == 'PDFSyntaxError' or 'syntax' in str(e).lower():
            diagnostic_notes.append(f"PDF syntax error: {e}")
        else:
            diagnostic_notes.append(f"Unexpected error: {e}")
        return PDFExtractionResult(
            content="",
            extraction_tier="pdf-error",
            page_count=0,
            metadata={},
            diagnostic_notes=tuple(diagnostic_notes)
        )
    except Exception as e:
        diagnostic_notes.append(f"Unexpected error: {e}")
        return PDFExtractionResult(
            content="",
            extraction_tier="pdf-error",
            page_count=0,
            metadata={},
            diagnostic_notes=tuple(diagnostic_notes)
        )
    
    full_content = "\n\n".join(content_parts)
    
    return PDFExtractionResult(
        content=full_content,
        extraction_tier="pdf",
        page_count=page_count,
        metadata=metadata,
        diagnostic_notes=tuple(diagnostic_notes)
    )


def extract_pdf_from_file(filepath: str) -> PDFExtractionResult:
    with open(filepath, 'rb') as f:
        pdf_bytes = f.read()
    return extract_pdf_content(pdf_bytes)