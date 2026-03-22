# chatgpt_browser_api.py
# pip install playwright playwright-stealth
# playwright install chromium
import asyncio
import json
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Literal, Optional
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
# ─────────────────────────────────────────────────────────
# TYPE ALIASES
# ─────────────────────────────────────────────────────────
ModelMode      = Literal["instant", "thinking"]
ModelVersion   = Literal["latest", "5.2", "5.0", "o3"]
ThinkingEffort = Literal["standard", "extended"]
CHATGPT_URL    = "https://chatgpt.com"
PROFILE_DIR    = "chatgpt_profile"   # persistent browser profile (replaces cookies file)
TIMEOUT_MS     = 90_000
# ─────────────────────────────────────────────────────────
# CONFIG DATACLASS
# ─────────────────────────────────────────────────────────
@dataclass
class ChatConfig:
    mode:            ModelMode      = "instant"
    version:         ModelVersion   = "latest"
    thinking_effort: ThinkingEffort = "extended"
    custom_gpt_id:   Optional[str]  = None
# ─────────────────────────────────────────────────────────
# SHARED BROWSER ARGS
# ─────────────────────────────────────────────────────────
_LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
]
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
# ─────────────────────────────────────────────────────────
# FIRST-TIME LOGIN  (persistent profile — saves everything)
# ─────────────────────────────────────────────────────────
async def login_and_save_profile(profile_dir: str = PROFILE_DIR):
    """
    Opens a visible Chrome window with a persistent profile.
    Log in with your Google account; the entire browser state
    (cookies, localStorage, IndexedDB) is saved to profile_dir
    and reused on every subsequent headless run.
    """
    profile_path = str(Path(profile_dir).resolve())
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            profile_path,
            headless=False,
            channel="chrome",
            args=_LAUNCH_ARGS,
            user_agent=_UA,
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(CHATGPT_URL)
        print("👤  브라우저에서 구글 계정으로 로그인하세요.")
        print("    로그인 완료 후 여기 터미널에서 Enter를 누르세요.")
        await asyncio.get_event_loop().run_in_executor(None, input)
        print(f"💾  Profile saved → {profile_path}")
        await ctx.close()

# ─────────────────────────────────────────────────────────
# CORE CLIENT  (uses persistent profile)
# ─────────────────────────────────────────────────────────
class ChatGPTClient:
    def __init__(
        self,
        config:      ChatConfig = ChatConfig(),
        profile_dir: str        = PROFILE_DIR,
        headless:    bool       = True,
    ):
        self.config      = config
        self.profile_dir = str(Path(profile_dir).resolve())
        self.headless    = headless
        self._pw = self._ctx = self._page = None

    async def start(self):
        self._pw  = await async_playwright().start()
        self._ctx = await self._pw.chromium.launch_persistent_context(
            self.profile_dir,
            headless=self.headless,
            channel="chrome",
            args=_LAUNCH_ARGS,
            user_agent=_UA,
        )
        self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
        await Stealth().apply_stealth_async(self._page)
        await self._navigate_and_configure()

    async def close(self):
        if self._ctx: await self._ctx.close()
        if self._pw:  await self._pw.stop()

    # ── public API ───────────────────────────────────────
    async def send_message(self, text: str) -> str:
        page = self._page
        ta = page.locator("#prompt-textarea")
        await ta.click()
        await ta.fill("")
        await ta.press_sequentially(text, delay=25)
        turns_before = await page.locator('[data-testid^="conversation-turn-"]').count()
        send = page.locator('[data-testid="send-button"]')
        await send.wait_for(state="visible", timeout=5_000)
        await send.click()
        # Poll for new turn (wait_for_function blocked by CSP)
        start = time.time()
        while time.time() - start < TIMEOUT_MS / 1000:
            if await page.locator('[data-testid^="conversation-turn-"]').count() > turns_before:
                break
            await page.wait_for_timeout(300)
        else:
            raise TimeoutError("New conversation turn did not appear.")
        await self._wait_for_done()
        return await self._last_assistant_text()

    async def new_chat(self, config: Optional[ChatConfig] = None):
        if config is not None:
            self.config = config
        await self._navigate_and_configure()

    async def get_history(self) -> list[dict]:
        msgs  = self._page.locator('[data-message-author-role]')
        count = await msgs.count()
        out   = []
        for i in range(count):
            el   = msgs.nth(i)
            role = await el.get_attribute("data-message-author-role")
            text = (await el.inner_text()).strip()
            out.append({"role": role, "text": text})
        return out

    # ── navigation ───────────────────────────────────────
    async def _navigate_and_configure(self):
        cfg = self.config
        if cfg.custom_gpt_id:
            await self._go_to_custom_gpt(cfg.custom_gpt_id)
        else:
            await self._go_to_home()
            await self._set_model(cfg.mode, cfg.version, cfg.thinking_effort)

    async def _go_to_home(self):
        await self._page.goto(CHATGPT_URL, wait_until="domcontentloaded")
        await self._wait_past_cloudflare()
        await self._page.wait_for_selector("#prompt-textarea", timeout=30_000)

    async def _wait_past_cloudflare(self, timeout_s: int = 20):
        start = time.time()
        while time.time() - start < timeout_s:
            title = await self._page.title()
            if "Just a moment" not in title and "잠시만" not in title:
                return
            await self._page.wait_for_timeout(1_000)

    async def _go_to_custom_gpt(self, gpt_id: str):
        if gpt_id.startswith("http"):
            url = gpt_id
        elif gpt_id.startswith("g-"):
            url = f"{CHATGPT_URL}/g/{gpt_id}"
        else:
            url = f"{CHATGPT_URL}/g/g-{gpt_id}"
        await self._page.goto(url, wait_until="domcontentloaded")
        await self._wait_past_cloudflare()
        await self._page.wait_for_selector("#prompt-textarea", timeout=30_000)
        print(f"🤖  Custom GPT loaded: {url}")

    # ── model setup ──────────────────────────────────────
    async def _set_model(self, mode: ModelMode, version: ModelVersion, thinking_effort: ThinkingEffort):
        page = self._page
        # 1. Open model dropdown
        model_btn = page.locator('[data-testid="model-switcher-dropdown-button"]')
        await model_btn.wait_for(state="visible", timeout=8_000)
        await model_btn.click()
        await page.wait_for_timeout(400)
        # 2. Click "Configure…" if present; otherwise the dropdown IS the model picker
        configure = page.locator('[data-testid="model-configure-modal"]')
        if await configure.is_visible():
            await configure.click()
            await page.wait_for_timeout(600)
        # 3. Set version via combobox (paid tier only — free tier has no combobox)
        if version != "latest":
            combobox = page.locator('[role="combobox"]')
            if await combobox.is_visible():
                await combobox.click()
                await page.wait_for_timeout(300)
                opt = page.locator(f'[role="option"]:has-text("{version}")')
                if await opt.count() > 0:
                    await opt.first.click()
                    await page.wait_for_timeout(300)
        # 4. Set mode — buttons contain "Instant" or "Thinking" as first word
        mode_label = "Instant" if mode == "instant" else "Thinking"
        # Try class-based selector first, fall back to text-only
        mode_btn = page.locator(f'button.__menu-item:has-text("{mode_label}")')
        if await mode_btn.count() == 0:
            mode_btn = page.locator(f'button:has-text("{mode_label}")')
        await mode_btn.first.wait_for(state="visible", timeout=5_000)
        await mode_btn.first.click()
        await page.wait_for_timeout(300)
        # 5. Set thinking effort
        if mode == "thinking":
            await self._set_thinking_effort("Extended" if thinking_effort == "extended" else "Standard")
        # 6. Close modal
        close_btn = page.locator('[data-testid="close-button"]')
        if await close_btn.is_visible():
            await close_btn.click()
        else:
            await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)
        print(f"⚙️   Model: mode={mode}, version={version}, effort={thinking_effort if mode=='thinking' else 'n/a'}")

    async def _set_thinking_effort(self, effort_label: str):
        page = self._page
        effort_box = page.locator('[role="combobox"]:has-text("Extended"), [role="combobox"]:has-text("Standard")')
        try:
            await effort_box.first.wait_for(state="visible", timeout=3_000)
            if (await effort_box.first.inner_text()).strip() != effort_label:
                await effort_box.first.click()
                await page.wait_for_timeout(300)
                await page.locator(f'[role="option"]:has-text("{effort_label}")').first.click()
                await page.wait_for_timeout(300)
        except Exception:
            pass

    async def set_thinking_effort_from_composer(self, effort: ThinkingEffort):
        page = self._page
        effort_label = "Extended" if effort == "extended" else "Standard"
        pill = page.locator('.__composer-pill.group\\/pill[aria-haspopup="menu"]')
        await pill.wait_for(state="visible", timeout=5_000)
        await pill.click()
        await page.wait_for_timeout(300)
        await page.locator(f'[role="menuitemradio"]:has-text("{effort_label}")').first.click()
        await page.wait_for_timeout(200)
        print(f"💭  Thinking effort → {effort_label}")

    async def remove_thinking(self):
        btn = self._page.locator('[aria-label*="click to remove"]')
        if await btn.is_visible():
            await btn.click()

    async def _wait_for_done(self):
        page  = self._page
        start = time.time()
        # First wait for stop-button to appear (streaming started)
        await page.wait_for_timeout(500)
        for _ in range(20):
            if await page.locator('[data-testid="stop-button"]').is_visible():
                break
            await page.wait_for_timeout(300)
        # Then wait for stop-button to disappear (streaming finished)
        while time.time() - start < TIMEOUT_MS / 1000:
            if not await page.locator('[data-testid="stop-button"]').is_visible():
                await page.wait_for_timeout(300)
                return
            await page.wait_for_timeout(300)
        raise TimeoutError("Response timed out.")

    async def _last_assistant_text(self) -> str:
        page  = self._page
        msgs  = page.locator('[data-message-author-role="assistant"]')
        count = await msgs.count()
        if count == 0:
            return ""
        last     = msgs.nth(count - 1)
        markdown = last.locator(".markdown")
        if await markdown.count() > 0:
            return (await markdown.inner_text()).strip()
        return (await last.inner_text()).strip()

# ─────────────────────────────────────────────────────────
# SYNC WRAPPER
# ─────────────────────────────────────────────────────────
class ChatGPT:
    """
    Synchronous interface.
        gpt = ChatGPT(ChatConfig())
        print(gpt.chat("Hello!"))
        gpt.close()
    """
    def __init__(self, config: ChatConfig = ChatConfig(), headless: bool = True):
        self._client = ChatGPTClient(config=config, headless=headless)
        self._loop   = asyncio.new_event_loop()
        self._loop.run_until_complete(self._client.start())

    def chat(self, text: str) -> str:
        return self._loop.run_until_complete(self._client.send_message(text))

    def new_chat(self, config: Optional[ChatConfig] = None):
        self._loop.run_until_complete(self._client.new_chat(config))

    def set_thinking_effort(self, effort: ThinkingEffort):
        self._loop.run_until_complete(self._client.set_thinking_effort_from_composer(effort))

    def history(self) -> list[dict]:
        return self._loop.run_until_complete(self._client.get_history())

    def close(self):
        self._loop.run_until_complete(self._client.close())
        self._loop.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
