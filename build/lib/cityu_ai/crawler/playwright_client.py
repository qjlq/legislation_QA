import asyncio
import time
from pathlib import Path
from typing import Optional

from playwright.async_api import Browser, Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright


READINESS_EXPRESSION = "() => document.body ? document.body.innerText.trim().length : 0"
GOTO_TIMEOUT_MS = 30_000
READINESS_TIMEOUT_MS = 90_000
READINESS_POLL_INTERVAL_SECONDS = 0.25


async def _wait_for_body_text(page, *, timeout_ms: int = READINESS_TIMEOUT_MS) -> None:
    deadline = time.monotonic() + (timeout_ms / 1000)

    while True:
        try:
            if await page.evaluate(READINESS_EXPRESSION) > 0:
                return
        except PlaywrightError:
            pass

        if time.monotonic() >= deadline:
            raise PlaywrightTimeoutError(
                f"Timed out after {timeout_ms}ms waiting for non-empty body text"
            )

        await asyncio.sleep(READINESS_POLL_INTERVAL_SECONDS)


class PlaywrightFetcher:
    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
    
    async def start(self):
        """启动Playwright浏览器实例（用于持久化会话）"""
        if self.browser is None:
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch()
    
    async def stop(self):
        """关闭Playwright浏览器实例"""
        if self.browser:
            await self.browser.close()
            self.browser = None
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None
    
    async def fetch_html(self, url: str) -> str:
        """获取HTML内容"""
        # 如果浏览器已启动，则复用；否则创建临时浏览器
        if self.browser is not None:
            page = await self.browser.new_page()
            try:
                await page.goto(url, wait_until="commit", timeout=GOTO_TIMEOUT_MS)
                await _wait_for_body_text(page, timeout_ms=READINESS_TIMEOUT_MS)
                return await page.content()
            finally:
                await page.close()
        else:
            # 向后兼容：每次创建新浏览器
            browser: Browser | None = None
            async with async_playwright() as p:
                try:
                    browser = await p.chromium.launch()
                    page = await browser.new_page()
                    await page.goto(url, wait_until="commit", timeout=GOTO_TIMEOUT_MS)
                    await _wait_for_body_text(page, timeout_ms=READINESS_TIMEOUT_MS)
                    return await page.content()
                finally:
                    if browser is not None:
                        await browser.close()
    
    async def fetch_pdf(self, url: str, max_retries: int = 3) -> bytes:
        """下载PDF文件，通过下载处理捕获PDF内容"""
        if self.browser is None:
            await self.start()
        
        for attempt in range(max_retries):
            # 创建新上下文以启用下载
            context = await self.browser.new_context(
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                java_script_enabled=True,
                accept_downloads=True
            )
            
            page = await context.new_page()
            try:
                # 设置下载处理
                download_future = asyncio.Future()
                download_complete = False
                
                async def process_download(download, future):
                    nonlocal download_complete
                    try:
                        print(f"  Waiting for download to complete: {download.suggested_filename}")
                        download_path = await download.path()
                        print(f"  Download saved to: {download_path}")
                        
                        # 读取文件内容
                        pdf_bytes = Path(download_path).read_bytes()
                        print(f"  Read {len(pdf_bytes)} bytes from download")
                        
                        if not future.done():
                            future.set_result(pdf_bytes)
                        
                        # 删除临时文件
                        Path(download_path).unlink(missing_ok=True)
                        download_complete = True
                    except Exception as e:
                        print(f"  Error processing download: {e}")
                        if not future.done():
                            future.set_exception(e)
                
                def handle_download(download):
                    print(f"  Download started: {download.url}")
                    asyncio.create_task(process_download(download, download_future))
                
                page.on("download", handle_download)
                
                # 设置超时
                page.set_default_timeout(45000)
                
                print(f"  Navigating to {url} (attempt {attempt + 1}/{max_retries})")
                
                # 导航到URL
                response = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                print(f"  Initial response: {response.status if response else 'None'}")
                print(f"  Current URL: {page.url}")
                
                # 等待下载完成（最多30秒）
                try:
                    print(f"  Waiting for download...")
                    pdf_bytes = await asyncio.wait_for(download_future, timeout=30.0)
                    print(f"  ✓ PDF downloaded successfully: {len(pdf_bytes)} bytes")
                    
                    # 验证PDF签名
                    if pdf_bytes[:4] == b'%PDF':
                        print(f"  ✓ Valid PDF signature")
                    else:
                        print(f"  ⚠ Warning: No PDF signature, first bytes: {pdf_bytes[:100]}")
                    
                    await page.close()
                    await context.close()
                    return pdf_bytes
                    
                except asyncio.TimeoutError:
                    print(f"  Timeout waiting for download")
                    
                    # 检查当前页面状态
                    current_url = page.url
                    content = await page.content()
                    print(f"  Current URL: {current_url}")
                    print(f"  Page content length: {len(content)}")
                    
                    # 检查是否有JavaScript重定向
                    if 'document.location.href' in content and '.pdf' in content:
                        print(f"  Found JavaScript redirect")
                        import re
                        match = re.search(r'document\.location\.href\s*=\s*"([^"]+\.pdf)"', content)
                        if match:
                            redirect_url = match.group(1)
                            print(f"  Extracted redirect URL: {redirect_url}")
                            
                            # 尝试直接通过fetch获取
                            try:
                                fetch_result = await page.evaluate("""
                                    async (redirectUrl) => {
                                        try {
                                            const response = await fetch(redirectUrl, {
                                                method: 'GET',
                                                credentials: 'include',
                                                headers: {
                                                    'Accept': 'application/pdf'
                                                }
                                            });
                                            
                                            if (response.ok) {
                                                const arrayBuffer = await response.arrayBuffer();
                                                const bytes = new Uint8Array(arrayBuffer);
                                                return Array.from(bytes);
                                            } else {
                                                return null;
                                            }
                                        } catch (error) {
                                            console.error('Fetch error:', error);
                                            return null;
                                        }
                                    }
                                """, redirect_url)
                                
                                if fetch_result:
                                    pdf_bytes = bytes(fetch_result)
                                    print(f"  ✓ PDF fetched via JavaScript redirect: {len(pdf_bytes)} bytes")
                                    await page.close()
                                    await context.close()
                                    return pdf_bytes
                            except Exception as e:
                                print(f"  Fetch via JavaScript failed: {e}")
                    
                    # 如果没有下载完成，检查是否已经在PDF页面
                    if current_url.endswith('.pdf') and not download_complete:
                        print(f"  Already at PDF URL but no download triggered")
                        # 尝试重新加载以触发下载
                        try:
                            print(f"  Reloading page to trigger download...")
                            await page.reload(wait_until="networkidle", timeout=30000)
                            
                            # 再次等待下载
                            try:
                                pdf_bytes = await asyncio.wait_for(download_future, timeout=10.0)
                                print(f"  ✓ PDF downloaded after reload: {len(pdf_bytes)} bytes")
                                await page.close()
                                await context.close()
                                return pdf_bytes
                            except asyncio.TimeoutError:
                                print(f"  Still no download after reload")
                        except Exception as e:
                            print(f"  Reload failed: {e}")
                    
                    raise ValueError(f"Timeout waiting for PDF download from {url}")
                    
            except Exception as e:
                await page.close()
                await context.close()
                
                if attempt == max_retries - 1:
                    # 最后一次尝试失败，抛出异常
                    print(f"  PDF fetch failed after {max_retries} attempts: {e}")
                    raise
                print(f"  Attempt {attempt + 1} failed: {e}, retrying...")
                await asyncio.sleep(2 ** attempt)  # 指数退避
        
        raise ValueError(f"Failed to fetch PDF after {max_retries} attempts")
