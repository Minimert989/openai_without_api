"""
최초 1회 실행 — 구글 계정으로 로그인하면 브라우저 전체 상태가
chatgpt_profile/ 디렉토리에 저장됩니다 (쿠키 + localStorage + IndexedDB).
"""
import asyncio
from chatgpt_browser_api import login_and_save_profile

asyncio.run(login_and_save_profile())
