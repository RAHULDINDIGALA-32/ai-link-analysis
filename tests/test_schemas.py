from app.schemas import SEOImprovements


def test_seo_lengths_are_normalized_at_schema_boundary() -> None:
    seo = SEOImprovements(
        recommended_title="A very long title that exceeds the SEO title limit and should be clipped safely",
        meta_description="This is a deliberately long meta description that exceeds the supported maximum length and should be clipped at a word boundary before the response is returned to the API consumer.",
    )
    assert len(seo.recommended_title) <= 60
    assert len(seo.meta_description) <= 160
