
from django.urls import path
from . import views

urlpatterns = [
    path('broken/', views.orders_broken, name='orders-broken'),
    path('fixed/', views.orders_fixed, name='orders-fixed'),
]
