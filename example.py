"""
Quick smoke-test — run after login.py has saved chatgpt_cookies.json
"""
from chatgpt_browser_api import ChatGPT, ChatConfig

# Basic instant chat
with ChatGPT(ChatConfig()) as gpt:
    answer = gpt.chat("What is the capital of France?")
    print("Answer:", answer)
