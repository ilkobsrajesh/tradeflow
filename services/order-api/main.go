package main

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/segmentio/kafka-go"
	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/trace"
)

const topic = "orders.new"

const schema = `CREATE TABLE IF NOT EXISTS orders (
  id uuid PRIMARY KEY, client_id text NOT NULL, symbol text NOT NULL, side text NOT NULL,
  qty integer NOT NULL, price numeric(18,4) NOT NULL, status text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())`

var (
	tracer = otel.Tracer("tradeflow/order-api")
	logger = slog.New(slog.NewJSONHandler(os.Stdout, nil))
	db     *pgxpool.Pool
	writer *kafka.Writer
)

// headerCarrier lets OpenTelemetry read and write trace context in Kafka message headers.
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

type orderRequest struct {
	ClientID string  `json:"client_id"`
	Symbol   string  `json:"symbol"`
	Side     string  `json:"side"`
	Qty      int     `json:"qty"`
	Price    float64 `json:"price"`
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func fail(ctx context.Context, span trace.Span, w http.ResponseWriter, msg string, err error) {
	span.RecordError(err)
	span.SetStatus(codes.Error, msg)
	logCtx(ctx, slog.LevelError, msg, "error", err.Error())
	writeJSON(w, http.StatusInternalServerError, map[string]string{"error": msg})
}

func createOrder(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	span := trace.SpanFromContext(ctx)
	var req orderRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid JSON"})
		return
	}
	if req.ClientID == "" || req.Symbol == "" || (req.Side != "buy" && req.Side != "sell") || req.Qty <= 0 || req.Price <= 0 {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "client_id, symbol, side (buy|sell), qty > 0 and price > 0 are required"})
		return
	}
	id := uuid.NewString()
	span.SetAttributes(attribute.String("order.id", id), attribute.String("client.id", req.ClientID),
		attribute.String("order.symbol", req.Symbol), attribute.String("order.side", req.Side), attribute.Int("order.qty", req.Qty))

	if err := insertOrder(ctx, id, req); err != nil {
		fail(ctx, span, w, "insert order failed", err)
		return
	}
	if err := publish(ctx, id, req); err != nil {
		fail(ctx, span, w, "publish order event failed", err)
		return
	}
	logCtx(ctx, slog.LevelInfo, "order accepted", "order_id", id, "client_id", req.ClientID, "symbol", req.Symbol)
	writeJSON(w, http.StatusAccepted, map[string]string{"order_id": id, "status": "NEW"})
}

func insertOrder(ctx context.Context, id string, req orderRequest) error {
	ctx, span := tracer.Start(ctx, "INSERT orders", trace.WithSpanKind(trace.SpanKindClient),
		trace.WithAttributes(attribute.String("db.system", "postgresql"), attribute.String("db.operation", "INSERT"), attribute.String("db.sql.table", "orders")))
	defer span.End()
	_, err := db.Exec(ctx, `INSERT INTO orders (id, client_id, symbol, side, qty, price, status) VALUES ($1, $2, $3, $4, $5, $6, 'NEW')`,
		id, req.ClientID, req.Symbol, req.Side, req.Qty, req.Price)
	if err != nil {
		span.RecordError(err)
		span.SetStatus(codes.Error, "insert failed")
	}
	return err
}

func publish(ctx context.Context, id string, req orderRequest) error {
	ctx, span := tracer.Start(ctx, topic+" publish", trace.WithSpanKind(trace.SpanKindProducer),
		trace.WithAttributes(attribute.String("messaging.system", "kafka"), attribute.String("messaging.destination.name", topic), attribute.String("messaging.operation", "publish")))
	defer span.End()
	body, _ := json.Marshal(map[string]any{"order_id": id, "client_id": req.ClientID, "symbol": req.Symbol, "side": req.Side, "qty": req.Qty, "price": req.Price})
	headers := []kafka.Header{}
	otel.GetTextMapPropagator().Inject(ctx, headerCarrier{&headers})
	err := writer.WriteMessages(ctx, kafka.Message{Key: []byte(req.ClientID), Value: body, Headers: headers})
	if err != nil {
		span.RecordError(err)
		span.SetStatus(codes.Error, "publish failed")
	}
	return err
}

func getOrder(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	id := r.PathValue("id")
	if _, err := uuid.Parse(id); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid order id"})
		return
	}
	var o struct {
		ID       string  `json:"order_id"`
		ClientID string  `json:"client_id"`
		Symbol   string  `json:"symbol"`
		Side     string  `json:"side"`
		Qty      int     `json:"qty"`
		Price    float64 `json:"price"`
		Status   string  `json:"status"`
	}
	dctx, span := tracer.Start(ctx, "SELECT orders", trace.WithSpanKind(trace.SpanKindClient),
		trace.WithAttributes(attribute.String("db.system", "postgresql"), attribute.String("db.operation", "SELECT"), attribute.String("db.sql.table", "orders")))
	err := db.QueryRow(dctx, `SELECT id::text, client_id, symbol, side, qty, price::float8, status FROM orders WHERE id = $1`, id).
		Scan(&o.ID, &o.ClientID, &o.Symbol, &o.Side, &o.Qty, &o.Price, &o.Status)
	span.End()
	if errors.Is(err, pgx.ErrNoRows) {
		writeJSON(w, http.StatusNotFound, map[string]string{"error": "order not found"})
		return
	}
	if err != nil {
		fail(ctx, trace.SpanFromContext(ctx), w, "query order failed", err)
		return
	}
	writeJSON(w, http.StatusOK, o)
}

func initTracing(ctx context.Context) (*sdktrace.TracerProvider, error) {
	exp, err := otlptracehttp.New(ctx) // endpoint from OTEL_EXPORTER_OTLP_ENDPOINT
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
	for i := 0; i < 30; i++ {
		pool, err := pgxpool.New(ctx, "") // connection details from PGHOST, PGUSER, PGPASSWORD, PGDATABASE
		if err == nil {
			if err = pool.Ping(ctx); err == nil {
				return pool, nil
			}
			pool.Close()
		}
		lastErr = err
		time.Sleep(2 * time.Second)
	}
	return nil, lastErr
}

func ensureTopic(broker string) error {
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
	if _, err = db.Exec(ctx, schema); err != nil {
		logger.Error("schema setup failed", "error", err.Error())
		os.Exit(1)
	}

	broker := os.Getenv("KAFKA_BROKERS")
	for i := 0; i < 30; i++ {
		if err = ensureTopic(broker); err == nil {
			break
		}
		time.Sleep(2 * time.Second)
	}
	if err != nil {
		logger.Error("kafka topic setup failed", "error", err.Error())
		os.Exit(1)
	}
	writer = &kafka.Writer{Addr: kafka.TCP(broker), Topic: topic, Balancer: &kafka.Hash{},
		RequiredAcks: kafka.RequireOne, BatchTimeout: 10 * time.Millisecond}
	defer writer.Close()

	mux := http.NewServeMux()
	mux.Handle("POST /orders", otelhttp.NewHandler(http.HandlerFunc(createOrder), "POST /orders"))
	mux.Handle("GET /orders/{id}", otelhttp.NewHandler(http.HandlerFunc(getOrder), "GET /orders/{id}"))
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("ok")) })

	srv := &http.Server{Addr: ":8080", Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	go func() {
		<-ctx.Done()
		sctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		_ = srv.Shutdown(sctx)
	}()
	logger.Info("order-api listening", "addr", srv.Addr)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		logger.Error("server failed", "error", err.Error())
	}
}
