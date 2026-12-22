from django.conf import settings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from langchain.tools import tool
from .langchain_tools import (
    get_order_details,
    get_refund_history,
    check_delivery_status,
    search_knowledge_base,
    get_customer_risk_profile,
)
from .agents import SUPPORT_SYSTEM_PROMPT, MANAGER_SYSTEM_PROMPT, RISK_SYSTEM_PROMPT, _log_and_publish
from langgraph.checkpoint.memory import InMemorySaver
from .models import Conversation
from .event_queue import DONE, publish
from langchain.agents.middleware import wrap_tool_call


#initialize client
llm = ChatGoogleGenerativeAI(model=settings.API_KEY_MODEL, google_api_key=settings.GEMINI_API_KEY)

BASE_SUPPORT_TOOLS = [get_order_details, get_refund_history, check_delivery_status, search_knowledge_base]

checkpointer = InMemorySaver()


def _build_tool_logger_middleware(conv):
    """Build wrap_tool_call middleware that logs and publishes tool calls/results for conv."""
    @wrap_tool_call
    def log_tool_calls_middleware(request, handler):
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]

        _log_and_publish(
            conv,
            "tool_call",
            f"Calling tool {tool_name} with {tool_args}",
        )
        print("tool_name =>", tool_name)
        print("tool_args =>", tool_args)

        result = handler(request)
        print("tool call finished")
        print("result-->", result)

        _log_and_publish(
            conv,
            "tool_result",
            f"{tool_name} returned: {getattr(result, 'content', result)}",
        )
        return result

    return log_tool_calls_middleware


def run_support_agent_langchain(user_message, conversation_id, order_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)
    config = {"configurable": {"thread_id": str(conversation_id)}}

    contextual_message = f"[Context: this conversation about order #{order_id}, user: {user_id}] {user_message}"

    @tool
    def escalate_to_manager(case_summary: str) -> str:
        """
        Escalate the case to manager for refund decision. Always include customer's user_id in the case summary so manager can assess fraud risk accurately.
        Format: Start with 'Customer User ID: X' on the first line.
        """
        return run_manager_agent_langchain(case_summary, conversation_id)

    support_agent = create_agent(
        model=llm,
        tools=[*BASE_SUPPORT_TOOLS, escalate_to_manager],
        system_prompt=SUPPORT_SYSTEM_PROMPT,
        checkpointer=checkpointer,
        middleware=[_build_tool_logger_middleware(conv)],
    )

    try:
        result = support_agent.invoke(
            {"messages": [{"role": "user", "content": contextual_message}]},
            config=config,
        )
        final_text = str(result["messages"][-1].text)

        # save and publish final reply
        _log_and_publish(conv, "final", final_text)
        return final_text
    finally:
        publish(conversation_id, DONE)


def run_manager_agent_langchain(case_summary, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)
    _log_and_publish(
        conv,
        "manager",
        f"Case received for review: {case_summary[:200]}",
    )

    @tool
    def assess_fraud_risk(user_id: int) -> str:
        """
        Consult the risk agent to assess fraud risk for a customer. Use this when refund request looks suspicious or customer has multiple refund requests. Pass the user_id to get a risk verdict.
        """
        return run_risk_agent_langchain(user_id, conversation_id)

    manager_agent = create_agent(
        model=llm,
        system_prompt=MANAGER_SYSTEM_PROMPT,
        tools=[assess_fraud_risk],
        middleware=[_build_tool_logger_middleware(conv)],
    )

    result = manager_agent.invoke({
        "messages": [{"role": "user", "content": case_summary}]
    })
    decision = str(result["messages"][-1].text)
    _log_and_publish(conv, "manager", decision)
    return decision


def run_risk_agent_langchain(user_id, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)
    _log_and_publish(
        conv,
        "risk",
        f"Assessing fraud risk for user {user_id}",
    )

    risk_agent = create_agent(
        model=llm,
        system_prompt=RISK_SYSTEM_PROMPT,
        tools=[get_customer_risk_profile],
        middleware=[_build_tool_logger_middleware(conv)],
    )

    result = risk_agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": f"Please assess the fraud risk for user id {user_id}, use your tool to get their profile and return a verdict.",
            }
        ]
    })
    verdict = str(result["messages"][-1].text)
    _log_and_publish(conv, "risk", verdict)
    return verdict