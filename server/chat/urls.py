from django.urls import path
from .views import ChatViewSet

urlpatterns = [
    path("chat/<int:pk>/messages/", ChatViewSet.as_view({"get": "messages"})),
    path("chat/<int:pk>/send/", ChatViewSet.as_view({"post": "send"})),
    path("chat/<int:pk>/stream/", ChatViewSet.as_view({"post": "stream"})),
    path("chat/<int:pk>/regenerate/", ChatViewSet.as_view({"post": "regenerate"})),
    path("chat/<int:pk>/edit/", ChatViewSet.as_view({"post": "edit"})),
]