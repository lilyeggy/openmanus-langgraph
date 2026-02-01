import argparse
import asyncio
import sys
import os

from app.llm import LLM
from app.tool import ToolCollection, PythonExecute, BrowserUseTool, StrReplaceEditor, AskHuman, Terminate
from app.tool.mcp import MCPClients
from app.prompt.manus import SYSTEM_PROMPT
from app.langgraph.workflow import WorkflowBuilder
from app.langgraph.state import OpenManusState, AgentContext
from app.config import config
from app.logger import logger


async def run_with_langgraph(prompt: str, use_planning: bool = True) -> str:
    """Run the agent using LangGraph workflow"""
    logger.info("Initializing LangGraph workflow...")
    
    llm = LLM()
    
    tools = ToolCollection(
        PythonExecute(),
        BrowserUseTool(),
        StrReplaceEditor(),
        AskHuman(),
        Terminate(),
    )
    
    system_prompt = SYSTEM_PROMPT.format(directory=config.workspace_root)
    
    context = AgentContext(
        workspace_root=str(config.workspace_root),
        max_steps=50,
        enable_sandbox=config.sandbox.use_sandbox if config.sandbox else False,
        sandbox_config=config.sandbox.model_dump() if config.sandbox else None
    )
    
    builder = WorkflowBuilder(
        llm=llm,
        tools=tools,
        system_prompt=system_prompt,
        max_steps=50
    )
    
    graph = builder.build()
    compiled_graph = builder.compile()
    
    logger.info("Starting workflow execution...")
    
    initial_state = OpenManusState(
        max_steps=50,
        context=context
    )
    initial_state.add_message("user", prompt)
    
    config_dict = {"configurable": {"thread_id": initial_state.conversation_id}}
    
    try:
        async for event in compiled_graph.astream_events(initial_state, config=config_dict, version="v1"):
            kind = event["event"]
            if kind == "on_chat_model_stream":
                content = event["data"]["chunk"].content
                if content:
                    print(content, end="", flush=True)
            elif kind == "on_tool_start":
                logger.info(f"Tool started: {event['name']}")
            elif kind == "on_tool_end":
                logger.info(f"Tool finished: {event['name']}")
        
        result = await compiled_graph.ainvoke(initial_state, config=config_dict)
        
        if result.final_result:
            return result.final_result
        elif result.error_message:
            return f"Error: {result.error_message}"
        else:
            return "Execution completed without result"
            
    except Exception as e:
        logger.error(f"Workflow execution error: {e}")
        return f"Execution failed: {str(e)}"


async def main():
    parser = argparse.ArgumentParser(description="Run OpenManus with LangGraph workflow")
    parser.add_argument("--prompt", type=str, required=False, help="Input prompt for the agent")
    parser.add_argument("--no-planning", action="store_true", help="Disable planning mode")
    parser.add_argument("--interactive", action="store_true", help="Run in interactive mode")
    args = parser.parse_args()
    
    try:
        if args.interactive:
            print("OpenManus LangGraph Edition")
            print("=" * 50)
            while True:
                try:
                    prompt = input("\nEnter your prompt (or 'quit' to exit): ")
                    if prompt.lower() in ['quit', 'exit', 'q']:
                        print("Goodbye!")
                        break
                    if not prompt.strip():
                        continue
                    
                    print("\n" + "=" * 50)
                    print("Processing...")
                    result = await run_with_langgraph(prompt, use_planning=not args.no_planning)
                    print("\n" + "=" * 50)
                    print("Result:")
                    print(result)
                except KeyboardInterrupt:
                    print("\nInterrupted. Type 'quit' to exit.")
                except Exception as e:
                    logger.error(f"Error: {e}")
        else:
            prompt = args.prompt
            if not prompt:
                prompt = input("Enter your prompt: ")
            
            if not prompt.strip():
                logger.warning("Empty prompt provided.")
                return
            
            result = await run_with_langgraph(prompt, use_planning=not args.no_planning)
            print("\n" + "=" * 50)
            print("Final Result:")
            print(result)
            
    except KeyboardInterrupt:
        logger.warning("Operation interrupted.")
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
