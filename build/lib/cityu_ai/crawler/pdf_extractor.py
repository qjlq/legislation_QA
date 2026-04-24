from dataclasses import dataclass
from typing import Optional, Tuple
import pdfplumber
from io import BytesIO


@dataclass(frozen=True)
class PDFExtractionResult:
    """PDF提取结果，模拟MarkdownExtraction结构"""
    content: str
    extraction_tier: str = "pdf"
    page_count: int = 0
    metadata: dict = None
    diagnostic_notes: Tuple[str, ...] = ()
    
    def __post_init__(self):
        if self.metadata is None:
            object.__setattr__(self, 'metadata', {})


def extract_pdf_content(pdf_bytes: bytes) -> PDFExtractionResult:
    """
    从PDF字节数据中提取文本内容
    
    Args:
        pdf_bytes: PDF文件的字节数据
        
    Returns:
        PDFExtractionResult包含提取的文本和元数据
    """
    diagnostic_notes = []
    content_parts = []
    metadata = {}
    page_count = 0
    
    try:
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            page_count = len(pdf.pages)
            
            # 提取元数据
            if pdf.metadata:
                metadata = dict(pdf.metadata)
            
            # 逐页提取文本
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
            
            # 尝试提取表格（如果需要）
            # for i, page in enumerate(pdf.pages, 1):
            #     tables = page.extract_tables()
            #     if tables:
            #         diagnostic_notes.append(f"Page {i} has {len(tables)} tables")
    
    except Exception as e:
        # 检查是否为PDF语法错误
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
    """从文件路径提取PDF内容"""
    with open(filepath, 'rb') as f:
        pdf_bytes = f.read()
    return extract_pdf_content(pdf_bytes)