import hashlib
import math
import os
import re
from decimal import Decimal
from time import perf_counter

import openai

from backend import config

PRICES = {
    "gpt-5.4-mini": ("0.75", "4.50"), "gpt-5-mini": ("0.25", "2.00"),
    "gpt-5-nano": ("0.05", "0.40"), "gpt-4o-mini": ("0.15", "0.60"),
    "gpt-4.1-mini": ("0.40", "1.60"), "gpt-4.1": ("2.00", "8.00"),
    "gpt-6-luna": ("0.10", "0.50"), "gpt-6.2-sol": ("2.00", "10.00"),
    "text-embedding-3-small": ("0.02", "0"),
}
CLIENT = openai.OpenAI(api_key=config.OPENAI_KEY, timeout=14, max_retries=0) if config.LIVE else None
REASONING = {"reasoning": {"effort": "low"}} if config.MODEL.startswith(("gpt-5", "gpt-6")) else {}


class AIError(Exception):
    def __init__(self, code, retry=False):
        self.code = code
        self.retry = retry
        super().__init__(code)


def estimate_cost(model, tokens_in, tokens_out):
    rates = PRICES.get(model)
    configured = (os.getenv("OPENAI_INPUT_USD_PER_MTOK"), os.getenv("OPENAI_OUTPUT_USD_PER_MTOK"))
    if model == config.MODEL and all(configured):
        rates = configured
    if rates is None:
        return None
    return (tokens_in * Decimal(rates[0]) + tokens_out * Decimal(rates[1])) / 1_000_000


class Trace:
    def __init__(self):
        self.events = []

    def record(self, operation, model, start, usage=None, error=None):
        tokens_in = int(getattr(usage, "input_tokens", getattr(usage, "prompt_tokens", 0)) or 0)
        tokens_out = int(getattr(usage, "output_tokens", 0) or 0)
        self.events.append((
            operation, "openai" if config.LIVE else "demo", model, round((perf_counter() - start) * 1000),
            tokens_in, tokens_out, estimate_cost(model, tokens_in, tokens_out) if config.LIVE else Decimal(0), error,
        ))

    def flush(self, db, org_id, workflow_id=None):
        if self.events:
            with db.cursor() as cursor:
                cursor.executemany(
                    """insert into ai_traces(org_id,workflow_id,operation,provider,model,latency_ms,
                       input_tokens,output_tokens,estimated_usd,error_code) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [(org_id, workflow_id, *event) for event in self.events],
                )

    def invoke(self, operation, model, call):
        start = perf_counter()
        try:
            result = call()
        except openai.RateLimitError:
            error = AIError("provider_rate_limit", True)
        except (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError):
            error = AIError("provider_unavailable", True)
        except openai.APIError:
            error = AIError("provider_request_failed")
        except ValueError:
            error = AIError("invalid_model_output")
        else:
            self.record(operation, model, start, result.usage)
            return result
        self.record(operation, model, start, error=error.code)
        raise error

    def structured(self, operation, instructions, untrusted_data, schema):
        result = self.invoke(operation, config.MODEL, lambda: CLIENT.responses.parse(
            model=config.MODEL, instructions=instructions, input=untrusted_data, text_format=schema,
            max_output_tokens=3200, store=False, **REASONING,
        ))
        if result.output_parsed is None:
            self.events[-1] = (*self.events[-1][:-1], "invalid_model_output")
            raise AIError("invalid_model_output")
        return result.output_parsed

    def embeddings(self, texts):
        if not config.LIVE:
            start = perf_counter()
            vectors = [demo_vector(value) for value in texts]
            self.record("embedding", "demo-hash-v1", start)
            return vectors
        result = self.invoke("embedding", config.EMBED_MODEL, lambda: CLIENT.embeddings.create(
            model=config.EMBED_MODEL, input=texts, dimensions=config.EMBED_DIM,
        ))
        if len(result.data) != len(texts) or any(
            len(item.embedding) != config.EMBED_DIM or not all(map(math.isfinite, item.embedding))
            for item in result.data
        ):
            self.events[-1] = (*self.events[-1][:-1], "invalid_embedding")
            raise AIError("invalid_embedding")
        return [item.embedding for item in sorted(result.data, key=lambda item: item.index)]


def demo_vector(text):
    vector = [0.0] * config.EMBED_DIM
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        key = hashlib.blake2s(word.encode(), digest_size=4).digest()
        vector[int.from_bytes(key, "big") % len(vector)] += 1
    length = math.sqrt(sum(value * value for value in vector)) or 1
    return [round(value / length, 7) for value in vector]


def vector_literal(vector):
    return "[" + ",".join(map(str, vector)) + "]"


def embedding_space():
    return config.EMBED_MODEL + ":256" if config.LIVE else "demo-hash-v1"
