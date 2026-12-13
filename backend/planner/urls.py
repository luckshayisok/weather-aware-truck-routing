from django.urls import path

from . import views

urlpatterns = [
    path("health", views.HealthView.as_view(), name="health"),
    path("geocode", views.GeocodeView.as_view(), name="geocode"),
    path("plan", views.PlanView.as_view(), name="plan"),
    path("trips", views.TripView.as_view(), name="trips"),
    path("trips/<str:trip_id>/assess", views.AssessView.as_view(), name="trip-assess"),
    path("heatmap/<str:corridor_id>", views.HeatmapView.as_view(), name="heatmap"),
]
