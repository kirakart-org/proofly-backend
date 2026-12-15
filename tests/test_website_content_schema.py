
from ai.website_builder.schemas.website_content import (
    WebsiteContent,
    WebsiteSectionContent,
    WebsiteItem,
    ButtonContent,
)


def test_website_content_schema():
    content = WebsiteContent(
        business_name="Zepto Corporations",
        tagline="Everyday essentials made convenient",
        sections=[
            WebsiteSectionContent(
                type="hero",
                headline="Your everyday essentials",
                description="Shop groceries and daily essentials.",
                primary_cta=ButtonContent(
                    label="Explore Products",
                    action="scroll",
                ),
            ),
            WebsiteSectionContent(
                type="featured_products",
                headline="Popular Products",
                items=[
                    WebsiteItem(
                        id=1,
                        title="Fresh Apples",
                        price=149,
                        currency="INR",
                        image_url="https://example.com/apple.jpg",
                    )
                ],
            ),
        ],
    )

    assert content.business_name == "Zepto Corporations"
    assert len(content.sections) == 2
    assert content.sections[1].items[0].price == 149
