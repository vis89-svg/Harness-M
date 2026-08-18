"""File processors for extracting text from various formats for RAG."""

import os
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
        """Process PDF file and extract text."""
        if not PDF_AVAILABLE:
            raise ImportError("pdfplumber not installed. pip install pdfplumber")
        
        text = ""
        chunks = []
        page_count = 0
        
        try:
            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)
                
                for i, page in enumerate(pdf.pages):
                    try:
                        page_text = page.extract_text()
                        if page_text:
                            text += page_text + "\n"
                            
                            # Create chunks of ~2000 characters
                            if len(text) >= 2000:
                                chunks.append({
                                    "text": text[-2000:],
                                    "source": file_path,
                                    "page": i + 1,
                                    "chunk_index": len(chunks),
                                })
                                text = ""  # Reset for next chunk
                    except Exception:
                        continue
                        
        except Exception as e:
            raise Exception(f"Error processing PDF: {e}")
        
        # Add remaining text
        if text.strip():
            chunks.append({
                "text": text.strip(),
                "source": file_path,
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