
from support.models import Conversation, Message
from django.shortcuts import render, get_object_or_404
import json
from django.http import  JsonResponse
import time 
from orders.models import Order
from support.agents import run_support_agent



def chat(request, order_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        user_message = data.get("message")

        if not user_message:
            return JsonResponse({"error": "empty message"}, status=400)
        
        order = get_object_or_404(Order, id=order_id, user=request.user)
        
        conversation, created = Conversation.objects.get_or_create(user=request.user, order=order)

        Message.objects.create(conversation=conversation, role="user", content=user_message)
        #send user message &conversation msg to llm
        reply = run_support_agent(user_message, conversation.id, order.id, request.user.id)
        #store the llm reply
        Message.objects.create(conversation=conversation, role="agent", content=reply)

        # time.sleep(5)
        return JsonResponse({"reply": reply})