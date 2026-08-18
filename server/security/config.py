"""
Security configuration and utilities for the AI chatbot.

Core principle (Phase 20): API keys never reach the frontend.
Browser communicates only with Django backend; all secrets stay server-side.
"""

# API Key Configuration
# -------------------
# All API keys must be kept server-side. Never embed in templates, JS, or frontend code.

# Environment variables (set in production, .env for development)
# - GROQ_API_KEY: Groq API key (backend only)
# - SUPABASE_URL: Supabase project URL (can be frontend-safe)
# - SUPABASE_ANON_KEY: Supabase anonymous key (safe for frontend)
# - SUPABASE_SERVICE_ROLE_KEY: Supabase service role key (backend only - for server operations)

# Recommended .env structure:
# # Backend-accessible (all environments)
# GROQ_API_KEY=your_groq_key_here
# SUPABASE_SERVICE_ROLE_KEY=your_service_role_key
#
# # Frontend-safe (can be committed to repo)
# SUPABASE_URL=https://your-project.supabase.co
# SUPABASE_ANON_KEY=your_anon_key_here


# API Key Validation
def validate_groq_key(key):
    """
    Validate a Groq API key format.
    
    In production, this would make a test API call.
    For V1, performs basic format validation.
    """
    if not key:
        return False, "API key is empty"
    
    # Groq keys typically start with 'sk-' or similar patterns
    # This is a basic check - real validation requires API call
    if len(key) < 20:
        return False, "API key too short"
    
    return True, "Key format valid"


# Security Headers Middleware (Django)
# Add these headers to all responses via MIDDLEWARE


# Content Security Policy guidelines
CSP_GUIDELINES = {
    "default_src": ["'self'"],
    "script_src": ["'self'"],
    "style_src": ["'self'", "'unsafe-inline'"],
    "img_src": ["'self'", "data:", "https:"],
    "connect_src": ["'self'"],
    "font_src": ["'self'"],
    "frame_ancestors": ["'self'"],
    "base_uri": ["'self'"],
}


# Rate Limit Configuration (refer to config/rate_limits.py)
RATE_LIMIT_CONFIG = {
    "enable_django_rate_limits": True,
    "enable_ip_limits": True,
    "max_failures_before_captcha": 5,
}


# Input Validation Helpers
def sanitize_user_input(user_input):
    """
    Sanitize user input to prevent injection attacks.
    
    Strips potentially dangerous characters while preserving
    legitimate conversation content.
    """
    import re
    
    if not user_input:
        return user_input
    
    # Remove null bytes
    user_input = user_input.replace('\x00', '')
    
    # Basic HTML/script tag stripping (not comprehensive, use bleach in production)
    user_input = re.sub(r'<script[^>]*>.*?</script>', '', user_input, flags=re.IGNORECASE)
    user_input = re.sub(r'<[^>]+>', '', user_input)
    
    # Control character removal
    user_input = re.sub(r'[\x00-\x1f\x7f]', '', user_input)
    
    return user_input.strip()


# Allowed file types for uploads (Phase 19)
ALLOWED_FILE_TYPES = [
    'application/pdf',
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-word.document.macroEnabled.12',
    'image/jpeg',
    'image/png',
    'image/gif',
    'image/webp',
    'text/csv',
    'application/json',
]

# Maximum file sizes (Phase 19)
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
MAX_IMAGE_DIMENSION = 2048  # pixels


# Conversation Ownership Enforcement
def check_conversation_ownership(conversation, user):
    """
    Verify that a user owns a conversation.
    
    Returns:
        (bool, str): (owned, reason)
    """
    if conversation.user_id != user.id:
        return False, "You do not own this conversation"
    return True, ""


# API Key Exposure Protection
# ==========================
# CRITICAL: These must NEVER be included in API responses sent to the frontend

# ❌ NEVER do this in API views:
# return {"groq_api_key": GROQ_API_KEY, ...}

# ✅ ALWAYS do this instead:
# return {"response": ..., "model": ..., "tokens": ...}


# Secure Header Recommendations
SECURE_HEADERS = {
    "X_content_type_options": "nosniff",
    "X_frame_options": "DENY",
    "X_xss_protection": "1; mode=block",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


# Data Privacy Settings
DATA_PRIVACY = {
    "mask_sensitive_data": True,
    "log_conversation_content": False,  # Log metadata only, not content
    "retain_conversations_weeks": 90,  # Default retention period
    "allow_user_data_export": True,
}


# Export Data Format (Phase 35 - user data export)
EXPORT_FORMATS = {
    "conversations_csv": ["id", "title", "created_at", "updated_at", "user_id"],
    "messages_json": ["id", "role", "content", "created_at", "model", "token_count"],
    "memories_json": ["id", "content", "type", "importance", "created_at"],
}


# Failed Authentication Tracking
FAILED_AUTH_LIMIT = 5  # Lockout after 5 failed attempts
FAILED_AUTH_RESET_HOURS = 1  # Reset after 1 hour