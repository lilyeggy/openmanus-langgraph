from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field


class AgentNodeState(str, Enum):
    """Agent execution states for LangGraph"""

    IDLE = "idle"
    THINKING = "thinking"
    ACTING = "acting"
    PLANNING = "planning"
    EXECUTING = "executing"
    EVALUATING = "evaluating"
    FINISHED = "finished"
    ERROR = "error"
    AWAITING_INPUT = "awaiting_input"


class StepStatus(str, Enum):
    """Step execution status"""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class AgentMessage(BaseModel):
    """Message in agent conversation"""

    role: str
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_call_id: Optional[str] = None
    base64_image: Optional[str] = None
    name: Optional[str] = None


class PlanStep(BaseModel):
    """Plan step definition"""

    step_id: str
    description: str
    status: StepStatus = StepStatus.PENDING
    agent_type: Optional[str] = None
    depends_on: List[str] = Field(default_factory=list)
    result: Optional[str] = None
    error: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class Plan(BaseModel):
    """Execution plan"""

    plan_id: str
    title: str
    goal: str
    steps: List[PlanStep] = Field(default_factory=list)
    current_step_index: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class ToolExecution(BaseModel):
    """Tool execution record"""

    tool_name: str
    arguments: Dict[str, Any]
    result: Optional[str] = None
    error: Optional[str] = None
    start_time: datetime = Field(default_factory=datetime.now)
    end_time: Optional[datetime] = None
    duration_ms: Optional[int] = None


class AgentContext(BaseModel):
    """Agent execution context"""

    workspace_root: str = "/workspace"
    max_steps: int = 50
    max_observe: int = 10000
    timeout_seconds: int = 300
    enable_sandbox: bool = False
    sandbox_config: Optional[Dict[str, Any]] = None


class OpenManusState(BaseModel):
    """
    Unified state for LangGraph workflow.
    Contains all information needed for agent execution.
    """

    # Core conversation state
    conversation_id: str = Field(
        default_factory=lambda: f"conv_{datetime.now().timestamp()}"
    )
    messages: List[AgentMessage] = Field(default_factory=list)

    # Agent state
    current_agent: str = "manus"
    agent_state: AgentNodeState = AgentNodeState.IDLE
    agent_history: List[Dict[str, Any]] = Field(default_factory=list)

    # Planning state
    current_plan: Optional[Plan] = None
    plan_history: List[Plan] = Field(default_factory=list)

    # Execution state
    current_step: int = 0
    max_steps: int = 50
    completed_steps: List[str] = Field(default_factory=list)
    failed_steps: List[str] = Field(default_factory=list)

    # Tool execution state
    tool_executions: List[ToolExecution] = Field(default_factory=list)
    last_tool_result: Optional[str] = None

    # Context
    context: AgentContext = Field(default_factory=AgentContext)

    # Results
    final_result: Optional[str] = None
    error_message: Optional[str] = None

    # Metadata
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    class Config:
        arbitrary_types_allowed = True

    def to_dict(self) -> Dict[str, Any]:
        """Convert state to dictionary"""
        return self.model_dump()

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OpenManusState":
        """Create state from dictionary"""
        return cls(**data) if data else cls()

    def add_message(self, role: str, content: str, **kwargs) -> None:
        """Add message to conversation"""
        message = AgentMessage(role=role, content=content, **kwargs)
        self.messages.append(message)
        self.updated_at = datetime.now()

    def add_tool_execution(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        result: Optional[str] = None,
        error: Optional[str] = None,
    ) -> ToolExecution:
        """Record tool execution"""
        from datetime import datetime as dt

        execution = ToolExecution(
            tool_name=tool_name,
            arguments=arguments,
            result=result,
            error=error,
            end_time=dt.now(),
        )

        if execution.start_time and execution.end_time:
            execution.duration_ms = int(
                (execution.end_time - execution.start_time).total_seconds() * 1000
            )

        self.tool_executions.append(execution)
        self.last_tool_result = result or error
        self.updated_at = datetime.now()

        return execution

    def get_recent_messages(self, n: int = 10) -> List[AgentMessage]:
        """Get recent messages"""
        return self.messages[-n:] if n > 0 else self.messages

    def get_tool_executions_by_name(self, tool_name: str) -> List[ToolExecution]:
        """Get tool executions by tool name"""
        return [e for e in self.tool_executions if e.tool_name == tool_name]

    def update_plan_step(
        self, step_id: str, status: StepStatus, result: Optional[str] = None
    ) -> None:
        """Update plan step status"""
        if self.current_plan:
            for step in self.current_plan.steps:
                if step.step_id == step_id:
                    step.status = status
                    step.result = result
                    step.updated_at = datetime.now()
                    self.updated_at = datetime.now()
                    break

    def create_plan(self, plan_id: str, title: str, goal: str) -> Plan:
        """Create new plan"""
        plan = Plan(plan_id=plan_id, title=title, goal=goal)
        self.current_plan = plan
        self.plan_history.append(plan)
        self.updated_at = datetime.now()
        return plan

    def add_plan_step(
        self, step_id: str, description: str, agent_type: Optional[str] = None
    ) -> None:
        """Add step to current plan"""
        if self.current_plan:
            step = PlanStep(
                step_id=step_id, description=description, agent_type=agent_type
            )
            self.current_plan.steps.append(step)
            self.updated_at = datetime.now()

    def mark_step_complete(self, step_id: str, result: Optional[str] = None) -> None:
        """Mark step as completed"""
        self.update_plan_step(step_id, StepStatus.COMPLETED, result)
        self.completed_steps.append(step_id)
        if self.current_plan:
            self.current_plan.current_step_index += 1
        self.updated_at = datetime.now()

    def mark_step_failed(self, step_id: str, error: str) -> None:
        """Mark step as failed"""
        self.update_plan_step(step_id, StepStatus.FAILED, error)
        self.failed_steps.append(step_id)
        self.updated_at = datetime.now()

    def set_error(self, error_message: str) -> None:
        """Set error state"""
        self.error_message = error_message
        self.agent_state = AgentNodeState.ERROR
        self.updated_at = datetime.now()

    def set_agent_state(self, state: AgentNodeState) -> None:
        """Set agent state"""
        self.agent_state = state
        self.updated_at = datetime.now()

    def set_final_result(self, result: str) -> None:
        """Set final result"""
        self.final_result = result
        self.agent_state = AgentNodeState.FINISHED
        self.updated_at = datetime.now()
