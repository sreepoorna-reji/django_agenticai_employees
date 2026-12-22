from google import genai
from google.genai import types
from decouple import config
from django.conf import settings
from .tools import get_order_details, get_refund_history, check_delivery_status, get_customer_risk_profile ,search_knowledge_base
from .models import Conversation, Message, AgentLog
from .event_queue import publish, DONE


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

RISK_SYSTEM_PROMPT = """
You are a fraud risk analyst at CoolBreeze AC.
A support manager has sent you a customer profile for risk assessment.

Your job:
- Analyse the customer's order and refund patterns
- Identify suspicious behaviour
- Return a clear risk verdict

Risk levels:
- LOW — genuine customer, normal behaviour
- MEDIUM — some suspicious signals, proceed with caution
- HIGH — clear fraud pattern, recommend denial

Your response format:
- Risk Level: LOW / MEDIUM / HIGH
- Key Signals: what you found suspicious or genuine
- Recommendation: what manager should do

Important:
- Be objective — base verdict on data only
- One bad refund does not make someone fraudulent
- Look for patterns — not isolated incidents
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

MANAGER_TOOLS = [  #bridge b/w manager & risk
    {
        "name": "assess_fraud_risk",
        "description": "Consult the risk agent to assess fraud risk for a customer. Use this when refund request looks suspicious or customer has multiple refund requests. Pass the user_id to get a risk verdict.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to assess fraud risk for"
                }
            },
            "required": ["user_id"]
        }
    }
]


RISK_TOOLS = [
    {
        "name": "get_customer_risk_profile",
        "description": "Get complete risk profile for a customer including order history, refund patterns and ratio. Use this to assess fraud risk.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to assess risk for"
                }
            },
            "required": ["user_id"]
        }
    }
]

def to_gemini_tools(tools):
    """Convert Anthropic-style tool definitions into Gemini Tool declarations."""
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name=t["name"],
                    description=t["description"],
                    parameters_json_schema=t["input_schema"],
                )
                for t in tools
            ]
        )
    ]


GEMINI_TOOLS = to_gemini_tools(SUPPORT_TOOLS)
GEMINI_MANAGER_TOOLS = to_gemini_tools(MANAGER_TOOLS)
GEMINI_RISK_TOOLS = to_gemini_tools(RISK_TOOLS)


#execute tool -> bridge b/w python functions(tools)
def execute_tool(tool_name, tool_input, conversation=None):
    if tool_name == "get_order_details":
        return get_order_details(tool_input["order_id"])

    if tool_name == "get_refund_history":
        return get_refund_history(tool_input["user_id"])

    if tool_name == "check_delivery_status":
        return check_delivery_status(tool_input["tracking_number"], tool_input["carrier"])

    if tool_name == "escalate_to_manager":
        case_summary = tool_input["case_summary"]
        print("escalating to manager", case_summary)
        decision = run_manager_agent(case_summary, conversation=conversation)
        print("decision", decision)
        return decision

    if tool_name == 'assess_fraud_risk':
        user_id = tool_input['user_id']
        print("Consulting risk agent for user==>", user_id)
        verdict = run_risk_agent(user_id, conversation=conversation)
        print("risk verdict==>", verdict)
        return verdict 
    
    if tool_name == 'get_customer_risk_profile':
        return get_customer_risk_profile(tool_input['user_id'])

    if tool_name == "search_knowledge_base":
        return search_knowledge_base(tool_input["query"])

    return {"error": f"Tool '{tool_name}' is not implemented yet."}


def _log_and_publish(conversation, event_type, message):
    """Persist an AgentLog entry and publish the event to live SSE subscribers."""
    if not conversation:
        return
    publish(conversation.id, {"type": event_type, "message": message})
    AgentLog.objects.create(
        conversation=conversation,
        event_type=event_type,
        message=message,
    )


def _run_agent_loop(
    messages,
    system_instruction,
    tools,
    fallback_text,
    label="",
    conversation=None,
    final_event_type="final",
):
    """Run a Gemini generate_content tool-calling loop until a text reply is returned."""
    prefix = f"{label} " if label else ""
    for _ in range(10):
        response = client.models.generate_content(
            model=gemini_model,
            contents=messages,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools,
                max_output_tokens=1024,
            ),
        )

        print(f"{prefix}finish_reason==>", response.candidates[0].finish_reason)
        print(f"{prefix}function_calls==>", response.function_calls)

        if response.function_calls:
            messages.append(response.candidates[0].content)

            tool_parts = []
            for call in response.function_calls:
                _log_and_publish(
                    conversation,
                    "tool_call",
                    f"Calling tool {call.name} with {call.args}",
                )

                print(f"{prefix}tool call==>", call.name)
                print(f"{prefix}tool input==>", call.args)
                result = execute_tool(call.name, call.args, conversation=conversation)

                _log_and_publish(
                    conversation,
                    "tool_result",
                    f"{call.name} returned: {result}",
                )

                print(f"{prefix}tool result==>", result)
                tool_parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response={"result": result},
                    )
                )

            messages.append(types.Content(role="user", parts=tool_parts))
            continue

        final_reply = response.text or ""
        _log_and_publish(conversation, final_event_type, final_reply)
        if conversation and final_event_type == "final":
            publish(conversation.id, DONE)
        return final_reply

    if conversation and final_event_type == "final":
        publish(conversation.id, DONE)
    return fallback_text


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

    return _run_agent_loop(
        messages=conversation_messages,
        system_instruction=SUPPORT_SYSTEM_PROMPT + f"\n\nContext: this conversation about order #{order_id}, user: {user_id}",
        tools=GEMINI_TOOLS,
        fallback_text="Sorry, I couldn't complete that request right now. Please try again.",
        conversation=conv,
    )


def run_manager_agent(case_summary, conversation=None):
    _log_and_publish(
        conversation,
        "manager",
        f"Case received for review: {case_summary[:200]}",
    )

    manager_messages = [
        types.Content(
            role="user",  # user is task giver
            parts=[types.Part.from_text(text=case_summary)],
        )
    ]

    return _run_agent_loop(
        messages=manager_messages,
        system_instruction=MANAGER_SYSTEM_PROMPT,
        tools=GEMINI_MANAGER_TOOLS,
        fallback_text="Unable to reach a decision.",
        label="manager",
        conversation=conversation,
        final_event_type="manager",
    )


def run_risk_agent(user_id, conversation=None):
    _log_and_publish(
        conversation,
        "risk",
        f"Assessing fraud risk for user {user_id}",
    )

    risk_messages = [
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"Please assess the fraud risk for user id {user_id}, use your tool to get their profile and return a verdict."
                )
            ],
        )
    ]

    return _run_agent_loop(
        messages=risk_messages,
        system_instruction=RISK_SYSTEM_PROMPT,
        tools=GEMINI_RISK_TOOLS,
        fallback_text="Unable to assess fraud risk.",
        label="risk",
        conversation=conversation,
        final_event_type="risk",
    )



