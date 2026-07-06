from langchain.agents import create_agent, AgentState
from langchain.agents.middleware import SummarizationMiddleware, before_model
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime
from langchain.tools import tool
from langchain_openai import ChatOpenAI

from dataclasses import dataclass

@tool("search_contact_info", description="Search for contact information by name.")
def search_contact_info(name: str) -> dict:
    # Simulated contact information database
    contact_db = {
        "Alice": {"name": "Alice", "email": "alice@example.com"}
        }
    return contact_db.get(name, {"name": name, "email": "not found"})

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
    tools=[search_contact_info],
    middleware=[
        SummarizationMiddleware(
            model=llm,
            trigger=[("messages", 15)],
            keep=("messages", 5)
            ),
        ],
    checkpointer=checkpointer,
    )

config: RunnableConfig = {"configurable": {"thread_id": "1"}}
result = agent.invoke({"messages": [{"role": "user", "content": "get contact info for Alice"}]}, config=config)

print("=== Final Response ===")
print(result)
