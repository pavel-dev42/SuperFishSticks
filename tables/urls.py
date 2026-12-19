from django.urls import path

from . import mvp, technical, views

urlpatterns = [
    path("", views.index),
    path("api/tables/<slug:name>/", views.rows),
    path("api/tables/<slug:name>/export/", views.export),
    path("api/mvp/overview/", mvp.overview),
    path("api/mvp/recommendations/", mvp.recommendations),
    path("api/mvp/recommendations/export/", mvp.recommendations_export),
    path("api/mvp/models/", mvp.models),
    path("api/mvp/scenarios/", mvp.scenarios),
    path("api/mvp/weekly/", mvp.weekly),
    path("api/mvp/checks/", mvp.checks),
    path("api/mvp/future/", mvp.future),
    path("api/mvp/future/export/", mvp.future_export),
    path("api/mvp/metrics-daily/", mvp.metrics_daily),
    path("api/mvp/seller/", technical.seller),
    path("api/mvp/upload/", technical.upload),
    path("api/mvp/upload/status/<str:job_id>/", technical.upload_status),
    path("api/mvp/logs/", technical.logs),
    path("api/mvp/logs/export/", technical.logs_export),
]
