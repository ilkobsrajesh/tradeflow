package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"math"
	"net"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/segmentio/kafka-go"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/trace"
)

var (
	tracer   = otel.Tracer("tradeflow/matching")
	logger   = slog.New(slog.NewJSONHandler(os.Stdout, nil))
	db       *pgxpool.Pool
	writer   *kafka.Writer
	inTopic  = env("TOPIC_IN", "orders.checked")
	outTopic = env("TOPIC_OUT", "trades.executed")
	maxAge   = envFloat("MAX_PRICE_AGE_SECONDS", 10)
	spread   = envFloat("SPREAD", 0.0005)
)

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

func envFloat(k string, d float64) float64 {
	if f, err := strconv.ParseFloat(os.Getenv(k), 64); err == nil {
		return f
	}
	return d
}

type headerCarrier struct{ headers *[]kafka.Header }

func (c headerCarrier) Get(key string) string {
	for _, h := range *c.headers {
		if h.Key == key {
			return string(h.Value)
		}
	}
	return ""
}

func (c headerCarrier) Set(key, val string) {
	for i, h := range *c.headers {
		if h.Key == key {
			(*c.headers)[i].Value = []byte(val)
			return
		}
	}
	*c.headers = append(*c.headers, kafka.Header{Key: key, Value: []byte(val)})
}

func (c headerCarrier) Keys() []string {
	keys := make([]string, 0, len(*c.headers))
	for _, h := range *c.headers {
		keys = append(keys, h.Key)
	}
	return keys
}

func logCtx(ctx context.Context, level slog.Level, msg string, args ...any) {
	if sc := trace.SpanContextFromContext(ctx); sc.IsValid() {
		args = append(args, "trace_id", sc.TraceID().String(), "span_id", sc.SpanID().String())
	}
	logger.Log(ctx, level, msg, args...)
}

type order struct {
	OrderID  string  `json:"order_id"`
	ClientID string  `json:"client_id"`
	Symbol   string  `json:"symbol"`
	Side     string  `json:"side"`
	Qty      int     `json:"qty"`
	Price    float64 `json:"price"`
}

func dbSpan(ctx context.Context, op, table string) (context.Context, trace.Span) {
	return tracer.Start(ctx, op+" "+table, trace.WithSpanKind(trace.SpanKindClient),
		trace.WithAttributes(attribute.String("db.system", "postgresql"), attribute.String("db.operation", op), attribute.String("db.sql.table", table)))
}

func marketPrice(ctx context.Context, symbol string) (float64, float64, error) {
	ctx, span := dbSpan(ctx, "SELECT", "prices")
	defer span.End()
	var price, age float64
	err := db.QueryRow(ctx, `SELECT price::float8, EXTRACT(EPOCH FROM now() - updated_at)::float8 FROM prices WHERE symbol = $1`, symbol).Scan(&price, &age)
	if err == nil {
		span.SetAttributes(attribute.Float64("market.price", price), attribute.Float64("market.price_age_seconds", age))
	}
	return price, age, err
}

func reject(ctx context.Context, o order, reason string) error {
	ctx, span := dbSpan(ctx, "UPDATE", "orders")
	defer span.End()
	tag, err := db.Exec(ctx, `UPDATE orders SET status = 'REJECTED', risk_reason = $2, updated_at = now() WHERE id = $1::uuid AND status = 'RISK_APPROVED'`, o.OrderID, reason)
	if err == nil && tag.RowsAffected() == 0 {
		logCtx(ctx, slog.LevelInfo, "duplicate or replayed message skipped", "order_id", o.OrderID)
		return nil
	}
	logCtx(ctx, slog.LevelInfo, "order rejected", "order_id", o.OrderID, "reason", reason)
	return err
}

func fill(ctx context.Context, o order, execPrice float64) error {
	uctx, span := dbSpan(ctx, "UPDATE", "orders")
	tag, err := db.Exec(uctx, `UPDATE orders SET status = 'FILLED', exec_price = $2, updated_at = now() WHERE id = $1::uuid AND status = 'RISK_APPROVED'`, o.OrderID, execPrice)
	span.End()
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		logCtx(ctx, slog.LevelInfo, "duplicate or replayed message skipped", "order_id", o.OrderID)
		return nil
	}
	pctx, pspan := tracer.Start(ctx, outTopic+" publish", trace.WithSpanKind(trace.SpanKindProducer),
		trace.WithAttributes(attribute.String("messaging.system", "kafka"), attribute.String("messaging.destination.name", outTopic), attribute.String("messaging.operation", "publish")))
	defer pspan.End()
	body, _ := json.Marshal(map[string]any{"trade_id": uuid.NewString(), "order_id": o.OrderID, "client_id": o.ClientID,
		"symbol": o.Symbol, "side": o.Side, "qty": o.Qty, "price": execPrice, "order_price": o.Price})
	headers := []kafka.Header{}
	otel.GetTextMapPropagator().Inject(pctx, headerCarrier{&headers})
	if err := writer.WriteMessages(pctx, kafka.Message{Key: []byte(o.ClientID), Value: body, Headers: headers}); err != nil {
		pspan.RecordError(err)
		pspan.SetStatus(codes.Error, "publish failed")
		return err
	}
	logCtx(ctx, slog.LevelInfo, "order filled", "order_id", o.OrderID, "symbol", o.Symbol, "exec_price", execPrice)
	return nil
}

func process(ctx context.Context, msg kafka.Message) {
	parent := otel.GetTextMapPropagator().Extract(ctx, headerCarrier{&msg.Headers})
	ctx, span := tracer.Start(parent, inTopic+" process", trace.WithSpanKind(trace.SpanKindConsumer),
		trace.WithAttributes(attribute.String("messaging.system", "kafka"), attribute.String("messaging.destination.name", inTopic),
			attribute.String("messaging.operation", "process"), attribute.Int("messaging.kafka.partition", msg.Partition), attribute.Int64("messaging.kafka.offset", msg.Offset)))
	defer span.End()

	var o order
	if err := json.Unmarshal(msg.Value, &o); err != nil {
		span.RecordError(err)
		logCtx(ctx, slog.LevelError, "bad message, skipped", "error", err.Error())
		return
	}
	span.SetAttributes(attribute.String("order.id", o.OrderID), attribute.String("client.id", o.ClientID), attribute.String("order.symbol", o.Symbol))

	price, age, err := marketPrice(ctx, o.Symbol)
	var reason string
	switch {
	case errors.Is(err, pgx.ErrNoRows):
		reason = "no market price for " + o.Symbol
	case err != nil:
		span.RecordError(err)
		span.SetStatus(codes.Error, "price lookup failed")
		logCtx(ctx, slog.LevelError, "price lookup failed", "error", err.Error())
		return
	case age > maxAge:
		reason = fmt.Sprintf("stale market price for %s: %.1fs old (max %.0fs)", o.Symbol, age, maxAge)
	}
	if reason != "" {
		span.SetAttributes(attribute.String("matching.decision", "REJECTED"))
		if err := reject(ctx, o, reason); err != nil {
			span.RecordError(err)
		}
		return
	}
	exec := price * (1 + spread)
	if o.Side == "sell" {
		exec = price * (1 - spread)
	}
	exec = math.Round(exec*10000) / 10000
	span.SetAttributes(attribute.String("matching.decision", "FILLED"), attribute.Float64("trade.price", exec))
	if err := fill(ctx, o, exec); err != nil {
		span.RecordError(err)
		span.SetStatus(codes.Error, "fill failed")
		logCtx(ctx, slog.LevelError, "fill failed", "error", err.Error())
	}
}

func initTracing(ctx context.Context) (*sdktrace.TracerProvider, error) {
	exp, err := otlptracehttp.New(ctx)
	if err != nil {
		return nil, err
	}
	res, err := resource.New(ctx, resource.WithFromEnv(), resource.WithTelemetrySDK(), resource.WithHost())
	if err != nil {
		return nil, err
	}
	tp := sdktrace.NewTracerProvider(sdktrace.WithBatcher(exp), sdktrace.WithResource(res))
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(propagation.TraceContext{}, propagation.Baggage{}))
	return tp, nil
}

func connectDB(ctx context.Context) (*pgxpool.Pool, error) {
	var lastErr error
	for i := 0; i < 60; i++ {
		pool, err := pgxpool.New(ctx, "")
		if err == nil {
			if _, err = pool.Exec(ctx, `ALTER TABLE orders ADD COLUMN IF NOT EXISTS exec_price numeric(18,4)`); err == nil {
				return pool, nil
			}
			pool.Close()
		}
		lastErr = err
		logger.Info("waiting for database and orders table", "error", err.Error())
		time.Sleep(2 * time.Second)
	}
	return nil, lastErr
}

func ensureTopic(broker, topic string) error {
	conn, err := kafka.Dial("tcp", broker)
	if err != nil {
		return err
	}
	defer conn.Close()
	if _, err := conn.ReadPartitions(topic); err == nil {
		return nil
	}
	ctrl, err := conn.Controller()
	if err != nil {
		return err
	}
	cc, err := kafka.Dial("tcp", net.JoinHostPort(ctrl.Host, strconv.Itoa(ctrl.Port)))
	if err != nil {
		return err
	}
	defer cc.Close()
	if err := cc.CreateTopics(kafka.TopicConfig{Topic: topic, NumPartitions: 3, ReplicationFactor: 1}); err != nil {
		if _, perr := conn.ReadPartitions(topic); perr == nil {
			return nil
		}
		return err
	}
	return nil
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer stop()
	tp, err := initTracing(ctx)
	if err != nil {
		logger.Error("tracing init failed", "error", err.Error())
		os.Exit(1)
	}
	defer func() {
		sctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = tp.Shutdown(sctx)
	}()
	if db, err = connectDB(ctx); err != nil {
		logger.Error("database not reachable", "error", err.Error())
		os.Exit(1)
	}
	defer db.Close()

	broker := env("KAFKA_BROKERS", "kafka:9092")
	for _, t := range []string{inTopic, outTopic} {
		for i := 0; i < 30; i++ {
			if err = ensureTopic(broker, t); err == nil {
				break
			}
			time.Sleep(2 * time.Second)
		}
		if err != nil {
			logger.Error("kafka topic setup failed", "topic", t, "error", err.Error())
			os.Exit(1)
		}
	}
	writer = &kafka.Writer{Addr: kafka.TCP(broker), Topic: outTopic, Balancer: &kafka.Hash{}, RequiredAcks: kafka.RequireOne, BatchTimeout: 10 * time.Millisecond}
	defer writer.Close()
	reader := kafka.NewReader(kafka.ReaderConfig{Brokers: []string{broker}, GroupID: "matching", Topic: inTopic, MaxWait: 250 * time.Millisecond})
	defer reader.Close()

	logger.Info("matching consuming", "topic", inTopic, "max_price_age_seconds", maxAge)
	for {
		msg, err := reader.FetchMessage(ctx)
		if err != nil {
			if ctx.Err() != nil {
				return
			}
			logger.Error("fetch failed", "error", err.Error())
			time.Sleep(time.Second)
			continue
		}
		process(ctx, msg)
		if err := reader.CommitMessages(ctx, msg); err != nil && ctx.Err() == nil {
			logger.Error("commit failed", "error", err.Error())
		}
	}
}
