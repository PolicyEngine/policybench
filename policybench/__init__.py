"""PolicyBench package initialization."""

import os

# LiteLLM's development mode loads .env on import, before caller code can
# configure it. Set its mode before any PolicyBench entry point imports it.
os.environ["LITELLM_MODE"] = "PRODUCTION"
