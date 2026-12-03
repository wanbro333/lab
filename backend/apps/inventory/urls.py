from django.urls import path
from . import views

urlpatterns = [
    path("items/", views.items, name="items"),
    path("stock/", views.stock, name="stock"),
    path("locations/", views.locations, name="inventory-locations"),
    path("inbound/", views.inbound, name="inventory-inbound"),
]
