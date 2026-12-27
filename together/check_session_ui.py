"""Optional Playwright check of sign-out and tablet handoff on fictional data."""

import os
import tempfile
import threading
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from . import home_bridge, local_home_data, schedule_requests
from .core import Store
from .server import TogetherServer


def check(browser, url, store):
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(5000)

    def login(name, password):
        page.fill("#loginForm [name=username]", name)
        page.fill("#loginForm [name=password]", password)
        page.click("#loginForm button")
        expect(page.locator("#app")).to_be_visible()

    page.goto(url)
    login("parent_one", "fictional password A")
    expect(page.locator("#agenda")).to_contain_text("Fictional trip")
    page.get_by_role("button", name="Child One", exact=True).click()
    expect(page.locator("#agenda")).not_to_contain_text("Fictional trip")
    page.get_by_role("button", name="Family", exact=True).click()
    page.click("#calendarOptions > summary")
    page.fill("#calendarSearch", "Library trip draft")
    page.click("[data-view=more]")
    page.fill("#recoverySetupForm [name=hint]", "A fictional hint")
    page.fill("#recoverySetupForm [name=current_password]", "fictional password A")
    page.click("#recoverySetupForm button")
    expect(page.locator("#backupCode")).to_be_visible()

    legacy = context.new_page()
    legacy.goto(url + "/legacy")
    expect(legacy.locator("#workspace")).to_be_visible()
    page.click("#logout")
    expect(legacy.locator("#signIn")).to_be_visible()
    login("parent_two", "fictional password B")
    page.click("[data-view=more]")
    expect(page.locator("#backupCode")).to_be_empty()
    expect(page.locator("#recoverySetupForm [name=hint]")).to_have_value("")
    expect(page.locator("#calendarSearch")).to_have_value("")

    tablet = context.new_page()
    tablet.goto(url + "/kids")
    tablet.fill("#pairForm [name=code]", store.pair_child_code("child_one"))
    tablet.click("#pairForm button")
    expect(tablet.locator("#greeting")).to_contain_text("Child One")
    expect(page.locator("#login")).to_be_visible()
    assert context.request.get(url + "/api/home/state").status == 401
    context.close()


def main():
    with tempfile.TemporaryDirectory() as folder, patch.object(home_bridge, "_source", return_value={}):
        store = Store(Path(folder) / "together.sqlite")
        store.add_user("parent_one", "Alex", "fictional password A")
        store.add_user("parent_two", "Morgan", "fictional password B")
        with closing(local_home_data.database(local_home_data.records_path(store.path))) as db:
            schedule_requests.create(db, "parent_one", dict(type="vacation",
                start_day=date.today().isoformat(), proposed_plan="Fictional trip"))
        with TogetherServer(("127.0.0.1", 0), store) as server, sync_playwright() as playwright:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch(executable_path=os.getenv("TOGETHER_TEST_CHROMIUM"))
                try:
                    check(browser, f"http://127.0.0.1:{server.server_port}", store)
                finally:
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("Parent account switch and child handoff passed.")


if __name__ == "__main__":
    main()
