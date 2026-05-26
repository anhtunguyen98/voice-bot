#!/usr/bin/env bash
# Boot a local vLLM server exposing an OpenAI-compatible endpoint for Qwen.
# Requires vLLM in a separate env (NOT in the voicebot uv env, to keep its
# deps clean). Adjust the model and tensor-parallel size for your GPU.
set -euo pipefail

MODEL="${QWEN_MODEL:-Qwen/Qwen3-8B-Instruct}"
PORT="${VLLM_PORT:-8001}"

exec python -m vllm.entrypoints.openai.api_server \
  --model "$MODEL" \
  --port "$PORT" \
  --max-model-len 8192 \
  --gpu-memory-utilization 0.85
