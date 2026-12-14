import json
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from .logger import setup_logger

logger = setup_logger("DOMController")


def _validate_local_cdp_url(cdp_url: str) -> str:
    """Allow only local loopback Chrome remote-debugging endpoints."""
    parsed = urlparse(str(cdp_url or "").strip())
    if parsed.scheme.lower() not in ("http", "https", "ws", "wss"):
        raise ValueError(f"Unsupported CDP URL scheme: {parsed.scheme}")
    host = (parsed.hostname or "").strip().lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"CDP URL must target localhost/127.0.0.1, got '{host}'")
    return cdp_url


class DOMController:
    """
    Browser DOM automation controller backed by Playwright.
    Defaults to attaching to Chrome Remote Debugging (CDP) on 127.0.0.1:9222,
    falling back to launching an isolated browser when CDP is unavailable.
    """

    def __init__(self, cdp_url=None, prefer_cdp=True):
        self._playwright = None
        self._browser = None
        self._page = None
        self._browser_name = "chrome"
        self._is_cdp = False
        self.cdp_url = cdp_url or os.environ.get("TESS_CHROME_CDP_URL") or "http://127.0.0.1:9222"
        self.prefer_cdp = prefer_cdp

    def _is_portal_active(self):
        import requests
        try:
            res = requests.get("http://localhost:8000/api/browser/status", timeout=1.0)
            if res.status_code == 200:
                return res.json().get("connected", False)
        except Exception:
            pass
        return False

    def _ensure_portal_connected(self):
        if self._is_portal_active():
            return True
            
        import requests
        import time
        try:
            print("Activating TESS Browser Portal...")
            requests.post("http://localhost:8000/api/browser/launch", timeout=1.0)
            
            # Wait up to 10 seconds for it to boot and connect the websocket
            for _ in range(20):
                if self._is_portal_active():
                    print("TESS Browser Portal Connected!")
                    return True
                time.sleep(0.5)
        except Exception as e:
            logger.warning(f"Failed to launch TESS Browser Portal: {e}")
            
        return False

    def _execute_in_portal(self, action, code="", url=""):
        import requests
        try:
            res = requests.post("http://localhost:8000/api/browser/execute", json={
                "action": action,
                "code": code,
                "url": url
            }, timeout=25.0)
            if res.status_code == 200:
                return res.json()
        except Exception as e:
            logger.warning(f"Failed to communicate with TESS Browser Portal: {e}")
        return {"status": "error", "error": "Communication failed"}

    def _reset_session(self):
        if not self._is_cdp:
            try:
                if self._page:
                    self._page.close()
            except Exception:
                pass
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        self._page = None
        self._browser = None
        self._is_cdp = False

    def _is_session_alive(self):
        if not self._page or not self._browser:
            return False
        try:
            if self._page.is_closed():
                return False
            if not self._browser.is_connected():
                return False
            return True
        except Exception:
            return False

    def _launch_browser(self, browser_name="edge", headless=False):
        target = (browser_name or "edge").lower()
        if target in ["edge", "msedge", "microsoft-edge"]:
            try:
                self._browser_name = "edge"
                return self._playwright.chromium.launch(channel="msedge", headless=headless)
            except Exception as e:
                logger.warning(f"MS Edge launch failed; fallback to Chromium: {e}")
        if target == "chrome":
            try:
                self._browser_name = "chrome"
                return self._playwright.chromium.launch(channel="chrome", headless=headless)
            except Exception as e:
                logger.warning(f"Chrome launch failed; fallback to Chromium: {e}")
        self._browser_name = "chromium"
        return self._playwright.chromium.launch(headless=headless)

    def _connect_cdp(self, cdp_url=None):
        """Attach to a running Chrome instance via remote debugging (CDP)."""
        url = _validate_local_cdp_url(cdp_url or self.cdp_url)
        browser = self._playwright.chromium.connect_over_cdp(url, timeout=3000)
        contexts = getattr(browser, "contexts", []) or []
        if contexts and getattr(contexts[0], "pages", None):
            page = contexts[0].pages[-1]
        elif contexts:
            page = contexts[0].new_page()
        else:
            ctx = browser.new_context()
            page = ctx.new_page()
        self._browser = browser
        self._page = page
        self._is_cdp = True
        self._browser_name = "chrome-cdp"
        logger.info(f"Attached to Chrome Remote Debugging at {url}")
        return page

    def _ensure_page(self, headless=False, browser_name="chrome", force_recreate=False):
        if force_recreate:
            self._reset_session()
        if self._is_session_alive():
            if browser_name and not self._is_cdp and browser_name.lower() != self._browser_name:
                self._reset_session()
            else:
                return self._page
        if self._page:
            return self._page
        self._playwright = sync_playwright().start()
        if self.prefer_cdp and not headless:
            try:
                return self._connect_cdp(self.cdp_url)
            except Exception as e:
                logger.info(f"Chrome CDP unavailable at {self.cdp_url} ({e}); falling back to browser launch.")
        self._is_cdp = False
        self._browser = self._launch_browser(browser_name=browser_name, headless=headless)
        self._page = self._browser.new_page()
        return self._page

    def _all_frames(self, page):
        try:
            return list(page.frames)
        except Exception:
            return [page.main_frame]

    def _parse_role_selector(self, selector):
        # role=button;name=Log in;exact=true
        raw = selector[len("role="):].strip()
        parts = [p.strip() for p in raw.split(";") if p.strip()]
        if not parts:
            return None, {}
        role = parts[0]
        opts = {}
        for item in parts[1:]:
            if "=" not in item:
                continue
            k, v = item.split("=", 1)
            k = k.strip().lower()
            v = v.strip()
            if k in ["exact", "checked", "disabled", "selected"]:
                opts[k] = str(v).lower() in ["1", "true", "yes", "on"]
            elif k in ["name", "level"]:
                opts[k] = v
        return role, opts

    def _locator_from_selector(self, container, selector):
        s = str(selector or "").strip()
        if not s:
            return None
        if s.startswith("xpath="):
            return container.locator(f"xpath={s[len('xpath='):]}")
        if s.startswith("css="):
            return container.locator(s[len("css="):])
        if s.startswith("text="):
            txt = s[len("text="):].strip()
            return container.get_by_text(txt)
        if s.startswith("role="):
            role, opts = self._parse_role_selector(s)
            if role:
                try:
                    return container.get_by_role(role, **opts)
                except Exception:
                    return container.get_by_role(role)
        return container.locator(s)

    def _find_locator(self, selector, timeout=8000):
        page = self._ensure_page()
        frames = self._all_frames(page)
        last_err = None
        for frame in frames:
            try:
                loc = self._locator_from_selector(frame, selector)
                if loc is None:
                    continue
                loc.first.wait_for(state="attached", timeout=timeout)
                return loc.first
            except Exception as e:
                last_err = e
                continue
        if last_err:
            raise last_err
        raise RuntimeError(f"Could not locate selector: {selector}")

    def _retry_action(self, fn, retries=2):
        last = None
        for _ in range(retries + 1):
            try:
                return fn()
            except Exception as e:
                last = e
                page = self._ensure_page(force_recreate=True)
                _ = page
        raise last

    def open(self, url=None, headless=False, browser_name="edge"):
        if self._ensure_portal_connected():
            if url:
                res = self._execute_in_portal(action="navigate", url=url)
                if res.get("status") == "success":
                    return f"Browser navigated to {url}"
                else:
                    raise RuntimeError(res.get("error", "Navigation failed"))
            return "Browser session active."

        page = self._ensure_page(headless=headless, browser_name=browser_name)
        if url:
            def _go():
                page.goto(url, timeout=60000, wait_until="domcontentloaded")
            self._retry_action(_go, retries=1)
            return f"DOM session opened and navigated to {url}"
        return "DOM session opened."

    def navigate(self, url, browser_name="edge", headless=False):
        if not url:
            return "Provide a URL for navigation."
        if self._ensure_portal_connected():
            res = self._execute_in_portal(action="navigate", url=url)
            if res.get("status") == "success":
                return f"Browser navigated to {url}"
            else:
                raise RuntimeError(res.get("error", "Navigation failed"))

        page = self._ensure_page(headless=headless, browser_name=browser_name)
        def _go():
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
        self._retry_action(_go, retries=1)
        return f"Navigated to {url}"

    def click(self, selector):
        if not selector:
            return "Provide a selector for click."
        if self._ensure_portal_connected():
            js_code = f"""
            (() => {{
                const selector = {json.dumps(selector)};
                let el = null;
                if (selector.startsWith('xpath=')) {{
                    const xp = selector.substring(6);
                    el = document.evaluate(xp, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                }} else if (selector.startsWith('text=')) {{
                    const txt = selector.substring(5);
                    el = Array.from(document.querySelectorAll('*')).find(e => e.innerText === txt || e.textContent === txt);
                }} else {{
                    const cleanSel = selector.startsWith('css=') ? selector.substring(4) : selector;
                    el = document.querySelector(cleanSel);
                }}
                if (el) {{
                    el.click();
                    return "clicked";
                }}
                throw new Error("Element not found: " + selector);
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return f"Clicked selector: {selector}"
            else:
                raise RuntimeError(res.get("error", f"Click failed on selector: {selector}"))

        def _run():
            loc = self._find_locator(selector)
            loc.scroll_into_view_if_needed(timeout=5000)
            loc.click(timeout=15000)
        self._retry_action(_run, retries=1)
        return f"Clicked selector: {selector}"

    def type(self, selector, text, clear_first=False):
        if not selector:
            return "Provide a selector for typing."
        if self._ensure_portal_connected():
            js_code = f"""
            (() => {{
                const selector = {json.dumps(selector)};
                const text = {json.dumps(text)};
                const clear = {json.dumps(clear_first)};
                let el = null;
                if (selector.startsWith('xpath=')) {{
                    const xp = selector.substring(6);
                    el = document.evaluate(xp, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                }} else if (selector.startsWith('text=')) {{
                    const txt = selector.substring(5);
                    el = Array.from(document.querySelectorAll('*')).find(e => e.innerText === txt || e.textContent === txt);
                }} else {{
                    const cleanSel = selector.startsWith('css=') ? selector.substring(4) : selector;
                    el = document.querySelector(cleanSel);
                }}
                if (el) {{
                    el.focus();
                    if (clear) {{
                        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {{
                            el.value = '';
                        }} else if (el.isContentEditable) {{
                            el.innerText = '';
                        }}
                    }}
                    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {{
                        el.value = clear ? text : el.value + text;
                    }} else if (el.isContentEditable) {{
                        if (clear) el.innerText = text;
                        else el.innerText += text;
                    }}
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    return "typed";
                }}
                throw new Error("Element not found: " + selector);
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return f"Typed into selector: {selector}"
            else:
                raise RuntimeError(res.get("error", f"Typing failed on selector: {selector}"))

        def _run():
            loc = self._find_locator(selector)
            loc.scroll_into_view_if_needed(timeout=5000)
            if clear_first:
                loc.fill(str(text or ""), timeout=15000)
            else:
                loc.click(timeout=10000)
                loc.type(str(text or ""), delay=20, timeout=15000)
        self._retry_action(_run, retries=1)
        return f"Typed into selector: {selector}"

    def press(self, key):
        if self._ensure_portal_connected():
            js_code = f"""
            (() => {{
                const active = document.activeElement || document.body;
                active.dispatchEvent(new KeyboardEvent('keydown', {{ key: {json.dumps(key)}, bubbles: true }}));
                active.dispatchEvent(new KeyboardEvent('keypress', {{ key: {json.dumps(key)}, bubbles: true }}));
                active.dispatchEvent(new KeyboardEvent('keyup', {{ key: {json.dumps(key)}, bubbles: true }}));
                return "pressed";
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return f"Pressed key: {key}"
            else:
                raise RuntimeError(res.get("error", "Press failed"))

        page = self._ensure_page()
        page.keyboard.press(str(key or "").strip())
        return f"Pressed key: {key}"

    def wait_for(self, selector, state="visible", timeout=10000):
        if self._ensure_portal_connected():
            js_code = f"""
            new Promise((resolve, reject) => {{
                const selector = {json.dumps(selector)};
                const timeout = {int(timeout)};
                const start = Date.now();
                
                const check = () => {{
                    let el = null;
                    if (selector.startsWith('xpath=')) {{
                        const xp = selector.substring(6);
                        el = document.evaluate(xp, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                    }} else if (selector.startsWith('text=')) {{
                        const txt = selector.substring(5);
                        el = Array.from(document.querySelectorAll('*')).find(e => e.innerText === txt || e.textContent === txt);
                    }} else {{
                        const cleanSel = selector.startsWith('css=') ? selector.substring(4) : selector;
                        el = document.querySelector(cleanSel);
                    }}
                    
                    if (el) {{
                        resolve("visible");
                    }} else if (Date.now() - start > timeout) {{
                        reject(new Error("Timeout waiting for selector: " + selector));
                    }} else {{
                        setTimeout(check, 250);
                    }}
                }};
                check();
            }})
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return f"Waited for selector: {selector} ({state})"
            else:
                raise RuntimeError(res.get("error", "Wait failed"))

        loc = self._find_locator(selector, timeout=timeout)
        loc.wait_for(state=state, timeout=int(timeout))
        return f"Waited for selector: {selector} ({state})"

    def extract_text(self, selector=None, max_chars=2000):
        if self._ensure_portal_connected():
            js_code = f"""
            (() => {{
                const selector = {json.dumps(selector)};
                let el = document.body;
                if (selector) {{
                    if (selector.startsWith('xpath=')) {{
                        el = document.evaluate(selector.substring(6), document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                    }} else if (selector.startsWith('text=')) {{
                        el = Array.from(document.querySelectorAll('*')).find(e => e.innerText === selector.substring(5));
                    }} else {{
                        el = document.querySelector(selector.startsWith('css=') ? selector.substring(4) : selector);
                    }}
                }}
                return el ? el.innerText : '';
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return str(res.get("result", ""))[:int(max_chars)]
            else:
                raise RuntimeError(res.get("error", "Text extraction failed"))

        page = self._ensure_page()
        if selector:
            txt = self._find_locator(selector, timeout=10000).inner_text(timeout=15000)
        else:
            txt = page.locator("body").inner_text(timeout=15000)
        return (txt or "")[:int(max_chars)]

    def get_html(self, selector=None, max_chars=3000):
        if self._ensure_portal_connected():
            js_code = f"""
            (() => {{
                const selector = {json.dumps(selector)};
                let el = document.body;
                if (selector) {{
                    if (selector.startsWith('xpath=')) {{
                        el = document.evaluate(selector.substring(6), document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
                    }} else {{
                        el = document.querySelector(selector.startsWith('css=') ? selector.substring(4) : selector);
                    }}
                }}
                return el ? el.innerHTML : document.documentElement.outerHTML;
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return str(res.get("result", ""))[:int(max_chars)]
            else:
                raise RuntimeError(res.get("error", "HTML extraction failed"))

        page = self._ensure_page()
        if selector:
            html = self._find_locator(selector, timeout=10000).inner_html(timeout=15000)
        else:
            html = page.content()
        return (html or "")[:int(max_chars)]

    def evaluate(self, script):
        if not script:
            return "Provide JavaScript code for eval."
        if self._ensure_portal_connected():
            res = self._execute_in_portal(action="execute_js", code=script)
            if res.get("status") == "success":
                result = res.get("result")
                try:
                    return json.dumps(result, ensure_ascii=True)
                except Exception:
                    return str(result)
            else:
                raise RuntimeError(res.get("error", "Evaluation failed"))

        page = self._ensure_page()
        result = page.evaluate(script)
        try:
            return json.dumps(result, ensure_ascii=True)
        except Exception:
            return str(result)

    def elements(self, selector=None, limit=20):
        if self._ensure_portal_connected():
            sel = selector or "a,button,input,textarea,select,[role='button'],[role='link']"
            js_code = f"""
            (() => {{
                const sel = {json.dumps(sel)};
                const limit = {int(limit)};
                const nodes = Array.from(document.querySelectorAll(sel)).slice(0, limit);
                return nodes.map((el, idx) => ({{
                    index: idx,
                    tag: (el.tagName || '').toLowerCase(),
                    id: el.id || '',
                    classes: el.className || '',
                    role: el.getAttribute('role') || '',
                    name: el.getAttribute('name') || '',
                    ariaLabel: el.getAttribute('aria-label') || '',
                    text: (el.innerText || el.textContent || '').trim().slice(0, 140),
                    visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
                }}));
            }})()
            """
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return json.dumps(res.get("result"), ensure_ascii=True)
            else:
                raise RuntimeError(res.get("error", "Elements query failed"))

        page = self._ensure_page()
        sel = str(selector or "a,button,input,textarea,select,[role='button'],[role='link']")
        handle = page.evaluate(
            """([css, limit]) => {
                const nodes = Array.from(document.querySelectorAll(css)).slice(0, limit);
                return nodes.map((el, idx) => ({
                    index: idx,
                    tag: (el.tagName || '').toLowerCase(),
                    id: el.id || '',
                    classes: el.className || '',
                    role: el.getAttribute('role') || '',
                    name: el.getAttribute('name') || '',
                    ariaLabel: el.getAttribute('aria-label') || '',
                    text: (el.innerText || el.textContent || '').trim().slice(0, 140),
                    visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
                }));
            }""",
            [sel, int(limit)],
        )
        return json.dumps(handle, ensure_ascii=True)

    def info(self):
        if self._ensure_portal_connected():
            js_code = "JSON.stringify({url: window.location.href, title: document.title, browser: 'TESS Custom Browser'})"
            res = self._execute_in_portal(action="execute_js", code=js_code)
            if res.get("status") == "success":
                return res.get("result")
            else:
                raise RuntimeError(res.get("error", "Info failed"))

        page = self._ensure_page()
        return json.dumps(
            {"url": page.url, "title": page.title(), "browser": self._browser_name},
            ensure_ascii=True,
        )

    def screenshot(self, path=None):
        if self._ensure_portal_connected():
            return "Screenshots are supported natively on the host system."

        page = self._ensure_page()
        target = str(path or "dom_page.png")
        page.screenshot(path=target, full_page=True)
        return f"DOM screenshot saved: {target}"

    def close(self):
        if self._ensure_portal_connected():
            return "Browser Portal active."

        self._reset_session()
        if self._playwright:
            self._playwright.stop()
        self._playwright = None
        return "DOM session closed."

