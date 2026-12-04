from django.urls import path

from apps.chatbot.views import ChatMessageView, ChatUsageView

urlpatterns = [
    path("chat/messages", ChatMessageView.as_view(), name="chat-messages"),
    path("chat/messages/", ChatMessageView.as_view()),
    path("chat/usage", ChatUsageView.as_view(), name="chat-usage"),
    path("chat/usage/", ChatUsageView.as_view()),
]
