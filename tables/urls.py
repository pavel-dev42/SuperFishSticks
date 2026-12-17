from django.urls import path

from . import views

urlpatterns = [
    path("", views.index),
    path("api/tables/<slug:name>/", views.rows),
    path("api/tables/<slug:name>/export/", views.export),
]
