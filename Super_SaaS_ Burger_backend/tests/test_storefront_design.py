from pydantic import ValidationError
import pytest

from app.schemas.storefront_design import StorefrontBanner, StorefrontDesign


def test_storefront_design_persists_order_and_round_trips_category_keys():
    design = StorefrontDesign(
        banners=[
            StorefrontBanner(name="Primeiro", image_url="https://assets.example/first.webp"),
            StorefrontBanner(name="Segundo", image_url="https://assets.example/second.webp", active=False),
        ],
        category_icons={5: "drink"},
    )
    restored = StorefrontDesign.model_validate(design.model_dump(mode="json"))
    assert [banner.name for banner in restored.banners] == ["Primeiro", "Segundo"]
    assert restored.category_icons == {5: "drink"}
    assert not restored.banners[1].active


@pytest.mark.parametrize("fields", [
    {"action": "product"},
    {"action": "coupon"},
    {"action": "external", "external_url": "javascript:alert(1)"},
    {"starts_on": "2026-12-02", "ends_on": "2026-12-01"},
])
def test_banner_rejects_invalid_destination_or_dates(fields):
    with pytest.raises(ValidationError):
        StorefrontBanner(name="Oferta", image_url="https://assets.example/banner.webp", **fields)
