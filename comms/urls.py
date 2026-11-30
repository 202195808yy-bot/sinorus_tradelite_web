from django.urls import path
from . import views

app_name = "comms"

urlpatterns = [
    path("tasks/", views.TasksCenterView.as_view(), name="tasks"),
]
