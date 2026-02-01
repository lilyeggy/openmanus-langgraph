#!/bin/bash
set -e

echo "Starting OpenManus Container..."

CONFIG_DIR="/app/OpenManus/config"
WORKSPACE_DIR="/app/OpenManus/workspace"

if [ ! -f "$CONFIG_DIR/config.toml" ]; then
    echo "Creating default config.toml..."
    mkdir -p "$CONFIG_DIR"
    if [ -f "$CONFIG_DIR/config.example.toml" ]; then
        cp "$CONFIG_DIR/config.example.toml" "$CONFIG_DIR/config.toml"
        echo "Please update $CONFIG_DIR/config.toml with your API keys."
    else
        echo "Warning: No config.example.toml found. Please create config.toml manually."
    fi
fi

mkdir -p "$WORKSPACE_DIR"

if [ -n "${API_KEY}" ]; then
    echo "Using API key from environment variable..."
    python -c "
import toml
config_path = '/app/OpenManus/config/config.toml'
config = toml.load(config_path)
config['llm']['default']['api_key'] = '${API_KEY}'
if '${BASE_URL}':
    config['llm']['default']['base_url'] = '${BASE_URL}'
with open(config_path, 'w') as f:
    toml.dump(config, f)
print('Config updated with environment variables.')
" 2>/dev/null || echo "Could not update config with environment variables."
fi

if [ "${1}" = "python" ] || [ "${1}" = "main.py" ]; then
    exec python main.py "$@"
elif [ "${1}" = "python" ] && [ "${2}" = "main_langgraph.py" ]; then
    exec python main_langgraph.py "$@"
elif [ "${1}" = "python" ] && [ "${2}" = "run_flow.py" ]; then
    exec python run_flow.py "$@"
elif [ "${1}" = "python" ] && [ "${2}" = "run_mcp.py" ]; then
    exec python run_mcp.py "$@"
elif [ "${1}" = "bash" ]; then
    exec /bin/bash
else
    exec "$@"
fi
