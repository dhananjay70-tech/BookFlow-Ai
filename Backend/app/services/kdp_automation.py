"""Playwright-based Amazon KDP browser automation with validated selectors and explicit user gates."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.config import get_settings
from app.models.job import AmazonApprovalStatus, JobStatus, SubmissionStatus, WorkflowStage
from app.schemas.book import BookMetadata, KdpPublishRequest
from app.utils.file_handler import get_job_generated_dir

logger = logging.getLogger(__name__)

_KDP_LANGUAGE_CODES = {
    "af": "afrikaans",
    "ar": "arabic",
    "br": "breton",
    "ca": "catalan",
    "cy": "welsh",
    "da": "danish",
    "de": "german",
    "en": "english",
    "es": "spanish",
    "eu": "basque",
    "fa": "persian",
    "fi": "finnish",
    "fr": "french",
    "ga": "irish",
    "gd": "scots_gaelic",
    "gl": "galician",
    "gu": "gujarati",
    "he": "hebrew",
    "hi": "hindi",
    "is": "icelandic",
    "it": "italian",
    "ja": "japanese",
    "la": "latin",
    "lb": "luxembourgish",
    "ml": "malayalam",
    "mr": "marathi",
    "nb": "norwegian_bokmal",
    "nl": "dutch",
    "nn": "norwegian_nynorsk",
    "no": "norwegian",
    "oc": "provencal",
    "pt": "portuguese",
    "rm": "romansh",
    "sco": "scots",
    "sv": "swedish",
    "ta": "tamil",
    "zh": "traditional_chinese",
}


class KdpAutomationError(RuntimeError):
    """Base error for KDP browser automation failures."""


class KdpSelectorValidationError(KdpAutomationError):
    """Raised when expected Amazon KDP UI selectors fail runtime validation."""


@dataclass(frozen=True)
class SelectorSpec:
    """Named list of candidate selectors verified at runtime before interaction."""

    name: str
    candidates: tuple[str, ...]
    description: str


# Candidate selectors validated dynamically at runtime (never assumed valid without probing)
KDP_SELECTORS: dict[str, SelectorSpec] = {
    "create_ebook_btn": SelectorSpec(
        name="create_ebook_btn",
        candidates=(
            # Verified against the KDP /create format-picker snapshot:
            # <span data-test-id="create-new-title-format-card-create-new-ebook">
            #   <button class="a-button-text"><span>Create eBook</span></button>
            "[data-test-id='create-new-title-format-card-create-new-ebook'] button",
            # Verified against the live authenticated KDP Bookshelf DOM:
            # <a class="a-button-text a-text-center" href="/action/dualbookshelf.createnew/create">+ Create new title or series</a>
            # The href is locale-independent; text candidates are fallbacks.
            "a[href*='dualbookshelf.createnew/create']",
            "a[href*='createnew/create']",
            "a:has-text('Create new title or series')",
            "a:has-text('Create new title')",
            "a:has-text('+ Create')",
            "button:has-text('Create new title')",
        ),
        description="KDP control to start a Kindle eBook draft",
    ),
    "create_ebook_format_btn": SelectorSpec(
        name="create_ebook_format_btn",
        candidates=(
            # Verified against live KDP /en_US/create format-picker DOM:
            # <span data-test-id="create-new-title-format-card-create-new-ebook" class="a-button ...">
            #   <button class="a-button-text"><span>Create eBook</span></button>
            "[data-test-id='create-new-title-format-card-create-new-ebook'] button",
            "[data-test-id='create-new-title-format-card-create-new-ebook']",
            "button:has-text('Create eBook')",
        ),
        description="KDP format picker button for Kindle eBook",
    ),
    "title_input": SelectorSpec(
        name="title_input",
        candidates=(
            "input[name='data[title]']",
            "input#data-print-book-title",
            "input[aria-label*='Book Title' i]",
            "input[id*='title' i]",
        ),
        description="Book title input field",
    ),
    "language_text_input": SelectorSpec(
        name="language_text_input",
        candidates=(
            "input[aria-label='language-dropdown-editable-text']",
            "input[aria-label*='language' i]",
        ),
        description="Visible KDP language autocomplete control",
    ),
    "language_dropdown_button": SelectorSpec(
        name="language_dropdown_button",
        candidates=("button[aria-label='language-dropdown']",),
        description="Visible KDP language autocomplete dropdown button",
    ),
    "subtitle_input": SelectorSpec(
        name="subtitle_input",
        candidates=(
            "input[name='data[subtitle]']",
            "input[aria-label*='Subtitle' i]",
            "input[id*='subtitle' i]",
        ),
        description="Book subtitle input field",
    ),
    "author_first_input": SelectorSpec(
        name="author_first_input",
        candidates=(
            "input[name*='primary_author'][name*='first_name']",
            "input[aria-label*='First name' i]",
            "input[id*='author-first' i]",
        ),
        description="Primary author first name field",
    ),
    "author_last_input": SelectorSpec(
        name="author_last_input",
        candidates=(
            "input[name*='primary_author'][name*='last_name']",
            "input[aria-label*='Last name' i]",
            "input[id*='author-last' i]",
        ),
        description="Primary author last name field",
    ),
    "description_input": SelectorSpec(
        name="description_input",
        candidates=(
            "textarea[name*='description' i]",
            "div[contenteditable='true'][aria-label*='Description' i]",
            "[data-testid='book-description-editor']",
        ),
        description="Book description editor",
    ),
    "rights_owned_radio": SelectorSpec(
        name="rights_owned_radio",
        candidates=(
            # Verified against live KDP details-page DOM:
            # <input id="non-public-domain" type="radio" name="data-is-public-domain" value="false">
            # "I own the copyright..." is value=false; value=true is PUBLIC DOMAIN — do not select it.
            "input#non-public-domain",
            "input[name='data-is-public-domain'][value='false']",
            "label[for='non-public-domain']",
            "label:has-text('I own the copyright')",
        ),
        description="Publishing rights declaration option (I own the copyright)",
    ),
    "keywords_inputs": SelectorSpec(
        name="keywords_inputs",
        candidates=(
            "input[name*='keywords']",
            "input[id*='keyword']",
            "input[aria-label*='Keyword' i]",
        ),
        description="KDP search keyword inputs",
    ),
    "categories_trigger": SelectorSpec(
        name="categories_trigger",
        candidates=(
            # Verified against live KDP details-page DOM (disabled until the
            # Sexually Explicit Images or Title answer is selected; KDP calls it
            # the Adult-only question in the category warning).
            "#categories-modal-button",
            "button:has-text('Choose categories')",
            "button:has-text('Edit categories')",
        ),
        description="Categories selection modal trigger",
    ),
    "save_and_continue_btn": SelectorSpec(
        name="save_and_continue_btn",
        candidates=(
            "button:has-text('Save and Continue')",
            "input[type='submit'][value*='Save and Continue' i]",
            "#save-and-continue-announce",
        ),
        description="Save and Continue workflow button",
    ),
    "manuscript_upload_input": SelectorSpec(
        name="manuscript_upload_input",
        candidates=(
            "input[type='file'][accept*='epub' i]",
            "input[type='file'][name*='manuscript' i]",
            "input[type='file'][id*='manuscript' i]",
        ),
        description="EPUB manuscript file input",
    ),
    "cover_upload_input": SelectorSpec(
        name="cover_upload_input",
        candidates=(
            "input[type='file'][accept*='jpg' i]",
            "input[type='file'][accept*='image' i]",
            "input[type='file'][name*='cover' i]",
            "input[type='file'][id*='cover' i]",
        ),
        description="Cover image file input",
    ),
    "ai_disclosure_no_radio": SelectorSpec(
        name="ai_disclosure_no_radio",
        candidates=(
            "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
            "div[data-a-accordion-row-name='no'] a.a-accordion-row",
            "div[data-a-accordion-row-name='no'] a:has(h5:has-text('No'))",
        ),
        description="AI-generated content disclosure 'No' accordion row",
    ),
    "ai_disclosure_yes_radio": SelectorSpec(
        name="ai_disclosure_yes_radio",
        candidates=(
            "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
            "div[data-a-accordion-row-name='yes'] a.a-accordion-row",
            "div[data-a-accordion-row-name='yes'] a:has(h5:has-text('Yes'))",
        ),
        description="AI-generated content 'Yes' disclosure accordion row",
    ),
    "previewer_launch_btn": SelectorSpec(
        name="previewer_launch_btn",
        candidates=(
            "button:has-text('Launch Previewer')",
            "a:has-text('Launch Previewer')",
            "#preview-button",
        ),
        description="Kindle Online Previewer trigger",
    ),
    "list_price_input": SelectorSpec(
        name="list_price_input",
        candidates=(
            # Verified live DOM: per-marketplace price inputs named
            # data[digital][channels][amazon][<marketplace>][price_vat_inclusive]
            "input[name='data[digital][channels][amazon][US][price_vat_inclusive]']",
            "input[name*='channels'][name*='amazon'][name*='US'][name*='price' i]",
            "input.price-input[name*='US']",
            "input[aria-label*='List price' i]",
            "input[id*='price-usd' i]",
        ),
        description="USD (Amazon.com) list price input",
    ),
    "publish_ebook_btn": SelectorSpec(
        name="publish_ebook_btn",
        candidates=(
            # Verified live DOM: "Publish Your Kindle eBook" lives in
            # button#save-and-publish-announce inside span#a-button#save-and-publish
            "#save-and-publish button",
            "#save-and-publish-announce",
            "button:has-text('Publish Your Kindle eBook')",
            "input[type='submit'][value*='Publish Your Kindle eBook' i]",
            "#publish-confirm-button",
        ),
        description="Final irreversible Publish Your Kindle eBook button",
    ),
}


@dataclass
class ActivePublishSession:
    """In-memory synchronization primitives for interactive auth and final confirmation."""

    job_id: str
    auth_event: asyncio.Event = field(default_factory=asyncio.Event)
    final_confirm_event: asyncio.Event = field(default_factory=asyncio.Event)
    final_approved: bool | None = None
    notes: str | None = None
    cancel_requested: bool = False
    # Event loop the automation coroutine is running on (set by the runner thread);
    # endpoints use it to signal events thread-safely.
    loop: Any = None


class KdpSessionRegistry:
    """Tracks active interactive KDP automation sessions without storing credentials."""

    def __init__(self) -> None:
        self._sessions: dict[str, ActivePublishSession] = {}

    def create(self, job_id: str) -> ActivePublishSession:
        session = ActivePublishSession(job_id=job_id)
        self._sessions[job_id] = session
        return session

    def get(self, job_id: str) -> ActivePublishSession | None:
        return self._sessions.get(job_id)

    def remove(self, job_id: str) -> None:
        self._sessions.pop(job_id, None)


kdp_session_registry = KdpSessionRegistry()


ProgressCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


class KdpAutomationService:
    """Automates KDP Kindle eBook draft creation, uploads, and user-approved submission via Playwright."""

    def __init__(self, page_factory: Callable[..., Any] | None = None) -> None:
        self.settings = get_settings()
        self._page_factory = page_factory

    _playwright_launch_ok: bool | None = None

    @classmethod
    def check_playwright_available(cls) -> bool:
        """Verify Playwright is installed AND its Chromium binary can actually launch.

        Result is cached for the process lifetime — the health endpoint is polled
        frequently, so we must not spawn a browser on every request.
        """
        if cls._playwright_launch_ok is not None:
            return cls._playwright_launch_ok
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                browser.close()
            cls._playwright_launch_ok = True
        except Exception:
            cls._playwright_launch_ok = False
        return cls._playwright_launch_ok

    async def validate_selector(self, page: Any, spec: SelectorSpec, *, timeout_ms: int = 5000) -> Any:
        """Probe candidate selectors and return the first verified visible/enabled element.

        Iterates ALL matches of each candidate (not just `.first`) — generic text
        selectors like `:has-text('Create')` often match hidden chrome before the
        real control, which previously caused false validation failures.
        """
        for selector in spec.candidates:
            try:
                locator = page.locator(selector)
                count = await locator.count()
                for idx in range(min(count, 10)):
                    candidate = locator.nth(idx)
                    try:
                        await candidate.wait_for(state="visible", timeout=min(timeout_ms, 4000))
                    except Exception:
                        # File inputs on upload widgets may be visually hidden; allow attached file inputs
                        if "input[type='file']" in selector:
                            return candidate
                        continue
                    is_enabled = getattr(candidate, "is_enabled", None)
                    if callable(is_enabled):
                        try:
                            if not await is_enabled():
                                continue
                        except Exception:
                            pass
                    return candidate
            except Exception:
                continue
        raise KdpSelectorValidationError(
            f"Unable to validate KDP UI selector '{spec.name}' ({spec.description}). "
            f"Tried: {', '.join(spec.candidates)}"
        )

    # URL fragments that indicate an Amazon authentication / challenge screen.
    # These are reliable: Amazon serves auth flows under /ap/* paths.
    _AUTH_URL_MARKERS = (
        "ap/signin",
        "ap/mfa",
        "ap/cvf",
        "ap/captcha",
        "ap/register",
        "ap/maplanding",
        "ap/forgot",
        "challenge",
        "signin",
        "sign-in",
    )
    _OTP_URL_MARKERS = ("ap/mfa", "ap/cvf", "otp", "two-step")
    _CAPTCHA_URL_MARKERS = ("captcha", "challenge")

    # STRONG page-content phrases only. Weak phrases like "two-step verification"
    # or "sign in" appear in legitimate KDP pages (e.g. the Bookshelf help link
    # "Two-Step Verification (2SV)") and caused false auth detection — verified
    # against the live authenticated bookshelf DOM. URL markers are authoritative;
    # content markers are only a fallback for CAPTCHA imagery and explicit
    # one-time-code prompts that cannot appear on normal KDP screens.
    _CAPTCHA_CONTENT_MARKERS = (
        "enter the characters you see",
        "type the characters you see",
        "enter the characters below",
    )
    _OTP_CONTENT_MARKERS = (
        "enter the code we sent",
        "we sent you a code",
        "security code",
        "one-time password",
        "one time password",
        "enter your authenticator code",
    )

    async def _page_control_inventory(self, page: Any, limit: int = 25) -> str:
        """List visible buttons/links on the page for selector-failure diagnostics."""
        try:
            items = await page.evaluate(
                """() => {
                    const out = [];
                    document.querySelectorAll(
                        'button, a[href], input[type="submit"], [role="button"]'
                    ).forEach(el => {
                        const r = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        const visible = r.width > 0 && r.height > 0
                            && style.visibility !== 'hidden' && style.display !== 'none';
                        if (!visible) return;
                        const text = (el.innerText || el.value
                            || el.getAttribute('aria-label') || '').trim()
                            .replace(/\\s+/g, ' ').slice(0, 60);
                        if (text) out.push(el.tagName.toLowerCase() + ':' + text);
                    });
                    return out.slice(0, 25);
                }"""
            )
            return " | ".join(str(i) for i in (items or []))[:600]
        except Exception:
            return ""

    @staticmethod
    async def _safe_url(page: Any) -> str:
        try:
            return (getattr(page, "url", "") or "").lower()
        except Exception:
            return ""

    @staticmethod
    async def _safe_title(page: Any) -> str:
        title_fn = getattr(page, "title", None)
        if not callable(title_fn):
            return ""
        try:
            return await title_fn() or ""
        except Exception:
            return ""

    @classmethod
    def _url_is_auth(cls, url: str) -> bool:
        u = (url or "").lower()
        return any(marker in u for marker in cls._AUTH_URL_MARKERS)

    @classmethod
    def _url_auth_kind(cls, url: str) -> str:
        """Classify an auth-ish URL: 'otp' | 'captcha' | 'signin' | ''."""
        u = (url or "").lower()
        if not cls._url_is_auth(u):
            return ""
        if any(marker in u for marker in cls._OTP_URL_MARKERS):
            return "otp"
        if any(marker in u for marker in cls._CAPTCHA_URL_MARKERS):
            return "captcha"
        return "signin"

    @classmethod
    async def _content_auth_kind(cls, page: Any) -> str:
        """Return 'captcha' | 'otp' | '' using only strong content markers."""
        try:
            content_fn = getattr(page, "content", None)
            if not callable(content_fn):
                return ""
            content = ((await content_fn()) or "").lower()
        except Exception:
            return ""
        if any(marker in content for marker in cls._CAPTCHA_CONTENT_MARKERS):
            return "captcha"
        if any(marker in content for marker in cls._OTP_CONTENT_MARKERS):
            return "otp"
        return ""

    @classmethod
    async def is_auth_or_challenge_page(cls, page: Any) -> bool:
        """Detect Amazon sign-in, OTP/MFA, or CAPTCHA challenge screens (never bypassed)."""
        url = await cls._safe_url(page)
        if cls._url_is_auth(url):
            return True
        return bool(await cls._content_auth_kind(page))

    @classmethod
    async def _is_authenticated_kdp_page(cls, page: Any) -> bool:
        """Require a recognizable KDP page before treating sign-in as complete."""
        url = await cls._safe_url(page)
        if not re.match(r"^https?://kdp\.amazon\.com(?:/|$)", url):
            return False
        if cls._url_is_auth(url) or re.search(
            r"/(?:en_[a-z]{2}/)?(?:307|404)(?:[/?#]|$)", url
        ):
            return False

        title = (await cls._safe_title(page)).casefold()
        if "404" in title or "not found" in title:
            return False

        # These controls are from the KDP Bookshelf, title setup, and pricing
        # pages already used by this workflow; a KDP host alone is insufficient.
        authenticated_controls = (
            "a[href*='dualbookshelf.createnew/create']",
            "[data-test-id='create-new-title-format-card-create-new-ebook'] button",
            "input[name='data[title]']",
            "input[aria-label='language-dropdown-editable-text']",
            "input[type='file'][accept*='epub' i]",
            "input.price-input",
            "#save-and-publish button",
        )
        for selector in authenticated_controls:
            try:
                locator = page.locator(selector)
                for index in range(await locator.count()):
                    candidate = locator.nth(index)
                    is_visible = getattr(candidate, "is_visible", None)
                    if not callable(is_visible) or await is_visible():
                        return True
            except Exception as exc:
                logger.debug("KDP authenticated-page selector check failed (%s): %s", selector, exc)
                continue

        try:
            body_text = (await page.inner_text("body") or "").casefold()
        except Exception as exc:
            logger.debug("Could not read KDP page body for authentication check: %s", exc)
            body_text = ""
        if any(
            marker in body_text
            for marker in (
                "your kindle ebook has been submitted",
                "submitted for review",
                "publishing confirmation",
            )
        ):
            return True

        return await cls._any_tax_or_bank_page([page])

    @staticmethod
    def _context_pages(context: Any, preferred_page: Any) -> list[Any]:
        """All open pages in the browser context (sign-in may open a new tab)."""
        pages: list[Any] = []
        try:
            raw = getattr(context, "pages", None)
            if raw:
                pages = list(raw)
        except Exception:
            pages = []
        if not pages and preferred_page is not None:
            pages = [preferred_page]
        if preferred_page is not None and all(p is not preferred_page for p in pages):
            pages.insert(0, preferred_page)
        return pages

    @classmethod
    async def _scan_auth_state(cls, pages: list[Any]) -> dict[str, Any]:
        """Scan every open page and require an authenticated KDP control.

        A non-auth page such as KDP's /en_US/307 error route is not proof of
        authentication. `signature` also tracks readiness so SPA transitions
        reset the activity-based timeout.
        """
        waiting = False
        kind = ""
        sig_parts: list[str] = []
        primary_url, primary_title = "", ""
        kdp_ready = False
        for p in pages:
            url = await cls._safe_url(p)
            title = await cls._safe_title(p)
            if not primary_url:
                primary_url, primary_title = url, title
            url_kind = cls._url_auth_kind(url)
            content_kind = await cls._content_auth_kind(p)
            page_ready = await cls._is_authenticated_kdp_page(p)
            kdp_ready = kdp_ready or page_ready
            sig_parts.append(f"{url}|{title}|{url_kind or content_kind}|{page_ready}")
            if url_kind or content_kind:
                waiting = True
                # URL classification wins; fall back to strong content markers.
                page_kind = url_kind or content_kind
                if page_kind in ("captcha", "otp"):
                    kind = page_kind
                elif not kind:
                    kind = page_kind or "signin"
        if not waiting and not kdp_ready:
            waiting = True
            kind = "page"
        return {
            "waiting": waiting,
            "kind": kind,
            "kdp_ready": kdp_ready,
            "url": primary_url,
            "title": primary_title,
            "signature": "||".join(sorted(sig_parts)),
        }

    @staticmethod
    def _resolve_active_page(pages: list[Any], preferred: Any) -> Any:
        """Pick the page to continue automation on after auth completes."""
        if not pages:
            return preferred
        # Prefer the original page if it is still open.
        if preferred is not None and any(p is preferred for p in pages):
            return preferred
        return pages[0]

    @staticmethod
    def _auth_prompt_for_kind(kind: str) -> str:
        if kind == "page":
            return (
                "KDP has not loaded a verifiable authenticated page (the browser may be on an "
                "error or redirect page). Complete sign-in manually if requested, then navigate "
                "to a working KDP page and click 'I've Completed Sign-In — Resume'."
            )
        if kind == "captcha":
            return (
                "A CAPTCHA challenge was detected. Complete it manually in the browser window — "
                "BookFlow never solves CAPTCHAs — then the workflow resumes automatically."
            )
        if kind == "otp":
            return (
                "Amazon is requesting OTP / two-step verification. Approve the sign-in prompt on your "
                "device or enter the code in the browser window, then the workflow resumes automatically."
            )
        return (
            "Please complete Amazon KDP sign-in directly in the browser window "
            "(or click 'I've Completed Sign-In — Resume'), then the workflow continues automatically."
        )

    async def _wait_for_field_ready(
        self, page: Any, locator: Any, field_name: str, *, timeout_ms: int = 10000
    ) -> None:
        try:
            await locator.wait_for(state="visible", timeout=timeout_ms)
            deadline = time.monotonic() + timeout_ms / 1000
            is_enabled = getattr(locator, "is_enabled", None)
            if not callable(is_enabled):
                raise KdpAutomationError("enabled state is not available")
            while not await is_enabled():
                if time.monotonic() >= deadline:
                    raise KdpAutomationError("control remained disabled")
                await page.wait_for_timeout(200)
        except Exception as exc:
            logger.error("KDP details field %s is not ready: %s", field_name, exc)
            raise KdpAutomationError(
                f"KDP details field '{field_name}' is not visible and enabled: {exc}"
            ) from exc

    async def _fill_and_verify_details_field(
        self, page: Any, locator: Any, value: str, field_name: str
    ) -> None:
        try:
            await self._wait_for_field_ready(page, locator, field_name)
            await locator.fill(value)
            actual = await locator.input_value()
        except Exception as exc:
            logger.error("KDP details field %s could not be filled: %s", field_name, exc)
            raise KdpAutomationError(
                f"KDP details field '{field_name}' could not be filled: {exc}"
            ) from exc
        if actual != value:
            reason = (
                f"entered value was not retained (expected length {len(value)}, "
                f"actual length {len(actual or '')})"
            )
            logger.error("KDP details field %s validation failed: %s", field_name, reason)
            raise KdpAutomationError(f"KDP details field '{field_name}' is invalid: {reason}.")

    async def _select_amazon_custom_dropdown(
        self,
        page: Any,
        *,
        field_name: str,
        input_spec: SelectorSpec,
        trigger_spec: SelectorSpec,
        native_selector: str,
        value: str,
        job_id: str | None = None,
    ) -> str:
        """Select an option through Amazon's visible autocomplete UI and verify its binding."""
        try:
            input_loc = await self.validate_selector(page, input_spec, timeout_ms=10000)
            await self._wait_for_field_ready(page, input_loc, field_name)
            trigger = await self.validate_selector(page, trigger_spec, timeout_ms=10000)
            await self._wait_for_field_ready(page, trigger, field_name)

            native_select = page.locator(native_selector).first
            if await native_select.count() != 1:
                raise KdpAutomationError(
                    f"the native value control {native_selector!r} is missing or ambiguous"
                )
            native_option = native_select.locator(f"option[value={json.dumps(value)}]")
            if await native_option.count() != 1:
                raise KdpAutomationError(
                    f"the native value control has no unique option for {value!r}"
                )
            display_label = (await native_option.inner_text()).strip()
            if not display_label:
                raise KdpAutomationError(
                    f"the native option for {value!r} has no visible label"
                )

            await trigger.click(timeout=10000)

            menu = None
            for control in (input_loc, trigger):
                for attribute in ("aria-controls", "aria-owns"):
                    menu_id = await control.get_attribute(attribute)
                    if menu_id:
                        candidate = page.locator(f'[id={json.dumps(menu_id)}]').first
                        try:
                            await candidate.wait_for(state="visible", timeout=3000)
                        except Exception:
                            continue
                        menu = candidate
                        break
                if menu is not None:
                    break

            if menu is None:
                visible_menus = page.locator("ul.ui-autocomplete:visible")
                await visible_menus.first.wait_for(state="visible", timeout=10000)
                matching_menus = []
                for index in range(await visible_menus.count()):
                    candidate = visible_menus.nth(index)
                    text_lines = {
                        line.strip().casefold()
                        for line in (await candidate.inner_text()).splitlines()
                        if line.strip()
                    }
                    if display_label.casefold() in text_lines:
                        matching_menus.append(candidate)
                if len(matching_menus) != 1:
                    raise KdpAutomationError(
                        f"expected one visible autocomplete menu containing "
                        f"{display_label!r}, found {len(matching_menus)}"
                    )
                menu = matching_menus[0]

            option = menu.get_by_text(display_label, exact=True)
            if await option.count() != 1:
                raise KdpAutomationError(
                    f"expected one visible {display_label!r} option, found {await option.count()}"
                )
            await self._wait_for_field_ready(page, option, field_name)
            await option.click(timeout=10000)

            deadline = time.monotonic() + 5.0
            actual_label = ""
            actual_value = ""
            while time.monotonic() < deadline:
                actual_label = (await input_loc.input_value()).strip()
                actual_value = await native_select.input_value()
                if (
                    actual_label.casefold() == display_label.casefold()
                    and actual_value == value
                ):
                    logger.info(
                        "KDP custom dropdown %s selected %r (%s)",
                        field_name,
                        display_label,
                        value,
                    )
                    return value
                await page.wait_for_timeout(100)

            raise KdpAutomationError(
                f"selection verification failed (visible label={actual_label!r}, "
                f"native value={actual_value!r}, expected label={display_label!r}, "
                f"value={value!r})"
            )
        except Exception as exc:
            logger.error("KDP custom dropdown %s selection failed: %s", field_name, exc)
            artifact_context = ""
            if job_id:
                try:
                    artifact_context = "; " + await self._capture_failure_context(
                        page, job_id, f"{field_name.lower().replace(' ', '_')}_selection"
                    )
                except Exception:
                    logger.exception(
                        "Could not capture KDP custom dropdown %s failure artifacts",
                        field_name,
                    )
            raise KdpAutomationError(
                f"KDP details field '{field_name}' could not select {value!r}: "
                f"{exc}{artifact_context}"
            ) from exc

    async def _set_kdp_language(
        self, page: Any, language: str, *, job_id: str | None = None
    ) -> str:
        normalized = (language or "").strip().casefold().replace("_", "-")
        base_language = normalized.split("-", 1)[0]
        language_value = _KDP_LANGUAGE_CODES.get(
            normalized,
            _KDP_LANGUAGE_CODES.get(
                base_language,
                normalized.replace("-", "_").replace(" ", "_"),
            ),
        )
        if not language_value:
            logger.error("KDP details field Language is missing from metadata.")
            raise KdpAutomationError(
                "KDP details field 'Language' is missing; refusing to choose a default."
            )

        return await self._select_amazon_custom_dropdown(
            page,
            field_name="Language",
            input_spec=KDP_SELECTORS["language_text_input"],
            trigger_spec=KDP_SELECTORS["language_dropdown_button"],
            native_selector="#data-language-native",
            value=language_value,
            job_id=job_id,
        )

    @staticmethod
    async def _read_kdp_details_state(page: Any) -> dict[str, Any]:
        state = await page.evaluate(
            """() => {
                const value = selector => {
                    const el = document.querySelector(selector);
                    return el ? (el.value ?? '') : null;
                };
                const checkedValue = selector => {
                    const el = document.querySelector(`${selector}:checked`);
                    return el ? el.value : null;
                };
                return {
                    title: value('input[name="data[title]"]'),
                    subtitle: value('input[name="data[subtitle]"]'),
                    author_first: value('input[name="data[primary_author][first_name]"]'),
                    author_last: value('input[name="data[primary_author][last_name]"]'),
                    description: value('input[name="data[description]"]'),
                    language: value('select[name="data[language]"]'),
                    rights_checked: Boolean(document.querySelector('#non-public-domain')?.checked),
                    rights_value: value('input[name="data[is_public_domain]"]'),
                    adult_radio: checkedValue('input[name="data[is_adult_content]-radio"]'),
                    adult_value: value('input[name="data[is_adult_content]"]'),
                    keywords: [...document.querySelectorAll('input[name^="data[keywords]"]')]
                        .map(el => el.value),
                    category_ids: [...document.querySelectorAll(
                        'input[name^="data[selected_browse_nodes]"][name$="[id]"]'
                    )].map(el => el.value).filter(Boolean),
                    category_labels: [...document.querySelectorAll('.react-categories ul li')]
                        .map(el => el.innerText.trim()).filter(Boolean),
                    marketplace: value('select[name="data[digital][home_marketplace]"]')
                };
            }"""
        )
        return state if isinstance(state, dict) else {}

    @staticmethod
    def _adult_declaration_verified(state: dict[str, Any], expected: str | None = None) -> bool:
        """Verify an explicit KDP radio selection and its backing form value."""
        selected = state.get("adult_radio")
        bound_value = state.get("adult_value")
        return (
            selected in ("true", "false")
            and selected == bound_value
            and (expected is None or selected == expected)
        )

    @staticmethod
    def _details_form_issues(state: dict[str, Any], expected: dict[str, Any]) -> list[str]:
        issues: list[str] = []
        if not state:
            return ["Details form state could not be read from the KDP page."]

        for key, label in (
            ("title", "Book title"),
            ("author_first", "Author first name"),
            ("author_last", "Author last name"),
            ("description", "Description"),
            ("language", "Language"),
        ):
            if key == "author_first" and not expected.get(key):
                continue
            actual = state.get(key)
            wanted = expected.get(key)
            if not isinstance(actual, str) or not actual.strip():
                issues.append(f"{label}: required value is blank.")
            elif key == "description":
                actual_text = re.sub(
                    r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(actual))
                ).strip()
                wanted_text = re.sub(
                    r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(str(wanted or "")))
                ).strip()
                if actual_text != wanted_text:
                    issues.append(
                        f"{label}: entered text was not retained "
                        f"(expected length {len(wanted_text)}, actual length {len(actual_text)})."
                    )
            elif actual.casefold() != str(wanted or "").casefold():
                issues.append(f"{label}: value does not match the source metadata.")

        subtitle = expected.get("subtitle")
        if subtitle:
            actual = state.get("subtitle")
            if not isinstance(actual, str) or not actual.strip():
                issues.append("Subtitle: provided metadata was not entered.")
            elif actual != subtitle:
                issues.append("Subtitle: entered value does not match the source metadata.")
        if len(str(expected.get("title") or "")) + len(str(subtitle or "")) > 200:
            issues.append("Book title and subtitle: combined length exceeds KDP's 200-character limit.")

        if not state.get("rights_checked") or state.get("rights_value") != "false":
            issues.append(
                "Publishing rights: the user-confirmed 'I own the copyright' option is not selected."
            )
        expected_adult = "true" if expected.get("adult_content") else "false"
        actual_adult_radio = state.get("adult_radio")
        if actual_adult_radio not in ("true", "false"):
            issues.append(
                "Sexually Explicit Images or Title: an explicit Yes/No answer is not selected."
            )
        elif actual_adult_radio != expected_adult:
            issues.append(
                "Sexually Explicit Images or Title: the selected answer differs from the user's choice."
            )
        if (
            not KdpAutomationService._adult_declaration_verified(state, expected_adult)
            or state.get("adult_value") != expected_adult
        ):
            issues.append(
                "Adult-only category gate: the selected answer is not reflected in KDP's form value."
            )

        expected_keywords = expected.get("keywords") or []
        actual_keywords = state.get("keywords") or []
        for index, keyword in enumerate(expected_keywords):
            actual = actual_keywords[index] if index < len(actual_keywords) else None
            if actual != keyword:
                issues.append(f"Keyword {index + 1}: entered value is missing or differs from metadata.")
        if not isinstance(state.get("marketplace"), str) or not state["marketplace"].strip():
            issues.append("Primary marketplace: no value is selected.")
        return issues

    @staticmethod
    def _details_state_summary(state: dict[str, Any]) -> dict[str, Any]:
        return {
            "title_present": bool(state.get("title")),
            "subtitle_present": bool(state.get("subtitle")),
            "author_first_present": bool(state.get("author_first")),
            "author_last_present": bool(state.get("author_last")),
            "description_length": len(str(state.get("description") or "")),
            "language": state.get("language"),
            "rights_checked": state.get("rights_checked"),
            "adult_radio": state.get("adult_radio"),
            "adult_value": state.get("adult_value"),
            "keyword_count": sum(bool(value) for value in (state.get("keywords") or [])),
            "category_count": len(state.get("category_ids") or []),
            "category_labels": state.get("category_labels") or [],
            "marketplace": state.get("marketplace"),
        }

    @staticmethod
    async def _visible_validation_messages(page: Any) -> list[str]:
        try:
            messages = await page.evaluate(
                """() => {
                    const visible = el => {
                        const r = el.getBoundingClientRect();
                        const s = getComputedStyle(el);
                        return r.width > 0 && r.height > 0
                            && s.display !== 'none' && s.visibility !== 'hidden';
                    };
                    return [...document.querySelectorAll(
                        '.a-alert-inline-error, [role="alert"], [aria-invalid="true"]'
                    )].filter(visible).map(el => {
                        const input = el.matches('input,select,textarea')
                            ? el : el.querySelector('input,select,textarea');
                        const field = input
                            ? (input.name || input.id || input.getAttribute('aria-label') || 'form field')
                            : (el.id || 'form');
                        const text = (el.innerText || el.textContent || '').trim()
                            .replace(/\\s+/g, ' ');
                        return text ? `${field}: ${text}` : '';
                    }).filter(Boolean);
                }"""
            )
            return [str(message) for message in (messages or []) if str(message).strip()]
        except Exception as exc:
            logger.warning("Could not read KDP inline validation messages: %s", exc)
            return []

    @staticmethod
    def _unique_job_artifact_path(job_id: str, filename: str) -> Path:
        out_dir = get_job_generated_dir(job_id)
        candidate = out_dir / filename
        if not candidate.exists():
            return candidate
        stem, suffix = candidate.stem, candidate.suffix
        while True:
            candidate = out_dir / f"{stem}_{time.time_ns()}{suffix}"
            if not candidate.exists():
                return candidate

    async def _capture_failure_context(
        self,
        page: Any,
        job_id: str,
        name: str,
        screenshots: list[str] | None = None,
    ) -> str:
        """Save screenshot + HTML snapshot + return a human-readable page-state summary."""
        shot = await self._capture_screenshot(page, job_id, f"kdp_fail_{name}.png")
        if shot and screenshots is not None:
            screenshots.append(shot)
        html_path = None
        try:
            html = await page.content()
            html_path = self._unique_job_artifact_path(job_id, f"kdp_fail_{name}.html")
            html_path.write_text(html, encoding="utf-8")
        except Exception as exc:
            logger.warning("Could not save KDP failure HTML snapshot %s: %s", name, exc)
        url = await self._safe_url(page)
        title = await self._safe_title(page)
        messages = await self._visible_validation_messages(page)
        return (
            f"page_url={url} title={title!r} screenshot={shot} html={html_path} "
            f"inline_validation_messages={messages!r}"
        )

    # Extra keywords used to fuzzy-match KDP browse-node labels when the AI's
    # suggested path does not exist verbatim in KDP's category tree.
    _CATEGORY_SYNONYMS = {
        "resume": ("resume", "cv", "biograph", "memoir", "career", "reference", "profile"),
        "resumes": ("resume", "cv", "biograph", "memoir", "career", "reference", "profile"),
        "career": ("career", "job", "reference", "business", "occupation"),
        "careers": ("career", "job", "reference", "business", "occupation"),
        "reference": ("reference", "test", "certification", "study"),
        "computers": ("computer", "software", "technology", "tech", "internet"),
        "technology": ("computer", "software", "technology", "tech", "digital"),
    }

    @classmethod
    def _category_option_score(cls, option_text: str, segments: list[str]) -> int:
        """Score a browse-node label against the suggested path segments.

        Exact keyword hits score 10; each additional distinct keyword that appears
        in the label adds 2 (capped at 6) so e.g. "Job Hunting & Careers" beats
        "Business Development & Entrepreneurship" for career/resume segments.
        """
        text = option_text.strip().lower()
        if not text or text == "select one":
            return -1
        matched: set[str] = set()
        exact = False
        words = set(re.findall(r"[a-z0-9]+", text))
        for seg in segments:
            needle = seg.strip().lower()
            if not needle:
                continue
            keywords = {needle, *cls._CATEGORY_SYNONYMS.get(needle, ())}
            for kw in keywords:
                if not kw:
                    continue
                if text == kw:
                    exact = True
                elif kw in text:
                    matched.add(kw)
                elif kw in words or (len(kw) >= 4 and any(w.startswith(kw[:4]) for w in words)):
                    matched.add(kw)
        return (10 if exact else 0) + min(6, 2 * len(matched))

    _CATEGORY_CHECKBOX_SELECTOR = (
        ".a-popover-modal input[type='checkbox'], [role='dialog'] input[type='checkbox']"
    )

    async def _category_checkboxes(self, page: Any) -> list[dict[str, Any]]:
        """Return unchecked placement checkboxes inside the categories modal."""
        cbs = page.locator(self._CATEGORY_CHECKBOX_SELECTOR)
        out: list[dict[str, Any]] = []
        try:
            count = await cbs.count()
        except Exception:
            return out
        for i in range(count):
            cb = cbs.nth(i)
            try:
                if not await cb.is_visible() or await cb.is_checked():
                    continue
                label = await cb.evaluate(
                    "el => { const l = el.closest('label'); return l ? l.innerText.trim() : ''; }"
                )
                out.append({"index": i, "label": label or ""})
            except Exception:
                continue
        return out

    async def _check_category_boxes(
        self, page: Any, segments: list[str], max_checks: int
    ) -> int:
        """Check the best-scoring placement checkboxes; returns how many were checked.

        KDP renders these as fancy checkboxes whose real <input> is visually hidden,
        so Playwright's .check() fails actionability — click the wrapping <label>
        via DOM instead, which toggles the input and fires the change events React
        listens to. Candidates are re-queried after every check because the panel
        re-renders and indexes go stale.
        """
        checked = 0
        cbs = page.locator(self._CATEGORY_CHECKBOX_SELECTOR)
        for _ in range(max_checks):
            candidates = await self._category_checkboxes(page)
            if not candidates:
                break
            best = max(
                candidates,
                key=lambda c: self._category_option_score(c["label"], segments),
            )
            score = self._category_option_score(best["label"], segments)
            if checked > 0 and score < 6:
                break
            if checked > 0 and score <= 0:
                break
            try:
                await cbs.nth(best["index"]).evaluate(
                    "el => { const l = el.closest('label'); (l || el).click(); }"
                )
                await asyncio.sleep(0.5)
                checked += 1
            except Exception:
                break
        return checked

    async def _fill_kdp_categories(
        self, page: Any, metadata: BookMetadata, job_id: str | None = None
    ) -> bool:
        """Fill the KDP categories modal (verified live DOM).

        The modal has cascading <select name='react-aui-*'> dropdowns that navigate
        Amazon's browse-node tree, plus a "Placement" panel of checkboxes — one per
        child of the deepest selected node. Checking a box is what actually creates
        a category placement (max 3, tracked by an "N out of 3" counter). Selecting
        in the dropdowns alone does NOT place a category.

        Strategy: for up to 3 placements, click "Add another category", drill the
        selects toward the best-scoring nodes, and check the best-scoring
        checkboxes. Root categories already used by earlier chains are skipped.
        """
        declaration_state = await self._read_kdp_details_state(page)
        if not self._adult_declaration_verified(declaration_state):
            artifact_context = ""
            if job_id is not None:
                artifact_context = "; " + await self._capture_failure_context(
                    page, job_id, "categories_adult_declaration", screenshots=None
                )
            logger.error(
                "KDP category selection blocked: explicit Sexually Explicit Images or Title "
                "answer is not selected and verified."
            )
            raise KdpAutomationError(
                "KDP categories cannot be selected until the explicit Sexually Explicit Images "
                "or Title answer (the Adult-only category gate) is selected and verified."
                + artifact_context
            )

        paths = [c for c in (metadata.suggested_categories or []) if c.strip()][:3]
        if not paths:
            return False
        segments = [
            seg.strip()
            for path in paths
            for seg in path.split(">")
            if seg.strip()
        ]
        if not segments:
            return False
        try:
            selects = page.locator("select[name^='react-aui']")
            used_root_ids: set[str] = set()
            placements = 0

            async def _placeholder_select() -> Any | None:
                for _ in range(40):  # poll up to ~4s for the next level's select
                    for i in range(await selects.count()):
                        cand = selects.nth(i)
                        try:
                            if not await cand.is_visible():
                                continue
                            val = await cand.evaluate("el => el.value")
                            if '"key"' not in (val or ""):
                                return cand
                        except Exception:
                            continue
                    await asyncio.sleep(0.1)
                return None

            async def _best_option(target: Any, exclude_ids: set[str]) -> tuple[int, int, list[dict]]:
                options = await target.evaluate(
                    "el => [...el.options].map(o => ({text: o.text.trim(), value: o.value}))"
                )
                best_idx, best_score = -1, 0
                for idx, opt in enumerate(options):
                    if '"key"' not in (opt.get("value") or ""):
                        continue
                    if exclude_ids and '"level":0' in (opt.get("value") or ""):
                        try:
                            node_id = str(json.loads(opt["value"]).get("nodeId", ""))
                            if node_id and node_id in exclude_ids:
                                continue
                        except Exception:
                            pass
                    score = self._category_option_score(opt.get("text", ""), segments)
                    if score > best_score:
                        best_idx, best_score = idx, score
                return best_idx, best_score, options

            for chain in range(3):
                if placements >= 3:
                    break
                if chain > 0:
                    add_btn = page.locator("button:has-text('Add another category')").last
                    try:
                        if await add_btn.count() == 0 or not await add_btn.is_enabled():
                            break
                        await add_btn.click()
                        await asyncio.sleep(1.5)
                    except Exception:
                        break
                # Drill this chain: at each level, check whether the placement
                # panel already offers a strong match (>=8); if so check boxes and
                # finish. Otherwise descend via the best-scoring select option.
                chain_checked = False
                for _ in range(6):
                    if placements >= 3:
                        break
                    # Strong checkbox match -> place and stop drilling.
                    cands = await self._category_checkboxes(page)
                    best_cb = max(
                        (self._category_option_score(c["label"], segments) for c in cands),
                        default=-1,
                    )
                    if best_cb >= 8:
                        n = await self._check_category_boxes(page, segments, 3 - placements)
                        placements += n
                        chain_checked = n > 0
                        break
                    target = await _placeholder_select()
                    if target is None:
                        break
                    best_idx, best_score, options = await _best_option(target, used_root_ids)
                    if best_idx < 0:
                        break
                    # Root-level selects (level:0) accept the best remaining root
                    # even with a weak score so later chains can reach distinct
                    # top-level categories; deeper levels require a real match.
                    is_root = any('"level":0' in (o.get("value") or "") for o in options[:3])
                    if best_score < (1 if is_root else 3):
                        break
                    await target.select_option(index=best_idx)
                    try:
                        chosen = await target.evaluate(
                            "el => { try { const o = el.options[el.selectedIndex]; return JSON.parse(o.value); } catch(e) { return {}; } }"
                        )
                        if chosen.get("level") == 0 and chosen.get("nodeId"):
                            used_root_ids.add(str(chosen["nodeId"]))
                    except Exception:
                        pass
                    await asyncio.sleep(1.2)
                # Ensure each chain yields at least one placement when possible.
                if not chain_checked and placements < 3:
                    n = await self._check_category_boxes(page, segments, 3 - placements)
                    placements += n
                # Drain any leftover placeholder selects in this chain so the next
                # "Add another category" chain starts clean.
                for _ in range(6):
                    target = await _placeholder_select()
                    if target is None:
                        break
                    best_idx, best_score, _ = await _best_option(target, set())
                    if best_idx < 0:
                        break
                    await target.select_option(index=best_idx)
                    await asyncio.sleep(0.8)
            # KDP auto-places nodes when a drill-down reaches a leaf, so our own
            # counter can under-report — verify against the modal's checked boxes.
            checked_boxes = await page.evaluate(
                """() => {
                    const m = [...document.querySelectorAll('.a-popover-modal, [role=dialog]')]
                        .find(d => d.offsetWidth);
                    if (!m) return 0;
                    return [...m.querySelectorAll('input[type=checkbox]')]
                        .filter(c => c.checked).length;
                }"""
            )
            total = max(placements, int(checked_boxes or 0))
            logger.info("KDP categories placements: %d", total)
            return total > 0
        except Exception as exc:
            logger.info("KDP category modal fill skipped: %s", exc)
            return False

    async def _click_button_resilient(
        self, page: Any, locator: Any, job_id: str, label: str
    ) -> None:
        """Click a KDP button, surviving sticky overlays/processing spinners.

        KDP's Save & Continue can be covered by sticky nav or temporarily
        unstable while EPUB processing runs — scroll into view, retry the
        normal click, then fall back to a DOM click which bypasses hit-testing.
        """
        try:
            await locator.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            await locator.click(timeout=15000)
            return
        except Exception as exc:
            logger.info("%s normal click failed (%s); trying DOM click", label, exc)
        try:
            await locator.evaluate("el => el.click()")
            return
        except Exception as exc:
            logger.info("%s DOM click failed (%s); trying force click", label, exc)
        await locator.click(timeout=15000, force=True)

    async def _complete_ai_disclosure_subquestions(self, page: Any, disc: Any) -> None:
        """Fill the expanded KDP generative-AI questionnaire after 'Yes'.

        Verified DOM: selects #generative-ai-questionnaire-{text,images,translations}
        with NONE/PARTIAL_AND_*/FEW_AND_*/etc values; non-NONE answers reveal tool
        text inputs and an affirmation control inside the same accordion.
        """
        try:
            mappings = [
                (
                    "#generative-ai-questionnaire-text",
                    "PARTIAL_AND_MINIMAL" if disc.ai_generated_text else "NONE",
                ),
                (
                    "#generative-ai-questionnaire-images",
                    "FEW_AND_MINIMAL" if disc.ai_generated_images else "NONE",
                ),
                ("#generative-ai-questionnaire-translations", "NONE"),
            ]
            for sel, val in mappings:
                loc = page.locator(sel).first
                try:
                    if await loc.count() > 0:
                        await loc.select_option(value=val)
                        await asyncio.sleep(0.6)
                except Exception as exc:
                    logger.info("AI disclosure select %s skipped: %s", sel, exc)
            # Tool inputs appear for each non-NONE answer — fill visible ones.
            tool_inputs = page.locator(
                "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
                "input[type='text'], "
                "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
                "input:not([type])"
            )
            for i in range(await tool_inputs.count()):
                inp = tool_inputs.nth(i)
                try:
                    if await inp.is_visible():
                        await inp.fill("Google Gemini")
                except Exception:
                    continue
            await self._ensure_ai_affirmations_checked(page, timeout_s=120.0)
            # Fallback: any native checkbox/radio still unchecked inside the
            # questionnaire accordion.
            affirms_native = page.locator(
                "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
                "input[type='checkbox'], "
                "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
                "input[type='radio']"
            )
            for i in range(await affirms_native.count()):
                cb = affirms_native.nth(i)
                try:
                    if await cb.is_visible() and not await cb.is_checked():
                        await cb.evaluate("el => { const l = el.closest('label'); (l || el).click(); }")
                        await asyncio.sleep(0.3)
                except Exception:
                    continue
        except Exception as exc:
            logger.info("AI disclosure sub-questions skipped: %s", exc)

    async def _ensure_ai_affirmations_checked(self, page: Any, timeout_s: float = 120.0) -> None:
        """Check every unchecked KDP 'confirm your answers are accurate' box.

        These are React role=checkbox divs labelled mdn-checkbox-label-* that only
        render after KDP finishes processing the uploaded files. Success is measured
        by the shrinking count of aria-checked='false' matches — checked boxes
        detach from the locator, so get_attribute on it is unreliable.
        """
        try:
            affirms = page.locator(
                "div[role='checkbox'][aria-checked='false']"
                "[aria-labelledby^='mdn-checkbox-label']"
            )
            deadline = time.monotonic() + timeout_s
            seen_any = False
            while time.monotonic() < deadline:
                before = await affirms.count()
                if before == 0:
                    if seen_any:
                        return  # every affirmation now checked
                    await asyncio.sleep(1.0)
                    continue
                seen_any = True
                box = affirms.first
                try:
                    if not await box.is_visible():
                        await asyncio.sleep(1.0)
                        continue
                    await box.click(timeout=4000)
                except Exception:
                    await asyncio.sleep(1.0)
                    continue
                await asyncio.sleep(0.8)
                if await affirms.count() >= before:
                    # Click did not register — try the wrapping label once.
                    try:
                        await box.evaluate(
                            "el => { const l = el.closest('label'); (l || el).click(); }"
                        )
                    except Exception:
                        pass
                    await asyncio.sleep(0.8)
        except Exception:
            pass

    async def _wait_for_step_advance(
        self,
        page: Any,
        job_id: str,
        step_name: str,
        stay_marker: str,
        timeout_s: float = 25.0,
        expected_fields: dict[str, Any] | None = None,
    ) -> None:
        """After Save & Continue, verify KDP actually advanced past the current step.

        KDP validates required fields client-side; a failed save silently stays on
        the same step. Poll the URL — if `stay_marker` is still present after the
        timeout, dump diagnostics and raise a clear error instead of failing later
        on an unrelated selector.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while loop.time() < deadline:
            url = await self._safe_url(page)
            if stay_marker not in url:
                return
            await asyncio.sleep(1.0)
        # Grace re-check: KDP's save→redirect can land right at the deadline.
        await asyncio.sleep(2.0)
        if stay_marker not in await self._safe_url(page):
            return
        inline_errors = await self._visible_validation_messages(page)
        field_summary: dict[str, Any] = {}
        field_issues: list[str] = []
        if step_name == "details":
            try:
                state = await self._read_kdp_details_state(page)
                field_summary = self._details_state_summary(state)
                if expected_fields is not None:
                    field_issues = self._details_form_issues(state, expected_fields)
            except Exception as exc:
                field_issues = [f"Could not inspect details fields: {exc}"]
        logger.error(
            "KDP did not advance from %s: field_issues=%s inline_validation=%s "
            "field_state=%s",
            step_name,
            field_issues,
            inline_errors,
            field_summary,
        )
        ctx = await self._capture_failure_context(page, job_id, f"stuck_{step_name}")
        raise KdpAutomationError(
            f"KDP did not advance past the '{step_name}' step after Save and Continue "
            f"(URL still contains '{stay_marker}'). "
            f"field_issues={field_issues!r} inline_validation={inline_errors!r} "
            f"field_state={field_summary!r}. {ctx}"
        )

    async def _capture_screenshot(self, page: Any, job_id: str, filename: str) -> str | None:
        try:
            shot_path = self._unique_job_artifact_path(job_id, filename)
            await page.screenshot(path=str(shot_path), full_page=False)
            return str(shot_path)
        except Exception as exc:
            logger.debug("Screenshot capture skipped (%s): %s", filename, exc)
            return None

    async def run_workflow(
        self,
        *,
        job_id: str,
        metadata: BookMetadata,
        epub_path: str,
        cover_path: str,
        request: KdpPublishRequest,
        session: ActivePublishSession,
        on_update: ProgressCallback,
    ) -> dict[str, Any]:
        """Execute the 15-step KDP publishing workflow with interactive auth & final approval gates."""
        if not request.confirm_start:
            raise ValueError("Explicit user confirmation (confirm_start=true) is required.")
        if not request.rights_confirmed:
            raise ValueError("Publishing rights confirmation (rights_confirmed=true) is required.")
        if not request.ai_disclosure_confirmed:
            raise ValueError("AI-content disclosure confirmation (ai_disclosure_confirmed=true) is required.")
        if request.is_adult_content is None:
            raise ValueError(
                "An explicit answer to KDP's Sexually Explicit Images or Title question "
                "(also used by the Adult-only category gate) is required."
            )

        epub_file = Path(epub_path)
        cover_file = Path(cover_path)
        if not epub_file.exists():
            raise FileNotFoundError(f"Validated EPUB file not found: {epub_file}")
        if not cover_file.exists():
            raise FileNotFoundError(f"Validated cover file not found: {cover_file}")

        screenshots: list[str] = []

        async def emit(payload: dict[str, Any]) -> None:
            res = on_update(payload)
            if asyncio.iscoroutine(res):
                await res

        async def _sel(spec: SelectorSpec, *, timeout_ms: int = 5000) -> Any:
            """validate_selector + debug artifacts: on failure, record the actual
            page URL/title and save a screenshot + HTML snapshot for diagnosis."""
            try:
                return await self.validate_selector(page, spec, timeout_ms=timeout_ms)
            except KdpSelectorValidationError as exc:
                shot = await self._capture_screenshot(page, job_id, f"kdp_selector_fail_{spec.name}.png")
                html_path = None
                try:
                    html = await page.content()
                    html_path = self._unique_job_artifact_path(
                        job_id, f"kdp_selector_fail_{spec.name}.html"
                    )
                    html_path.write_text(html, encoding="utf-8")
                except Exception:
                    pass
                page_url = await self._safe_url(page)
                page_title = await self._safe_title(page)
                controls = await self._page_control_inventory(page)
                logger.warning(
                    "KDP selector '%s' failed on %s title=%r. Available buttons and links: %s",
                    spec.name,
                    page_url,
                    page_title,
                    controls or "(none found)",
                )
                raise KdpSelectorValidationError(
                    f"{exc} | actual_page_url={page_url} title={page_title!r} "
                    f"visible_controls={controls!r} "
                    f"screenshot={shot} html_snapshot={html_path}"
                ) from exc

        if request.dry_run:
            await emit(
                {
                    "status": JobStatus.PENDING.value,
                    "current_stage": WorkflowStage.VALIDATED.value,
                    "submission_status": SubmissionStatus.NOT_STARTED.value,
                    "amazon_approval_status": AmazonApprovalStatus.NOT_SUBMITTED.value,
                    "progress": 88.0,
                    "message": "Dry run verified all KDP preflight requirements without opening live Amazon KDP.",
                }
            )
            return {
                "dry_run": True,
                "submission_status": SubmissionStatus.NOT_STARTED.value,
                "amazon_approval_status": AmazonApprovalStatus.NOT_SUBMITTED.value,
                "kdp_title_id": None,
                "confirmation_reference": None,
                "screenshot_paths": [],
                "message": "Dry-run preflight checks passed. No KDP draft or submission was performed.",
            }

        playwright_ctx = None
        browser_context = None
        page = None

        try:
            if self._page_factory is not None:
                page = await self._page_factory(job_id=job_id, request=request)
            else:
                from playwright.async_api import async_playwright

                playwright_ctx = await async_playwright().start()
                profile_dir = self.settings.kdp_profile_path / "default"
                profile_dir.mkdir(parents=True, exist_ok=True)
                headless = (
                    request.headless
                    if request.headless is not None
                    else self.settings.kdp_headless
                )
                logger.info(
                    "Launching KDP Chromium job_id=%s headless=%s profile=%s",
                    job_id,
                    headless,
                    profile_dir,
                )
                browser_context = await playwright_ctx.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=headless,
                    viewport={"width": 1366, "height": 900},
                    args=["--start-maximized"],
                )
                browser_version = "unknown"
                try:
                    if browser_context.browser is not None:
                        browser_version = browser_context.browser.version
                except Exception:
                    pass
                logger.info(
                    "KDP Chromium launched job_id=%s version=%s headless=%s",
                    job_id,
                    browser_version,
                    headless,
                )
                await emit(
                    {
                        "status": JobStatus.RUNNING.value,
                        "current_stage": WorkflowStage.PUBLISHING.value,
                        "progress": 88.5,
                        "message": (
                            f"Chromium browser launched (headless={headless}, "
                            f"v{browser_version}). Keep this window open — Amazon "
                            "sign-in/OTP may be required."
                        ),
                    }
                )
                page = browser_context.pages[0] if browser_context.pages else await browser_context.new_page()
                page.set_default_timeout(self.settings.kdp_action_timeout_ms)

            # Step 1: Open Amazon KDP
            await emit(
                {
                    "status": JobStatus.RUNNING.value,
                    "current_stage": WorkflowStage.PUBLISHING.value,
                    "progress": 89.0,
                    "message": "Opening Amazon KDP Bookshelf.",
                }
            )
            bookshelf_url = f"{self.settings.kdp_base_url.rstrip('/')}/en_US/bookshelf"
            # KDP often redirects immediately (sign-in, region, or session restore),
            # which surfaces as net::ERR_ABORTED. Retry once, then evaluate whatever
            # page the redirect landed on instead of failing outright.
            for nav_attempt in range(2):
                try:
                    await page.goto(bookshelf_url, wait_until="domcontentloaded")
                    break
                except Exception as nav_exc:
                    logger.warning(
                        "KDP bookshelf navigation attempt %d interrupted: %s", nav_attempt + 1, nav_exc
                    )
                    if nav_attempt == 1:
                        await asyncio.sleep(1.5)
                    else:
                        await asyncio.sleep(1.0)
            final_url = await self._safe_url(page)
            if final_url.startswith(("chrome-error://", "about:blank", "chrome://")):
                raise KdpAutomationError(
                    f"Could not load Amazon KDP bookshelf (browser ended on '{final_url}'). "
                    "Check network connectivity and retry publishing."
                )

            # Steps 2 & 3: Interactive authentication / OTP / CAPTCHA handling.
            # Scans every open page — Amazon sign-in can happen in a popup/new tab.
            page = await self._ensure_kdp_session(
                page, browser_context, job_id, session, emit, screenshots
            )

            # KDP may require one-time tax & banking setup before publishing
            page = await self._wait_for_tax_bank_setup(
                page, job_id, session, emit, screenshots, context=browser_context
            )

            # KDP limits the number of unfinished titles — repeatedly clicking
            # "Create new title" fails silently at Save & Continue ("Title creation
            # limit reached"). If a draft for this book already exists on the
            # bookshelf, resume it instead of creating another title.
            resumed_draft_id: str | None = None
            try:
                draft_ids = await page.evaluate(
                    """() => {
                        const ids = new Set();
                        document.querySelectorAll('a[href*="title-setup/kindle/"]').forEach(a => {
                            const m = (a.href || '').match(/title-setup\\/kindle\\/([A-Za-z0-9]+)/);
                            if (m) ids.add(m[1]);
                        });
                        return [...ids];
                    }"""
                )
                wanted = (metadata.title or "").strip().lower()
                base = self.settings.kdp_base_url.rstrip("/")
                for did in (draft_ids or [])[:5]:
                    probe_url = f"{base}/en_US/title-setup/kindle/{did}/details"
                    try:
                        await page.goto(probe_url, wait_until="domcontentloaded")
                        await page.wait_for_timeout(2500)
                        existing_title = await page.evaluate(
                            "() => { const el = document.querySelector('input[name=\"data[title]\"]');"
                            " return el ? el.value : ''; }"
                        )
                        if wanted and wanted in (existing_title or "").lower():
                            resumed_draft_id = did
                            break
                    except Exception as probe_exc:
                        logger.info("KDP draft probe %s failed: %s", did, probe_exc)
                if resumed_draft_id is None and draft_ids:
                    # No title match — return to the bookshelf for the create flow.
                    await page.goto(bookshelf_url, wait_until="domcontentloaded")
                    await page.wait_for_load_state("domcontentloaded")
            except Exception as resume_exc:
                logger.info("KDP draft resume check skipped: %s", resume_exc)
                resumed_draft_id = None

            if resumed_draft_id is not None:
                await emit(
                    {
                        "status": JobStatus.RUNNING.value,
                        "current_stage": WorkflowStage.PUBLISHING.value,
                        "progress": 91.0,
                        "message": (
                            f"Resuming existing KDP draft {resumed_draft_id} "
                            "instead of creating a new title."
                        ),
                    }
                )
                page = await self._ensure_kdp_session(
                    page, browser_context, job_id, session, emit, screenshots
                )
            else:
                # Step 4: Navigate to Kindle eBook creation.
                # KDP may land directly on the /create format picker (the
                # bookshelf can redirect there) — then the eBook card's
                # "Create eBook" button is the correct control, and the
                # bookshelf "Create new title" anchor does not exist.
                async def _open_format_picker() -> None:
                    nonlocal page
                    picker_url = await self._safe_url(page)
                    if not self._is_kdp_format_picker_url(picker_url):
                        raise KdpAutomationError(
                            "Refusing to click the KDP Create eBook control outside the "
                            f"verified format picker (current URL: {picker_url!r})."
                        )

                    # The /create picker is a React app; wait for its exact
                    # Kindle card before checking the button's visible state.
                    try:
                        await page.wait_for_selector(
                            "[data-test-id='create-new-title-format-card-create-new-ebook'] "
                            "button",
                            state="visible",
                            timeout=20000,
                        )
                    except Exception:
                        logger.info(
                            "KDP format picker did not render within 20s; "
                            "running the validated selector probe for diagnostics."
                        )
                        await _sel(KDP_SELECTORS["create_ebook_btn"], timeout_ms=8000)
                    format_btn = page.locator(KDP_SELECTORS["create_ebook_btn"].candidates[0])
                    enabled_deadline = time.monotonic() + 8.0
                    is_enabled = getattr(format_btn, "is_enabled", None)
                    if not callable(is_enabled):
                        raise KdpAutomationError(
                            "Cannot verify whether the KDP Create eBook button is enabled."
                        )
                    while not await is_enabled():
                        if time.monotonic() >= enabled_deadline:
                            format_btn = await _sel(
                                KDP_SELECTORS["create_ebook_btn"], timeout_ms=8000
                            )
                            break
                        await page.wait_for_timeout(250)

                    format_btn = await _sel(KDP_SELECTORS["create_ebook_btn"], timeout_ms=8000)
                    button_text = (await format_btn.inner_text()).strip()
                    aria_label = await format_btn.get_attribute("aria-label")
                    accessible_name = (aria_label or button_text).strip()
                    if accessible_name != "Create eBook":
                        raise KdpAutomationError(
                            "Refusing to click an unexpected KDP format-picker control: "
                            f"accessible name was {accessible_name!r}."
                        )

                    await format_btn.click()
                    await page.wait_for_url(
                        re.compile(r"/title-setup/kindle(?:-ebook)?/[^/?#]+(?:[/?#]|$)", re.IGNORECASE),
                        wait_until="domcontentloaded",
                        timeout=30000,
                    )
                    page = await self._ensure_kdp_session(
                        page, browser_context, job_id, session, emit, screenshots
                    )
                    if not self._is_kdp_ebook_setup_url(await self._safe_url(page)):
                        raise KdpAutomationError(
                            "KDP Create eBook was clicked, but navigation to the Kindle "
                            f"eBook setup page was not confirmed (current URL: "
                            f"{await self._safe_url(page)!r})."
                        )
                    await _sel(KDP_SELECTORS["title_input"], timeout_ms=30000)

                if self._is_kdp_format_picker_url(await self._safe_url(page)):
                    logger.info("KDP already on /create format picker; selecting Kindle eBook.")
                    await emit(
                        {
                            "status": JobStatus.RUNNING.value,
                            "current_stage": WorkflowStage.PUBLISHING.value,
                            "progress": 91.5,
                            "message": "KDP opened the create-format picker; selecting Kindle eBook.",
                        }
                    )
                    await _open_format_picker()
                else:
                    try:
                        create_btn = await _sel(KDP_SELECTORS["create_ebook_btn"])
                    except KdpSelectorValidationError:
                        # Bookshelf control absent — the page may already be the
                        # format picker under a non-standard URL.
                        logger.info(
                            "Bookshelf create control not found; trying KDP format picker."
                        )
                        await _open_format_picker()
                    else:
                        await create_btn.click()
                        await page.wait_for_load_state("domcontentloaded")
                        page = await self._ensure_kdp_session(
                            page, browser_context, job_id, session, emit, screenshots
                        )
                        new_page_url = await self._safe_url(page)
                        if self._is_kdp_format_picker_url(new_page_url):
                            await _open_format_picker()
                        elif not self._is_kdp_ebook_setup_url(new_page_url):
                            raise KdpAutomationError(
                                "KDP did not open the format picker or Kindle eBook setup "
                                f"after selecting Create new title (current URL: {new_page_url!r})."
                            )

            # Extract KDP draft title ID from URL if assigned
            kdp_title_id = self._extract_kdp_title_id(getattr(page, "url", ""))
            await emit(
                {
                    "status": JobStatus.RUNNING.value,
                    "current_stage": WorkflowStage.PUBLISHING.value,
                    "submission_status": SubmissionStatus.DRAFT_CREATED.value,
                    "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
                    "progress": 92.0,
                    "message": "Kindle eBook draft created on KDP.",
                }
            )

            # Step 5: Enter and verify the details fields before saving.
            if not metadata.title.strip():
                logger.error("KDP details field Book title is blank in metadata.")
                raise KdpAutomationError("KDP details field 'Book title' is missing from metadata.")
            title_loc = await _sel(KDP_SELECTORS["title_input"])
            await self._fill_and_verify_details_field(
                page, title_loc, metadata.title.strip(), "Book title"
            )

            subtitle_value = (metadata.subtitle or "").strip()
            if subtitle_value:
                sub_loc = await _sel(KDP_SELECTORS["subtitle_input"], timeout_ms=10000)
                await self._fill_and_verify_details_field(
                    page, sub_loc, subtitle_value, "Subtitle"
                )

            author = (
                (metadata.author or "").strip()
                or str((metadata.provenance.verified_from_pdf or {}).get("author") or "").strip()
            )
            if not author:
                logger.error(
                    "KDP details field Author is missing and no verified PDF author is available."
                )
                raise KdpAutomationError(
                    "KDP details field 'Author' is missing; no verified PDF author is available, "
                    "so no name will be invented."
                )
            author_parts = author.split()
            author_first = " ".join(author_parts[:-1]) if len(author_parts) > 1 else ""
            author_last = author_parts[-1]
            if author_first:
                first_loc = await _sel(KDP_SELECTORS["author_first_input"])
                await self._fill_and_verify_details_field(
                    page, first_loc, author_first, "Author first name"
                )
            last_loc = await _sel(KDP_SELECTORS["author_last_input"])
            await self._fill_and_verify_details_field(
                page, last_loc, author_last, "Author last name"
            )

            language_value = await self._set_kdp_language(
                page, metadata.language, job_id=job_id
            )

            # Description: KDP renders a CKEditor 4 widget (iframe.cke_wysiwyg_frame)
            # bound to hidden input data[description]. Prefer the CKEDITOR JS API so
            # the binding stays in sync; fall back to plain field selectors.
            desc_text = metadata.description.strip()[:4000]
            if not desc_text:
                logger.error("KDP details field Description is blank in metadata.")
                raise KdpAutomationError("KDP details field 'Description' is missing from metadata.")
            desc_done = False
            try:
                desc_done = bool(
                    await page.evaluate(
                        """(text) => {
                            const k = window.CKEDITOR;
                            if (!k || !k.instances) return false;
                            const names = Object.keys(k.instances);
                            if (!names.length) return false;
                            k.instances[names[0]].setData(text);
                            return true;
                        }""",
                        desc_text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>"),
                    )
                )
            except Exception as ck_exc:
                logger.info("CKEditor description API unavailable: %s", ck_exc)
            if not desc_done:
                desc_loc = await _sel(KDP_SELECTORS["description_input"], timeout_ms=4000)
                await self._fill_and_verify_details_field(
                    page, desc_loc, desc_text, "Description"
                )

            # Step 9 & 10: Rights, adult-content declaration, keywords, categories
            try:
                rights_loc = await _sel(KDP_SELECTORS["rights_owned_radio"])
                await self._wait_for_field_ready(page, rights_loc, "Publishing rights")
                await rights_loc.click()
                rights_checked = await rights_loc.is_checked()
                rights_value = await page.locator(
                    "input[name='data[is_public_domain]']"
                ).input_value()
            except Exception as exc:
                artifact_context = await self._capture_failure_context(
                    page, job_id, "publishing_rights", screenshots=screenshots
                )
                logger.error("KDP Publishing Rights interaction failed: %s", exc)
                raise KdpAutomationError(
                    f"KDP Publishing Rights could not be selected and verified: {exc}; "
                    f"{artifact_context}"
                ) from exc
            if not request.rights_confirmed or not rights_checked or rights_value != "false":
                artifact_context = await self._capture_failure_context(
                    page, job_id, "publishing_rights", screenshots=screenshots
                )
                logger.error(
                    "KDP details field Publishing rights failed verification: "
                    "confirmed=%s checked=%s form_value=%r",
                    request.rights_confirmed,
                    rights_checked,
                    rights_value,
                )
                raise KdpAutomationError(
                    "KDP details field 'Publishing rights' was not verified. "
                    "The user must confirm the copyright declaration before continuing. "
                    + artifact_context
                )

            # KDP uses this one explicit radio group both for the sexually explicit
            # declaration and for the Adult-only category gate. Its hidden binding
            # defaults to "false", so only the checked radio proves an answer exists.
            adult_value = "true" if request.is_adult_content else "false"
            adult_radio = page.locator(
                f"input[name='data[is_adult_content]-radio'][value='{adult_value}']"
            ).first
            adult_label = page.locator(
                f"label:has(input[name='data[is_adult_content]-radio'][value='{adult_value}'])"
            ).first
            hidden_adult = page.locator("input[name='data[is_adult_content]'][type='hidden']").first
            try:
                await self._wait_for_field_ready(
                    page, adult_label, "Sexually Explicit Images or Title answer"
                )
                if not await adult_radio.is_checked():
                    await adult_label.click(timeout=4000)
                adult_deadline = time.monotonic() + 5.0
                while time.monotonic() < adult_deadline:
                    if (
                        await adult_radio.is_checked()
                        and await hidden_adult.input_value() == adult_value
                    ):
                        break
                    await page.wait_for_timeout(200)
                else:
                    raise KdpAutomationError(
                        "KDP's explicit Sexually Explicit Images or Title answer was not "
                        "retained in the Adult-only category gate."
                    )
            except Exception as exc:
                artifact_context = await self._capture_failure_context(
                    page, job_id, "adult_declaration", screenshots=screenshots
                )
                logger.error(
                    "KDP adult declaration failed verification: requested=%s error=%s",
                    adult_value,
                    exc,
                )
                raise KdpAutomationError(
                    f"KDP's Sexually Explicit Images or Title / Adult-only declaration "
                    f"failed verification: {exc}; {artifact_context}"
                ) from exc

            await self._fill_keywords(page, metadata.keywords)

            # AI-suggested categories are not sufficiently precise to select a
            # marketplace placement automatically. Preserve existing KDP choices.
            logger.info(
                "KDP suggested categories were not changed automatically; preserving existing selections."
            )

            expected_fields = {
                "title": metadata.title.strip(),
                "subtitle": subtitle_value or None,
                "author_first": author_first,
                "author_last": author_last,
                "description": desc_text,
                "language": language_value,
                "keywords": [keyword[:50] for keyword in metadata.keywords[:7]],
                "adult_content": request.is_adult_content,
            }
            try:
                details_state = await self._read_kdp_details_state(page)
            except Exception as exc:
                artifact_context = await self._capture_failure_context(
                    page, job_id, "details_state_unreadable", screenshots=screenshots
                )
                logger.error("Could not verify KDP details form state: %s", exc)
                raise KdpAutomationError(
                    f"KDP details state could not be verified before Save and Continue: "
                    f"{exc}; {artifact_context}"
                ) from exc
            field_issues = self._details_form_issues(details_state, expected_fields)
            state_summary = self._details_state_summary(details_state)
            logger.info(
                "KDP details pre-save state: %s; validation_issues=%s",
                state_summary,
                field_issues,
            )
            if field_issues:
                artifact_context = await self._capture_failure_context(
                    page, job_id, "details_pre_save", screenshots=screenshots
                )
                logger.error("KDP details validation blocked Save and Continue: %s", field_issues)
                raise KdpAutomationError(
                    "KDP details fields failed pre-save validation: "
                    + "; ".join(field_issues)
                    + "; "
                    + artifact_context
                )

            cat_debug_path = self._unique_job_artifact_path(
                job_id, "kdp_categories_debug.json"
            )
            cat_debug_path.write_text(
                json.dumps(
                    {
                        "attempted": False,
                        "reason": "AI suggestions are not applied automatically.",
                        "existing_category_count": len(details_state.get("category_ids") or []),
                        "existing_category_labels": details_state.get("category_labels") or [],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            pre_save_path = self._unique_job_artifact_path(job_id, "kdp_pre_save_state.json")
            pre_save_path.write_text(
                json.dumps(state_summary, indent=2),
                encoding="utf-8",
            )

            save_btn = await _sel(KDP_SELECTORS["save_and_continue_btn"])
            await self._click_button_resilient(page, save_btn, job_id, "details_save")
            await page.wait_for_load_state("domcontentloaded")
            # KDP may raise a confirmation dialog after Save & Continue (marketplace
            # change, category warning, etc.) — accept visible confirm buttons.
            for _ in range(25):
                await asyncio.sleep(0.5)
                if "/details" not in await self._safe_url(page):
                    break
                try:
                    dlg_btn = page.locator(
                        ".a-popover-modal:visible button.a-button-primary, "
                        "[role='dialog']:visible button.a-button-primary, "
                        ".a-popover-modal:visible button:has-text('Continue'), "
                        "[role='dialog']:visible button:has-text('Continue'), "
                        ".a-popover-modal:visible button:has-text('OK'), "
                        "[role='dialog']:visible button:has-text('OK')"
                    ).last
                    if await dlg_btn.count() > 0 and await dlg_btn.is_visible():
                        await dlg_btn.click(timeout=3000)
                except Exception:
                    pass
            # KDP validates required fields client-side — verify we actually left
            # the details step instead of failing later on the content page.
            await self._wait_for_step_advance(
                page,
                job_id,
                "details",
                "/details",
                timeout_s=90.0,
                expected_fields=expected_fields,
            )
            page = await self._ensure_kdp_session(
                page, browser_context, job_id, session, emit, screenshots
            )

            # Step 6, 7, 8, 11: Content page (EPUB manuscript, Cover, AI Disclosure, Preview)
            manuscript_input = await _sel(KDP_SELECTORS["manuscript_upload_input"])
            await manuscript_input.set_input_files(str(epub_file))
            await emit(
                {
                    "status": JobStatus.RUNNING.value,
                    "submission_status": SubmissionStatus.MANUSCRIPT_UPLOADED.value,
                    "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
                    "progress": 94.0,
                    "message": "EPUB manuscript uploaded to KDP draft.",
                }
            )

            cover_input = await _sel(KDP_SELECTORS["cover_upload_input"])
            await cover_input.set_input_files(str(cover_file))
            await emit(
                {
                    "status": JobStatus.RUNNING.value,
                    "submission_status": SubmissionStatus.COVER_UPLOADED.value,
                    "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
                    "progress": 95.0,
                    "message": "Cover image uploaded to KDP draft.",
                }
            )

            # AI-content questionnaire: verified DOM is an accordion
            # (div[data-a-accordion-row-name='yes'|'no']) — answering 'Yes' expands
            # per-type dropdowns (texts/images/translations) plus tool inputs.
            disc = metadata.ai_disclosure
            ai_yes = bool(disc.ai_generated_text or disc.ai_generated_images)
            ai_spec = (
                KDP_SELECTORS["ai_disclosure_yes_radio"]
                if ai_yes
                else KDP_SELECTORS["ai_disclosure_no_radio"]
            )
            ai_loc = await _sel(ai_spec)
            await ai_loc.click()
            await asyncio.sleep(1.5)
            if ai_yes:
                await self._complete_ai_disclosure_subquestions(page, disc)

            # DRM question: required radio data[is_drm]-radio (value 'true' applies
            # DRM, 'false' allows PDF/EPUB download and reveals a consent checkbox).
            try:
                drm_yes = page.locator(
                    "input[name='data[is_drm]-radio'][value='true']"
                ).first
                if await drm_yes.count() > 0:
                    label = page.locator(
                        "label:has(input[name='data[is_drm]-radio'][value='true'])"
                    ).first
                    target = label if await label.count() > 0 else drm_yes
                    await target.click(timeout=5000)
                    await asyncio.sleep(0.8)
                else:
                    drm_no = page.locator(
                        "input[name='data[is_drm]-radio'][value='false']"
                    ).first
                    if await drm_no.count() > 0:
                        label = page.locator(
                            "label:has(input[name='data[is_drm]-radio'][value='false'])"
                        ).first
                        target = label if await label.count() > 0 else drm_no
                        await target.click(timeout=5000)
                        await asyncio.sleep(0.8)
                        consent = page.locator("#data-non-drm-download-consent").first
                        if await consent.count() > 0:
                            try:
                                if not await consent.is_checked():
                                    await consent.evaluate("el => el.click()")
                            except Exception:
                                pass
            except Exception as drm_exc:
                logger.info("DRM question skipped: %s", drm_exc)

            try:
                preview_btn = await _sel(KDP_SELECTORS["previewer_launch_btn"], timeout_ms=3000)
                await preview_btn.click()
            except KdpSelectorValidationError:
                logger.info("Previewer button not immediately clickable; continuing to pricing.")

            save_content_btn = await _sel(KDP_SELECTORS["save_and_continue_btn"])
            # KDP validates the content step client-side; late-rendering controls
            # (AI affirmations, DRM) can still be pending — retry Save & Continue
            # a few times, re-checking affirmations between attempts.
            advanced = False
            last_content_err: Exception | None = None
            for save_attempt in range(3):
                await self._click_button_resilient(
                    page, save_content_btn, job_id, f"content_save_{save_attempt + 1}"
                )
                await page.wait_for_load_state("domcontentloaded")
                try:
                    # KDP processes the uploaded EPUB asynchronously — allow
                    # generous time, then verify we reached the pricing step.
                    await self._wait_for_step_advance(
                        page, job_id, "content", "/content", timeout_s=90.0
                    )
                    advanced = True
                    break
                except KdpAutomationError as adv_err:
                    last_content_err = adv_err
                    if save_attempt < 2:
                        logger.info(
                            "Content step did not advance (attempt %d); "
                            "re-checking affirmations and retrying save.",
                            save_attempt + 1,
                        )
                        await self._ensure_ai_affirmations_checked(page, timeout_s=45.0)
                        await asyncio.sleep(2.0)
            if not advanced:
                raise last_content_err or KdpAutomationError(
                    "KDP did not advance past the 'content' step."
                )
            page = await self._ensure_kdp_session(
                page, browser_context, job_id, session, emit, screenshots
            )

            # KDP disables the Publish button when the seller account profile /
            # tax / bank information is incomplete ("Account Information
            # Incomplete" alert on the pricing page). Pause for the user BEFORE
            # filling prices — verified live as the actual publish blocker.
            page = await self._wait_for_tax_bank_setup(
                page, job_id, session, emit, screenshots, context=browser_context
            )

            # Step 12: Pricing & territories page. Price inputs render per
            # marketplace and may lag navigation — poll for them first.
            price_loc = None
            for _ in range(30):
                try:
                    price_loc = await _sel(KDP_SELECTORS["list_price_input"], timeout_ms=2000)
                    break
                except KdpSelectorValidationError:
                    await asyncio.sleep(1.0)
            if price_loc is None:
                raise KdpSelectorValidationError(
                    KDP_SELECTORS["list_price_input"],
                    "pricing page price inputs did not render within 30s",
                )

            # Royalty plan radio must be selected before pricing validates.
            # 70% requires list price >= $2.99; otherwise fall back to 35%.
            want_70 = "70" in str(getattr(request, "royalty_plan", "70%"))
            if want_70 and request.list_price_usd < 2.99:
                want_70 = False
            royalty_value = "70_PERCENT" if want_70 else "35_PERCENT"
            try:
                roy_state = await page.evaluate(
                    """(sel) => {
                        const r = document.querySelector(sel);
                        if (!r) return 'missing';
                        if (!r.checked) {
                            const l = r.closest('label');
                            (l || r).click();
                        }
                        return r.checked ? 'checked' : 'unclicked';
                    }""",
                    f"input[name='data[digital][royalty_rate]-radio'][value='{royalty_value}']",
                )
                logger.info("KDP royalty plan %s selection: %s", royalty_value, roy_state)
                await asyncio.sleep(1.0)
            except Exception as roy_exc:
                logger.info("Royalty rate selection skipped: %s", roy_exc)

            price_text = f"{request.list_price_usd:.2f}"
            await price_loc.fill(price_text)
            # jele-bound inputs can silently reject fill(); verify the value and
            # fall back to a DOM set + input/change events if it did not take.
            try:
                actual_price = await price_loc.input_value()
                if actual_price != price_text:
                    await page.evaluate(
                        """([sel, val]) => {
                            const el = document.querySelector(sel);
                            if (!el) return;
                            el.value = val;
                            el.dispatchEvent(new Event('input', {bubbles: true}));
                            el.dispatchEvent(new Event('change', {bubbles: true}));
                            el.dispatchEvent(new Event('blur', {bubbles: true}));
                        }""",
                        "input[name='data[digital][channels][amazon][US][price_vat_inclusive]']",
                        price_text,
                    )
            except Exception:
                pass
            # Blur so KDP registers the price, then use KDP's own
            # "Base all marketplaces on this price" control to auto-convert the
            # USD price into every marketplace currency (verified live DOM).
            try:
                await price_loc.press("Tab")
            except Exception:
                pass
            await asyncio.sleep(1.5)
            try:
                await page.evaluate(
                    """() => {
                        const a = [...document.querySelectorAll('a')].find(
                            x => x.textContent.includes('Base all marketplaces')
                        );
                        if (a) a.click();
                    }"""
                )
            except Exception as base_exc:
                logger.info("Base-all-marketplaces price link skipped: %s", base_exc)
            # Wait until every marketplace price input is populated.
            for _ in range(20):
                try:
                    empty = await page.evaluate(
                        "() => [...document.querySelectorAll('input.price-input')]"
                        ".filter(i => !i.value).length"
                    )
                    if empty == 0:
                        break
                except Exception:
                    break
                await asyncio.sleep(1.0)

            # Log the verified value of every pricing field before polling the
            # publish button — makes future 'button disabled' failures diagnosable.
            try:
                pricing_state = await page.evaluate(
                    """() => {
                        const prices = [...document.querySelectorAll('input.price-input')]
                            .map(i => ({m: (i.name.match(/amazon\\]\\[([A-Z]+)\\]/)||[])[1]||'?', v: i.value}));
                        const roy = document.querySelector("input[name='data[digital][royalty_rate]']");
                        const royRadio = [...document.querySelectorAll("input[name='data[digital][royalty_rate]-radio']")]
                            .find(r => r.checked);
                        const btn = document.querySelector('#save-and-publish button');
                        const alerts = [...document.querySelectorAll('.a-alert-content, .a-alert-inline-error')]
                            .map(e => e.innerText.trim()).filter(t => t && t.length > 15).slice(0, 6);
                        return {
                            royalty_hidden: roy ? roy.value : null,
                            royalty_checked: royRadio ? royRadio.value : null,
                            price_filled: prices.filter(p => p.v).length,
                            price_total: prices.length,
                            us_price: (prices.find(p => p.m === 'US') || {}).v || null,
                            publish_disabled: btn ? btn.disabled : null,
                            alerts: alerts,
                        };
                    }"""
                )
                logger.info("KDP pricing state job_id=%s: %s", job_id, pricing_state)
            except Exception as state_exc:
                logger.info("KDP pricing state dump skipped: %s", state_exc)

            # The Publish button stays disabled until the pricing form validates —
            # poll for an enabled instance (configurable timeout) before the
            # final-approval pause.
            pub_timeout_s = float(self.settings.kdp_publish_button_timeout_seconds)
            publish_btn = None
            poll_deadline = time.monotonic() + pub_timeout_s
            while time.monotonic() < poll_deadline:
                try:
                    publish_btn = await _sel(
                        KDP_SELECTORS["publish_ebook_btn"], timeout_ms=2000
                    )
                    break
                except KdpSelectorValidationError:
                    await asyncio.sleep(1.0)
            if publish_btn is None:
                # The account-info/tax/bank alert can render late — check once
                # more (waits for the user if it is present), then re-poll briefly.
                page = await self._wait_for_tax_bank_setup(
                    page, job_id, session, emit, screenshots, context=browser_context
                )
                retry_deadline = time.monotonic() + 30.0
                while time.monotonic() < retry_deadline:
                    try:
                        publish_btn = await _sel(
                            KDP_SELECTORS["publish_ebook_btn"], timeout_ms=2000
                        )
                        break
                    except KdpSelectorValidationError:
                        await asyncio.sleep(1.0)
            if publish_btn is None:
                ctx = await self._capture_failure_context(
                    page, job_id, "publish_button_disabled"
                )
                raise KdpSelectorValidationError(
                    KDP_SELECTORS["publish_ebook_btn"],
                    f"publish button did not become enabled within {pub_timeout_s:.0f}s "
                    f"(pricing form still invalid — check royalty plan, marketplace "
                    f"prices, or pending KDP processing). {ctx}",
                )
            pre_shot = await self._capture_screenshot(page, job_id, "kdp_pre_submit.png")
            if pre_shot:
                screenshots.append(pre_shot)

            # Step 13: MANDATORY pause for explicit final user approval
            await emit(
                {
                    "status": JobStatus.AWAITING_CONFIRMATION.value,
                    "current_stage": WorkflowStage.AWAITING_FINAL_APPROVAL.value,
                    "submission_status": SubmissionStatus.AWAITING_FINAL_CONFIRMATION.value,
                    "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
                    "progress": 97.0,
                    "requires_user_action": True,
                    "action_prompt": (
                        "KDP draft, EPUB manuscript, cover, disclosures, and pricing are prepared. "
                        "Call POST /api/publish/{job_id}/confirm-submit with confirm_final_submit=true to submit "
                        "to Amazon KDP, or confirm_final_submit=false to keep as a draft."
                    ),
                }
            )

            await session.final_confirm_event.wait()
            if not session.final_approved or session.cancel_requested:
                return {
                    "dry_run": False,
                    "submission_status": SubmissionStatus.CANCELLED.value,
                    "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
                    "kdp_title_id": kdp_title_id,
                    "confirmation_reference": None,
                    "screenshot_paths": screenshots,
                    "message": "Final submission declined by user. Book remains saved as an unpublished KDP draft.",
                }

            # Step 14 & 15: Submit and capture actual Amazon confirmation
            await self._click_button_resilient(page, publish_btn, job_id, "final_publish")
            await page.wait_for_load_state("domcontentloaded")
            page = await self._ensure_kdp_session(
                page, browser_context, job_id, session, emit, screenshots
            )

            # Amazon can redirect to tax/bank setup at final publish — pause for the user
            page = await self._wait_for_tax_bank_setup(
                page, job_id, session, emit, screenshots, context=browser_context
            )

            confirmation_ref = await self._extract_submission_confirmation(page)
            post_shot = await self._capture_screenshot(page, job_id, "kdp_submitted.png")
            if post_shot:
                screenshots.append(post_shot)

            if not confirmation_ref:
                raise KdpAutomationError(
                    "Clicked Publish on KDP, but could not verify Amazon's submission confirmation banner/status. "
                    "Inspect kdp_submitted.png and your KDP Bookshelf before retrying."
                )

            return {
                "dry_run": False,
                "submission_status": SubmissionStatus.SUBMITTED.value,
                "amazon_approval_status": AmazonApprovalStatus.PENDING_AMAZON_REVIEW.value,
                "kdp_title_id": kdp_title_id or self._extract_kdp_title_id(getattr(page, "url", "")),
                "confirmation_reference": confirmation_ref,
                "screenshot_paths": screenshots,
                "message": (
                    "Book submitted to Amazon KDP. Note: Amazon's review and approval process is pending; "
                    "the book is submitted, not yet live/approved."
                ),
            }

        finally:
            if self._page_factory is None:
                if browser_context is not None:
                    try:
                        await browser_context.close()
                    except Exception:
                        pass
                if playwright_ctx is not None:
                    try:
                        await playwright_ctx.stop()
                    except Exception:
                        pass

    @classmethod
    async def _any_tax_or_bank_page(cls, pages: list[Any]) -> bool:
        for p in pages:
            url = await cls._safe_url(p)
            if any(marker in url for marker in ("/tax", "tax-interview", "/bank", "payment")):
                return True
            try:
                content_fn = getattr(p, "content", None)
                if callable(content_fn):
                    content = ((await content_fn()) or "").lower()
            except Exception:
                continue
            markers = (
                "tax interview",
                "tax information",
                "bank account information",
                "add a bank account",
                "payment method",
                "withholding tax",
                "tax identity",
                # Verified live: KDP disables the Publish button and shows this
                # alert when the seller account profile/tax/bank info is incomplete.
                "account information incomplete",
                "complete your account information",
                "still setting up your account",
            )
            if any(marker in content for marker in markers):
                return True
        return False

    async def _wait_for_tax_bank_setup(
        self,
        page: Any,
        job_id: str,
        session: ActivePublishSession,
        emit: ProgressCallback,
        screenshots: list[str],
        context: Any = None,
    ) -> Any:
        """Pause the workflow if Amazon KDP demands tax/bank details; wait for the user.

        Tax and banking information is entered manually by the user in the opened
        browser — BookFlow never collects or submits those credentials itself.
        Returns the page to continue on (may change if auth was required mid-setup).
        """
        pages = self._context_pages(context, page)
        if not await self._any_tax_or_bank_page(pages):
            return self._resolve_active_page(pages, page)

        shot = await self._capture_screenshot(pages[0] if pages else page, job_id, "kdp_tax_bank_required.png")
        if shot:
            screenshots.append(shot)

        await emit(
            {
                "status": JobStatus.PAUSED_FOR_AUTH.value,
                "current_stage": WorkflowStage.AWAITING_KDP_LOGIN.value,
                "progress": 91.0,
                "requires_user_action": True,
                "action_prompt": (
                    "Amazon KDP requires your account information (profile, tax "
                    "interview, and/or bank details) before this book can be "
                    "published — the Publish button stays disabled until it is "
                    "complete. Finish it directly in the browser window (Account "
                    "settings → tax/bank info) — BookFlow never handles this data "
                    "— then the workflow continues automatically."
                ),
            }
        )

        deadline = asyncio.get_running_loop().time() + float(self.settings.kdp_auth_timeout_seconds)
        while asyncio.get_running_loop().time() < deadline:
            if session.cancel_requested:
                raise KdpAutomationError("Publishing cancelled while waiting for KDP tax/bank setup.")
            pages = self._context_pages(context, page)
            # If Amazon demands sign-in/OTP during tax setup, handle auth first.
            auth_state = await self._scan_auth_state(pages)
            if auth_state["waiting"]:
                page = await self._wait_for_authentication(
                    page, session, context=context, emit=emit, job_id=job_id, screenshots=screenshots
                )
                pages = self._context_pages(context, page)
                deadline = asyncio.get_running_loop().time() + float(self.settings.kdp_auth_timeout_seconds)
                continue
            if not await self._any_tax_or_bank_page(pages):
                return self._resolve_active_page(pages, page)
            await asyncio.sleep(2.0)
        raise KdpAutomationError(
            "Timed out waiting for Amazon KDP tax/bank account setup in the browser window."
        )

    async def _wait_for_authentication(
        self,
        page: Any,
        session: ActivePublishSession,
        *,
        context: Any = None,
        emit: ProgressCallback | None = None,
        job_id: str | None = None,
        screenshots: list[str] | None = None,
    ) -> Any:
        """Wait until the user finishes Amazon sign-in / OTP / CAPTCHA in the browser.

        Scans ALL open pages in the browser context (sign-in can happen in a popup
        or a second tab). The idle timeout slides forward whenever any page's
        URL/title changes, so an actively-used login form is never cut off; an
        absolute cap prevents waiting forever. Returns the page to continue on.
        """
        idle_timeout = float(self.settings.kdp_auth_timeout_seconds)
        # Absolute cap: 4x the idle window, so a user actively working is never
        # timed out but a forgotten browser cannot hang the job indefinitely.
        absolute_timeout = idle_timeout * 4.0
        loop = asyncio.get_running_loop()
        start = loop.time()
        idle_deadline = start + idle_timeout
        absolute_deadline = start + absolute_timeout
        last_signature: str | None = None
        last_kind = ""
        last_beat = 0.0

        async def _emit(payload: dict[str, Any]) -> None:
            if emit is None:
                return
            res = emit(payload)
            if asyncio.iscoroutine(res):
                await res

        while True:
            if session.cancel_requested:
                raise KdpAutomationError("Publishing cancelled while waiting for KDP authentication.")

            pages = self._context_pages(context, page)
            state = await self._scan_auth_state(pages)
            now = loop.time()

            if state["signature"] != last_signature:
                # Page activity (navigation, redirects, SPA updates) resets the
                # idle timer — the user is actively logging in.
                last_signature = state["signature"]
                idle_deadline = now + idle_timeout
                logger.info(
                    "KDP auth wait: page state changed job_id=%s url=%s title=%s kind=%s kdp_ready=%s",
                    job_id,
                    state["url"][:120],
                    state["title"][:80],
                    state["kind"],
                    state["kdp_ready"],
                )

            if not state["waiting"]:
                if last_kind:
                    await _emit(
                        {
                            "status": JobStatus.RUNNING.value,
                            "current_stage": WorkflowStage.PUBLISHING.value,
                            "progress": 91.0,
                            "requires_user_action": False,
                            "message": "Amazon authentication completed — continuing KDP publish workflow.",
                        }
                    )
                    logger.info("KDP auth completed for job_id=%s", job_id)
                return self._resolve_active_page(pages, page)

            # Still on an auth/challenge screen.
            if state["kind"] != last_kind:
                last_kind = state["kind"]
                if screenshots is not None and job_id is not None:
                    diagnostic_page = pages[0] if pages else page
                    if state["kind"] == "page":
                        diagnostics = await self._capture_failure_context(
                            diagnostic_page,
                            job_id,
                            "kdp_page_unverified",
                            screenshots=screenshots,
                        )
                        logger.warning(
                            "KDP authentication is unverified job_id=%s: %s",
                            job_id,
                            diagnostics,
                        )
                    else:
                        shot = await self._capture_screenshot(
                            diagnostic_page, job_id, "kdp_auth_required.png"
                        )
                        if shot:
                            screenshots.append(shot)
                await _emit(
                    {
                        "status": JobStatus.PAUSED_FOR_AUTH.value,
                        "current_stage": WorkflowStage.AWAITING_KDP_LOGIN.value,
                        "progress": 90.0,
                        "requires_user_action": True,
                        "action_prompt": self._auth_prompt_for_kind(state["kind"]),
                        "auth_state": state["kind"],
                        "auth_url": state["url"],
                        "auth_title": state["title"],
                    }
                )
            elif now - last_beat >= 30.0:
                # Periodic heartbeat so the UI shows the session is alive.
                last_beat = now
                await _emit(
                    {
                        "status": JobStatus.PAUSED_FOR_AUTH.value,
                        "current_stage": WorkflowStage.AWAITING_KDP_LOGIN.value,
                        "progress": 90.0,
                        "requires_user_action": True,
                        "action_prompt": self._auth_prompt_for_kind(state["kind"]),
                        "auth_state": state["kind"],
                        "auth_url": state["url"],
                        "auth_title": state["title"],
                    }
                )

            if session.auth_event.is_set():
                # User clicked "Resume" — give the page a moment to redirect,
                # then re-evaluate on the next loop iteration.
                session.auth_event.clear()
                await asyncio.sleep(1.0)
                continue

            try:
                await asyncio.wait_for(session.auth_event.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass

            now = loop.time()
            if now > absolute_deadline:
                raise KdpAutomationError(
                    "Timed out waiting for Amazon KDP authentication (absolute limit reached). "
                    "Your KDP profile session is preserved — sign in once in the browser and retry publishing."
                )
            if now > idle_deadline:
                raise KdpAutomationError(
                    "Timed out waiting for user authentication / OTP / CAPTCHA completion on Amazon KDP "
                    f"(no page activity for {int(idle_timeout)}s). Complete sign-in in the browser window "
                    "and retry — your saved KDP profile and all job checkpoints are preserved."
                )

    async def _ensure_kdp_session(
        self,
        page: Any,
        context: Any,
        job_id: str,
        session: ActivePublishSession,
        emit: ProgressCallback,
        screenshots: list[str],
    ) -> Any:
        """Re-check all open pages for auth/challenge screens; pause for the user if found.

        Amazon can expire the session or demand re-authentication at ANY step
        (draft creation, uploads, final publish), not just on the first load.
        Returns the page to continue automation on.
        """
        pages = self._context_pages(context, page)
        state = await self._scan_auth_state(pages)
        if not state["waiting"]:
            return self._resolve_active_page(pages, page)

        logger.info(
            "KDP auth re-check triggered job_id=%s stage_page=%s kind=%s",
            job_id,
            state["url"][:120],
            state["kind"],
        )
        diagnostic_page = pages[0] if pages else page
        if state["kind"] == "page":
            diagnostics = await self._capture_failure_context(
                diagnostic_page,
                job_id,
                "kdp_page_unverified",
                screenshots=screenshots,
            )
            logger.warning(
                "KDP page could not be verified after navigation job_id=%s: %s",
                job_id,
                diagnostics,
            )
        else:
            shot = await self._capture_screenshot(
                diagnostic_page, job_id, "kdp_auth_required.png"
            )
            if shot:
                screenshots.append(shot)
        await emit(
            {
                "status": JobStatus.PAUSED_FOR_AUTH.value,
                "current_stage": WorkflowStage.AWAITING_KDP_LOGIN.value,
                "progress": 90.0,
                "requires_user_action": True,
                "action_prompt": self._auth_prompt_for_kind(state["kind"]),
                "auth_state": state["kind"],
            }
        )
        return await self._wait_for_authentication(
            page, session, context=context, emit=emit, job_id=job_id, screenshots=screenshots
        )

    async def _fill_keywords(self, page: Any, keywords: list[str]) -> None:
        if not keywords:
            return
        locator = None
        for selector in KDP_SELECTORS["keywords_inputs"].candidates:
            candidate = page.locator(selector)
            if await candidate.count() > 0:
                locator = candidate
                break
        if locator is None:
            logger.error("KDP details field Keywords has no matching inputs.")
            raise KdpAutomationError("KDP details field 'Keywords' inputs are missing.")

        count = await locator.count()
        if count < min(len(keywords), 7):
            logger.error(
                "KDP details field Keywords has %d inputs for %d requested values.",
                count,
                min(len(keywords), 7),
            )
            raise KdpAutomationError(
                f"KDP details field 'Keywords' has only {count} inputs for "
                f"{min(len(keywords), 7)} provided values."
            )
        for idx, keyword in enumerate(keywords[:7]):
            await self._fill_and_verify_details_field(
                page,
                locator.nth(idx),
                keyword[:50],
                f"Keyword {idx + 1}",
            )

    @staticmethod
    def _is_kdp_format_picker_url(url: str) -> bool:
        """True when KDP serves the /create title-format picker page."""
        return bool(re.search(r"/create/?(?:[?#]|$)", url or "", re.IGNORECASE))

    @staticmethod
    def _is_kdp_ebook_setup_url(url: str) -> bool:
        """True when KDP has opened a Kindle eBook title-setup workflow."""
        return bool(
            re.search(
                r"/title-setup/kindle(?:-ebook)?/[^/?#]+(?:[/?#]|$)",
                url or "",
                re.IGNORECASE,
            )
        )

    @staticmethod
    def _extract_kdp_title_id(url: str) -> str | None:
        match = re.search(r"/(?:title-setup/kindle-ebook|title-setup|kindle-ebook)/([A-Za-z0-9_-]{6,})", url or "")
        return match.group(1) if match else None

    @staticmethod
    async def _extract_submission_confirmation(page: Any) -> str | None:
        try:
            body_text = await page.inner_text("body")
        except Exception:
            try:
                body_text = await page.content()
            except Exception:
                return None

        lowered = (body_text or "").lower()
        confirm_patterns = (
            r"(your kindle ebook has been submitted[^\n.]{0,120})",
            r"(submitted for review[^\n.]{0,120})",
            r"(in review[^\n.]{0,120})",
            r"(publishing confirmation[^\n.]{0,120})",
        )
        for pat in confirm_patterns:
            m = re.search(pat, lowered, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return None
