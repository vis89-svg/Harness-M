from django.urls import path
from .views import ObservabilityViewSet

urlpatterns = [
    path("", ObservabilityViewSet.as_view({"get": "list"})),
    path("stats/", ObservabilityViewSet.as_view({"get": "stats"})),
    path("costs/", ObservabilityViewSet.as_view({"get": "costs"})),
]