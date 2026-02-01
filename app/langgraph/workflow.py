from typing import Any, Dict, Optional, List, Callable
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.prebuilt import ToolNode

from app.langgraph.state import OpenManusState, AgentNodeState
from app.langgraph.nodes import AgentNode, PlanningNode, EvaluationNode, ErrorHandlerNode
from app.llm import LLM
from app.tool import ToolCollection
from app.logger import logger


class WorkflowBuilder:
    """Builder for LangGraph workflow"""
    
    def __init__(
        self,
        llm: LLM,
        tools: Optional[ToolCollection] = None,
        system_prompt: Optional[str] = None,
        max_steps: int = 50,
        use_memory_checkpointer: bool = True
    ):
        self.llm = llm
        self.tools = tools or ToolCollection()
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.use_memory_checkpointer = use_memory_checkpointer
        
        self.graph = StateGraph(OpenManusState)
        self.checkpointer = None
        
        # Initialize nodes
        self._setup_nodes()
    
    def _setup_nodes(self):
        """Initialize all nodes"""
        self.agent_node = AgentNode(
            name="manus",
            system_prompt=self.system_prompt or "You are Manus, a versatile AI agent.",
            llm=self.llm,
            tools=self.tools,
            max_steps=self.max_steps
        )
        
        self.planning_node = PlanningNode(self.llm)
        self.evaluation_node = EvaluationNode(self.llm)
        self.error_handler = ErrorHandlerNode()
    
    def build(self) -> StateGraph:
        """Build the workflow graph"""
        self._add_nodes()
        self._add_edges()
        self._set_entry_and_finish()
        
        return self.graph
    
    def _add_nodes(self):
        """Add nodes to the graph"""
        # Planning nodes
        self.graph.add_node("create_plan", self._create_plan_wrapper)
        self.graph.add_node("get_next_step", self._get_next_step_wrapper)
        
        # Agent execution nodes
        self.graph.add_node("think", self._think_wrapper)
        self.graph.add_node("act", self._act_wrapper)
        
        # Evaluation nodes
        self.graph.add_node("evaluate", self._evaluate_wrapper)
        self.graph.add_node("summarize", self._summarize_wrapper)
        
        # Error handling
        self.graph.add_node("handle_error", self._handle_error_wrapper)
    
    def _add_edges(self):
        """Add edges to the graph"""
        # Plan creation flow
        self.graph.add_edge("create_plan", "get_next_step")
        
        # Agent execution loop
        self.graph.add_edge("think", "act")
        self.graph.add_edge("act", "evaluate")
        
        # Decision points
        self.graph.add_conditional_edges(
            "get_next_step",
            self._should_execute_step,
            {
                "execute": "think",
                "finished": "summarize",
            }
        )
        
        self.graph.add_conditional_edges(
            "evaluate",
            self._should_continue,
            {
                "continue": "get_next_step",
                "finished": "summarize",
                "error": "handle_error",
            }
        )
        
        # Error handling
        self.graph.add_edge("handle_error", END)
        
        # Final state
        self.graph.add_edge("summarize", END)
    
    def _set_entry_and_finish(self):
        """Set entry and finish points"""
        self.graph.set_entry_point("create_plan")
    
    def _create_plan_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for plan creation"""
        import asyncio
        return asyncio.run(self.planning_node.create_plan(state))
    
    def _get_next_step_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for getting next step"""
        import asyncio
        return asyncio.run(self.planning_node.get_next_step(state))
    
    def _think_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for think node"""
        import asyncio
        return asyncio.run(self.agent_node.think(state))
    
    def _act_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for act node"""
        import asyncio
        return asyncio.run(self.agent_node.act(state))
    
    def _evaluate_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for evaluation"""
        import asyncio
        return asyncio.run(self.evaluation_node.evaluate_step(state))
    
    def _summarize_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for summary"""
        import asyncio
        return asyncio.run(self.evaluation_node.summarize(state))
    
    def _handle_error_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        """Wrapper for error handling"""
        import asyncio
        return asyncio.run(self.error_handler.handle_error(state))
    
    def _should_execute_step(self, state: OpenManusState) -> str:
        """Decide whether to execute next step or finish"""
        next_step = getattr(state, 'next_step', None)
        if next_step is None:
            return "finished"
        return "execute"
    
    def _should_continue(self, state: OpenManusState) -> str:
        """Decide whether to continue or finish"""
        import asyncio
        
        async def check():
            result = await self.evaluation_node.should_continue(state)
            return result.get("reason", "finished") if not result.get("should_continue", True) else "continue"
        
        import asyncio
        return asyncio.run(check())
    
    def compile(self, checkpointer: Optional = None) -> Any:
        """Compile the graph with checkpointer"""
        if checkpointer:
            self.checkpointer = checkpointer
        elif self.use_memory_checkpointer:
            self.checkpointer = MemorySaver()
        
        return self.graph.compile(checkpointer=self.checkpointer)
    
    async def run(self, prompt: str, **kwargs) -> Dict[str, Any]:
        """Run the workflow"""
        # Initialize state
        initial_state = OpenManusState(
            max_steps=self.max_steps,
            context=kwargs.get("context")
        )
        
        # Add user message
        from app.langgraph.state import AgentMessage
        initial_state.add_message("user", prompt)
        
        # Compile and run
        graph = self.compile()
        
        config = {"configurable": {"thread_id": initial_state.conversation_id}}
        
        result = await graph.ainvoke(initial_state, config=config)
        
        return result


class SimpleWorkflowBuilder:
    """Simplified workflow builder for single agent execution"""
    
    def __init__(
        self,
        llm: LLM,
        tools: Optional[ToolCollection] = None,
        system_prompt: Optional[str] = None,
        max_steps: int = 50
    ):
        self.llm = llm
        self.tools = tools or ToolCollection()
        self.system_prompt = system_prompt or "You are a helpful AI assistant."
        self.max_steps = max_steps
        
        self.graph = StateGraph(OpenManusState)
    
    def build(self) -> StateGraph:
        """Build simple workflow graph"""
        self.graph.add_node("think", self._think_wrapper)
        self.graph.add_node("act", self._act_wrapper)
        self.graph.add_node("evaluate", self._evaluate_wrapper)
        
        self.graph.add_edge("think", "act")
        self.graph.add_edge("act", "evaluate")
        
        self.graph.add_conditional_edges(
            "evaluate",
            self._should_continue,
            {
                "continue": "think",
                "finished": END,
            }
        )
        
        self.graph.set_entry_point("think")
        
        return self.graph
    
    def _think_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        import asyncio
        agent = AgentNode(
            name="agent",
            system_prompt=self.system_prompt,
            llm=self.llm,
            tools=self.tools,
            max_steps=self.max_steps
        )
        return asyncio.run(agent.think(state))
    
    def _act_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        import asyncio
        agent = AgentNode(
            name="agent",
            system_prompt=self.system_prompt,
            llm=self.llm,
            tools=self.tools,
            max_steps=self.max_steps
        )
        return asyncio.run(agent.act(state))
    
    def _evaluate_wrapper(self, state: OpenManusState) -> Dict[str, Any]:
        if state.current_step >= state.max_steps:
            return {"should_continue": False, "reason": "max_steps"}
        
        pending = getattr(state, 'pending_tool_calls', []) or []
        if not pending:
            return {"should_continue": False, "reason": "no_more_tools"}
        
        return {"should_continue": True}
    
    def _should_continue(self, state: OpenManusState) -> str:
        reason = state.get("reason", "max_steps")
        if reason == "max_steps" or reason == "no_more_tools":
            return "finished"
        return "continue"
    
    def compile(self):
        """Compile the graph"""
        return self.graph.compile()
    
    async def run(self, prompt: str) -> Dict[str, Any]:
        """Run the workflow"""
        initial_state = OpenManusState(max_steps=self.max_steps)
        initial_state.add_message("user", prompt)
        
        graph = self.compile()
        result = await graph.ainvoke(initial_state)
        
        return result


class WorkflowRegistry:
    """Registry for pre-built workflows"""
    
    _workflows: Dict[str, Callable] = {}
    
    @classmethod
    def register(cls, name: str):
        """Decorator to register a workflow builder"""
        def decorator(func):
            cls._workflows[name] = func
            return func
        return decorator
    
    @classmethod
    def get(cls, name: str) -> Optional[Callable]:
        """Get a registered workflow builder"""
        return cls._workflows.get(name)
    
    @classmethod
    def list_workflows(cls) -> List[str]:
        """List all registered workflows"""
        return list(cls._workflows.keys())
