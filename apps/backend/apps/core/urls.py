from django.urls import path

from .views import (
    AdminSiteConfigView,
    HealthView,
    PublicSiteConfigView,
    ScheduledTasksView,
)

urlpatterns = [
    path("health", HealthView.as_view(), name="health"),
    path("site-config", PublicSiteConfigView.as_view(), name="site-config"),
    path("site-config/", PublicSiteConfigView.as_view()),
    path("admin/site-config", AdminSiteConfigView.as_view(), name="admin-site-config"),
    path("admin/site-config/", AdminSiteConfigView.as_view()),
    path(
        "internal/run-scheduled-tasks",
        ScheduledTasksView.as_view(),
        name="run-scheduled-tasks",
    ),
]
