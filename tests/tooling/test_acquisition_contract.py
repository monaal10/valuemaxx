"""Campaign capture stays optional, tenant-bound and on the capability projection."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_campaign_capture_is_installed_before_authentication() -> None:
    main = (ROOT / "web/console/src/main.tsx").read_text()
    assert main.index("captureBrowserAcquisition();") < main.index("createRoot(root)")


def test_only_new_organization_is_bound_before_delivery() -> None:
    onboarding = (ROOT / "web/console/src/routes/Onboarding.tsx").read_text()
    assert onboarding.index("await createOrganization(") < onboarding.index(
        "bindBrowserAcquisition(org.id)"
    )
    assert onboarding.index("await setActiveOrganization(org.id)") < onboarding.index(
        "deliverBrowserAcquisition(org.id,"
    )
    source = (ROOT / "web/console/src/lib/acquisition.ts").read_text()
    assert "context.organizationId !== organizationId" in source
    assert "void deliverAcquisition(" in source
    assert "referrer" not in source.lower().replace(
        "referrer,", ""
    )  # Never collect a raw referrer.


def test_landing_bundle_ships_the_campaign_bridge() -> None:
    assert "web/landing/acquisition.js" in (ROOT / "cloudflare/landing/build.sh").read_text()
    assert 'src="/acquisition.js"' in (ROOT / "web/landing/index.html").read_text()
