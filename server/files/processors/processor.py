"""File processors for extracting text from various formats for RAG."""

import os
import re
from typing import Dict, Any, List, Optional
from pathlib import Path

# Try to import optional dependencies
try:
    import pdfplumber
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False


class FileProcessor:
    """Process uploaded files and extract text content for RAG."""
    
    # Supported extensions and their processors
    PROCESSORS = {
        '.pdf': '_process_pdf',
        '.docx': '_process_docx',
        '.doc': '_process_docx',  # doc is similar to docx
        '.txt': '_process_txt',
        '.md': '_process_markdown',
        '.csv': '_process_csv',
        '.json': '_process_json',
        '.xlsx': '_process_xlsx',
    }
    
    def __init__(self):
        self.processed_count = 0
        self.chunk_count = 0
    
    def process(self, file_path: str, filename: str = None) -> Dict[str, Any]:
        """
        Process a file and extract text content.
        
        Args:
            file_path: Path to the file on disk
            filename: Original filename (for extension detection)
        
        Returns:
            dict with extracted text, chunks, and metadata
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")
        
        # Determine file extension
        ext = Path(file_path).suffix.lower()
        if not ext:
            ext = Path(filename).suffix.lower() if filename else ""
        
        # Get processor method
        processor_method = self.PROCESSORS.get(ext)
        if not processor_method:
            raise ValueError(f"Unsupported file type: {ext}")
        
        # Call the appropriate processor
        processor = getattr(self, processor_method, None)
        if not processor:
            raise ValueError(f"Processor not implemented for {ext}")
        
        return processor(file_path)
    
    def _process_pdf(self, file_path: str) -> Dict[str, Any]:
        """Process PDF file and extract text with page references.

        Pages containing real tables are emitted as "TABLE row:" lines that
        keep every cell including unit headers (e.g. "Amount (₹ lakh)")
        attached to the row, so downstream consumers never lose column
        units. Prose is extracted alongside with page markers.
        """
        text_parts = []
        chunks = []
        page_count = 0

        try:
            if PDF_AVAILABLE:
                with pdfplumber.open(file_path) as pdf:
                    page_count = len(pdf.pages)
                    for i, page in enumerate(pdf.pages):
                        part_lines = []
                        try:
                            table = page.extract_table()
                            if table and len(table) >= 2:
                                for row in table:
                                    cells = [
                                        (c or "").strip().replace("|", "/")
                                        for c in row
                                    ]
                                    if any(cells):
                                        part_lines.append(
                                            "TABLE row: " + " | ".join(cells)
                                        )
                        except Exception:
                            pass
                        try:
                            page_text = page.extract_text()
                        except Exception:
                            page_text = None
                        if page_text and page_text.strip():
                            if part_lines:
                                part_lines.append("---")
                                part_lines.append(page_text)
                            else:
                                part_lines.append(page_text)
                        if part_lines:
                            text_parts.append(
                                f"[Page {i + 1}]\n" + "\n".join(part_lines)
                            )
            else:
                from pypdf import PdfReader

                reader = PdfReader(file_path)
                page_count = len(reader.pages)
                for i, page in enumerate(reader.pages):
                    try:
                        page_text = page.extract_text(
                            extraction_mode="layout"
                        ) or ""
                    except Exception:
                        page_text = page.extract_text() or ""
                    if page_text.strip():
                        text_parts.append(f"[Page {i + 1}]\n{page_text}")
        except Exception as e:
            raise Exception(f"Error processing PDF: {e}")

        text = "\n\n".join(text_parts)

        # Create chunks of ~2000 characters with page references
        current_chunk = ""
        current_pages = set()
        for part in text_parts:
            if len(current_chunk) + len(part) > 2000 and current_chunk:
                chunks.append({
                    "text": current_chunk,
                    "source": file_path,
                    "pages": sorted(current_pages),
                    "chunk_index": len(chunks),
                })
                current_chunk = part
                current_pages = {
                    int(m) for m in re.findall(r"\[Page (\d+)\]", part)
                }
            else:
                current_chunk += ("\n\n" if current_chunk else "") + part
                current_pages.update(
                    int(m) for m in re.findall(r"\[Page (\d+)\]", part)
                )
        if current_chunk.strip():
            chunks.append({
                "text": current_chunk,
                "source": file_path,
                "pages": sorted(current_pages),
                "chunk_index": len(chunks),
            })

        self.processed_count += 1
        self.chunk_count += len(chunks)

        return {
            "full_text": text,
            "chunks": chunks,
            "extension": ".pdf",
            "page_count": page_count,
            "success": True,
        }
    
    def _process_docx(self, file_path: str) -> Dict[str, Any]:
        """Process DOCX file and extract text."""
        if not DOCX_AVAILABLE:
            raise ImportError("python-docx not installed. pip install python-docx")
        
        try:
            doc = Document(file_path)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            
            # Create chunks
            chunks = []
            if len(text) > 2000:
                chunks.append({
                    "text": text[:2000],
                    "source": file_path,
                })
                chunks.append({
                    "text": text[2000:],
                    "source": file_path,
                })
            else:
                chunks.append({
                    "text": text,
                    "source": file_path,
                })
            
            self.processed_count += 1
            self.chunk_count += len(chunks)
            
            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".docx",
                "success": True,
            }
            
        except Exception as e:
            raise Exception(f"Error processing DOCX: {e}")
    
    def _process_txt(self, file_path: str) -> Dict[str, Any]:
        """Process TXT file and extract text."""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
            
            # Create chunks
            chunks = []
            if len(text) > 2000:
                chunks.append({
                    "text": text[:2000],
                    "source": file_path,
                })
                chunks.append({
                    "text": text[2000:],
                    "source": file_path,
                })
            else:
                chunks.append({
                    "text": text,
                    "source": file_path,
                })
            
            self.processed_count += 1
            self.chunk_count += len(chunks)
            
            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".txt",
                "success": True,
            }
            
        except Exception as e:
            raise Exception(f"Error processing TXT: {e}")
    
    def _process_markdown(self, file_path: str) -> Dict[str, Any]:
        """Process Markdown file and extract text."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
            
            # Basic markdown stripping (remove headers, bold, etc.)
            import re
            # Remove headers (# ## ###)
            text = re.sub(r'^#+\s+', '', text, flags=re.MULTILINE)
            # Remove bold/italic markers
            text = re.sub(r'\*\*([^\*]+)\*\*', r'\1', text)
            text =  re.sub(r'\*([^\*]+)\*', r'\1', text)
            
            # Create chunks
            chunks = []
            if len(text) > 2000:
                chunks.append({
                    "text": text[:2000],
                    "source": file_path,
                })
                chunks.append({
                    "text": text[2000:],
                    "source": file_path,
                })
            else:
                chunks.append({
                    "text": text,
                    "source": file_path,
                })
            
            self.processed_count += 1
            self.chunk_count += len(chunks)
            
            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".md",
                "success": True,
            }
            
        except Exception as e:
            raise Exception(f"Error processing Markdown: {e}")
    
    def _process_csv(self, file_path: str) -> Dict[str, Any]:
        """Process CSV file and extract structured data."""
        try:
            import csv
            rows = []
            headers = []
            
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                reader = csv.reader(f)
                headers = next(reader, [])  # First row as headers
                for row in reader:
                    rows.append(row)
            
            # Create text representation
            text = "CSV Data:\n"
            if headers:
                text += "Headers: " + " | ".join(headers) + "\n"
            for row in rows[:50]:  # Limit to first 50 rows
                text += "Row: " + " | ".join(str(cell) for cell in row) + "\n"
            
            # Create single chunk for CSV
            chunks = [
                {
                    "text": text,
                    "source": file_path,
                    "type": "csv",
                    "headers": headers,
                    "row_count": len(rows),
                }
            ]
            
            self.processed_count += 1
            self.chunk_count += len(chunks)
            
            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".csv",
                "success": True,
            }
            
        except Exception as e:
            raise Exception(f"Error processing CSV: {e}")
    
    def _process_json(self, file_path: str) -> Dict[str, Any]:
        """Process JSON file and extract structured data."""
        try:
            import json
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Convert to text representation
            text = f"JSON Data:\n{json.dumps(data, indent=2)[:5000]}"
            
            # Create single chunk
            chunks = [
                {
                    "text": text,
                    "source": file_path,
                    "type": "json",
                    "success": True,
                }
            ]
            
            self.processed_count += 1
            self.chunk_count += len(chunks)
            
            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".json",
                "success": True,
            }
            
        except Exception as e:
            raise Exception(f"Error processing JSON: {e}")

    def _process_xlsx(self, file_path: str) -> Dict[str, Any]:
        """Process XLSX file and extract structured data (openpyxl)."""
        try:
            import openpyxl

            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                parts.append(f"Sheet: {ws.title}")
                max_row = min(ws.max_row or 0, 200)
                for row in ws.iter_rows(min_row=1, max_row=max_row):
                    values = [
                        str(cell.value) if cell.value is not None else ""
                        for cell in row
                    ]
                    if any(v.strip() for v in values):
                        parts.append(" | ".join(values))

            text = "\n".join(parts)
            chunks = [
                {
                    "text": text[:5000],
                    "source": file_path,
                    "type": "xlsx",
                    "row_count": len(parts) - len(wb.worksheets),
                }
            ]

            self.processed_count += 1
            self.chunk_count += len(chunks)

            return {
                "full_text": text,
                "chunks": chunks,
                "extension": ".xlsx",
                "success": True,
            }
        except Exception as e:
            raise Exception(f"Error processing XLSX: {e}")