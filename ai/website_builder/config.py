import os

AI_MOCK_MODE = (
    os.getenv("AI_MOCK_MODE", "false").lower() == "true"
)