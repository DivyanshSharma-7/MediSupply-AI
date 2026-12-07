"""Descriptive inventory threshold status helpers (no prediction logic)."""


def classify_stock_status(quantity_on_hand: int, safety_stock: int, minimum_stock: int) -> str:
    """Classify current stock strictly against configured threshold levels."""
    if quantity_on_hand <= safety_stock:
        return "critical"
    if quantity_on_hand <= minimum_stock:
        return "low"
    if minimum_stock > 0 and quantity_on_hand >= int(minimum_stock * 2.5):
        return "surplus"
    return "healthy"
