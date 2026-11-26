from urllib.parse import urlsplit

from app.schemas import Analysis, ComparisonRow


def post_process(analysis: Analysis, website: str, brand_name: str = "") -> Analysis:
    own_domain = (urlsplit(website).hostname or "").lower()
    competitors = []
    seen = set()
    for competitor in analysis.competitor_analysis.competitors:
        domain = (urlsplit(str(competitor.website)).hostname or "").lower() if competitor.website else ""
        key = competitor.name.strip().lower()
        if not key or key in seen or domain == own_domain or key == brand_name.strip().lower():
            continue
        seen.add(key)
        competitors.append(competitor.model_copy(update={"source": "ai_generated_suggestion"}))
    rows = [ComparisonRow(aspect="Primary service", your_brand=", ".join(analysis.competitor_analysis.main_products_services), competitors={c.name: c.main_service for c in competitors})]
    analysis.competitor_analysis = analysis.competitor_analysis.model_copy(update={"competitors": competitors, "comparison_table": rows})
    return analysis
