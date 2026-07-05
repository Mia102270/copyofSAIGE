from langchain.agents import create_agent, AgentState
from langchain.agents.middleware import SummarizationMiddleware, before_model
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime
from langchain.tools import tool
from langchain_openai import ChatOpenAI

from dataclasses import dataclass

# 1. 初始化持久化器
checkpointer = InMemorySaver()

llm = ChatOpenAI(
    model="deepseek-v4-flash",
    api_key="sk-apF3BBQFuito3X2648DP1zghilHb1QHY4iueAalkbWUCRrnc",
    base_url="https://app.ppapi.ai/v1",
)

@dataclass
class ContactInfo:
    name: str
    email: str

agent = create_agent(
    model=llm, 
    # tools=[search_contact_info],
    middleware=[
        SummarizationMiddleware(
            model=llm,
            trigger=[("messages", 15)],
            keep=("messages", 5)
            ),
        ],
    checkpointer=checkpointer,
    )

# config: RunnableConfig = {"configurable": {"thread_id": "1"}}
final_response = agent.invoke({"messages": [{"role": "user", "content": "tell me a joke"}]}, stream_mode="values")

print("=== Final Response ===")
print(final_response)

