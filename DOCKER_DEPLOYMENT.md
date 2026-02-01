# Docker Deployment

OpenManus supports Docker containerization for easy deployment and scaling.

## Quick Start with Docker

### 1. Build the Image

```bash
docker build -t openmanus:latest .
```

### 2. Run with Docker Compose (Recommended)

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

### 3. Run with Docker

```bash
docker run -it --rm \
  -v $(pwd)/config:/app/OpenManus/config:ro \
  -v $(pwd)/workspace:/app/OpenManus/workspace \
  -e API_KEY="your-api-key" \
  openmanus:latest
```

## Docker Services

### openmanus
Main agent service with standard execution mode.

```bash
docker-compose run --rm openmanus
```

### openmanus-langgraph
Agent service with LangGraph workflow support.

```bash
docker-compose run --rm openmanus-langgraph
```

### openmanus-flow
Multi-agent flow execution service.

```bash
docker-compose run --rm openmanus-flow
```

### openmanus-mcp
MCP server service.

```bash
docker-compose run --rm openmanus-mcp
```

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| API_KEY | LLM API key | Required |
| BASE_URL | LLM API base URL | Required |
| LOG_LEVEL | Log level (DEBUG, INFO, WARNING, ERROR) | INFO |
| PYTHONUNBUFFERED | Disable output buffering | 1 |

### Volume Mounts

| Host Path | Container Path | Description |
|-----------|----------------|-------------|
| ./config | /app/OpenManus/config | Configuration files (read-only) |
| ./workspace | /app/OpenManus/workspace | Working directory |
| ./logs | /app/OpenManus/logs | Log files |

## Production Deployment

### Docker Swarm

```bash
docker stack deploy -c docker-compose.prod.yml openmanus
```

### Kubernetes

See [deployments/kubernetes/README.md](deployments/kubernetes/README.md) for Kubernetes deployment instructions.

## Environment File

Create a `.env` file:

```bash
API_KEY=your-api-key
BASE_URL=https://api.example.com/v1
LOG_LEVEL=INFO
```

## Health Check

The container includes health checks:

```bash
# Check health status
docker inspect --format='{{.State.Health.Status}}' openmanus-app
```

## Troubleshooting

### Permission Issues

If you encounter permission errors, ensure the workspace directory is writable:

```bash
chmod -R 777 workspace
```

### API Connection Issues

Verify your API key and base URL:

```bash
docker-compose exec openmanus python -c "
from app.config import config
print(f'Model: {config.llm[\"default\"].model}')
print(f'Base URL: {config.llm[\"default\"].base_url}')
"
```
