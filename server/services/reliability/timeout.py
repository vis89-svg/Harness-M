"""Timeout reliability handler for AI API calls."""

import signal
from functools import wraps


class TimeoutError(Exception):
    """Custom timeout exception"""
    pass


def _raise_timeout(signum, frame):
    """Signal handler to raise timeout"""
    raise TimeoutError("AI API call timed out")


def timeout(seconds=30, error_message="AI API call timed out"):
    """
    Decorator to set a timeout on a function call.

    Uses SIGALRM on Unix platforms. On Windows (no SIGALRM), the
    timeout wrapping is skipped and the function runs as-is.

    Usage:
        @timeout(seconds=30)
        def my_function():
            ...
    """
    if not hasattr(signal, "SIGALRM"):
        # Windows: no SIGALRM support, skip timeout wrapping
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                return func(*args, **kwargs)
            return wrapper
        return decorator

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Set alarm signal
            old_handler = signal.signal(signal.SIGALRM, _raise_timeout)
            signal.alarm(seconds)
            try:
                result = func(*args, **kwargs)
                signal.alarm(0)  # Cancel alarm
                return result
            except TimeoutError:
                signal.alarm(0)
                raise TimeoutError(error_message)
            finally:
                # Ensure alarm is cancelled
                try:
                    signal.alarm(0)
                except ValueError:
                    pass
                # Restore original handler
                signal.signal(signal.SIGALRM, old_handler)
        return wrapper
    return decorator