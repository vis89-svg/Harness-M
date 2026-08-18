"""Observability tracking for the AI chatbot.

Tracks: provider, model, input tokens, output tokens, latency, errors,
tool calls, fallbacks - allowing analysis of model usage and costs.
"""

import time
from typing import Optional, Dict, Any, List
from django.db import models


class UsageRecord(models.Model):
    """Model to track API usage and performance."""
    
    # Timing
    timestamp = models.DateTimeField(auto_now_add=True)
    latency_ms = models.IntegerField(null=True, blank=True)
    
    # Provider and model
    provider = models.CharField(max_length=50, default="groq")
    model = models.CharField(max_length=100, default="openai/gpt-oss-20b")
    
    # Token counts
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)
    
    # Error tracking
    error_type = models.CharField(max_length=50, null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)
    
    # Tool calls
    tool_calls = models.JSONField(null=True, blank=True, default=dict)
    
    # Fallback info
    used_fallback = models.BooleanField(default=False)
    fallback_provider = models.CharField(max_length=50, null=True, blank=True)
    
    # Conversation reference
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usage_records"
    )
    
    # User reference
    user = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    
    class Meta:
        ordering = ["-timestamp"]
        verbose_name = "Usage Record"
        verbose_name_plural = "Usage Records"
    
    def __str__(self):
        return f"{self.provider}:{self.model} @ {self.timestamp}"
    
    def to_summary(self) -> Dict[str, Any]:
        """Return a summary dict for analytics."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "provider": self.provider,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms": self.latency_ms,
            "error": self.error_message if self.error_type else None,
            "tool_calls": self.tool_calls if self.tool_calls else None,
            "fallback": self.used_fallback,
        }


class ObservabilityService:
    """Service for recording and retrieving observability data."""
    
    def __init__(self):
        pass
    
    def record_usage(
        self,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
        error: Optional[str] = None,
        tool_calls: Optional[List[Dict]] = None,
        used_fallback: bool = False,
        fallback_provider: Optional[str] = None,
        conversation=None,
        user=None,
    ) -> UsageRecord:
        """
        Record a usage event.
        
        Args:
            provider: AI provider name (groq, openrouter, ollama)
            model: Model name used
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            latency_ms: Response latency in milliseconds
            error: Error message if any
            tool_calls: List of tool call dicts
            used_fallback: Whether a fallback provider was used
            fallback_provider: Name of fallback provider if used
            conversation: Conversation instance
            user: User instance
        
        Returns:
            UsageRecord instance
        """
        from chat.models import Conversation
        
        record = UsageRecord.objects.create(
            provider=provider,
            model=model,
            conversation=conversation,
            user=user,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            latency_ms=latency_ms,
            error_type=type(error).__name__ if error else None,
            error_message=error,
            tool_calls=tool_calls,
            used_fallback=used_fallback,
            fallback_provider=fallback_provider,
        )

        return record
    
    def get_recent_records(
        self,
        conversation=None,
        user=None,
        limit: int = 100,
    ) -> List[UsageRecord]:
        """Get recent usage records with filters."""
        from chat.models import Conversation
        
        queryset = UsageRecord.objects.all()
        
        if conversation:
            queryset = queryset.filter(conversation=conversation)
        if user:
            queryset = queryset.filter(user=user)
        
        return list(queryset.order_by("-timestamp")[:limit])
    
    def get_stats_by_model(self, days: int = 30) -> Dict[str, Any]:
        """Get usage statistics grouped by model."""
        from datetime import timedelta
        from django.utils import timezone
        
        since = timezone.now() - timedelta(days=days)
        
        # Simple aggregation (in production would use Django aggregations)
        records = UsageRecord.objects.filter(timestamp__gte=since)
        
        stats = {}
        for record in records:
            model = record.model
            if model not in stats:
                stats[model] = {
                    "requests": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "avg_latency_ms": 0,
                    "errors": 0,
                }
            
            stats[model]["requests"] += 1
            stats[model]["input_tokens"] += record.input_tokens
            stats[model]["output_tokens"] += record.output_tokens
            stats[model]["total_tokens"] += record.total_tokens
            
            if record.latency_ms:
                stats[model]["avg_latency_ms"] = (
                    stats[model]["avg_latency_ms"] + record.latency_ms
                ) / 2  # Simplified running average
            
            if record.error_message:
                stats[model]["errors"] += 1
        
        # Calculate averages
        for model, s in stats.items():
            if s["requests"] > 0:
                s["avg_input_tokens"] = s["input_tokens"] / s["requests"]
                s["avg_output_tokens"] = s["output_tokens"] / s["requests"]
                s["avg_total_tokens"] = s["total_tokens"] / s["requests"]
                # Note: avg_latency_ms is already a running average, not truly averaged
        
        return stats
    
    def get_cost_estimate(self, days: int = 30) -> Dict[str, Any]:
        """Estimate costs based on usage records."""
        from django.utils import timezone
        from datetime import timedelta
        
        since = timezone.now() - timedelta(days=days)
        records = UsageRecord.objects.filter(timestamp__gte=since)
        
        # Cost per 1k tokens by model (approximate Groq pricing)
        cost_per_1k = {
            "openai/gpt-oss-20b": 0.00015,
            "openai/gpt-oss-120b": 0.0006,
            "groq/compound-mini": 0.00025,
        }
        
        total_cost = 0.0
        model_costs = {}
        
        for record in records:
            model = record.model
            if model not in model_costs:
                model_costs[model] = 0.0
            
            # Calculate cost: (total_tokens / 1000) * cost_per_1k
            if model in cost_per_1k:
                cost = (record.total_tokens / 1000) * cost_per_1k[model]
                model_costs[model] += cost
                total_cost += cost
        
        return {
            "period_days": days,
            "total_records": records.count(),
            "total_cost_usd": round(total_cost, 4),
            "model_costs": {k: round(v, 4) for k, v in model_costs.items()},
            "cost_per_1k_map": cost_per_1k,
        }