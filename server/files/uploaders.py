"""File upload handlers for Supabase Storage integration."""

import os
import typing
import mimetypes
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from pathlib import Path

# Supabase configuration (set via Django settings environment)
# SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY
# should be configured in Django settings/env vars

# Supabase client - initialized lazily or via provided client
# supabase_client = None

# Allowed file types
ALLOWED_FILE_TYPES = [
    'application/pdf',
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/msword',
    'image/jpeg',
    'image/png',
    'image/gif',
    'image/webp',
    'text/csv',
    'application/json',
]

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB


def sanitize_filename(filename: str) -> str:
    """Sanitize filename to prevent path traversal and security issues."""
    import re
    
    # Remove path separators and dangerous characters
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', filename)
    
    # Limit length
    if len(safe) > 255:
        name, ext = safe[:200], safe[200:]
        safe = name + ext
    
    # Ensure filename is not empty
    if not safe.strip():
        safe = f"file_{datetime.utcnow().timestamp()}"
    
    return safe


def validate_file(file_data: bytes, filename: str) -> Tuple[bool, str]:
    """
    Validate a file before upload.
    
    Returns:
        (is_valid, reason) tuple
    """
    # Check file size
    if len(file_data) > MAX_FILE_SIZE:
        return False, f"File too large: {len(file_data) / (1024*1024):.1f}MB (max: 10MB)"
    
    # Check file type
    guessed_type, _ = mimetypes.guess_type(filename)
    
    if guessed_type and guessed_type not in ALLOWED_FILE_TYPES:
        # Allow if extension is recognized even if mime type differs
        allowed_extensions = [ext.lstrip('.') for ext in ALLOWED_FILE_TYPES]
        file_ext = os.path.splitext(filename)[1].lower()
        if file_ext and file_ext.lstrip('.') not in allowed_extensions:
            return False, f"File type not allowed: {guessed_type}"
    
    return True, "Valid file"


def get_allowed_file_types() -> typing.List[str]:
    """Get list of allowed file types for upload."""
    return ALLOWED_FILE_TYPES.copy()


def get_max_file_size() -> int:
    """Get maximum allowed file size in bytes (10MB default)."""
    return MAX_FILE_SIZE


def upload_file_to_supabase(supabase_client, file_data: bytes, filename: str,
                            bucket: str = "documents") -> Dict[str, Any]:
    """
    Upload a file to Supabase Storage.
    
    Args:
        supabase_client: Initialized Supabase client
        file_data: Raw file bytes
        filename: Original filename
        bucket: Storage bucket name
    
    Returns:
        dict with upload results including URL and metadata
    """
    # Sanitize filename
    safe_filename = sanitize_filename(filename)
    
    # Generate unique path with timestamp
    from datetime import datetime
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    name, ext = os.path.splitext(safe_filename)
    unique_path = f"uploads/{timestamp}_{name}{ext}"
    
    try:
        # Upload file
        supabase_client.storage.from_(bucket).upload(
            unique_path,
            file_data,
        )
        
        # Get public URL
        url = supabase_client.storage.from_(bucket).get_public_url(unique_path)
        
        return {
            "success": True,
            "filename": safe_filename,
            "original_filename": filename,
            "path": unique_path,
            "url": url,
            "bucket": bucket,
            "size": len(file_data),
            "uploaded_at": datetime.utcnow().isoformat(),
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "filename": filename,
        }