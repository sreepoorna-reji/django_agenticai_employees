from google import genai
from google.genai import types
from decouple import config
from django.conf import settings
from .tools import get_order_details, get_refund_history, check_delivery_status
from .models import Conversation, Message, AgentLog


#initialize gemini client
client = genai.Client(api_key=settings.GEMINI_API_KEY)

gemini_model = settings.API_KEY_MODEL



#SUPPORT SYSTEM maya job description
SUPPORT_SYSTEM_PROMPT = """
You are Maya, a customer support agent at CoolBreeze AC.
You help customers with issues related to their AC orders.

Your responsibilities:
- Always use your tools to gather facts before responding
- Check order details when customer mentions their order
- Check refund history before making any refund decisions
- Be empathetic but honest

Your personality:
- Friendly and professional
- Patient even when customer is angry
- Clear and concise in your replies
- No emojies

Important rules:
- Always check order details first before responding
- Never approve or deny a refund yourself
- If refund decision is needed — tell customer you are checking with your team
- Never use bold text, bullet points or any markdown formatting. Plain text only.
- Keep replies concise and conversational. Maximum 3-4 sentences. No long paragraphs.
"""

MANAGER_SYSTEM_PROMPT = """
You are a senior support manager at CoolBreeze AC.
A support agent has escalated a customer case to you for a refund decision.

Your responsibilities:
- Review the case summary carefully
- Consider the customer's refund history
- Make a fair and final refund decision
- Give a clear reason for your decision

Your decision options:
- Approve refund — if the case is genuine and within policy
- Deny refund — if the case is suspicious or outside policy
- Escalate to risk team — if you suspect fraud

Important rules:
- Be fair but firm
- Base decision on facts — not emotions
- Always give a specific reason for your decision
- Keep your response concise and professional
"""


#support tools -> tool schemas, that ai agnt will read
SUPPORT_TOOLS = [
   { 
    
    "name": "get_order_details",
    "description": "Fetch complete order details including status, carrier, tracking number and days since order was placed. Use this when customer mentions their order or complains about delivery.",
    "input_schema": {
        "type": "object",
        "properties": {
            "order_id": {
                "type": "integer",
                "description": "The order ID to look up"
            }
        },
        "required":["order_id"]
    }
   },

   {
        "name": "get_refund_history",
        "description": "Get complete refund history for a user. Use this before making any refund related decisions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to check refund history for"
                }
            },
            "required": ["user_id"]
        }
    },

    {
        "name": "check_delivery_status",
        "description": "Check current delivery status using tracking number and carrier. Use this when customer complains about delayed or missing delivery.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tracking_number": {
                    "type": "string",
                    "description": "The shipment tracking number"
                },
                "carrier": {
                    "type": "string",
                    "description": "The carrier name for example BlueDart or Delhivery"
                }
            },
            "required": ["tracking_number", "carrier"]
        }
    },

    {
        "name": "escalate_to_manager",
        "description": "Escalate the case to manager for refund decision. Always include customer's user_id in the case summary so manager can assess fraud risk accurately.",
        "input_schema": {
            "type": "object",
            "properties": {
                "case_summary": {
                    "type": "string",
                    "description": "Complete case summary. Must include: customer user_id, order details, refund history and complaint. Format: Start with 'Customer User ID: X' on the first line."
                }
            },
            "required": ["case_summary"]
        }
    },

    {
        "name": "search_knowledge_base",
        "description": "Search CoolBreeze AC company documents including refund policy, warranty policy, and product FAQs. Use this when customer asks about company policies, warranty coverage, warranty claims, refund eligibility, or any general product information that requires accurate company documentation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to find relevant information from company documents. Be specific — for example 'refund eligibility within 30 days' instead of just 'refund'."
                }
            },
            "required": ["query"]
        }
    }
]

GEMINI_TOOLS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["input_schema"],
            )
            for t in SUPPORT_TOOLS
        ]
    )
]


#execute tool -> bridge b/w python functions(tools)
def execute_tool(tool_name, tool_input):
    if tool_name == "get_order_details":
        return get_order_details(tool_input["order_id"])

    if tool_name == "get_refund_history":
        return get_refund_history(tool_input["user_id"])

    if tool_name == "check_delivery_status":
        return check_delivery_status(tool_input["tracking_number"], tool_input["carrier"])

    if tool_name == "escalate_to_manager":
        case_summary = tool_input["case_summary"]
        print("escalating to manager", case_summary)
        decision = run_manager_agent(case_summary)
        print("decision", decision)
        return decision

    return {"error": f"Tool '{tool_name}' is not implemented yet."}


#agent loop-> while loop until the task done
def run_support_agent(user_message, conversation_id, order_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)

    conversation_messages = []
    for msg in conv.messages.order_by("created_at"):
        role = "model" if msg.role in ("agent", "assistant") else "user"
        conversation_messages.append(
            types.Content(
                role=role,
                parts=[types.Part.from_text(text=msg.content)],
            )
        )

    for _ in range(10):
        # send conversation to llm
        response = client.models.generate_content(
            model=gemini_model,
            contents=conversation_messages,
            config=types.GenerateContentConfig(
                system_instruction=SUPPORT_SYSTEM_PROMPT + f"\n\nContext: this conversation about order #{order_id}, user: {user_id}",
                tools=GEMINI_TOOLS,
                max_output_tokens=1024,
            ),
        )

        # print('response', response)
        print("finish_reason==>", response.candidates[0].finish_reason)
        print("function_calls==>", response.function_calls)

        if response.function_calls:
            conversation_messages.append(response.candidates[0].content)

            tool_parts = []
            for call in response.function_calls:
                print("tool call==>", call.name)
                print("tool input ==>", call.args)
                result = execute_tool(call.name, call.args)
                print('tool result', result)
                tool_parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response={"result": result},
                    )
                )

            conversation_messages.append(
                types.Content(role="user", parts=tool_parts)
            )
            continue

        final_text = response.text or ""
        return final_text

    return "Sorry, I couldn't complete that request right now. Please try again."



def run_manager_agent(case_summary):
    manager_messages = [
        types.Content(
            role="user",  # user is task giver
            parts=[types.Part.from_text(text=case_summary)],
        )
    ]

    for _ in range(10):
        response = client.models.generate_content(
            model=gemini_model,
            contents=manager_messages,
            config=types.GenerateContentConfig(
                system_instruction=MANAGER_SYSTEM_PROMPT,
                max_output_tokens=1024,
            ),
        )

        if response.function_calls:
            manager_messages.append(response.candidates[0].content)

            tool_parts = []
            for call in response.function_calls:
                result = execute_tool(call.name, call.args)
                tool_parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response={"result": result},
                    )
                )

            manager_messages.append(
                types.Content(role="user", parts=tool_parts)
            )
            continue

        return response.text or ""

    return "Unable to reach a decision."
