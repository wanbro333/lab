from django.urls import path
from . import views

urlpatterns = [
    path("colleges/", views.list_colleges),
    path("colleges/<int:college_id>/research-groups/", views.list_research_groups),
    path("csrf/", views.csrf),
    path("me/", views.me),
    path("login/", views.sign_in),
    path("logout/", views.sign_out),
]
