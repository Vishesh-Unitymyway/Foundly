import json
import math
import time
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError


class EmbeddingProviderError(RuntimeError):
    pass


class BedrockEmbeddingProvider:
    TRANSIENT_ERRORS = {
        "InternalServerException",
        "ModelNotReadyException",
        "RequestTimeout",
        "ServiceUnavailableException",
        "ThrottlingException",
        "TooManyRequestsException",
    }

    def __init__(
        self,
        model_id: str,
        region_name: str,
        max_attempts: int = 2,
    ) -> None:
        if "embed" not in model_id.casefold():
            raise ValueError("BEDROCK_MODEL_ID must identify an embedding model.")
        self.model_id = model_id
        self._client = boto3.client("bedrock-runtime", region_name=region_name)
        self._max_attempts = max(1, min(max_attempts, 3))

    def embed(self, text: str) -> list[float]:
        if not text.strip() or len(text) > 4000:
            raise EmbeddingProviderError("Embedding input must contain 1-4000 characters.")
        request = json.dumps({"inputText": text}).encode("utf-8")
        for attempt in range(self._max_attempts):
            try:
                response = self._client.invoke_model(
                    modelId=self.model_id,
                    body=request,
                    contentType="application/json",
                    accept="application/json",
                )
                payload: Any = json.loads(response["body"].read())
                embedding = payload.get("embedding")
                if (
                    not isinstance(embedding, list)
                    or not embedding
                    or any(
                        not isinstance(value, (int, float)) or not math.isfinite(float(value))
                        for value in embedding
                    )
                ):
                    raise EmbeddingProviderError("Bedrock returned an invalid embedding vector.")
                return [float(value) for value in embedding]
            except ClientError as error:
                code = error.response.get("Error", {}).get("Code")
                if code not in self.TRANSIENT_ERRORS or attempt + 1 == self._max_attempts:
                    raise EmbeddingProviderError("Bedrock embedding request failed.") from error
                time.sleep(0.1 * (2**attempt))
            except (BotoCoreError, KeyError, TypeError, json.JSONDecodeError) as error:
                raise EmbeddingProviderError("Bedrock embedding response was invalid.") from error
        raise EmbeddingProviderError("Bedrock embedding attempts were exhausted.")
