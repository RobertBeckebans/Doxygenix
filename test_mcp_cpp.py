#!/usr/bin/env python3
"""
Simple test for a local MCP C++ server using pydantic-ai.

Starts the `mcp-cpp-server` executable and runs a minimal synchronous chat loop
via `pydantic_ai.Agent` and `pydantic_ai.mcp.MCPServerStdio`.

Adjust `MODEL` and `COMMAND` if needed for your environment.
"""

from dotenv import load_dotenv
import logging
from pathlib import Path
import subprocess
import sys
from pydantic_ai import Agent
from pydantic_ai.mcp import MCPServerStdio
from pydantic_ai.toolsets.fastmcp import FastMCPToolset
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider

MODEL = "openai:gpt-4o"  # replace with a model available in your setup
#MODEL = "anthropic:claude-3-5-sonnet-latest"
COMMAND = "mcp-cpp-server.exe"  # or the full path to the .exe if not on PATH

load_dotenv()

Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("logs/mcp_client.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

ollama_model = OpenAIChatModel(
    model_name="gpt-oss:20b",
    #model_name="qwen3-coder",
    provider=OllamaProvider(base_url='http://localhost:11434/v1'),
)

def main() -> None:
    # try:
    #     proc = subprocess.Popen([COMMAND], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # except FileNotFoundError:
    #     print(f"Unable to start '{COMMAND}'. Ensure the executable is on PATH or update COMMAND.")
    #     sys.exit(1)

    # # Build an MCP stdio server wrapper that will communicate with the subprocess
    server = MCPServerStdio(command=COMMAND, args=["--log-file", "logs/mcp_server.log"])
    #server = FastMCPToolset('http://localhost:8000/mcp')

    # Construct an Agent which will use the MCP server as a toolset
    agent = Agent(ollama_model, toolsets=[server])
    #agent = Agent(MODEL)

    #print(f"Started {COMMAND} (pid={proc.pid}). Enter empty line to exit.")

    while True:
        try:
            msg = input("You: ")
        except EOFError:
            break
        if not msg.strip():
            break

        #try:
        res = agent.run_sync(user_prompt=msg)
        out = getattr(res, "output", None)
        if out is not None:
            print("AI:", out)
        else:
            try:
                print("AI:", res.all_messages())
            except Exception:
                print("AI: (no output)")
        #except Exception as e:
        #    print("Agent error:", e)


if __name__ == "__main__":
    main()
