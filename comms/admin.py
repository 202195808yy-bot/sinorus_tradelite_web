from django.contrib import admin
from .models import Message, MessageThread, Notification, ThreadParticipant

admin.site.register(MessageThread)
admin.site.register(ThreadParticipant)
admin.site.register(Message)
admin.site.register(Notification)
