"""Tests for KDP publishing confirmation gates, dry-run validation, and mocked Playwright automation."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.schemas.book import BookMetadata, KdpPublishRequest
from app.services.kdp_automation import (
    ActivePublishSession,
    KDP_SELECTORS,
    KdpAutomationError,
    KdpAutomationService,
    KdpSelectorValidationError,
    SelectorSpec,
)
from tests.conftest import build_sample_book_pdf


_LANGUAGE_DROPDOWN_DOM = """
<span class="a-dropdown-container">
  <select id="data-language-native" aria-hidden="true" style="visibility:hidden">
    <option value="english">English</option>
  </select>
  <input aria-label="language-dropdown-editable-text">
  <button aria-label="language-dropdown"></button>
</span>
<ul id="ui-id-1" class="ui-autocomplete ui-menu" style="display:none"></ul>
"""


def _build_validated_job(client: TestClient, tmp_path: Path) -> tuple[str, Path, Path]:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]
    assert client.post(f"/api/extract/{job_id}").status_code == 200
    assert (
        client.post(
            f"/api/metadata/{job_id}",
            json={
                "title_override": "KDP Ready Book",
                "description_override": "Validated description for automated KDP publishing test.",
                "author_override": "Jane Doe",
                "keywords_override": ["kdp", "ebook"],
                "categories_override": ["Computers / General"],
            },
        ).status_code
        == 200
    )
    cov = client.post(f"/api/cover/{job_id}").json()
    ep = client.post(f"/api/epub/{job_id}").json()
    val = client.post(f"/api/validate/{job_id}").json()
    assert val["passed"] is True
    return job_id, Path(ep["generated_epub_path"]), Path(cov["cover_path"])


def test_publish_requires_confirmations_and_validation(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    with pdf_path.open("rb") as f:
        unvalidated_job = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]

    # Rejected without confirm_start
    r1 = client.post(
        f"/api/publish/{unvalidated_job}",
        json={"confirm_start": False, "rights_confirmed": True, "ai_disclosure_confirmed": True},
    )
    assert r1.status_code == 400

    missing_rights = client.post(
        f"/api/publish/{unvalidated_job}",
        json={
            "confirm_start": True,
            "rights_confirmed": False,
            "ai_disclosure_confirmed": True,
            "is_adult_content": False,
        },
    )
    assert missing_rights.status_code == 400
    assert "publishing rights confirmation" in missing_rights.json()["detail"].lower()

    # Rejected before EPUB validation passes
    r2 = client.post(
        f"/api/publish/{unvalidated_job}",
        json={
            "confirm_start": True,
            "rights_confirmed": True,
            "ai_disclosure_confirmed": True,
            "is_adult_content": False,
        },
    )
    assert r2.status_code == 409

    missing_adult_answer = client.post(
        f"/api/publish/{unvalidated_job}",
        json={"confirm_start": True, "rights_confirmed": True, "ai_disclosure_confirmed": True},
    )
    assert missing_adult_answer.status_code == 400
    assert "sexually explicit images or title" in missing_adult_answer.json()["detail"].lower()
    assert "adult-only category gate" in missing_adult_answer.json()["detail"].lower()

    # Validated job dry-run succeeds without touching live KDP
    job_id, _, _ = _build_validated_job(client, tmp_path)
    dry = client.post(
        f"/api/publish/{job_id}",
        json={
            "confirm_start": True,
            "rights_confirmed": True,
            "ai_disclosure_confirmed": True,
            "is_adult_content": False,
            "dry_run": True,
        },
    )
    assert dry.status_code == 200
    assert dry.json()["submission_status"] == "not_started"
    assert dry.json()["amazon_approval_status"] == "not_submitted"


def test_resume_auth_endpoint_signals_the_active_session(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "resume-auth.pdf")
    with pdf_path.open("rb") as file:
        job_id = client.post(
            "/api/upload",
            files={"file": ("resume-auth.pdf", file, "application/pdf")},
        ).json()["job_id"]
    session = ActivePublishSession(job_id=job_id)
    monkeypatch.setattr(
        "app.routes.publishing.kdp_session_registry.get",
        lambda _job_id: session,
    )

    response = client.post(f"/api/publish/{job_id}/resume-auth")

    assert response.status_code == 200
    assert session.auth_event.is_set()


class _FakeLocator:
    def __init__(self, page: "_FakeKdpPage", selector: str, index: int = 0) -> None:
        self.page = page
        self.selector = selector
        self.index = index

    @property
    def first(self) -> "_FakeLocator":
        return self

    async def count(self) -> int:
        if self.selector == "ul.ui-autocomplete:visible":
            return int(self.page.language_menu_open)
        if "option[value=" in self.selector:
            return int(self.page.language_option_present)
        if "text=English" in self.selector:
            return int(self.page.language_menu_open)
        if "keywords" in self.selector:
            return 7
        return 1 if self.selector in self.page.valid_selectors else 0

    async def wait_for(self, state: str = "visible", timeout: int = 2500) -> None:
        if "ui-autocomplete:visible" in self.selector or "text=English" in self.selector:
            if self.page.language_menu_open:
                return
            raise TimeoutError("language menu is not visible")
        if "option[value=" in self.selector:
            if self.page.language_option_present:
                return
            raise TimeoutError("language option is missing")
        if self.selector not in self.page.valid_selectors:
            raise TimeoutError("not visible")

    async def click(self, **_kwargs) -> None:
        self.page.actions.append(("click", self.selector))
        if self.selector == "button[aria-label='language-dropdown']":
            self.page.language_menu_open = True
        if "text=English" in self.selector:
            if self.page.fail_language_option_click:
                raise RuntimeError("mock English option click failure")
            self.page.details_state["language"] = "english"
            self.page.language_label = "English"
        if self.selector == "input#non-public-domain":
            self.page.details_state["rights_checked"] = True
            self.page.details_state["rights_value"] = "false"
        if "label:has(input[name='data[is_adult_content]-radio']" in self.selector:
            answer = "true" if "value='true'" in self.selector else "false"
            self.page.details_state["adult_radio"] = answer
            self.page.details_state["adult_value"] = answer
        if "create-new-title-format-card-create-new-ebook" in self.selector:
            self.page.url = "https://kdp.amazon.com/en_US/title-setup/kindle-ebook/KDP123456"
        elif "createnew" in self.selector:
            self.page.url = "https://kdp.amazon.com/en_us/create"
        if "Publish Your Kindle eBook" in self.selector:
            self.page.published_clicked = True
            self.page.body_text = "Your Kindle eBook has been submitted for review."

    async def is_enabled(self) -> bool:
        if "ui-autocomplete:visible" in self.selector or "text=English" in self.selector:
            return self.page.language_menu_open
        if "create-new-title-format-card-create-new-ebook" in self.selector:
            if self.page.create_button_enable_checks:
                self.page.create_button_enable_checks -= 1
                return False
        return self.selector in self.page.valid_selectors

    async def scroll_into_view_if_needed(self, **_kwargs) -> None:
        return None

    async def evaluate(self, _script: str) -> None:
        return None

    async def press(self, _key: str) -> None:
        return None

    async def fill(self, value: str) -> None:
        self.page.actions.append(("fill", self.selector, value))
        if "data[title]" in self.selector:
            self.page.details_state["title"] = value
        elif "data[subtitle]" in self.selector:
            self.page.details_state["subtitle"] = value
        elif "primary_author" in self.selector and "first_name" in self.selector:
            self.page.details_state["author_first"] = value
        elif "primary_author" in self.selector and "last_name" in self.selector:
            self.page.details_state["author_last"] = value
        elif "description" in self.selector:
            self.page.details_state["description"] = value
        elif "keywords" in self.selector:
            values = self.page.details_state["keywords"]
            values[self.index] = value

    async def inner_text(self) -> str:
        if "option[value=" in self.selector or "text=English" in self.selector:
            return "English"
        if self.selector == "ul.ui-autocomplete:visible":
            return "English" if self.page.language_menu_open else ""
        if "create-new-title-format-card-create-new-ebook" in self.selector:
            return "Create eBook"
        return self.page.body_text

    async def get_attribute(self, _name: str) -> str | None:
        return None

    async def input_value(self) -> str:
        if "language-dropdown-editable-text" in self.selector:
            return self.page.language_label
        if "data[title]" in self.selector:
            return self.page.details_state["title"]
        if "data[subtitle]" in self.selector:
            return self.page.details_state["subtitle"]
        if "primary_author" in self.selector and "first_name" in self.selector:
            return self.page.details_state["author_first"]
        if "primary_author" in self.selector and "last_name" in self.selector:
            return self.page.details_state["author_last"]
        if "description" in self.selector:
            return self.page.details_state["description"]
        if "keywords" in self.selector:
            return self.page.details_state["keywords"][self.index]
        if "data[language]" in self.selector:
            return self.page.details_state["language"]
        if self.selector == "#data-language-native":
            return self.page.details_state["language"]
        if "data[is_public_domain]" in self.selector:
            return self.page.details_state["rights_value"]
        if "data[is_adult_content]" in self.selector:
            return self.page.details_state["adult_value"]
        return ""

    async def is_checked(self) -> bool:
        if self.selector == "input#non-public-domain":
            return self.page.details_state["rights_checked"]
        if "data[is_adult_content]-radio" in self.selector:
            expected = "true" if "value='true'" in self.selector else "false"
            return self.page.details_state["adult_radio"] == expected
        return False

    async def select_option(self, *, value: str, **_kwargs) -> list[str]:
        if "data[language]" in self.selector:
            raise AssertionError("hidden KDP language selects must not be manipulated")
        return [value]

    async def set_input_files(self, path: str) -> None:
        self.page.actions.append(("upload", self.selector, path))

    def nth(self, idx: int) -> "_FakeLocator":
        return _FakeLocator(self.page, self.selector, idx)

    def locator(self, selector: str) -> "_FakeLocator":
        return _FakeLocator(self.page, f"{self.selector} >> {selector}")

    def get_by_text(self, text: str, *, exact: bool = False) -> "_FakeLocator":
        assert exact
        return _FakeLocator(self.page, f"{self.selector} >> text={text}")


class _FakeKdpPage:
    def __init__(self) -> None:
        self.url = "https://kdp.amazon.com/ap/signin"
        self.auth_cleared = False
        self.published_clicked = False
        self.create_button_enable_checks = 2
        self.body_text = "Sign in to KDP"
        self.actions: list[tuple] = []
        self.details_state = {
            "title": "",
            "subtitle": "",
            "author_first": "",
            "author_last": "",
            "description": "",
            "language": "",
            "rights_checked": False,
            "rights_value": "false",
            "adult_radio": None,
            "adult_value": "false",
            "keywords": [""] * 7,
            "category_ids": ["existing-category"],
            "category_labels": ["Existing category"],
            "marketplace": "US",
        }
        self.valid_selectors = {
            "a[href*='dualbookshelf.createnew/create']",
            "[data-test-id='create-new-title-format-card-create-new-ebook'] button",
            "input[aria-label='language-dropdown-editable-text']",
            "button[aria-label='language-dropdown']",
            "#data-language-native",
            "input[name='data[title]']",
            "input[name='data[subtitle]']",
            "input[name*='primary_author'][name*='first_name']",
            "input[name*='primary_author'][name*='last_name']",
            "textarea[name*='description' i]",
            "input#non-public-domain",
            "input[name='data[is_public_domain]']",
            "input[name='data[is_adult_content]'][type='hidden']",
            "input[name='data[is_adult_content]-radio'][value='false']",
            "input[name='data[is_adult_content]-radio'][value='true']",
            "label:has(input[name='data[is_adult_content]-radio'][value='false'])",
            "label:has(input[name='data[is_adult_content]-radio'][value='true'])",
            "input[name*='keywords']",
            "input[name='data[description]']",
            "select[name='data[digital][home_marketplace]']",
            "button:has-text('Choose categories')",
            "button:has-text('Save and Continue')",
            "input[type='file'][accept*='epub' i]",
            "input[type='file'][accept*='jpg' i]",
            "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
            "div[data-a-accordion-row-name='no'] a.a-accordion-row",
            "div[data-a-accordion-row-name='no'] a:has(h5:has-text('No'))",
            "div[data-a-accordion-name='generative-ai-questionnaire-accordion'] "
            "div[data-a-accordion-row-name='yes'] a.a-accordion-row",
            "button:has-text('Launch Previewer')",
            "input[name='data[digital][channels][amazon][US][price_vat_inclusive]']",
            "button:has-text('Publish Your Kindle eBook')",
        }
        self.language_menu_open = False
        self.language_label = ""
        self.language_option_present = True
        self.fail_language_option_click = False

    async def goto(self, url: str, wait_until: str = "domcontentloaded") -> None:
        self.url = url if self.auth_cleared else "https://kdp.amazon.com/ap/signin"

    async def content(self) -> str:
        return "Sign in to KDP" if not self.auth_cleared else _LANGUAGE_DROPDOWN_DOM

    async def inner_text(self, selector: str) -> str:
        return self.body_text

    async def wait_for_load_state(self, state: str = "domcontentloaded") -> None:
        return None

    async def evaluate(self, script: str, *_args):
        if "category_ids" in script:
            return self.details_state
        return []

    async def wait_for_selector(
        self, selector: str, *, state: str = "visible", timeout: int = 30000
    ) -> None:
        if selector not in self.valid_selectors:
            raise TimeoutError(f"{selector} is not {state}")

    async def wait_for_timeout(self, _timeout: int) -> None:
        return None

    async def wait_for_url(self, url: re.Pattern[str], **_kwargs) -> None:
        if not url.search(self.url):
            raise TimeoutError(f"URL did not match {url.pattern}: {self.url}")

    async def screenshot(self, path: str, full_page: bool = False) -> None:
        Path(path).write_bytes(b"FAKEPNG")

    def locator(self, selector: str) -> _FakeLocator:
        return _FakeLocator(self, selector)


def test_kdp_workflow_pauses_for_auth_and_final_approval(client: TestClient, tmp_path: Path) -> None:
    job_id, epub_path, cover_path = _build_validated_job(client, tmp_path)
    fake_page = _FakeKdpPage()
    events: list[dict] = []
    session = ActivePublishSession(job_id=job_id)

    async def page_factory(**_kwargs):
        return fake_page

    async def on_update(payload: dict) -> None:
        events.append(payload)
        if payload.get("current_stage") == "awaiting_kdp_login":
            fake_page.auth_cleared = True
            fake_page.url = "https://kdp.amazon.com/en_US/bookshelf"
            session.auth_event.set()
        if payload.get("current_stage") == "awaiting_final_approval":
            # Verify Publish button has NOT been clicked yet!
            assert fake_page.published_clicked is False
            session.final_approved = True
            session.final_confirm_event.set()

    service = KdpAutomationService(page_factory=page_factory)
    meta = BookMetadata(
        title="KDP Ready Book",
        subtitle="Subtitle",
        description="Book description",
        author="Jane Doe",
        keywords=["kdp", "ebook"],
        suggested_categories=["Computers"],
    )
    req = KdpPublishRequest(
        confirm_start=True,
        rights_confirmed=True,
        ai_disclosure_confirmed=True,
        is_adult_content=False,
        list_price_usd=9.99,
    )

    result = asyncio.run(
        service.run_workflow(
            job_id=job_id,
            metadata=meta,
            epub_path=str(epub_path),
            cover_path=str(cover_path),
            request=req,
            session=session,
            on_update=on_update,
        )
    )

    assert fake_page.published_clicked is True
    assert fake_page.details_state["rights_checked"] is True
    assert fake_page.details_state["adult_radio"] == "false"
    assert fake_page.actions.index(
        ("click", "label:has(input[name='data[is_adult_content]-radio'][value='false'])")
    ) < fake_page.actions.index(("click", "button:has-text('Save and Continue')"))
    assert (
        "click",
        "[data-test-id='create-new-title-format-card-create-new-ebook'] button",
    ) in fake_page.actions
    assert fake_page.create_button_enable_checks == 0
    assert KdpAutomationService._is_kdp_ebook_setup_url(fake_page.url)
    assert result["submission_status"] == "submitted"
    assert result["amazon_approval_status"] == "pending_amazon_review"
    assert result["kdp_title_id"] == "KDP123456"
    assert "submitted" in result["confirmation_reference"].lower()
    assert any(e.get("current_stage") == "awaiting_kdp_login" for e in events)
    assert any(e.get("current_stage") == "awaiting_final_approval" for e in events)


def test_kdp_workflow_declining_final_submit_keeps_draft_only(client: TestClient, tmp_path: Path) -> None:
    job_id, epub_path, cover_path = _build_validated_job(client, tmp_path)
    fake_page = _FakeKdpPage()
    fake_page.auth_cleared = True
    fake_page.url = "https://kdp.amazon.com/en_US/bookshelf"
    session = ActivePublishSession(job_id=job_id)

    async def page_factory(**_kwargs):
        return fake_page

    async def on_update(payload: dict) -> None:
        if payload.get("current_stage") == "awaiting_final_approval":
            session.final_approved = False
            session.final_confirm_event.set()

    service = KdpAutomationService(page_factory=page_factory)
    meta = BookMetadata(
        title="KDP Ready Book",
        description="Book description",
        author="Jane Doe",
    )
    req = KdpPublishRequest(
        confirm_start=True,
        rights_confirmed=True,
        ai_disclosure_confirmed=True,
        is_adult_content=False,
    )

    result = asyncio.run(
        service.run_workflow(
            job_id=job_id,
            metadata=meta,
            epub_path=str(epub_path),
            cover_path=str(cover_path),
            request=req,
            session=session,
            on_update=on_update,
        )
    )

    assert fake_page.published_clicked is False
    assert result["submission_status"] == "cancelled"
    assert result["amazon_approval_status"] == "draft_only"


def test_auth_wait_detects_login_completed_in_second_tab() -> None:
    """Regression: Amazon sign-in may complete in a popup/second tab.

    The old detector only inspected pages[0], so login finishing in another tab
    looked like a permanent timeout. The context-aware scan must detect it.
    """
    from types import SimpleNamespace

    bookshelf_page = _FakeKdpPage()
    bookshelf_page.auth_cleared = True
    bookshelf_page.url = "https://kdp.amazon.com/en_US/bookshelf"

    signin_page = _FakeKdpPage()  # second tab still on the sign-in screen
    context = SimpleNamespace(pages=[bookshelf_page, signin_page])
    session = ActivePublishSession(job_id="job-x")
    events: list[dict] = []

    async def on_update(payload: dict) -> None:
        events.append(payload)

    service = KdpAutomationService()

    async def _finish_login() -> None:
        await asyncio.sleep(0.2)
        signin_page.auth_cleared = True
        signin_page.url = "https://kdp.amazon.com/en_US/bookshelf"
        signin_page.body_text = "Bookshelf"

    async def _run() -> object:
        finisher = asyncio.create_task(_finish_login())
        resolved = await service._wait_for_authentication(
            bookshelf_page, session, context=context, emit=on_update, job_id="job-x"
        )
        await finisher
        return resolved

    resolved = asyncio.run(_run())
    assert resolved is bookshelf_page
    assert any(e.get("current_stage") == "awaiting_kdp_login" for e in events)
    assert any("authentication completed" in (e.get("message") or "") for e in events)


def test_auth_wait_does_not_accept_kdp_404_and_supports_manual_resume(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from types import SimpleNamespace

    page = _FakeKdpPage()
    page.auth_cleared = True
    page.url = "https://kdp.amazon.com/en_US/307"
    page.body_text = "404 Page not found"
    page.valid_selectors.clear()
    monkeypatch.setattr(
        "app.services.kdp_automation.get_job_generated_dir", lambda _job_id: tmp_path
    )
    context = SimpleNamespace(pages=[page])
    session = ActivePublishSession(job_id="job-404")
    events: list[dict] = []
    service = KdpAutomationService()

    async def on_update(payload: dict) -> None:
        events.append(payload)
        if payload.get("current_stage") == "awaiting_kdp_login":
            page.url = "https://kdp.amazon.com/en_US/bookshelf"
            page.body_text = "Bookshelf"
            page.valid_selectors.add("a[href*='dualbookshelf.createnew/create']")
            session.auth_event.set()

    async def _run() -> object:
        auth_state = await service._scan_auth_state([page])
        assert auth_state["waiting"] is True
        assert auth_state["kind"] == "page"
        return await service._wait_for_authentication(
            page,
            session,
            context=context,
            emit=on_update,
            job_id="job-404",
            screenshots=[],
        )

    resolved = asyncio.run(_run())

    assert resolved is page
    assert any(event.get("auth_state") == "page" for event in events)
    assert any("authentication completed" in (event.get("message") or "") for event in events)
    assert list(tmp_path.glob("kdp_fail_kdp_page_unverified*.html"))
    assert list(tmp_path.glob("kdp_fail_kdp_page_unverified*.png"))


def test_authenticated_page_check_accepts_kdp_submission_confirmation() -> None:
    page = _FakeKdpPage()
    page.auth_cleared = True
    page.url = "https://kdp.amazon.com/en_US/title-setup/kindle-ebook/KDP123456"
    page.valid_selectors.clear()
    page.body_text = "Your Kindle eBook has been submitted for review."

    assert asyncio.run(KdpAutomationService._is_authenticated_kdp_page(page)) is True


def test_selector_validation_rejects_missing_dom_elements() -> None:
    fake_page = _FakeKdpPage()
    service = KdpAutomationService()
    missing_spec = SelectorSpec(
        name="missing_element",
        candidates=("#does-not-exist", "[data-nope='1']"),
        description="Missing test selector",
    )
    with pytest.raises(KdpSelectorValidationError):
        asyncio.run(service.validate_selector(fake_page, missing_spec, timeout_ms=200))


def test_click_button_resilient_falls_back_to_dom_click() -> None:
    """If the normal click times out (overlay/processing spinner), the resilient
    helper must fall back to a DOM click instead of failing the workflow."""

    class _FlakyLocator:
        def __init__(self) -> None:
            self.evaluated = False
            self.force_clicked = False

        async def scroll_into_view_if_needed(self, **_kw):
            return None

        async def click(self, **kw):
            if kw.get("force"):
                self.force_clicked = True
                return
            raise TimeoutError("element is not stable")

        async def evaluate(self, _script):
            self.evaluated = True

    loc = _FlakyLocator()
    service = KdpAutomationService()

    asyncio.run(service._click_button_resilient(None, loc, "job-x", "test_btn"))

    assert loc.evaluated is True
    assert loc.force_clicked is False


def test_click_button_resilient_last_resort_force_click() -> None:
    """When even the DOM click fails, the helper must try a force click."""

    class _DeadLocator:
        def __init__(self) -> None:
            self.force_clicked = False

        async def scroll_into_view_if_needed(self, **_kw):
            return None

        async def click(self, **kw):
            if kw.get("force"):
                self.force_clicked = True
                return
            raise TimeoutError("covered by overlay")

        async def evaluate(self, _script):
            raise RuntimeError("detached")

    loc = _DeadLocator()
    service = KdpAutomationService()

    asyncio.run(service._click_button_resilient(None, loc, "job-x", "test_btn"))

    assert loc.force_clicked is True


def test_ensure_ai_affirmations_checked_no_boxes_returns() -> None:
    """When no affirmation checkboxes exist, the poller must return after its
    (short) timeout instead of hanging or raising."""
    from types import SimpleNamespace

    class _EmptyLocator:
        @property
        def first(self):
            return self

        async def count(self):
            return 0

    page = SimpleNamespace(locator=lambda _sel: _EmptyLocator())
    service = KdpAutomationService()

    asyncio.run(service._ensure_ai_affirmations_checked(page, timeout_s=0.3))


def test_kdp_browser_is_headed_by_default() -> None:
    """The KDP browser must launch visibly (headless=False) unless explicitly
    overridden — users must see and interact with the Amazon sign-in window."""
    from app.config import get_settings

    assert get_settings().kdp_headless is False


def test_pricing_page_account_incomplete_pauses_for_user() -> None:
    """Regression: KDP shows 'Account Information Incomplete' on the pricing page
    and keeps the Publish button disabled until the seller completes account,
    tax, and bank details. The workflow must pause with an actionable prompt
    instead of polling a disabled button and failing opaquely."""
    page = _FakeKdpPage()
    page.auth_cleared = True
    page.url = "https://kdp.amazon.com/en_US/title-setup/kindle/x/pricing"
    state = {"blocked": True}

    async def content() -> str:
        if state["blocked"]:
            return (
                "Account Information Incomplete. You must complete your account "
                "information to publish items."
            )
        return "KDP Pricing page"

    page.content = content
    session = ActivePublishSession(job_id="job-x")
    events: list[dict] = []

    async def emit(payload: dict) -> None:
        events.append(payload)

    service = KdpAutomationService()

    async def _clear() -> None:
        await asyncio.sleep(0.3)
        state["blocked"] = False

    async def _run() -> object:
        clearer = asyncio.create_task(_clear())
        resolved = await service._wait_for_tax_bank_setup(
            page, "job-x", session, emit, [], context=None
        )
        await clearer
        return resolved

    resolved = asyncio.run(_run())

    assert resolved is page
    assert any(e.get("requires_user_action") for e in events)
    assert any("account information" in str(e.get("action_prompt", "")).lower() for e in events)


def test_format_picker_url_detection() -> None:
    svc = KdpAutomationService()
    assert svc._is_kdp_format_picker_url("https://kdp.amazon.com/en_us/create")
    assert svc._is_kdp_format_picker_url("https://kdp.amazon.com/en_US/create?ref_=x")
    assert not svc._is_kdp_format_picker_url("https://kdp.amazon.com/en_US/bookshelf")
    assert svc._is_kdp_ebook_setup_url(
        "https://kdp.amazon.com/en_US/title-setup/kindle-ebook/KDP123456"
    )
    assert svc._is_kdp_ebook_setup_url(
        "https://kdp.amazon.com/en_US/title-setup/kindle/KDP123456/details"
    )
    assert not svc._is_kdp_ebook_setup_url("https://kdp.amazon.com/en_us/create")
    assert not svc._is_kdp_format_picker_url(
        "https://kdp.amazon.com/en_US/title-setup/kindle/abc123/details"
    )


def test_create_picker_snapshot_matches_format_selector() -> None:
    """Regression: resolve the exact accessible Create eBook button in the real snapshot."""
    snap = (
        Path(__file__).resolve().parents[1]
        / "generated"
        / "ac91d049b03f4eaa81aa957ad034da73"
        / "kdp_selector_fail_create_ebook_btn.html"
    )
    if not snap.exists():
        pytest.skip("KDP /create failure snapshot not present")
    html = snap.read_text(encoding="utf-8", errors="replace")
    spec = KDP_SELECTORS["create_ebook_btn"]
    assert spec.candidates[0] == (
        "[data-test-id='create-new-title-format-card-create-new-ebook'] button"
    )
    button = re.search(
        r'<span\s+data-test-id="create-new-title-format-card-create-new-ebook"[^>]*>'
        r".*?<button\b([^>]*)>(.*?)</button>",
        html,
        re.DOTALL,
    )
    assert button is not None
    attributes, button_markup = button.groups()
    button_text = re.sub(r"<[^>]+>", "", button_markup)
    assert re.sub(r"\s+", " ", button_text).strip() == "Create eBook"
    assert 'aria-label=' not in attributes
    assert 'type="button"' in attributes
    assert 'data-test-id="create-new-title-format-card-create-new-ebook"' in html
    assert "What would you like to create?" in html
    assert "Account Information Incomplete" not in html
    assert "<iframe" not in html
    assert "dualbookshelf.createnew/create" not in html


def _valid_kdp_details_state() -> tuple[dict, dict]:
    state = {
        "title": "Resume",
        "subtitle": "Professional Resume",
        "author_first": "Dhananjay",
        "author_last": "Kumar",
        "description": "Professional resume details.",
        "language": "english",
        "rights_checked": True,
        "rights_value": "false",
        "adult_radio": "false",
        "adult_value": "false",
        "keywords": ["Resume", "Computer Science"],
        "category_ids": ["16977190011"],
        "category_labels": ["Computers & Technology › Computerized Home & Entertainment"],
        "marketplace": "US",
    }
    expected = {
        "title": "Resume",
        "subtitle": "Professional Resume",
        "author_first": "Dhananjay",
        "author_last": "Kumar",
        "description": "Professional resume details.",
        "language": "english",
        "adult_content": False,
        "keywords": ["Resume", "Computer Science"],
    }
    return state, expected


def test_details_validation_reports_missing_fields_and_unchecked_adult_answer() -> None:
    state, expected = _valid_kdp_details_state()
    state["title"] = ""
    state["adult_radio"] = None

    issues = KdpAutomationService._details_form_issues(state, expected)

    assert "Book title: required value is blank." in issues
    assert any(issue.startswith("Sexually Explicit Images or Title:") for issue in issues)
    assert any(issue.startswith("Adult-only category gate:") for issue in issues)


def test_kdp_categories_are_blocked_without_explicit_adult_declaration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    page = _FakeKdpPage()
    page.details_state["adult_radio"] = None
    page.details_state["adult_value"] = "false"
    monkeypatch.setattr(
        "app.services.kdp_automation.get_job_generated_dir", lambda _job_id: tmp_path
    )
    metadata = BookMetadata(
        title="Resume",
        description="Professional resume details.",
        suggested_categories=["Computers"],
    )

    with pytest.raises(KdpAutomationError, match="cannot be selected until"):
        asyncio.run(
            KdpAutomationService()._fill_kdp_categories(
                page, metadata, job_id="job-missing-adult-answer"
            )
        )

    assert not any("categories" in action[1].lower() for action in page.actions if len(action) > 1)
    assert list(tmp_path.glob("kdp_fail_categories_adult_declaration*.html"))
    assert list(tmp_path.glob("kdp_fail_categories_adult_declaration*.png"))


def test_details_validation_reports_invalid_language_rights_and_keywords() -> None:
    state, expected = _valid_kdp_details_state()
    state["language"] = "german"
    state["rights_checked"] = False
    state["keywords"][1] = "Wrong keyword"

    issues = KdpAutomationService._details_form_issues(state, expected)

    assert "Language: value does not match the source metadata." in issues
    assert any(issue.startswith("Publishing rights:") for issue in issues)
    assert "Keyword 2: entered value is missing or differs from metadata." in issues


def test_kdp_language_custom_dropdown_selects_and_verifies_native_value() -> None:
    page = _FakeKdpPage()
    service = KdpAutomationService()

    selected = asyncio.run(service._set_kdp_language(page, "en"))

    assert selected == "english"
    assert page.details_state["language"] == "english"
    assert page.language_label == "English"
    assert page.actions.index(
        ("click", "button[aria-label='language-dropdown']")
    ) < page.actions.index(
        ("click", "ul.ui-autocomplete:visible >> text=English")
    )
    assert not any(action[0] == "select" for action in page.actions)


def test_kdp_language_dropdown_failure_captures_html_and_screenshot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    page = _FakeKdpPage()
    page.auth_cleared = True
    page.fail_language_option_click = True
    monkeypatch.setattr(
        "app.services.kdp_automation.get_job_generated_dir", lambda _job_id: tmp_path
    )

    with pytest.raises(KdpAutomationError, match="mock English option click failure"):
        asyncio.run(KdpAutomationService()._set_kdp_language(page, "en", job_id="job-x"))

    assert list(tmp_path.glob("kdp_fail_language_selection*.html"))
    assert list(tmp_path.glob("kdp_fail_language_selection*.png"))


def test_details_step_waits_for_successful_navigation() -> None:
    from types import SimpleNamespace

    page = SimpleNamespace(url="https://kdp.amazon.com/en_US/title-setup/kindle/id/details")
    service = KdpAutomationService()

    async def _run() -> None:
        async def _navigate() -> None:
            await asyncio.sleep(0.05)
            page.url = "https://kdp.amazon.com/en_US/title-setup/kindle/id/content"

        navigation = asyncio.create_task(_navigate())
        await service._wait_for_step_advance(
            page, "job-x", "details", "/details", timeout_s=2
        )
        await navigation

    asyncio.run(_run())


def test_details_snapshot_contains_custom_language_and_adult_controls() -> None:
    snap = (
        Path(__file__).resolve().parents[1]
        / "generated"
        / "ac91d049b03f4eaa81aa957ad034da73"
        / "kdp_fail_stuck_details.html"
    )
    if not snap.exists():
        pytest.skip("KDP details failure snapshot not present")
    html = snap.read_text(encoding="utf-8", errors="replace")

    assert 'id="data-language-native"' in html
    assert 'aria-label="language-dropdown-editable-text"' in html
    assert 'button class="ui-corner-right ui-button-icon ui-autocomplete-nested-button" aria-label="language-dropdown"' in html
    assert 'class="ui-autocomplete ui-front ui-menu ui-widget ui-widget-content ui-corner-all" id="ui-id-1"' in html
    assert '<option value="english">English</option>' in html
    assert 'id="non-public-domain" type="radio" name="data-is-public-domain" value="false"' in html
    assert 'name="data[is_adult_content]" id="data-is-adult-content-hidden"' in html
    assert 'value="false"' in html
    assert 'id="categories-modal-button"' in html
    assert "Computerized Home &amp; Entertainment" in html
    assert len(re.findall(r'name="data\[keywords\]\[\d+\]"', html)) == 7
