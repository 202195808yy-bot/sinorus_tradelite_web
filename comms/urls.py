from django.urls import path
from . import views

app_name = "comms"

urlpatterns = [
    path("chats/", views.ChatListView.as_view(), name="chats"),
    path("tasks/", views.TasksCenterView.as_view(), name="tasks"),
    path("translate/", views.TranslatePreviewView.as_view(), name="translate_preview"),
]
