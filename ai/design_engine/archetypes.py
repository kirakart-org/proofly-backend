"""Design archetypes: coherent families of theme tokens and layout variants.

Each option list is ordered by preference. The first entry is the archetype's
signature choice; later entries are compatible alternatives.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Archetype:
    name: str
    label: str
    description: str
    preset: str
    theme: dict[str, tuple[str, ...]]
    variants: dict[str, tuple[str, ...]]
    order: tuple[str, ...]
    emphasis: str = "testimonials"
    emphasis_tone: str = "inverse"
    footer_tone: str = "inverse"
    components: dict[str, str] = field(default_factory=dict)


ARCHETYPES: dict[str, Archetype] = {
    a.name: a
    for a in (
        Archetype(
            name="artisan_warm",
            label="Artisan warm",
            description="Handmade, neighbourly and warm; suits bakeries, cafes and craft makers.",
            preset="bakery",
            theme={
                "palette": ("hearth", "blush"),
                "typography": ("editorial", "classic"),
                "corners": ("soft", "round"),
                "density": ("regular", "airy"),
                "layout_width": ("narrow", "standard"),
                "image_treatment": ("warm", "natural"),
            },
            variants={
                "Navbar": ("centered", "classic"),
                "Hero": ("asymmetric", "editorial", "split"),
                "ProductGrid": ("horizontal", "featured", "two-column", "menu"),
                "BrandStory": ("reversed", "split"),
                "ImageGallery": ("collage", "masonry", "grid"),
                "Testimonials": ("quote", "minimal", "cards"),
                "ContactSection": ("centered", "split"),
                "Footer": ("wordmark", "centered"),
            },
            order=("products", "about", "portfolio", "services", "testimonials"),
        ),
        Archetype(
            name="culinary_classic",
            label="Culinary classic",
            description="Appetising and hospitable with a menu-first structure; suits restaurants and dining.",
            preset="bakery",
            theme={
                "palette": ("sage", "hearth", "noir"),
                "typography": ("classic", "editorial"),
                "corners": ("sharp", "soft"),
                "density": ("regular", "compact"),
                "layout_width": ("standard", "wide"),
                "image_treatment": ("warm", "vivid"),
            },
            variants={
                "Navbar": ("transparent", "centered", "classic"),
                "Hero": ("fullscreen", "editorial", "split"),
                "ProductGrid": ("menu", "three-column", "horizontal"),
                "BrandStory": ("split", "centered"),
                "ImageGallery": ("mosaic", "filmstrip", "grid"),
                "Testimonials": ("spotlight", "cards", "carousel"),
                "ContactSection": ("split", "cards", "centered"),
                "Footer": ("columns", "centered"),
            },
            order=("products", "portfolio", "about", "services", "testimonials"),
            emphasis="about",
        ),
        Archetype(
            name="cinematic_luxury",
            label="Cinematic luxury",
            description="Dark, spacious and image-led; suits luxury photography, film and premium studios.",
            preset="photographer",
            theme={
                "palette": ("noir",),
                "typography": ("cinematic", "classic"),
                "corners": ("sharp",),
                "density": ("airy",),
                "layout_width": ("wide", "standard"),
                "image_treatment": ("cinematic", "mono"),
            },
            variants={
                "Navbar": ("transparent", "minimal"),
                "Hero": ("fullscreen", "editorial", "asymmetric"),
                "ProductGrid": ("two-column", "horizontal", "menu"),
                "BrandStory": ("centered", "reversed", "split"),
                "ImageGallery": ("masonry", "collage", "filmstrip", "grid"),
                "Testimonials": ("spotlight", "minimal", "carousel"),
                "ContactSection": ("split", "centered"),
                "Footer": ("centered", "wordmark"),
            },
            order=("portfolio", "about", "services", "products", "testimonials"),
            emphasis_tone="muted",
            footer_tone="muted",
        ),
        Archetype(
            name="bold_studio",
            label="Bold studio",
            description="Confident, high-contrast and energetic; suits agencies, startups and tech teams.",
            preset="agency",
            theme={
                "palette": ("volt", "coastal"),
                "typography": ("bold", "modern"),
                "corners": ("round", "soft"),
                "density": ("compact", "regular"),
                "layout_width": ("standard", "wide"),
                "image_treatment": ("vivid", "natural"),
            },
            variants={
                "Navbar": ("announcement", "floating", "classic"),
                "Hero": ("centered", "asymmetric", "split"),
                "ProductGrid": ("three-column", "cards", "featured", "two-column"),
                "BrandStory": ("split", "reversed"),
                "ImageGallery": ("grid", "mosaic", "filmstrip"),
                "Testimonials": ("cards", "carousel", "quote"),
                "ContactSection": ("cards", "split", "centered"),
                "Footer": ("columns", "wordmark"),
            },
            order=("services", "portfolio", "testimonials", "products", "about"),
            emphasis_tone="accent",
            components={"portfolio": "ProductGrid"},
        ),
        Archetype(
            name="independent_craft",
            label="Independent craft",
            description="Personal, clear and approachable; suits freelancers, consultants and solo creators.",
            preset="default",
            theme={
                "palette": ("coastal", "sage", "blush"),
                "typography": ("modern", "editorial"),
                "corners": ("soft", "round"),
                "density": ("regular", "airy"),
                "layout_width": ("narrow", "standard"),
                "image_treatment": ("natural", "mono"),
            },
            variants={
                "Navbar": ("floating", "minimal", "classic"),
                "Hero": ("split", "centered", "editorial"),
                "ProductGrid": ("two-column", "horizontal", "three-column", "menu"),
                "BrandStory": ("reversed", "split"),
                "ImageGallery": ("filmstrip", "grid", "masonry"),
                "Testimonials": ("minimal", "quote", "cards"),
                "ContactSection": ("centered", "split"),
                "Footer": ("centered", "columns"),
            },
            order=("about", "services", "portfolio", "testimonials", "products"),
            emphasis="services",
            emphasis_tone="muted",
            footer_tone="muted",
            components={"services": "BrandStory"},
        ),
        Archetype(
            name="calm_wellness",
            label="Calm wellness",
            description="Soft, gentle and restorative; suits beauty, wellness, florists and care services.",
            preset="default",
            theme={
                "palette": ("blush", "sage"),
                "typography": ("classic", "editorial"),
                "corners": ("round", "soft"),
                "density": ("airy", "regular"),
                "layout_width": ("standard", "narrow"),
                "image_treatment": ("natural", "warm"),
            },
            variants={
                "Navbar": ("centered", "floating"),
                "Hero": ("editorial", "split", "centered"),
                "ProductGrid": ("masonry", "two-column", "three-column"),
                "BrandStory": ("centered", "split"),
                "ImageGallery": ("collage", "masonry", "grid"),
                "Testimonials": ("quote", "spotlight", "cards"),
                "ContactSection": ("split", "centered"),
                "Footer": ("centered", "columns"),
            },
            order=("services", "products", "about", "portfolio", "testimonials"),
            emphasis_tone="muted",
            footer_tone="muted",
        ),
        Archetype(
            name="modern_commerce",
            label="Modern commerce",
            description="Clean and product-focused; suits shops, retail and online stores.",
            preset="default",
            theme={
                "palette": ("coastal", "volt", "sage"),
                "typography": ("modern", "bold"),
                "corners": ("soft", "round"),
                "density": ("compact", "regular"),
                "layout_width": ("wide", "standard"),
                "image_treatment": ("natural", "vivid"),
            },
            variants={
                "Navbar": ("classic", "announcement", "floating"),
                "Hero": ("split", "centered", "fullscreen"),
                "ProductGrid": ("cards", "three-column", "featured", "masonry"),
                "BrandStory": ("split", "reversed"),
                "ImageGallery": ("grid", "mosaic", "filmstrip"),
                "Testimonials": ("carousel", "cards", "quote"),
                "ContactSection": ("cards", "centered"),
                "Footer": ("columns", "centered"),
            },
            order=("products", "services", "testimonials", "portfolio", "about"),
        ),
        Archetype(
            name="refined_professional",
            label="Refined professional",
            description="Trustworthy, structured and understated; suits professional and local services.",
            preset="default",
            theme={
                "palette": ("coastal", "sage", "noir"),
                "typography": ("modern", "classic"),
                "corners": ("sharp", "soft"),
                "density": ("regular", "compact"),
                "layout_width": ("standard", "wide"),
                "image_treatment": ("natural", "mono"),
            },
            variants={
                "Navbar": ("classic", "minimal", "floating"),
                "Hero": ("split", "editorial", "centered"),
                "ProductGrid": ("three-column", "two-column", "horizontal", "menu"),
                "BrandStory": ("split", "reversed"),
                "ImageGallery": ("grid", "mosaic", "filmstrip"),
                "Testimonials": ("cards", "minimal", "carousel"),
                "ContactSection": ("split", "cards", "centered"),
                "Footer": ("columns", "centered"),
            },
            order=("services", "about", "testimonials", "portfolio", "products"),
        ),
    )
}

DEFAULT_ARCHETYPE = "refined_professional"
