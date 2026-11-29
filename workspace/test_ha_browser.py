import unittest

from playwright.sync_api import expect, sync_playwright
import test_action_wizard_browser as fixture


class EntitySettingsTest(unittest.TestCase):
    def test_entity_choices_follow_domain(self):
        template = dict(id="entity", name="Home Assistant", kind="homeassistant",
                        _widgetPackage=True, _storePackage="studio.home-assistant", _storeVersion="1.0.0")
        rows = [dict(entity_id=d+"."+n, domain=d, name=n, state="off")
                for d,n in [("light","desk"),("light","hall"),("cover","blind")]]
        with sync_playwright() as pw, fixture.ActionWizardTests().workspace(pw) as (page,*_):
            page.route("**/api/store/installed",lambda r:r.fulfill(json=dict(installed=[],widgets=[template])))
            page.route("**/api/home-assistant/catalog",lambda r:r.fulfill(json=dict(connection="test",entities=rows)))
            page.evaluate("window.dispatchEvent(new Event('studio-store-changed'))")
            page.locator("#mode-layout").click()
            page.locator("#widget-library").get_by_role("button",name="Home Assistant",exact=True).drag_to(page.locator("#core-screen"))
            domain = page.get_by_label("Entity type",exact=True)
            entity = page.get_by_label("Entity",exact=True)
            expect(domain.locator("option")).to_have_count(3)
            domain.select_option("light")
            expect(entity.locator("option")).to_have_count(3)
            entity.select_option("light.hall")
            expect(entity).to_have_value("light.hall")
            lamp=page.locator("#core-screen .ha-lamp-face")
            display=page.get_by_label("Display name",exact=True)
            expect(display).to_have_value("hall")
            expect(lamp).to_have_attribute("aria-label","hall · Off")
            display.fill("Desk lamp");display.press("Tab")
            expect(lamp).to_have_attribute("aria-label","Desk lamp · Off")
            page.get_by_label("Hide display name").check()
            expect(lamp).to_have_attribute("aria-label","Off")
            rows[1]["state"]="on"
            expect(lamp).to_have_attribute("aria-label","On",timeout=12000)
            page.get_by_label("Hide display name").uncheck()
            domain.select_option("cover")
            expect(entity).to_have_value("")
            expect(entity.locator("option")).to_have_count(2)
            entity.select_option("cover.blind")
            title=page.locator("#core-screen .canvas-widget.selected .native-title")
            expect(title).to_have_text("Desk lamp")
            display.fill("");display.press("Tab")
            expect(title).to_have_text("blind")
            expect(display).to_have_value("blind")
