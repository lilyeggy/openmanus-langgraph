from typing import Any, Dict, Optional, Callable
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage

from app.langgraph.state import OpenManusState, AgentNodeState, StepStatus
from app.llm import LLM
from app.tool import ToolCollection
from app.logger import logger
import json


class AgentNode:
    """Base agent node for LangGraph workflow"""
    
    def __init__(
        self,
        name: str,
        system_prompt: str,
        llm: LLM,
        tools: Optional[ToolCollection] = None,
        max_steps: int = 50
    ):
        self.name = name
        self.system_prompt = system_prompt
        self.llm = llm
        self.tools = tools or ToolCollection()
        self.max_steps = max_steps
    
    async def think(self, state: OpenManusState) -> Dict[str, Any]:
        """Think node: process current state and decide next action"""
        logger.info(f"[{self.name}] Thinking...")
        
        # Convert messages to LangChain format
        messages = self._convert_messages(state.messages)
        
        # Add system prompt if exists
        if self.system_prompt:
            messages = [SystemMessage(content=self.system_prompt)] + messages
        
        try:
            # Get response with tool options
            response = await self.llm.ask_tool(
                messages=messages,
                tools=self.tools.to_params() if self.tools.tools else None,
            )
            
            # Update state
            state.set_agent_state(AgentNodeState.THINKING)
            
            # Extract tool calls and content
            tool_calls = response.tool_calls if response and response.tool_calls else []
            content = response.content if response and response.content else ""
            
            # Add assistant message
            from app.langgraph.state import AgentMessage
            msg = AgentMessage(
                role="assistant",
                content=content,
                tool_calls=[tc.model_dump() for tc in tool_calls] if tool_calls else None
            )
            state.messages.append(msg)
            
            return {
                "agent_state": AgentNodeState.THINKING,
                "last_thought": content,
                "pending_tool_calls": tool_calls
            }
            
        except Exception as e:
            logger.error(f"[{self.name}] Error in think: {e}")
            state.set_error(str(e))
            return {"agent_state": AgentNodeState.ERROR, "error": str(e)}
    
    async def act(self, state: OpenManusState) -> Dict[str, Any]:
        """Act node: execute tool calls and handle results"""
        logger.info(f"[{self.name}] Acting...")
        
        state.set_agent_state(AgentNodeState.ACTING)
        
        # Get pending tool calls
        pending_calls = getattr(state, 'pending_tool_calls', []) or []
        
        if not pending_calls:
            return {"agent_state": AgentNodeState.IDLE}
        
        results = []
        for command in pending_calls:
            name = command.function.name
            args = json.loads(command.function.arguments or "{}")
            
            # Execute tool
            try:
                result = await self.tools.execute(name=name, tool_input=args)
                result_str = str(result)
                
                # Record execution
                state.add_tool_execution(name, args, result=result_str)
                
                # Add tool message
                from app.langgraph.state import AgentMessage
                tool_msg = AgentMessage(
                    role="tool",
                    content=result_str,
                    name=name,
                    tool_call_id=command.id
                )
                state.messages.append(tool_msg)
                results.append(result_str)
                
                logger.info(f"[{self.name}] Tool '{name}' result: {result_str[:200]}...")
                
            except Exception as e:
                error_msg = str(e)
                state.add_tool_execution(name, args, error=error_msg)
                logger.error(f"[{self.name}] Tool '{name}' error: {error_msg}")
                results.append(f"Error: {error_msg}")
        
        return {
            "agent_state": AgentNodeState.ACTING,
            "last_action_result": results,
            "current_step": state.current_step + 1
        }
    
    def _convert_messages(self, messages: list) -> list:
        """Convert internal message format to LangChain format"""
        langchain_messages = []
        for msg in messages:
            role = msg.role
            content = msg.content or ""
            
            if role == "user":
                langchain_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                langchain_messages.append(AIMessage(content=content))
            elif role == "system":
                langchain_messages.append(SystemMessage(content=content))
            elif role == "tool":
                langchain_messages.append(HumanMessage(content=f"[Tool: {msg.name}] {content}"))
        
        return langchain_messages


class PlanningNode:
    """Planning node for creating and managing execution plans"""
    
    def __init__(self, llm: LLM):
        self.llm = llm
    
    async def create_plan(self, state: OpenManusState) -> Dict[str, Any]:
        """Create initial execution plan"""
        logger.info("[Planning] Creating plan...")
        
        state.set_agent_state(AgentNodeState.PLANNING)
        
        # Get user request from last message
        user_messages = [m for m in state.messages if m.role == "user"]
        if not user_messages:
            return {"agent_state": AgentNodeState.ERROR, "error": "No user request found"}
        
        user_request = user_messages[-1].content
        
        # Create plan
        from datetime import datetime
        plan_id = f"plan_{datetime.now().timestamp()}"
        state.create_plan(plan_id, "Task Plan", user_request)
        
        # Add initial steps based on request
        await self._generate_steps(state, user_request)
        
        logger.info(f"[Planning] Plan created: {plan_id}")
        return {
            "agent_state": AgentNodeState.PLANNING,
            "current_plan": state.current_plan
        }
    
    async def _generate_steps(self, state: OpenManusState, request: str) -> None:
        """Generate plan steps using LLM"""
        system_msg = SystemMessage(
            content="You are a planning assistant. Create a clear, actionable plan with 3-7 steps."
        )
        user_msg = HumanMessage(
            content=f"Create a plan to accomplish: {request}\n\n"
                   f"Return a JSON array of steps with this format:\n"
                   f'[{{"step_id": "step_1", "description": "First step", "agent_type": "manus"}}]'
        )
        
        try:
            response = await self.llm.ask(
                messages=[user_msg],
                system_msgs=[system_msg],
                temperature=0.3
            )
            
            # Parse steps from response
            try:
                steps = json.loads(response)
                for step in steps:
                    state.add_plan_step(
                        step_id=step.get("step_id", f"step_{len(state.current_plan.steps) + 1}"),
                        description=step.get("description", ""),
                        agent_type=step.get("agent_type")
                    )
            except json.JSONDecodeError:
                # If parsing fails, create a simple single step
                state.add_plan_step("step_1", request)
                
        except Exception as e:
            logger.warning(f"[Planning] Failed to generate steps with LLM: {e}")
            state.add_plan_step("step_1", request)
    
    async def get_next_step(self, state: OpenManusState) -> Dict[str, Any]:
        """Get the next step to execute"""
        if not state.current_plan:
            return {"next_step": None, "agent_state": AgentNodeState.IDLE}
        
        plan = state.current_plan
        current_index = plan.current_step_index
        
        if current_index >= len(plan.steps):
            return {"next_step": None, "agent_state": AgentNodeState.FINISHED}
        
        next_step = plan.steps[current_index]
        next_step.status = StepStatus.IN_PROGRESS
        
        return {
            "next_step": next_step,
            "agent_state": AgentNodeState.EXECUTING,
            "current_step_id": next_step.step_id
        }
    
    async def evaluate_step(self, state: OpenManusState) -> Dict[str, Any]:
        """Evaluate step result and decide next action"""
        step_id = getattr(state, 'current_step_id', None)
        
        if not step_id:
            return {"should_continue": True}
        
        # Check if step completed successfully
        last_result = state.last_tool_result
        
        if last_result and not last_result.startswith("Error:"):
            state.mark_step_complete(step_id, last_result)
            return {"should_continue": state.current_plan.current_step_index < len(state.current_plan.steps)}
        else:
            state.mark_step_failed(step_id, last_result or "Unknown error")
            return {"should_continue": False, "step_failed": True}


class EvaluationNode:
    """Evaluation node for checking completion and quality"""
    
    def __init__(self, llm: LLM):
        self.llm = llm
    
    async def should_continue(self, state: OpenManusState) -> Dict[str, Any]:
        """Evaluate if the workflow should continue"""
        # Check max steps
        if state.current_step >= state.max_steps:
            logger.info(f"[Evaluation] Max steps ({state.max_steps}) reached")
            return {"should_continue": False, "reason": "max_steps_reached"}
        
        # Check if plan is complete
        if state.current_plan:
            is_complete = state.current_plan.current_step_index >= len(state.current_plan.steps)
            if is_complete:
                return {"should_continue": False, "reason": "plan_complete"}
        
        # Check for errors
        if state.error_message:
            return {"should_continue": False, "reason": "error", "error": state.error_message}
        
        return {"should_continue": True}
    
    async def summarize(self, state: OpenManusState) -> Dict[str, Any]:
        """Generate final summary"""
        logger.info("[Evaluation] Generating summary...")
        
        # Collect all results
        completed_steps = state.completed_steps
        failed_steps = state.failed_steps
        tool_results = [e.result for e in state.tool_executions if e.result]
        
        summary = f"Execution completed.\n\n"
        summary += f"Steps completed: {len(completed_steps)}\n"
        summary += f"Steps failed: {len(failed_steps)}\n"
        summary += f"Tools executed: {len(state.tool_executions)}\n\n"
        
        if tool_results:
            summary += "Key results:\n"
            for i, result in enumerate(tool_results[-5:], 1):
                summary += f"{i}. {result[:200]}...\n"
        
        state.set_final_result(summary)
        
        return {"final_result": summary, "agent_state": AgentNodeState.FINISHED}


class ErrorHandlerNode:
    """Error handling node"""
    
    async def handle_error(self, state: OpenManusState) -> Dict[str, Any]:
        """Handle error state"""
        logger.error(f"[ErrorHandler] Handling error: {state.error_message}")
        
        # Try to recover or graceful failure
        return {"should_retry": False, "error_handled": True}
