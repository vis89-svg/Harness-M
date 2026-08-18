"""Observability API views for usage analytics."""

from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.decorators import action

from .services import ObservabilityService


class ObservabilityViewSet(viewsets.ViewSet):
    """View usage records and analytics."""
    
    permission_classes = [permissions.IsAuthenticated]
    service = ObservabilityService()
    
    def list(self, request):
        """List recent usage records for the current user."""
        records = self.service.get_recent_records(
            user=request.user,
            limit=int(request.query_params.get("limit", 100)),
        )
        return Response([r.to_summary() for r in records])
    
    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Get usage statistics by model."""
        days = int(request.query_params.get("days", 30))
        stats = self.service.get_stats_by_model(days=days)
        return Response(stats)
    
    @action(detail=False, methods=["get"])
    def costs(self, request):
        """Get cost estimates."""
        days = int(request.query_params.get("days", 30))
        costs = self.service.get_cost_estimate(days=days)
        return Response(costs)