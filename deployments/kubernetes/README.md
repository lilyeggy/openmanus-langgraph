# Kubernetes Deployments for OpenManus

This directory contains Kubernetes deployment configurations for OpenManus.

## Files

- `config.yaml` - ConfigMap, Secret, and PersistentVolumeClaim definitions
- `deployment.yaml` - Deployment and Service definitions
- `hpa.yaml` - Horizontal Pod Autoscaler configuration

## Prerequisites

- Kubernetes cluster (v1.20+)
- kubectl configured
- Docker image built and pushed to registry

## Quick Start

1. Set required environment variables:

```bash
export API_KEY="your-api-key"
export BASE_URL="https://api.example.com/v1"
```

2. Apply configurations:

```bash
# Apply ConfigMap, Secret, and PVCs
kubectl apply -f config.yaml

# Apply Deployment and Service
kubectl apply -f deployment.yaml

# Apply HPA (optional)
kubectl apply -f hpa.yaml
```

3. Check status:

```bash
kubectl get pods -l app=openmanus
kubectl get svc openmanus
kubectl get hpa openmanus-hpa
```

## Configuration

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| API_KEY | LLM API key | Yes |
| BASE_URL | LLM API base URL | No |
| LOG_LEVEL | Python log level (INFO, DEBUG, etc.) | No |
| PYTHONUNBUFFERED | Disable Python output buffering | No |
| PYTHONPATH | Python module path | No |

### Resource Limits

The default resource configuration:
- CPU: 0.5 - 2 cores
- Memory: 1 - 4 GiB

Adjust these based on your workload requirements.

### Scaling

The HPA is configured to:
- Scale up when CPU > 70% or Memory > 80%
- Scale down after 5 minutes of stability
- Min 1 replica, max 10 replicas

## Cleanup

```bash
kubectl delete -f .
```
