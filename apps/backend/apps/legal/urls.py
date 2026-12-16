from django.urls import path

from .views import (
    AdminLegalDocumentUpdateView,
    AdminLegalOverviewView,
    AdminPostSaleContactUpdateView,
    PublicLegalDocumentView,
)

urlpatterns = [
    path("legal/<str:slug>", PublicLegalDocumentView.as_view(), name="legal-document-detail"),
    path("legal/<str:slug>/", PublicLegalDocumentView.as_view()),
    path("admin/legal", AdminLegalOverviewView.as_view(), name="admin-legal-overview"),
    path("admin/legal/", AdminLegalOverviewView.as_view()),
    path(
        "admin/legal/documents/<str:slug>",
        AdminLegalDocumentUpdateView.as_view(),
        name="admin-legal-document-update",
    ),
    path("admin/legal/documents/<str:slug>/", AdminLegalDocumentUpdateView.as_view()),
    path(
        "admin/legal/contact",
        AdminPostSaleContactUpdateView.as_view(),
        name="admin-legal-contact-update",
    ),
    path("admin/legal/contact/", AdminPostSaleContactUpdateView.as_view()),
]
