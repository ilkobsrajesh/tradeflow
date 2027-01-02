"""Traces, metrics and JSON logs. Never record the question, the answer or a key in any of them."""
import json
import logging
import sys

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def buckets(name, edges):
    return View(instrument_name=name, aggregation=ExplicitBucketHistogramAggregation(edges))


tracer_provider = TracerProvider()
tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(tracer_provider)
tracer = trace.get_tracer("tradeflow/assistant")

meter_provider = MeterProvider(
    metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15000)],
    views=[buckets("tradeflow.assistant.latency", [0.5, 1, 2, 3, 4, 5, 7.5, 10, 15, 20, 30, 60]),
           buckets("tradeflow.assistant.conversation.tokens", [250, 500, 1000, 1500, 2000, 3000, 5000, 10000]),
           buckets("tradeflow.assistant.conversation.cost", [0.0001, 0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.05])])
metrics.set_meter_provider(meter_provider)
meter = metrics.get_meter("tradeflow/assistant")
requests = meter.create_counter("tradeflow.assistant.requests", description="Questions, by outcome and prompt version")
latency = meter.create_histogram("tradeflow.assistant.latency", unit="s", description="Seconds to answer a question")
tokens = meter.create_histogram("tradeflow.assistant.conversation.tokens", description="Input and output tokens per conversation")
cost = meter.create_histogram("tradeflow.assistant.conversation.cost", description="List-price USD per conversation")

faq_cache = meter.create_counter("tradeflow.assistant.faq.cache", description="Public questions, by cache result: hit or miss")
escalations = meter.create_counter("tradeflow.assistant.escalations", description="Questions sent to the deep model, by reason and result")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {"time": self.formatTime(record), "level": record.levelname, "msg": record.getMessage()}
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            entry["trace_id"] = format(ctx.trace_id, "032x")
            entry["span_id"] = format(ctx.span_id, "016x")
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
log = logging.getLogger("assistant")
log.addHandler(handler)
log.setLevel(logging.INFO)
log.propagate = False


def shutdown():
    tracer_provider.shutdown()
    meter_provider.shutdown()
