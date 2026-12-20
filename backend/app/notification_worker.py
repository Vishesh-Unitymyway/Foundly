from app.api.v1.container import get_email_delivery_service


def handler(_event: dict, _context: object) -> dict[str, int]:
    delivered = get_email_delivery_service().process_pending()
    return {"delivered": delivered}
