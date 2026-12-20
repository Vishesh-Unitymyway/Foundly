import logging
from typing import Protocol

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)


class TransientEmailDeliveryError(Exception):
    pass


class PermanentEmailDeliveryError(Exception):
    pass


class EmailProvider(Protocol):
    def send(self, recipient: str, subject: str, text_body: str, html_body: str) -> bool: ...


class SesEmailProvider:
    def __init__(self, from_email: str, region_name: str | None = None) -> None:
        self._from_email = from_email
        self._client = boto3.client("sesv2", region_name=region_name)

    def send(self, recipient: str, subject: str, text_body: str, html_body: str) -> bool:
        try:
            response = self._client.send_email(
                FromEmailAddress=self._from_email,
                Destination={"ToAddresses": [recipient]},
                Content={
                    "Simple": {
                        "Subject": {
                            "Data": " ".join(subject.splitlines()),
                            "Charset": "UTF-8",
                        },
                        "Body": {
                            "Text": {"Data": text_body, "Charset": "UTF-8"},
                            "Html": {"Data": html_body, "Charset": "UTF-8"},
                        },
                    }
                },
            )
        except ClientError as error:
            error_code = error.response.get("Error", {}).get("Code", "Unknown")
            logger.error("SES organization email delivery failed; code=%s", error_code)
            transient_codes = {
                "InternalFailure",
                "RequestTimeout",
                "ServiceUnavailable",
                "Throttling",
                "TooManyRequestsException",
            }
            error_type = (
                TransientEmailDeliveryError
                if error_code in transient_codes
                else PermanentEmailDeliveryError
            )
            raise error_type(error_code) from error
        except BotoCoreError as error:
            logger.error(
                "SES organization email delivery failed; error_type=%s",
                type(error).__name__,
            )
            raise TransientEmailDeliveryError(type(error).__name__) from error
        return bool(response.get("MessageId"))


class UnconfiguredEmailProvider:
    def send(self, recipient: str, subject: str, text_body: str, html_body: str) -> bool:
        logger.error("Organization email delivery is unavailable because SES is not configured")
        return False
