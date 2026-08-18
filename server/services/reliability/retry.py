"""Retry reliability handler for transient failures."""

import time
import random
from functools import wraps


class RetryHandler:
    """Handler for retrying transient failures."""
    
    @staticmethod
    def retry(max_attempts=3, delay=1.0, backoff=2, 
              allowed_exceptions=(Exception,), 
              give_up_on=None):
        """
        Create a retry decorator.
        
        Args:
            max_attempts: Maximum number of attempts (including first)
            delay: Initial delay in seconds
            backoff: Multiplier for delay on each retry
            allowed_exceptions: Tuple of exceptions that trigger retry
            give_up_on: Exception type after which to give up (even if within max_attempts)
        
        Returns:
            Decorator function
        """
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                last_exception = None
                
                for attempt in range(1, max_attempts + 1):
                    try:
                        return func(*args, **kwargs)
                    except give_up_on as e:
                        # Give up immediately on specified exception
                        raise
                    except allowed_exceptions as e:
                        last_exception = e
                        
                        # Don't retry on last attempt
                        if attempt >= max_attempts:
                            break
                        
                        # Calculate delay with backoff and jitter
                        current_delay = delay * (backoff ** (attempt - 1))
                        jitter = random.uniform(0, 0.5 * current_delay)
                        total_delay = current_delay + jitter
                        
                        # Sleep before retry
                        time.sleep(total_delay)
                    except Exception as e:
                        # Unexpected exception, don't retry
                        raise
                
                # If we got here, all attempts failed
                raise last_exception
            
            return wrapper
        return decorator


def retry(max_attempts=3, delay=1.0, backoff=2,
          allowed_exceptions=(Exception,), give_up_on=None):
    """
    Convenience function to create a retry decorator.
    
    Args:
        Same as RetryHandler.retry()
    
    Returns:
        Decorator
    """
    return RetryHandler.retry(max_attempts, delay, backoff, 
                              allowed_exceptions, give_up_on)