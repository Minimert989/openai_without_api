# openai_without_api

ChatGPT browser automation — no API key required. Controls a real Chrome browser via Playwright to send messages and receive responses from ChatGPT, including Thinking models and Custom GPTs.

## How it works

Logs into ChatGPT once using a persistent browser profile (cookies + localStorage + IndexedDB). All subsequent runs reuse that profile headlessly — no re-login needed.

## Requirements

```bash
pip install playwright playwright-stealth
playwright install chromium
```

Google Chrome must be installed (`/Applications/Google Chrome.app` on macOS).

## Setup (one time)

```bash
python3 login.py
```

A Chrome window opens. Log in with your Google account, then press **Enter** in the terminal. Your session is saved to `chatgpt_profile/`.

## Usage

```python
from chatgpt_browser_api import ChatGPT, ChatConfig

# Default: Instant mode, latest model
with ChatGPT(ChatConfig()) as gpt:
    print(gpt.chat("What is the capital of France?"))

# Thinking mode
with ChatGPT(ChatConfig(mode="thinking", thinking_effort="extended")) as gpt:
    print(gpt.chat("Solve: x^3 - 6x^2 + 11x - 6 = 0"))

# Custom GPT
with ChatGPT(ChatConfig(custom_gpt_id="g-kZ0eYXlJe-scholar-gpt")) as gpt:
    print(gpt.chat("Find papers on transformer attention"))
```

### ChatConfig options

| Parameter | Values | Default |
|---|---|---|
| `mode` | `"instant"`, `"thinking"` | `"instant"` |
| `version` | `"latest"`, `"5.2"`, `"5.0"`, `"o3"` | `"latest"` |
| `thinking_effort` | `"standard"`, `"extended"` | `"extended"` |
| `custom_gpt_id` | GPT slug, ID, or full URL | `None` |

### ChatGPT class API

```python
gpt.chat(text)                        # send a message, return response
gpt.new_chat(config)                  # start a fresh conversation
gpt.history()                         # list of {role, text} dicts
gpt.set_thinking_effort("extended")   # change effort mid-session
gpt.close()                           # close the browser
```

### Async usage

```python
from chatgpt_browser_api import ChatGPTClient, ChatConfig

async def main():
    client = ChatGPTClient(ChatConfig())
    await client.start()
    print(await client.send_message("Hello!"))
    await client.close()
```

## Files

| File | Purpose |
|---|---|
| `chatgpt_browser_api.py` | Main library |
| `login.py` | One-time login to save browser profile |
| `example.py` | Quick smoke test |
| `chatgpt_profile/` | Saved browser session (gitignored) |

## Notes

- Re-run `login.py` if the session expires
- ChatGPT UI changes may require selector updates in `chatgpt_browser_api.py`
- Version/model availability depends on your ChatGPT plan
