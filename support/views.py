
from support.langchain_agents import run_support_agent_langchain
from support.models import Conversation, Message
from django.shortcuts import render, get_object_or_404
import json
from django.http import JsonResponse, StreamingHttpResponse
import time
from orders.models import Order
from support.agents import run_support_agent
from support.event_queue import subscribe, unsubscribe, publish
from django.contrib.admin.views.decorators import staff_member_required


def chat(request, order_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        user_message = data.get("message")

        if not user_message:
            return JsonResponse({"error": "empty message"}, status=400)
        
        order = get_object_or_404(Order, id=order_id, user=request.user)
        
        conversation, created = Conversation.objects.get_or_create(user=request.user, order=order)

        Message.objects.create(conversation=conversation, role="user", content=user_message)
        publish(conversation.id, {"type": "user_message", "message": user_message})
        #send user message &conversation msg to llm
        #reply = run_support_agent(user_message, conversation.id, order.id, request.user.id)

        reply = run_support_agent_langchain(user_message, conversation.id, order.id, request.user.id)
        #store the llm reply
        Message.objects.create(conversation=conversation, role="agent", content=reply)

        # time.sleep(5)
        return JsonResponse({"reply": reply})

@staff_member_required  #the staff members only see the dashboard not for others to see
def dashboard(request): #conversation listing
    conversations = Conversation.objects.all().order_by("-created_at")
    print("conversations==>", conversations)
    context = {
        'conversations': conversations,
    }
    return render(request, "support/dashboard.html", context)


@staff_member_required 
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    messages = conversation.messages.order_by("created_at")
    agentlogs = conversation.agentlogs.order_by("created_at")
    print("conversation==>", conversation)
    print("messages", messages),
    print("agentlogs", agentlogs)
    context = {
        "conversation": conversation,
        "messages": messages,
        "agentlogs": agentlogs
    }
    return render(request, "support/conversation_detail.html", context)

@staff_member_required 
def conversation_stream(request, conversation_id):
    def event_stream(conversation_id):
        q = subscribe(conversation_id)
        yield ": connected\n\n"

        try:
            while True:
                event = q.get() #wait for next event q

                yield f"data: {json.dumps(event)}\n\n"
        finally:
            unsubscribe(conversation_id, q)
    response = StreamingHttpResponse(event_stream(conversation_id), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response 
